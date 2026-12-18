"""Expose VERA as one stateless Vercel Function."""
import os

os.environ["VERA_HOSTED"] = "1"

from backend.main import app


@app.middleware("http")
async def restore_api_route(request, call_next):
    # Some adapters pass the rewrite destination to ASGI instead of the public path.
    route = request.query_params.get("vera_route")
    if request.scope["path"].rstrip("/") in {"/api/vera", "/api/vera.py", ""} and route:
        request.scope["path"] = "/api/" + route.lstrip("/")
        request.scope["raw_path"] = request.scope["path"].encode()
    return await call_next(request)
