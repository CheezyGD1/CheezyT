"""Cloudflare-backed Deco-AI planner and strict plan validation.

The AI is allowed to select only objects supplied by the Geometry Dash editor
adapter. This module never invents object IDs or writes directly into a level.
"""
from __future__ import annotations

import json
import os
from typing import Any

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator


class ObjectDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    object_id: int = Field(ge=1, le=2_000_000)
    name: str = Field(min_length=1, max_length=100)
    category: str = Field(min_length=1, max_length=40)
    tags: list[str] = Field(default_factory=list, max_length=20)


class DecoPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    level_description: str = Field(min_length=1, max_length=4000)
    style: str = Field(default="modern glow", min_length=1, max_length=80)
    difficulty: str = Field(default="medium", max_length=40)
    bounds: dict[str, float] = Field(
        default_factory=lambda: {"min_x": 0, "max_x": 3000, "min_y": -300, "max_y": 300}
    )
    available_objects: list[ObjectDefinition] = Field(min_length=1, max_length=300)
    existing_objects: list[dict[str, Any]] = Field(default_factory=list, max_length=500)
    max_new_objects: int = Field(default=180, ge=1, le=500)

    @field_validator("bounds")
    @classmethod
    def validate_bounds(cls, bounds: dict[str, float]) -> dict[str, float]:
        required = {"min_x", "max_x", "min_y", "max_y"}
        if set(bounds) != required:
            raise ValueError("bounds must contain min_x, max_x, min_y, and max_y")
        if bounds["min_x"] >= bounds["max_x"] or bounds["min_y"] >= bounds["max_y"]:
            raise ValueError("bounds minimums must be smaller than maximums")
        return bounds


class Placement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    object_id: int = Field(ge=1)
    x: float
    y: float
    rotation: float = Field(default=0, ge=-360, le=360)
    scale: float = Field(default=1, ge=0.25, le=4)
    color: str = Field(default="#FFFFFF", pattern=r"^#[0-9A-Fa-f]{6}$")
    z_layer: int = Field(default=1, ge=-10, le=10)
    group_ids: list[int] = Field(default_factory=list, max_length=10)


class DecoPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    theme: str = Field(min_length=1, max_length=80)
    rationale: str = Field(min_length=1, max_length=1000)
    placements: list[Placement]
    warnings: list[str] = Field(default_factory=list, max_length=20)


def _extract_json(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("AI response did not contain a JSON object")
    value = json.loads(text[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("AI response must be a JSON object")
    return value


async def generate_deco_plan(request: DecoPlanRequest) -> dict[str, Any]:
    worker_url = os.getenv("CLOUDFLARE_DECO_AI_URL", "").rstrip("/")
    shared_secret = os.getenv("DECO_AI_SHARED_SECRET", "")
    if not worker_url or not shared_secret:
        raise HTTPException(
            status_code=503,
            detail="Deco-AI is not configured. Set CLOUDFLARE_DECO_AI_URL and DECO_AI_SHARED_SECRET.",
        )

    payload = request.model_dump()
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=10.0)) as client:
            response = await client.post(
                f"{worker_url}/v1/deco/plan",
                json=payload,
                headers={"Authorization": f"Bearer {shared_secret}"},
            )
        if response.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail=f"Cloudflare Deco-AI returned HTTP {response.status_code}.",
            )
        data = response.json()
        plan = DecoPlan.model_validate(data.get("plan", data))
    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Deco-AI planning failed ({type(exc).__name__}).",
        ) from exc

    catalog = {item.object_id for item in request.available_objects}
    bounds = request.bounds
    validated: list[Placement] = []
    rejected = 0
    for placement in plan.placements:
        if placement.object_id not in catalog:
            rejected += 1
            continue
        if not (
            bounds["min_x"] <= placement.x <= bounds["max_x"]
            and bounds["min_y"] <= placement.y <= bounds["max_y"]
        ):
            rejected += 1
            continue
        validated.append(placement)

    if rejected:
        plan.warnings.append(
            f"{rejected} placement(s) were discarded because the object was not in the editor catalog or coordinates were out of bounds."
        )
    if not validated:
        raise HTTPException(
            status_code=502,
            detail="The AI produced no valid placements. Refresh the editor object catalog and try again.",
        )
    plan.placements = validated[: request.max_new_objects]
    return {
        "ok": True,
        "planner": "cloudflare-workers-ai",
        "format": "cheezyt.deco-plan.v1",
        "plan": plan.model_dump(),
        "stats": {
            "placements": len(plan.placements),
            "catalog_objects": len(catalog),
            "rejected": rejected,
        },
    }
