# Implementation Plan: AI-Powered Restaurant Recommendation System

This plan builds the system in [problemStatement.md](problemStatement.md) the way [architecture.md](architecture.md) specifies it. Work proceeds in phases. Each phase has a finish line: the next phase starts only after the current phase’s checks pass.

The product takes location, budget, cuisine, minimum rating, and free-text notes, searches a restaurant catalog built from the Hugging Face session dataset, and shows a short ranked list with a reason for each pick.

## How to use this plan

- Implement one phase at a time, in order. Later phases depend on the catalog schema, preference model, and API response shape defined earlier.
- Keep filtering, scoring, prompting, and HTTP in the modules named in the architecture. Route handlers call the pipeline. They do not rank restaurants themselves.
- Leave user accounts, ordering, payments, live Zomato APIs, model training, and search over raw sessions out of this build.
- `data/` holds the downloaded CSV and generated Parquet. Do not commit it. Commit `backend/.env.example` with empty secrets.

## Target layout

```text
ZomatoM1/
  architecture.md
  problemStatement.md
  implementation-plan.md
  backend/
    pyproject.toml
    .env.example
    app/
      main.py
      api/routes.py
      core/config.py
      domain/models.py
      domain/normalize.py
      domain/filters.py
      domain/ranker.py
      domain/prompt.py
      services/pipeline.py
      services/llm.py
      services/catalog.py
      ingest/build_catalog.py
    tests/
  data/
  frontend/
    index.html
    src/App.tsx
    src/api.ts
```

## Phase 0 — Project skeleton

**Goal.** A runnable backend package with configuration, ignored data files, and a place for tests. No recommendation behavior yet.

**Tasks**

1. Create the `backend/` tree above, including empty `__init__.py` files where the package needs them.
2. Add `pyproject.toml` for Python 3.11+ with FastAPI, Uvicorn, Pydantic v2, pandas or polars, pyarrow, `datasets`, an OpenAI-compatible client, pytest, and httpx.
3. Add `backend/.env.example` with `LLM_API_KEY` (empty), `LLM_BASE_URL` (`https://api.groq.com/openai/v1`), `LLM_MODEL` (`openai/gpt-oss-20b`), `LLM_TIMEOUT_SECONDS` (20), `CATALOG_PATH` (`data/catalog.parquet`), `CANDIDATE_LIMIT` (20), `RESULT_LIMIT` (5), `CORS_ORIGINS`, and `ADMIN_TOKEN`. These are the Groq settings Phase 2 uses. Do not put a real key in the example file.
4. Implement `app/core/config.py` to read those variables once. An empty `LLM_API_KEY` is valid and means fallback ranking.
5. Add a root `.gitignore` for `.env`, `data/raw/`, `data/*.parquet`, `data/catalog_meta.json`, virtualenvs, and frontend build output.
6. Add a one-line `GET /api/health` that reports the process is up. Catalog and LLM flags can be stubs until later phases fill them in.

**Done when**

- `uvicorn` starts the app from `backend/`.
- `GET /api/health` returns 200.
- Settings load from the environment, and the example env file contains no real key.

## Phase 1 — Data ingestion

**Maps to** problem statement step 1 (Data Ingestion) and architecture section 6.

**Goal.** Turn `csao_session_dataset.csv` (about 100,000 session rows) into one catalog row per restaurant.

