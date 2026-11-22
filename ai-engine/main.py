"""
Veritas AI & Similarity Engine
High-performance microservice providing document fingerprinting,
evasion detection, cohort collusion matrix, and AI writing forensics.
"""

import logging
import os

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from core.semantic_vector import get_embedding_engine_status
from routers.compare import router as compare_router
from routers.enterprise_architecture import router as enterprise_arch_router

VERSION = "2.0.0"
logger = logging.getLogger("veritas")

app = FastAPI(
    title="Veritas AI & Similarity Engine",
    description="Universal document integrity, plagiarism detection, and AI writing forensics microservice.",
    version=VERSION,
)


@app.exception_handler(Exception)
def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    """Logs the full error and returns a message with no internal details."""
    logger.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "The engine had an internal error. Try again later."})


@app.exception_handler(RequestValidationError)
def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Gives the standard 422 list, but does not send the submitted document back."""
    detail = [{"type": e["type"], "loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": detail})


class BodySizeLimitMiddleware:
    """Rejects a request with a declared body above the limit, before the body is read."""

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            declared = dict(scope["headers"]).get(b"content-length", b"")
            if declared.isdigit() and int(declared) > self.max_bytes:
                response = JSONResponse(status_code=413, content={"detail": "The request body is too large."})
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


# Two 15 MB files fit in one request. CORS is added later, so it also covers a 413.
app.add_middleware(BodySizeLimitMiddleware, max_bytes=32 * 1024 * 1024)

# Configure CORS for cloud (Render) and local development
cors_env = os.environ.get("CORS_ALLOWED_ORIGINS", "")
custom_origins = [o.strip() for o in cors_env.split(",") if o.strip()]

if custom_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=custom_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
else:
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^https://.*\.onrender\.com$|^http://localhost:\d+$|^http://127\.0\.0\.1:\d+$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

# Register routes
app.include_router(compare_router)
app.include_router(enterprise_arch_router)


@app.get("/", tags=["Health"])
@app.get("/health", tags=["Health"])
@app.get("/api/v1/health", tags=["Health"])
def health_check():
    """Service health check and status."""
    return {
        "status": "UP",
        "service": "Veritas AI Engine",
        "version": VERSION,
        "embedding_mode": get_embedding_engine_status()["engine_mode"],
        "endpoints": {
            "docs": "/docs",
            "one_to_one": "/api/v1/compare/one-to-one",
            "many_to_many": "/api/v1/compare/many-to-many",
            "one_to_many": "/api/v1/compare/one-to-many",
            "many_to_one": "/api/v1/compare/many-to-one",
            "ai_forensics": "/api/v1/detect/ai-forensics",
            "code_ast": "/api/v1/detect/code-ast",
            "extract_text": "/api/v1/extract-text",
            "full_report": "/api/v1/report/full",
        },
    }


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    # Auto-reload is for development only: set VERITAS_RELOAD=1
    reload = os.environ.get("VERITAS_RELOAD", "").lower() in ("1", "true")
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=reload)
