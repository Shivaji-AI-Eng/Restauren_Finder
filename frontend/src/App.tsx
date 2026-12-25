import { useEffect, useMemo, useState, type CSSProperties, type FormEvent, type ReactNode } from "react";
import {
  ApiError,
  fetchFilters,
  fetchRecommendations,
  type FilterMetadata,
  type RecommendationCard,
  type RecommendationResponse,
} from "./api";
import "./App.css";

const DEFAULT_RATING = 3.5;
const NOTES_MAX = 500;

type FormState = {
  location: string;
  budget: string;
  cuisine: string;
  minimumRating: number;
  notes: string;
};

function titleCaseSlug(slug: string): string {
  return slug
    .split("_")
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function formatRating(value: number): string {
  return value.toFixed(2);
}

function formatRatingFloor(value: number): string {
  return value.toFixed(1);
}

function displayMessage(message: string, cities: string[]): string {
  return cities.reduce((text, city) => text.replaceAll(city, titleCaseSlug(city)), message);
}

function secondaryLine(card: RecommendationCard): string {
  const parts: string[] = [];
  if (card.restaurant_type) {
    parts.push(card.restaurant_type);
  }
  if (card.avg_delivery_minutes != null) {
    parts.push(`Typical delivery ${card.avg_delivery_minutes} min`);
  }
  return parts.join(" · ");
}

function Icon({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <svg className={className} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      {children}
    </svg>
  );
}

function RestaurantIcon() {
  return (
    <Icon className="state-icon">
      <path
        d="M8 3v8a2 2 0 0 0 2 2h0V21M8 3c0 3 0 5 2 5s2-2 2-5M16 3v18M16 3c2.5 0 4 2 4 5v3h-4"
        stroke="currentColor"
        strokeWidth="1.7"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </Icon>
  );
}

function SearchOffIcon() {
  return (
    <Icon className="state-icon">
      <circle cx="11" cy="11" r="6.5" stroke="currentColor" strokeWidth="1.7" />
      <path d="M16 16.5 20.5 21M8.5 8.5l5 5M13.5 8.5l-5 5" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    </Icon>
  );
}

function InfoIcon() {
  return (
    <Icon className="banner-icon">
      <circle cx="12" cy="12" r="8.25" stroke="currentColor" strokeWidth="1.7" />
      <path d="M12 11v5M12 8h.01" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    </Icon>
  );
}

function ErrorIcon() {
  return (
    <Icon className="banner-icon">
      <circle cx="12" cy="12" r="8.25" stroke="currentColor" strokeWidth="1.7" />
      <path d="M12 8v5M12 16h.01" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
    </Icon>
  );
}

function StarIcon() {
  return (
    <svg className="star" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="currentColor"
        d="M12 3.6 14.4 9l5.9.5-4.5 3.8 1.4 5.7L12 16.3 6.8 19l1.4-5.7L3.7 9.5 9.6 9 12 3.6Z"
      />
    </svg>
  );
}

function SkeletonCards() {
  return (
    <div className="skeleton" aria-hidden="true">
      <div className="skeleton-summary">
        <div className="bone bone-line bone-wide" />
        <div className="bone bone-line bone-mid" />
      </div>
      {[0, 1, 2].map((item) => (
        <div key={item} className="skeleton-card">
          <div className="skeleton-row">
            <div className="skeleton-identity">
              <div className="bone bone-rank" />
              <div className="skeleton-copy">
                <div className="bone bone-title" />
                <div className="bone bone-line bone-meta" />
                <div className="bone bone-sub" />
              </div>
            </div>
            <div className="bone bone-rating" />
          </div>
          <div className="skeleton-chips">
            <div className="bone bone-chip" />
            <div className="bone bone-chip" />
            <div className="bone bone-chip" />
          </div>
          <div className="bone bone-line bone-full" />
        </div>
      ))}
    </div>
  );
}

export default function App() {
  const [filters, setFilters] = useState<FilterMetadata | null>(null);
  const [filtersError, setFiltersError] = useState<string | null>(null);
  const [filtersLoading, setFiltersLoading] = useState(true);
  const [filtersReloadKey, setFiltersReloadKey] = useState(0);
  const [form, setForm] = useState<FormState>({
    location: "",
    budget: "",
    cuisine: "",
    minimumRating: DEFAULT_RATING,
    notes: "",
  });
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<RecommendationResponse | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchFilters()
      .then((metadata) => {
        if (cancelled) {
          return;
        }
        setFilters(metadata);
        setFiltersError(null);
        setForm((current) => ({
          ...current,
          location:
            current.location ||
            (metadata.cities.includes("bengaluru") ? "bengaluru" : metadata.cities[0] || ""),
        }));
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setFilters(null);
          setFiltersError(error instanceof Error ? error.message : "Could not load filter options.");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setFiltersLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [filtersReloadKey]);

  function retryFilters() {
    setFiltersLoading(true);
    setFiltersError(null);
    setFiltersReloadKey((current) => current + 1);
  }

  const budgetOptions = useMemo(() => filters?.budget_bands ?? ["low", "medium", "high"], [filters]);
  const formLocked = submitting || filtersLoading || !filters;
  const notesLeft = NOTES_MAX - form.notes.length;
  const cards = result?.recommendations ?? [];
  const showEmpty = Boolean(result && cards.length === 0);
  const showInitial = !result && !requestError && !submitting;
  const sliderFill = `${(form.minimumRating / 5) * 100}%`;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!form.location || submitting || !filters) {
      return;
    }
    setSubmitting(true);
    setRequestError(null);
    try {
      const payload = await fetchRecommendations({
        location: form.location,
        budget: form.budget || null,
        cuisine: form.cuisine || null,
        minimum_rating: form.minimumRating,
        notes: form.notes.trim() || null,
        limit: 5,
      });
      setResult(payload);
    } catch (error: unknown) {
      setResult(null);
      if (error instanceof ApiError) {
        const cities = error.knownCities.length
          ? ` Known cities: ${error.knownCities.map(titleCaseSlug).join(", ")}.`
          : "";
        setRequestError(`${error.message}${cities}`);
      } else {
        setRequestError(error instanceof Error ? error.message : "Could not load recommendations.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  let resultsStatus: string | null = null;
  if (submitting) {
    resultsStatus = "Ranking catalog…";
  } else if (showEmpty) {
    resultsStatus = "0 matches";
  } else if (cards.length > 0) {
    resultsStatus = `${cards.length} ranked pick${cards.length === 1 ? "" : "s"}`;
  }

  return (
    <div className="app">
      <header className="topbar">
        <div className="topbar-inner">
          <p className="brand">Smart Restaurant Finder</p>
        </div>
      </header>

      <section className="hero">
        <div className="hero-inner">
          <div className="hero-copy">
            <p className="eyebrow">AI restaurant recommendations</p>
            <h1>Find a place that fits tonight</h1>
            <p className="lede">
              Choose a city, budget, cuisine, and rating floor. Notes such as quick service or family-friendly shape the
              ranking.
            </p>
          </div>
        </div>
      </section>

      <main className="workspace">
        <aside className="panel preferences" aria-label="Preferences">
          <h2>Preferences</h2>
          {filtersError ? (
            <div className="banner error filter-error" role="alert">
              <div className="filter-error-copy">
                <ErrorIcon />
                <p>{filtersError}</p>
              </div>
              <button className="retry-btn" type="button" onClick={retryFilters}>
                Retry
              </button>
            </div>
          ) : null}

          <form className="form" onSubmit={onSubmit}>
            <label className="field">
              <span className="field-label">
                Location {filters ? <span className="required">*</span> : null}
              </span>
              <select
                value={form.location}
                onChange={(event) => setForm((current) => ({ ...current, location: event.target.value }))}
                disabled={formLocked}
                required
              >
                {!form.location ? <option value="">{filtersError ? "Unavailable" : "Select a city"}</option> : null}
                {(filters?.cities ?? []).map((city) => (
                  <option key={city} value={city}>
                    {titleCaseSlug(city)}
                  </option>
                ))}
              </select>
            </label>

            <label className="field">
              <span className="field-label">Budget</span>
              <select
                value={form.budget}
                onChange={(event) => setForm((current) => ({ ...current, budget: event.target.value }))}
                disabled={formLocked}
              >
                <option value="">Any</option>
                {budgetOptions.map((band) => (
                  <option key={band} value={band}>
                    {titleCaseSlug(band)}
                  </option>
                ))}
              </select>
            </label>

            <label className="field">
              <span className="field-label">Cuisine</span>
              <select
                value={form.cuisine}
                onChange={(event) => setForm((current) => ({ ...current, cuisine: event.target.value }))}
                disabled={formLocked}
              >
                <option value="">Any</option>
                {(filters?.cuisines ?? []).map((cuisine) => (
                  <option key={cuisine} value={cuisine}>
                    {titleCaseSlug(cuisine)}
                  </option>
                ))}
              </select>
            </label>

            <label className="field">
              <span className="rating-head">
                <span className="field-label">Minimum rating</span>
                <span className="rating-readout">{formatRatingFloor(form.minimumRating)}</span>
              </span>
              <input
                className="rating-slider"
                type="range"
                min={0}
                max={5}
                step={0.1}
                value={form.minimumRating}
                disabled={formLocked}
                style={{ "--fill": sliderFill } as CSSProperties}
                onChange={(event) =>
                  setForm((current) => ({ ...current, minimumRating: Number(event.target.value) }))
                }
              />
              <span className="rating-scale">
                <span>0.0</span>
                <span>5.0</span>
              </span>
            </label>

            <div className="field">
              <div className="notes-head">
                <label htmlFor="notes-input">Additional preferences</label>
                <span className="notes-remaining">{notesLeft} left</span>
              </div>
              <textarea
                id="notes-input"
                rows={4}
                maxLength={NOTES_MAX}
                placeholder="Family-friendly, quick service, vegetarian dishes…"
                value={form.notes}
                disabled={formLocked}
                onChange={(event) => setForm((current) => ({ ...current, notes: event.target.value }))}
              />
              <p className="helper">Notes change ranking. They never override city, budget, cuisine, or rating.</p>
            </div>

            <button className="primary-btn" type="submit" disabled={formLocked || !form.location}>
              {submitting ? "Finding restaurants…" : "Get recommendations"}
            </button>
          </form>
        </aside>

        <section className="panel results" aria-live="polite" aria-busy={submitting}>
          <div className="results-head">
            <h2>Recommendations</h2>
            {resultsStatus ? <p className="results-status">{resultsStatus}</p> : null}
          </div>

          {requestError ? (
            <div className="banner error" role="alert">
              <ErrorIcon />
              <p>{requestError}</p>
            </div>
          ) : null}

          {submitting ? <SkeletonCards /> : null}

          {showInitial ? (
            <div className="placeholder">
              <RestaurantIcon />
              <p>Submit the form to see ranked restaurants.</p>
            </div>
          ) : null}

          {!submitting && result?.relaxed_cuisine && cards.length > 0 ? (
            <div className="banner note" role="status">
              <InfoIcon />
              <p>No exact cuisine match was found, so other restaurants in this city are shown.</p>
            </div>
          ) : null}
          {!submitting && result?.used_fallback && cards.length > 0 ? (
            <div className="banner note" role="status">
              <InfoIcon />
              <p>Ranked without the language model. Cards use catalog ratings and a short template explanation.</p>
            </div>
          ) : null}

          {!submitting && result?.summary && cards.length > 0 ? <p className="summary">{result.summary}</p> : null}

          {!submitting && showEmpty ? (
            <div className="empty">
              <SearchOffIcon />
              <h3>
                {displayMessage(
                  result?.message || "No restaurants matched these preferences.",
                  filters?.cities ?? [],
                )}
              </h3>
              <p>Loosen a field and submit again. Your current choices are still in the form.</p>
            </div>
          ) : null}

          {!submitting && cards.length > 0 ? (
            <ol className="cards">
              {cards.map((card, index) => (
                <li key={card.id} className="card">
                  <div className="card-head">
                    <div className="card-identity">
                      <span className="rank">{index + 1}</span>
                      <div className="card-copy">
                        <h3>{card.name}</h3>
                        <p className="meta">
                          {card.cuisine} · {card.estimated_cost}
                        </p>
                        {secondaryLine(card) ? <p className="secondary">{secondaryLine(card)}</p> : null}
                      </div>
                    </div>
                    <p className="rating">
                      <StarIcon />
                      {formatRating(card.rating)}
                    </p>
                  </div>
                  {card.sample_dishes.length > 0 ? (
                    <div className="dishes">
                      {card.sample_dishes.map((dish) => (
                        <span key={dish} className="chip">
                          {dish}
                        </span>
                      ))}
                    </div>
                  ) : null}
                  <p className="explanation">{card.explanation}</p>
                </li>
              ))}
            </ol>
          ) : null}
        </section>
      </main>
    </div>
  );
}
