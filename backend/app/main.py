from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.core.config import get_settings
from app.services.catalog import Catalog, CatalogLoadError, resolve_catalog_path
from app.services.llm import LLMClient


def create_app(catalog: Catalog | None = None, llm_client: LLMClient | None = None) -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.llm_client = llm_client
        if catalog is not None:
            app.state.catalog = catalog
        else:
            path = resolve_catalog_path(get_settings().catalog_path)
            try:
                app.state.catalog = Catalog.from_parquet(path)
            except CatalogLoadError:
                raise
            except Exception as exc:
                raise CatalogLoadError(f"Catalog failed to load: {path}") from exc
        yield

    app = FastAPI(title="Zomato Restaurant Recommendations", lifespan=lifespan)
    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    app.include_router(router, prefix="/api")

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": jsonable_encoder(exc.errors())})

    return app


app = create_app()
