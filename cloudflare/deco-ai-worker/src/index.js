const MAX_BODY_BYTES = 160_000;

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

function safeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let mismatch = 0;
  for (let i = 0; i < a.length; i++) mismatch |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return mismatch === 0;
}

function parseModelJson(raw) {
  let text = String(raw || "").trim();
  if (text.startsWith("```")) text = text.split("\n", 1)[1]?.replace(/```\s*$/, "").trim() || "";
  const start = text.indexOf("{");
  const end = text.lastIndexOf("}");
  if (start < 0 || end <= start) throw new Error("Model did not return JSON");
  return JSON.parse(text.slice(start, end + 1));
}

function validatePlan(plan, body) {
  if (!plan || typeof plan !== "object" || !Array.isArray(plan.placements)) {
    throw new Error("Invalid plan shape");
  }
  const allowed = new Map(body.available_objects.map((item) => [item.object_id, item]));
  const b = body.bounds;
  const placements = [];
  for (const p of plan.placements) {
    if (!p || !Number.isInteger(p.object_id) || !allowed.has(p.object_id)) continue;
    if (!Number.isFinite(p.x) || !Number.isFinite(p.y)) continue;
    if (p.x < b.min_x || p.x > b.max_x || p.y < b.min_y || p.y > b.max_y) continue;
    const color = /^#[0-9a-fA-F]{6}$/.test(p.color || "") ? p.color : "#FFFFFF";
    placements.push({
      object_id: p.object_id,
      x: p.x,
      y: p.y,
      rotation: Number.isFinite(p.rotation) ? Math.max(-360, Math.min(360, p.rotation)) : 0,
      scale: Number.isFinite(p.scale) ? Math.max(0.25, Math.min(4, p.scale)) : 1,
      color,
      z_layer: Number.isInteger(p.z_layer) ? Math.max(-10, Math.min(10, p.z_layer)) : 1,
      group_ids: Array.isArray(p.group_ids) ? p.group_ids.filter(Number.isInteger).slice(0, 10) : [],
    });
    if (placements.length >= body.max_new_objects) break;
  }
  if (!placements.length) throw new Error("No valid object placements");
  return {
    theme: String(plan.theme || body.style).slice(0, 80),
    rationale: String(plan.rationale || "AI-generated decoration layout.").slice(0, 1000),
    placements,
    warnings: Array.isArray(plan.warnings) ? plan.warnings.map(String).slice(0, 20) : [],
  };
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/health") {
      return json({ ok: true, service: "cheezyt-deco-ai", provider: "cloudflare-workers-ai", configured: Boolean(env.AI && env.DECO_AI_SHARED_SECRET) });
    }
    if (request.method !== "POST" || url.pathname !== "/v1/deco/plan") {
      return json({ error: "Not found" }, 404);
    }
    const supplied = (request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
    if (!safeEqual(supplied, env.DECO_AI_SHARED_SECRET || "")) return json({ error: "Unauthorized" }, 401);
    if (!env.AI || !env.DECO_AI_SHARED_SECRET) return json({ error: "Workers AI binding or shared secret is missing" }, 503);

    const declaredLength = Number(request.headers.get("content-length") || 0);
    if (declaredLength > MAX_BODY_BYTES) return json({ error: "Request too large" }, 413);
    let body;
    try {
      const raw = await request.text();
      if (raw.length > MAX_BODY_BYTES) return json({ error: "Request too large" }, 413);
      body = JSON.parse(raw);
    } catch {
      return json({ error: "Invalid JSON body" }, 400);
    }
    if (!body || !Array.isArray(body.available_objects) || !body.available_objects.length ||
        !body.bounds || !Number.isInteger(body.max_new_objects)) {
      return json({ error: "Missing level bounds, object catalog, or object limit" }, 400);
    }

    const catalog = body.available_objects.slice(0, 300).map((o) => ({
      object_id: o.object_id, name: String(o.name || "").slice(0, 100),
      category: String(o.category || "").slice(0, 40), tags: Array.isArray(o.tags) ? o.tags.slice(0, 20) : [],
    }));
    const system = [
      "You are Deco-AI, an expert Geometry Dash level decorator.",
      "Create a coherent, deliberate decoration plan, not random object spam.",
      "Use ONLY object_id values present in the supplied editor object catalog. Never invent IDs.",
      "Respect the supplied level bounds. Do not change gameplay, hitboxes, or existing objects.",
      "Use visual hierarchy: a restrained palette, repeated motifs, foreground/background depth, rhythm, and negative space.",
      "Do not use image assets, generic stock imagery, or non-Geometry-Dash objects.",
      "Return ONLY valid JSON with keys theme, rationale, placements, warnings.",
      "Each placement: object_id integer, x number, y number, rotation number, scale number, color #RRGGBB, z_layer integer, group_ids integer array.",
      "No markdown, no commentary outside JSON.",
    ].join(" ");
    const user = {
      request: String(body.level_description || "").slice(0, 4000),
      style: String(body.style || "modern glow").slice(0, 80),
      difficulty: String(body.difficulty || "medium").slice(0, 40),
      bounds: body.bounds,
      max_new_objects: Math.min(500, Math.max(1, body.max_new_objects)),
      available_objects: catalog,
      existing_objects: Array.isArray(body.existing_objects) ? body.existing_objects.slice(0, 500) : [],
    };

    try {
      const result = await env.AI.run(env.DECO_AI_MODEL || "@cf/meta/llama-3.1-8b-instruct", {
        messages: [
          { role: "system", content: system },
          { role: "user", content: JSON.stringify(user) },
        ],
        temperature: 0.2,
        max_tokens: 4096,
      });
      const raw = result?.response || result?.result?.response || "";
      const parsed = parseModelJson(raw);
      const plan = validatePlan(parsed, body);
      return json({
        ok: true,
        model: env.DECO_AI_MODEL || "@cf/meta/llama-3.1-8b-instruct",
        plan,
      });
    } catch (error) {
      return json({ error: "AI planning failed", detail: String(error?.message || error).slice(0, 240) }, 502);
    }
  },
};
