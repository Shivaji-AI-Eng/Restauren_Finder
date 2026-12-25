from __future__ import annotations

import secrets

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.domain.models import Preferences, RecommendationResponse
from app.services.catalog import Catalog, CatalogLoadError, resolve_catalog_path
from app.services.pipeline import recommend

router = APIRouter()


def get_catalog(request: Request) -> Catalog:
    catalog = getattr(request.app.state, "catalog", None)
    if catalog is None:
        raise HTTPException(status_code=503, detail="Catalog is not loaded")
    return catalog


def public_payload(result: RecommendationResponse) -> dict:
    return result.model_dump(exclude={"unknown_city", "known_cities"})


@router.get("/health")
def health(request: Request) -> dict[str, object]:
    settings = get_settings()
    catalog = getattr(request.app.state, "catalog", None)
    return {
        "status": "ok",
        "catalog_loaded": catalog is not None,
        "llm_configured": settings.llm_configured,
    }


@router.get("/filters")
def filters(request: Request) -> dict:
    return get_catalog(request).filter_metadata()


@router.post("/recommendations")
def recommendations(payload: Preferences, request: Request) -> JSONResponse:
    catalog = get_catalog(request)
    snapshot = catalog.all()
    llm_client = getattr(request.app.state, "llm_client", None)
    result = recommend(snapshot, payload, settings=get_settings(), llm_client=llm_client)
    if result.unknown_city:
        return JSONResponse(
            status_code=404,
            content={
                "message": result.message,
                "known_cities": result.known_cities,
            },
        )
    return JSONResponse(status_code=200, content=public_payload(result))


@router.post("/admin/reload-catalog")
def reload_catalog(
    request: Request,
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> dict[str, object]:
    settings = get_settings()
    expected = settings.admin_token.strip()
    if not expected:
        raise HTTPException(status_code=404, detail="Not found")
    provided = (x_admin_token or "").strip()
    if not provided or not secrets.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid admin token")

    path = resolve_catalog_path(settings.catalog_path)
    try:
        loaded = Catalog.from_parquet(path)
    except CatalogLoadError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    request.app.state.catalog = loaded
    return {"status": "reloaded", "restaurant_count": len(loaded.all())}
