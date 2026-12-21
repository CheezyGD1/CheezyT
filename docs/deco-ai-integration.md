# CheezyT Deco-AI architecture

This adds a real model-backed decoration planner. It does not pretend that a chat response or random placement loop is a Geometry Dash level editor.

## Request flow

1. The Geode/editor adapter reads the current level selection and obtains the **real object catalog from the running Geometry Dash installation**.
2. The adapter sends the selected region, style, difficulty, bounds, existing objects, and catalog to `POST /api/deco/plan`.
3. FastAPI authenticates to the private Cloudflare Worker using a server-side shared secret.
4. Cloudflare Workers AI generates a structured decoration plan.
5. The Worker and FastAPI independently reject object IDs that are not in the supplied catalog and positions outside the selected bounds.
6. FastAPI returns `cheezyt.deco-plan.v1`. The Geode adapter previews it and, only after user approval, converts each placement into the game's actual editor object representation.

## Cloudflare deployment

From `cloudflare/deco-ai-worker`:

```sh
npx wrangler login
npx wrangler secret put DECO_AI_SHARED_SECRET
npx wrangler deploy
```

Use a long random secret for the prompt. Do not commit it. Copy the deployed Worker URL, then set these private Render environment variables:

- `CLOUDFLARE_DECO_AI_URL=https://cheezyt-deco-ai.<your-subdomain>.workers.dev`
- `DECO_AI_SHARED_SECRET=<the same secret entered with wrangler>`

The Worker uses the Workers AI binding in `wrangler.toml`. The model can be changed with `DECO_AI_MODEL` after confirming that model is enabled for the Cloudflare account.

Check `GET https://<worker-host>/health` for Worker configuration. Check `GET /api/deco/health` on CheezyT for backend configuration.

## API contract

`POST /api/deco/plan` request:

```json
{
  "level_description": "Industrial neon factory section, strong silhouettes and clean negative space",
  "style": "industrial glow",
  "difficulty": "hard",
  "bounds": { "min_x": 0, "max_x": 1800, "min_y": -240, "max_y": 240 },
  "available_objects": [
    { "object_id": 1, "name": "Example from the live editor catalog", "category": "block", "tags": ["solid"] }
  ],
  "existing_objects": [],
  "max_new_objects": 120
}
```

The object ID above is illustrative only. The client must populate this list from the actual installed game's object database; never copy the example ID blindly.

Successful responses contain:

- `planner: cloudflare-workers-ai`
- `format: cheezyt.deco-plan.v1`
- `plan.theme`, `plan.rationale`, `plan.placements`, and `plan.warnings`
- `stats` with accepted placement and catalog counts

Each placement has `object_id`, `x`, `y`, `rotation`, `scale`, `color`, `z_layer`, and `group_ids`.

## Important editor boundary

This repository is the CheezyT web/backend repository, not the Geode mod repository. The server cannot safely or correctly create native Geometry Dash editor objects by itself. A Geode-side adapter is still required to:

- extract the actual selected region and live object catalog;
- display a preview and let the player accept, reject, or regenerate;
- map validated placements into native `GameObject` instances and editor serialization;
- preserve existing objects and undo/redo state.

This backend deliberately refuses unknown IDs and out-of-bounds coordinates. It never guesses object IDs, edits a level file, or silently applies a plan.