**Source.** [jason1966/abdullahsafwan333_zomato-cart-add-on-sessions-dataset](https://huggingface.co/datasets/jason1966/abdullahsafwan333_zomato-cart-add-on-sessions-dataset).

**Tasks**

1. Implement `backend/app/ingest/build_catalog.py`.
2. Download the dataset with `datasets.load_dataset(...)` or the CSV, and cache it under `data/raw/`. Fail the process with a non-zero exit if the download fails.
3. Keep only `restaurant_id`, `restaurant_name`, `restaurant_city`, `restaurant_cuisine`, `restaurant_price_tier`, `restaurant_rating`, `restaurant_type`, `restaurant_online_order`, `restaurant_is_chain`, `restaurant_delivery_time_avg`, `restaurant_avg_orders_per_day`, and `base_cart_item_names`. Drop user, cart, weather, and addon columns.
4. Normalize city and cuisine to lowercase snake case. Map `bangalore` to `bengaluru` so the problem statement’s “Bangalore” matches the file.
5. Group by `restaurant_id` and aggregate:
   - `name`, `city`, `cuisine`, `price_tier`, `restaurant_type`: most common value
   - `rating`: mean of `restaurant_rating`, rounded to 2 decimals
   - `avg_delivery_minutes`: mean delivery time, rounded
   - `avg_orders_per_day`: mean popularity
   - `online_order`, `is_chain`: booleans from the most common source value
   - `sample_dishes`: up to 5 most frequent names after splitting `base_cart_item_names` on `|`
   - `session_count`: number of source rows
6. Derive `cuisine_label` (`south_indian` → `South Indian`), `budget_band` (`1 → low`, `2 → medium`, `3 → high`), and `cost_label` (`Low (tier 1)`, `Medium (tier 2)`, `High (tier 3)`).
7. Drop rows missing name, city, or cuisine.
8. Write `data/catalog.parquet` and `data/catalog_meta.json` (source id, build time, source row count, restaurant count, dropped count, distinct cities, distinct cuisines, tier counts).
9. Log those same counts. Re-running the script overwrites both files and does not append.

**Done when**

- Unique restaurants are far below 100,000.
- Every catalog row has name, city, cuisine, a price tier of 1–3, a rating, and a cost label.
- Cities include the lowercase slugs present in the file (`delhi`, `bengaluru`, `mumbai`, `hyderabad`, `chennai`, `pune`, `kolkata`).
- Sample dishes are dish names, and no recommendation field uses `base_cart_value` as a price.
- A second run replaces the catalog and leaves a single metadata file.

## Phase 2 — Domain model, filters, pre-rank, and Groq

**Maps to** the hard-filter half of problem statement step 3, the prompt and rank in steps 3 and 4, and architecture sections 6.4 and 7.

**Goal.** Given a loaded catalog and a preference object, produce a deterministic candidate list, then ask Groq to rank and explain those candidates. Hard filters stay in code. Groq only sees the short candidate list. Displayed numbers still come from the catalog. No HTTP routes in this phase. If the Groq key is missing or the call fails, keep the deterministic order and a template explanation.

**LLM.** [Groq](https://console.groq.com/docs/openai), through its OpenAI-compatible Chat Completions API. One client, pointed at Groq. Do not add the Groq SDK beside it.

| Setting | Value |
| --- | --- |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` |
| `LLM_MODEL` | `openai/gpt-oss-20b` (production default). `openai/gpt-oss-120b` is the larger swap, via the same env var |
| `LLM_API_KEY` | Groq API key. Empty is valid and means fallback ranking |
| `LLM_TIMEOUT_SECONDS` | 20 |

Ask for structured output with `response_format` `{ "type": "json_schema", "json_schema": ... }` on `POST /openai/v1/chat/completions`. If that model rejects schema mode, use `{ "type": "json_object" }` and validate the same schema in code. Do not send `logprobs`, `logit_bias`, or `n` other than 1. A temperature of 0 is rewritten by Groq; use a small value above 0 if a call needs a fixed temperature.

**Tasks**

1. Add `app/domain/models.py` with:
   - `Restaurant` matching the catalog record
   - `Preferences`: `location` required, `budget` optional (`low` | `medium` | `high`), `cuisine` optional, `minimum_rating` default 0 in the domain (the UI later defaults the form to 3.5), `notes` optional with a max of about 500 characters, `limit` default 5 and max 5
   - `Recommendation` and the API response fields used later: `summary`, `relaxed_cuisine`, `used_fallback`, `message`, and the card fields (`id`, `name`, `cuisine`, `rating`, `estimated_cost`, `restaurant_type`, `avg_delivery_minutes`, `sample_dishes`, `explanation`)
2. Add `app/domain/normalize.py` for trim, lowercase slugs, and the `bangalore` → `bengaluru` alias. Use it for both stored cities and incoming locations.
3. Add `app/services/catalog.py` to load Parquet into memory and expose all restaurants plus filter metadata (cities, cuisines, budget bands, rating min/max).
4. Add `app/domain/filters.py`:
   - Location and minimum rating are always applied.
   - Budget and cuisine apply only when the user set them.
   - Budget matches `budget_band` exactly. Rating uses `rating >= minimum_rating`. Cuisine uses slug equality.
   - If cuisine was set and the strict result is empty, retry once without cuisine. Keep location and minimum rating. Record that cuisine was relaxed.
   - Notes never remove a restaurant.
5. Add `app/domain/ranker.py` with the score from the architecture:

   ```text
   score = (rating * 2) + log1p(avg_orders_per_day) / 5
           + delivery_bonus
           + notes_bonus
   ```

   - `delivery_bonus` applies when notes contain “quick”, “fast”, or “hurry” and delivery time is below the candidate median. Also favor Quick Bites and Delivery in that case.
   - Family notes favor Casual Dining and Fine Dining over pure Delivery.
   - “veg” / “vegetarian” is a soft boost from sample dish names. The dataset has no restaurant-level veg flag.
   - Keyword bonuses never override a hard filter.
   - Return at most `CANDIDATE_LIMIT` (20). If fewer survive, return all of them.
6. Add a pure function that builds the template explanation from rating, cuisine, and cost for the fallback path.
7. Add `app/domain/prompt.py`:
   - System message: recommend only from the candidate list, rank by fit, every returned id must be in that list, cite cuisine, rating, budget band, type, delivery time, or sample dishes, do not invent discounts, addresses, or dishes, one or two sentences per restaurant.
   - User message: normalized preferences (including raw notes) plus a JSON array of at most 20 candidates with `id`, `name`, `cuisine_label`, `budget_band`, `cost_label`, `rating`, `restaurant_type`, `online_order`, `avg_delivery_minutes`, `sample_dishes`. Ask for at most 5 restaurants, best first, and a one-paragraph summary.
8. Add `app/services/llm.py` behind `complete(messages) -> str`. It reads `LLM_BASE_URL`, `LLM_MODEL`, and `LLM_API_KEY` and calls Groq. Request this JSON shape:

   ```json
   {
     "summary": "Short paragraph comparing the set.",
     "recommendations": [
       { "restaurant_id": 428, "rank": 1, "explanation": "Why this place fits this user." }
     ]
   }
   ```

   Timeout from `LLM_TIMEOUT_SECONDS`. Do not log the API key or full prompts at info level. Debug logs may include candidate ids.
9. Add a response guard used by the Groq path:
   - On empty key, timeout, HTTP 5xx, or invalid JSON, keep the deterministic top 5 and set `used_fallback: true`.
   - Drop ids that were not in the candidate set.
   - Sort by `rank` and drop duplicate ids.
   - If nothing valid remains, use the fallback.
   - Hydrate name, cuisine, rating, cost, type, delivery time, and sample dishes from the catalog after the guard. Ignore any rating or price the model writes in prose when filling those fields.
10. Add pytest cases with a tiny in-memory catalog (a handful of restaurants, fixed ids):
   - city + cuisine + budget + rating returns only matching ids
   - `Bangalore` matches `bengaluru`
   - an unknown cuisine in a known city sets the relaxed flag and still respects rating
   - a known city with nothing above the rating floor returns an empty list and names the constraint
   - “quick service” reorders by delivery time and does not add restaurants that failed the budget or rating filter
   - the candidate list is capped at 20
11. Add tests with a fake Groq client (no network):
   - valid JSON reorders candidates and keeps catalog rating and cost
   - an unknown id is removed
   - duplicate ids collapse to one card
   - malformed JSON and a raised timeout set `used_fallback: true` and still return up to 5 cards
   - an empty `LLM_API_KEY` never calls the client

**Done when**

- The filter and rank tests pass without a network call.
- `filters.py` and `ranker.py` do not import FastAPI or the Groq client.
- The fake-client tests pass.
- With a real Groq key, one call for a known city and cuisine returns a summary, `used_fallback: false`, and explanations that mention real candidate fields.
- With the key unset, the same inputs return `used_fallback: true` and do not call Groq.

## Phase 3 — API with deterministic results

**Maps to** problem statement steps 2 and 3, using the fallback ranker as the only engine. The Groq client from Phase 2 stays off this path. The UI can be developed against this API before a Groq key exists.

**Goal.** HTTP endpoints that validate input, run filters and pre-rank, and return catalog-backed cards.

**Tasks**

1. Load the catalog in the FastAPI lifespan (`app/main.py`). If `CATALOG_PATH` is missing, refuse to start.
2. Implement routes in `app/api/routes.py`:

   | Method | Path | Behavior |
   | --- | --- | --- |
   | `GET` | `/api/health` | Process up, catalog loaded, `llm_configured` boolean. Never return the key |
   | `GET` | `/api/filters` | Cities, cuisines, budget bands, and rating bounds from catalog metadata |
   | `POST` | `/api/recommendations` | Validate, filter, pre-rank, return up to 5 cards |
   | `POST` | `/api/admin/reload-catalog` | Reload Parquet from disk. Disabled unless `ADMIN_TOKEN` is set and matches |

3. Wire `app/services/pipeline.py` so the route calls one function: normalize → filter → pre-rank → hydrate. In this phase the pipeline always sets `used_fallback: true` and uses template explanations.
4. Request body:

   ```json
   {
     "location": "Bengaluru",
     "budget": "medium",
     "cuisine": "Italian",
     "minimum_rating": 4.0,
     "notes": "Family-friendly, not too slow",
     "limit": 5
   }
   ```

5. Error behavior:
   - **400** for missing location, unknown budget, rating outside 0–5, or notes that are too long
   - **404** for a location slug that is not in the catalog, with the known cities in the body
   - **200** with an empty `recommendations` array and a `message` when the city is valid but rating, budget, or cuisine removes every row
   - **200** with `relaxed_cuisine: true` when an unknown cuisine still finds other places in that city
6. Card fields always come from the catalog: `estimated_cost` is `cost_label`, `cuisine` is `cuisine_label`, `rating` is the catalog mean.
7. Set CORS from `CORS_ORIGINS`.
8. Add API tests with the tiny catalog fixture (override the catalog dependency; do not require the full Parquet file):
   - health and filters
   - a matching request returns only in-constraint rows, ordered, at most 5
   - 400 and 404 cases
   - empty-result message
   - relaxed cuisine

**Done when**

- The tests pass.
- A manual `POST /api/recommendations` against the real catalog returns name, cuisine, rating, estimated cost, and a template explanation.
- Reload works with the admin token and returns 404 when the token is unset.

## Phase 4 — Groq on the API

**Maps to** problem statement steps 3 and 4 and architecture section 7.

**Goal.** Call the Groq client from Phase 2 inside the recommendation pipeline. Keep the Phase 3 response when the Groq key is missing or the call fails. Displayed numbers still come from the catalog.

**Tasks**

1. Point the pipeline at `app/domain/prompt.py` and `app/services/llm.py` from Phase 2. The live call goes to `https://api.groq.com/openai/v1` with `LLM_MODEL` (default `openai/gpt-oss-20b`). Do not add a second provider.
2. Run the Phase 2 response guard in the pipeline before hydrating cards:
   - On empty key, timeout, HTTP 5xx, or invalid JSON, keep the deterministic top 5 and set `used_fallback: true`.
   - Drop ids that were not in the candidate set.
   - Sort by `rank` and drop duplicate ids.
   - If nothing valid remains, use the fallback.
   - Hydrate name, cuisine, rating, cost, type, delivery time, and sample dishes from the catalog after the guard. Ignore any rating or price the model writes in prose when filling those fields.
3. Do not log the Groq API key or full prompts at info level. Debug logs may include candidate ids.
4. Tests with the fake Groq client from Phase 2, through `POST /api/recommendations`:
   - valid JSON reorders candidates and keeps catalog rating and cost
   - an unknown id is removed
   - duplicate ids collapse to one card
   - malformed JSON and a raised timeout set `used_fallback: true` and still return up to 5 cards
   - an empty `LLM_API_KEY` never calls Groq

**Done when**

- The fake-client tests pass.
- With a real Groq key, one request for a known city and cuisine returns a summary, `used_fallback: false`, and explanations that mention real candidate fields.
- With the key unset, the same request returns `used_fallback: true` and does not error.

## Phase 5 — Web UI

**Maps to** problem statement steps 2 and 5 and architecture section 9.

**Goal.** One screen where a person submits preferences and reads the recommendations. The browser talks only to the API.

**Tasks**

1. Scaffold `frontend/` with Vite and React.
2. Add `src/api.ts` for `GET /api/filters` and `POST /api/recommendations`.
3. Build the form in `src/App.tsx`:
   - Location select from `/api/filters`, with labels such as Delhi and Bengaluru
   - Budget: Low, Medium, High, or Any
   - Cuisine select from the catalog, or Any
   - Minimum rating control, default 3.5, step 0.1
   - Additional preferences text area
   - Submit button that stays disabled while the request is in flight
4. Render results:
   - Summary at the top when present
   - A visible note when `relaxed_cuisine` or `used_fallback` is true
   - Cards in returned order showing restaurant name, cuisine, rating, estimated cost, and explanation
   - A secondary line with restaurant type and typical delivery minutes
   - Empty state that shows the API `message`, leaves the form values in place, and lets the user loosen a field and submit again
5. Point the dev server at the API origin configured in Phase 3 CORS.
6. Add no accounts, maps, or photos.

**Done when**

- Choosing a catalog city and cuisine shows cards whose cuisine, rating, and cost match the API payload.
- Submitting twice without changes does not duplicate cards.
- An impossible rating floor shows the empty message and still allows another submit.
- The fallback banner appears when the API was started without `LLM_API_KEY`.

## Phase 6 — End-to-end checks

**Goal.** Confirm the workflow in the problem statement on the real catalog, including the failure cases in architecture section 15.

**Checks**

1. Catalog build prints a restaurant count far below 100,000, and every city and cuisine in the metadata appears in `GET /api/filters`.
2. A request for a known city, cuisine, budget, and minimum rating returns only rows that satisfy all four. Spot-check two cards against `catalog.parquet`.
3. Displayed rating and estimated cost match the catalog even if the explanation mentions different numbers.
4. A restaurant id that was not among the 20 candidates never appears in the response. Test this with the fake Groq client from Phase 2, and spot-check a live response against the filter output.
5. Unset `LLM_API_KEY` still returns up to 5 cards and `used_fallback: true`.
6. Notes such as “quick service” can change order and explanation text, and they never add a restaurant that fails location, budget, cuisine, or minimum rating.
7. Unknown city → 404 with known cities. Unknown cuisine in a known city → 200 and `relaxed_cuisine: true` when other places exist. Valid city, rating floor too high → 200, empty list, message names the constraint.
8. Walk the UI once for a successful search, once for the empty state, and once with the fallback banner.

**Done when**

- Each check above has a recorded result (test name or a short manual note).
- Phase 2 and Phase 4 automated tests still pass.

## Phase map

| Phase | Problem-statement step | Ship |
| --- | --- | --- |
| 0 | — | Package, config, health stub |
| 1 | Data ingestion | `data/catalog.parquet` |
| 2 | Integration layer (filter, pre-rank, Groq) | Domain tests and a fake Groq client |
| 3 | User input via API, deterministic output | `/api/filters`, `/api/recommendations` |
| 4 | Groq rank, explanations, summary on the API | Guarded recommendations, fallback intact |
| 5 | Preference form and result cards | One-screen UI |
| 6 | Full workflow | Checklist signed off |

## Suggested first milestone

Finish Phases 0–3 before UI work. Phase 2 locks the model to Groq (`https://api.groq.com/openai/v1`, `openai/gpt-oss-20b`) and tests that client with a fake. Phase 3 still serves deterministic cards so the API works with no key. Phase 4 turns the live Groq call on in the pipeline. Phase 5 only renders what the API already returns.
