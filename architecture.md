# Architecture: AI-Powered Restaurant Recommendation System

This document describes how to build the system in [problemStatement.md](problemStatement.md). The product takes location, budget, cuisine, minimum rating, and free-text preferences, searches a real restaurant catalog derived from the Hugging Face Zomato dataset, and returns a short ranked list with an explanation for each pick.

## 1. Goals and boundaries

**In scope**

- Load and preprocess [jason1966/abdullahsafwan333_zomato-cart-add-on-sessions-dataset](https://huggingface.co/datasets/jason1966/abdullahsafwan333_zomato-cart-add-on-sessions-dataset) (`csao_session_dataset.csv`, about 100,000 session rows).
- Build a restaurant catalog from those sessions.
- Collect preferences and return the top recommendations with cuisine, rating, estimated cost, and an AI-written reason.
- Keep ranking grounded in rows that actually passed the filters.

**Out of scope for the first build**

- User accounts, order placement, payments, live Zomato APIs, and personalization from a logged-in history.
- Training or fine-tuning a model. The LLM is called at request time.
- Semantic search over the full 100k sessions. Filtering is deterministic; the model only sees a small candidate set.

## 2. Design principles

1. **Catalog, then query.** The source file is one row per cart session, with the same restaurant repeated many times. Ingestion collapses that into one record per `restaurant_id` before any user request.
2. **Filter in code, reason in the model.** Location, cuisine, budget, and minimum rating are hard constraints. The LLM ranks and explains the survivors. It does not invent restaurants, ratings, or prices.
3. **Small prompts.** Send at most 20 candidates. Ask for a top-5 ranking plus an optional summary.
4. **Structured output.** The model returns JSON that the API validates against the candidate ids it was given. Unknown ids are dropped.
5. **Usable without the model.** If the LLM call fails or no key is configured, return the same candidates ordered by rating, then popularity, with a short template explanation so the UI still works.

## 3. System context

```mermaid
flowchart LR
    User[User] --> UI[Web UI]
    UI --> API[Recommendation API]
    API --> Filter[Preference filter]
    Filter --> Catalog[(Restaurant catalog)]
    API --> LLM[LLM provider]
    Ingest[Ingestion job] --> HF[Hugging Face dataset]
    Ingest --> Catalog
```

The user only talks to the web UI. The API owns filtering, prompt construction, and response shaping. Ingestion runs once at startup (or as a separate script) and writes a local catalog the API reads.

## 4. Logical architecture

Four layers, one process for the first build. Split them later only if the UI and API need to deploy separately.

| Layer | Responsibility | Does not |
| --- | --- | --- |
| Presentation | Preference form, loading and empty states, recommendation cards, summary | Call the dataset or the LLM directly |
| Application | Validate input, run the pipeline, map errors to HTTP responses | Embed ranking rules inside route handlers |
| Domain | Catalog lookup, hard filters, candidate scoring, prompt and response schemas | Know about HTTP or a specific model vendor |
| Infrastructure | Hugging Face download, catalog file, LLM client, config | Decide which restaurant is “best” |

```mermaid
flowchart TB
    subgraph presentation [Presentation]
        Form[Preference form]
        Results[Result list]
    end
    subgraph application [Application]
        Route["POST /recommendations"]
        Pipeline[Recommendation pipeline]
    end
    subgraph domain [Domain]
        Repo[Catalog repository]
        Filters[Hard filters]
        Ranker[Deterministic pre-rank]
        Prompt[Prompt builder]
        Guard[Response guard]
    end
    subgraph infrastructure [Infrastructure]
        Store[(catalog.parquet)]
        Client[LLM client]
    end
    Form --> Route --> Pipeline
    Pipeline --> Repo --> Store
    Pipeline --> Filters --> Ranker --> Prompt --> Client
    Client --> Guard --> Results
```

**Suggested stack**

- **API:** Python 3.11+, FastAPI, Pydantic v2.
- **Data:** `datasets` (Hugging Face) for download, pandas or polars for aggregation, Parquet on disk, loaded into memory at startup. The catalog is small after deduplication (hundreds of restaurants, not 100k sessions).
- **LLM:** An OpenAI-compatible chat API with JSON schema / structured output. The client is behind one interface so the provider can change via environment variables.
- **UI:** A single-page React app (Vite) that posts preferences and renders cards. A Streamlit UI is an acceptable shortcut if the goal is a demo in one process; the domain and pipeline stay the same.

## 5. Runtime request flow

```mermaid
sequenceDiagram
    actor User
    participant UI
    participant API
    participant Catalog
    participant LLM

    User->>UI: location, budget, cuisine, min rating, notes
    UI->>API: POST /api/recommendations
    API->>API: validate preferences
    API->>Catalog: load restaurants
    Catalog-->>API: catalog
    API->>API: hard filter
    alt no matches
        API-->>UI: empty result with a clear message
    else candidates exist
        API->>API: pre-rank and keep top 20
        API->>LLM: candidates + preferences, JSON schema
        LLM-->>API: ranked ids, explanations, summary
        API->>API: drop unknown ids, attach catalog fields
        API-->>UI: top 5 cards + summary
        UI-->>User: name, cuisine, rating, cost, explanation
    end
```

Steps inside the pipeline:

1. Normalize the request (trim strings, lowercase city and cuisine, map budget words to price tiers).
2. Apply hard filters. A restaurant must match location and meet the minimum rating. Cuisine and budget match when the user set them.
3. If the strict cuisine filter returns nothing, retry once with cuisine relaxed and say so in the response. Location and minimum rating stay strict.
4. Pre-rank survivors so the prompt contains the strongest options, not an arbitrary 20:
   - higher `rating` first
   - then higher `popularity` (`avg_orders_per_day`)
   - then lower delivery time when the notes mention speed
5. Build a prompt from preferences plus candidate facts only.
6. Call the LLM. On timeout, invalid JSON, or an empty key, use the deterministic order and template reasons.
7. Hydrate each accepted id with name, cuisine, rating, cost label, type, delivery time, sample dishes, and the model’s explanation.

## 6. Data architecture

### 6.1 Source shape

Each source row is a cart session. Restaurant attributes repeat. User and cart columns (`user_id`, `base_cart_value`, addon fields, weather, traffic) describe that session, not a stable restaurant profile. They are not copied into the catalog except where an aggregate is useful.

Columns used to build a restaurant:

| Source column | Use |
| --- | --- |
| `restaurant_id` | Primary key |
| `restaurant_name` | Display name (mode if branches disagree) |
| `restaurant_city` | Filter. Values are lowercase city slugs such as `delhi`, `bengaluru`, `mumbai`, `hyderabad`, `chennai`, `pune`, `kolkata` |
| `restaurant_cuisine` | Filter. Examples: `north_indian`, `south_indian`, `chinese`, `italian`, `continental`, `biryani`, `fast_food`, `desserts`, `arabian` |
| `restaurant_price_tier` | Budget. Integer 1, 2, or 3 |
| `restaurant_rating` | Minimum-rating filter and display. Average across sessions |
| `restaurant_type` | Context for the prompt (Casual Dining, Quick Bites, Cafe, Fine Dining, Delivery, and similar) |
| `restaurant_online_order` | Context (`Yes` / `No`) |
| `restaurant_is_chain` | Context |
| `restaurant_delivery_time_avg` | Mean delivery minutes. Used when notes mention quick service |
| `restaurant_avg_orders_per_day` | Popularity signal for pre-rank |
| `base_cart_item_names` | Sample dishes. Split on `\|`, count, keep the top few per restaurant |

### 6.2 Catalog record

One row per `restaurant_id` after aggregation:

| Field | Rule |
| --- | --- |
| `id` | `restaurant_id` |
| `name` | Most common `restaurant_name` |
| `city` | Most common `restaurant_city`, stored lowercase |
| `cuisine` | Most common `restaurant_cuisine`, stored as a slug |
| `cuisine_label` | Display form, e.g. `south_indian` → `South Indian` |
| `price_tier` | Most common `restaurant_price_tier` (1–3) |
| `budget_band` | `1 → low`, `2 → medium`, `3 → high` |
| `cost_label` | Display string derived from tier, e.g. `Low (tier 1)`, `Medium (tier 2)`, `High (tier 3)` |
| `rating` | Mean of `restaurant_rating`, rounded to 2 decimals |
| `restaurant_type` | Most common type |
| `online_order` | Boolean |
| `is_chain` | Boolean |
| `avg_delivery_minutes` | Mean delivery time, rounded |
| `avg_orders_per_day` | Mean popularity |
| `sample_dishes` | Up to 5 most frequent dish names |
| `session_count` | Number of source rows, for debugging data quality |

Write the catalog to `data/catalog.parquet` and a small `data/catalog_meta.json` (source revision, row counts, build time, distinct cities and cuisines). The API serves filter dropdowns from that metadata so the UI only offers values that exist.

### 6.3 Ingestion steps

1. Download the dataset with `datasets.load_dataset(...)` or the CSV directly. Cache under `data/raw/`.
2. Keep the columns listed above. Drop the rest.
3. Normalize city and cuisine to lowercase snake case. Map the alias `bangalore` → `bengaluru` on both ingest and query so the examples in the problem statement match the file.
4. Group by `restaurant_id` and aggregate as in the table above.
5. Drop rows missing name, city, or cuisine.
6. Write Parquet and metadata.
7. Log: source rows, unique restaurants, restaurants dropped, cities, cuisines, tier distribution.

Ingestion is idempotent. Re-running it overwrites the catalog. The API reads the catalog at startup and can reload it from an admin endpoint or a process restart. Do not re-download on every recommendation.

### 6.4 Preference model

```text
location:          required string, matched to city slug
budget:            optional enum: low | medium | high
cuisine:           optional string, matched to cuisine slug
minimum_rating:    optional number, default 0, range 0–5
notes:             optional free text, max ~500 characters
limit:             optional integer, default 5, max 5
```

Budget comparison is exact on `budget_band`. Minimum rating is `rating >= minimum_rating`. Location and cuisine use slug equality after alias normalization. `notes` is not a filter. It is passed to the LLM and, for a few keywords, adjusts pre-rank:

- “quick”, “fast”, “hurry” → prefer lower `avg_delivery_minutes` and types such as Quick Bites or Delivery
- “family” → prefer Casual Dining or Fine Dining over pure Delivery when both survive the hard filters
- “veg” / “vegetarian” → prefer candidates whose sample dishes look vegetarian; this is a soft hint because the dataset has no reliable restaurant-level veg flag

These keyword hints never override location, budget, cuisine, or minimum rating.

## 7. Recommendation engine

### 7.1 Deterministic pre-rank

Score used only to choose who enters the prompt and to order the fallback list:

```text
score = (rating * 2) + log1p(avg_orders_per_day) / 5
        + delivery_bonus
        + notes_bonus
```

`delivery_bonus` is a small positive amount when notes ask for speed and delivery time is below the candidate median. `notes_bonus` is the same idea for family-friendly types. The weights stay in one module (`ranker.py`) so they can be tuned without touching the prompt.

Cap the list at 20. If fewer than 20 survive, send all of them.

### 7.2 Prompt

System message (fixed):

- You recommend restaurants only from the candidate list.
- You rank by fit to the user’s preferences.
- Every `restaurant_id` you return must appear in the candidate list.
- Explanations cite concrete fields (cuisine, rating, budget band, type, delivery time, sample dishes).
- You do not invent discounts, addresses, or menu items that are not in the candidate.
- Tone is concise and specific. One or two sentences per restaurant.

User message (per request):

- Normalized preferences, including the raw notes.
- A JSON array of candidates with: id, name, cuisine_label, budget_band, cost_label, rating, restaurant_type, online_order, avg_delivery_minutes, sample_dishes.
- Instruction to return at most 5 restaurants, best first, plus a one-paragraph summary of the set.

### 7.3 Structured response

```json
{
  "summary": "Short paragraph comparing the set.",
  "recommendations": [
    {
      "restaurant_id": 428,
      "rank": 1,
      "explanation": "Why this place fits this user."
    }
  ]
}
```

The guard:

- Parse JSON. On failure, use the fallback ranker.
- Keep items whose `restaurant_id` is in the candidate set.
- Sort by `rank`, then drop duplicates.
- If the model returns nothing valid, use the fallback.
- Attach catalog fields in the API so displayed rating and cost always come from the catalog, never from model text.

### 7.4 What the client receives

```json
{
  "summary": "Italian places in Bengaluru under a medium budget, all rated 4.0 or higher.",
  "relaxed_cuisine": false,
  "used_fallback": false,
  "recommendations": [
    {
      "id": 467,
      "name": "Gino's Pizza - Branch 4",
      "cuisine": "Italian",
      "rating": 4.62,
      "estimated_cost": "Low (tier 1)",
      "restaurant_type": "Fine Dining",
      "avg_delivery_minutes": 50,
      "sample_dishes": ["Pepperoni Pizza"],
      "explanation": "Highest-rated Italian option in the city and inside the low-to-medium spend band."
    }
  ]
}
```

`estimated_cost` is the tier label. The dataset’s `restaurant_price_tier` is the cost signal the problem statement asks for. Do not present a session’s `base_cart_value` as the restaurant’s price. That number is one cart, not a menu average.

## 8. API

Base path `/api`. JSON in and out.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Process up, catalog loaded, LLM configured (boolean only, never the key) |
| `GET` | `/api/filters` | Cities, cuisines, budget bands, rating bounds for the form |
| `POST` | `/api/recommendations` | Run the pipeline |
| `POST` | `/api/admin/reload-catalog` | Reload Parquet from disk. Disabled unless `ADMIN_TOKEN` is set |

`POST /api/recommendations` request:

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

Errors:

| Status | When |
| --- | --- |
| 400 | Missing location, unknown budget, rating outside 0–5, notes too long |
| 404 | Location slug is not in the catalog. Body lists known cities |
| 200 with empty `recommendations` | Location is valid but nothing clears rating, budget, or cuisine. Include `message` explaining which constraint removed everything |

Unknown cuisine returns 200 with `relaxed_cuisine: true` when the retry finds other places in that city, and an empty list when the city itself has no rows above the rating floor.

## 9. User interface

One screen.

**Form**

- Location: select populated from `/api/filters`, plus the displayed labels Delhi, Bengaluru, and the other catalog cities.
- Budget: Low, Medium, High, or Any.
- Cuisine: select from catalog cuisines, or Any.
- Minimum rating: slider or number, default 3.5, step 0.1.
- Additional preferences: one text area.
- Submit button. Disable it while a request is in flight.

**Results**

- Summary paragraph at the top when present.
- A note when cuisine was relaxed or the deterministic fallback was used.
- Cards, best first. Each card shows restaurant name, cuisine, rating, estimated cost, and the explanation. Secondary line: restaurant type and typical delivery minutes.
- Empty state that names the constraint (for example, no Italian restaurants in Pune at rating 4.5 or above) and keeps the form values so the user can loosen one field.

No accounts, maps, or photos in the first build. The dataset does not include them.

## 10. Repository layout

```text
ZomatoM1/
  architecture.md
  problemStatement.md
  backend/
    pyproject.toml
    .env.example
    app/
      main.py                 # FastAPI app, lifespan loads catalog
      api/routes.py
      core/config.py          # env settings
      domain/models.py        # Restaurant, Preferences, Recommendation
      domain/normalize.py     # city and cuisine aliases
      domain/filters.py
      domain/ranker.py
      domain/prompt.py
      services/pipeline.py
      services/llm.py
      services/catalog.py
      ingest/build_catalog.py
  data/                       # gitignored raw CSV and generated parquet
  frontend/
    index.html
    src/App.tsx               # form + results
    src/api.ts
```

`data/` stays out of git. Commit `.env.example` with `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, and no secrets.

## 11. Configuration

| Variable | Role |
| --- | --- |
| `LLM_API_KEY` | Provider key. Empty enables fallback ranking |
| `LLM_BASE_URL` | OpenAI-compatible base URL |
| `LLM_MODEL` | Model name |
| `LLM_TIMEOUT_SECONDS` | Default 20 |
| `CATALOG_PATH` | Default `data/catalog.parquet` |
| `CANDIDATE_LIMIT` | Default 20 |
| `RESULT_LIMIT` | Default 5 |
| `CORS_ORIGINS` | Frontend origin |

Read configuration once at startup. Do not log the key or full prompts at info level. Debug logs may include candidate ids and token counts.

## 12. Failure handling

| Failure | Behavior |
| --- | --- |
| Dataset download fails | Ingestion exits non-zero. API refuses to start if the catalog file is missing |
| Catalog empty after filters | 200, empty list, message naming the filters |
| LLM timeout, 5xx, or bad JSON | `used_fallback: true`, deterministic top 5, template explanation from rating, cuisine, and cost |
| Model cites an id not in the candidate list | Drop that item |
| Model writes a rating that disagrees with the catalog | Ignore model numbers. Display catalog fields only |

## 13. How the pieces meet the problem statement

| Problem step | Where it lives |
| --- | --- |
| Data ingestion from Hugging Face, extract name, location, cuisine, cost, rating | `ingest/build_catalog.py` → `data/catalog.parquet` |
| User input | React form → `POST /api/recommendations` |
| Filter and prepare data, pass it into a prompt | `filters.py`, `ranker.py`, `prompt.py` |
| LLM ranks, explains, and summarizes | `services/llm.py` with the schema in section 7.3 |
| Display name, cuisine, rating, estimated cost, explanation | Result cards hydrated from the catalog plus `explanation` |

## 14. Build order

1. Ingestion script and catalog schema. Verify city, cuisine, and tier counts before any UI work.
2. Domain filters and pre-rank, with a few fixed preference examples and expected restaurant ids.
3. FastAPI routes returning the deterministic fallback only.
4. LLM client, prompt, and response guard. Confirm fallback when the key is missing.
5. Frontend form and cards against `/api/filters` and `/api/recommendations`.
6. Empty states: unknown city, cuisine relaxed, no rows above the rating floor, LLM fallback banner.

## 15. Verification

- Catalog build prints unique restaurants much smaller than 100,000, and every catalog city and cuisine appears in `/api/filters`.
- A request for a known city and cuisine returns only rows whose city, cuisine, budget band, and rating satisfy the request.
- Displayed rating and cost match the catalog, including when the model’s prose mentions different numbers.
- A candidate id that is not in the prompt never appears in the response.
- With `LLM_API_KEY` unset, the same request still returns up to 5 cards and `used_fallback: true`.
- Notes such as “quick service” change explanation text and, when delivery times differ, the order relative to an identical request with empty notes. They do not pull in restaurants outside the hard filters.
