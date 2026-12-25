const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") || "http://127.0.0.1:8000";

export type FilterMetadata = {
  cities: string[];
  cuisines: string[];
  budget_bands: string[];
  rating_min: number | null;
  rating_max: number | null;
};

export type RecommendationRequest = {
  location: string;
  budget?: string | null;
  cuisine?: string | null;
  minimum_rating: number;
  notes?: string | null;
  limit?: number;
};

export type RecommendationCard = {
  id: number;
  name: string;
  cuisine: string;
  rating: number;
  estimated_cost: string;
  restaurant_type: string | null;
  avg_delivery_minutes: number | null;
  sample_dishes: string[];
  explanation: string;
};

export type RecommendationResponse = {
  summary: string | null;
  relaxed_cuisine: boolean;
  used_fallback: boolean;
  message: string | null;
  recommendations: RecommendationCard[];
};

export class ApiError extends Error {
  status: number;
  knownCities: string[];

  constructor(message: string, status: number, knownCities: string[] = []) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.knownCities = knownCities;
  }
}

async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

function errorMessage(payload: unknown, fallback: string): string {
  if (!payload || typeof payload !== "object") {
    return fallback;
  }
  const body = payload as { message?: unknown; detail?: unknown };
  if (typeof body.message === "string" && body.message.trim()) {
    return body.message;
  }
  if (typeof body.detail === "string" && body.detail.trim()) {
    return body.detail;
  }
  return fallback;
}

export async function fetchFilters(): Promise<FilterMetadata> {
  const response = await fetch(`${API_BASE}/api/filters`);
  const payload = await readJson(response);
  if (!response.ok) {
    throw new ApiError(errorMessage(payload, "Could not load filter options."), response.status);
  }
  return payload as FilterMetadata;
}

export async function fetchRecommendations(request: RecommendationRequest): Promise<RecommendationResponse> {
  const response = await fetch(`${API_BASE}/api/recommendations`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });
  const payload = await readJson(response);
  if (!response.ok) {
    const knownCities =
      payload && typeof payload === "object" && Array.isArray((payload as { known_cities?: unknown }).known_cities)
        ? ((payload as { known_cities: unknown[] }).known_cities.map(String))
        : [];
    throw new ApiError(errorMessage(payload, "Could not load recommendations."), response.status, knownCities);
  }
  return payload as RecommendationResponse;
}
