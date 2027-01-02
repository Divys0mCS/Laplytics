"""Private, user-supplied studio model; never mounted on the public web tree."""
from pathlib import Path
from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

MODEL_NAME = "2026_redbull_rb22.glb"
POSTER_NAME = "2026_redbull_rb22-preview.png"
PRIVATE_MODELS = Path(__file__).resolve().parents[1] / "data" / "private" / "models"
MODEL_LIMIT = 50 * 1024**2


def private_model_path(name: str) -> Path | None:
    if name not in (MODEL_NAME, POSTER_NAME):
        return None
    path = PRIVATE_MODELS / name
    try:
        if path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= MODEL_LIMIT:
            return path
    except OSError:
        pass
    return None


def permitted_model_request(request: Request, *, enabled: bool, environment: str) -> bool:
    # The explicit development-only feature is intended for the existing
    # loopback-bound Docker workspace or private operator stage. This is not
    # authentication; never expose an enabled development server publicly.
    return (environment in ("development", "test")
            and enabled is True
            and request.url.hostname in ("localhost", "127.0.0.1", "::1")
            and request.headers.get("sec-fetch-site", "") != "cross-site")


def model_info(request: Request, *, enabled: bool, environment: str):
    available = permitted_model_request(request, enabled=enabled, environment=environment) and private_model_path(MODEL_NAME) is not None
    return JSONResponse({"available": available,
                         "poster": available and private_model_path(POSTER_NAME) is not None},
                        headers={"Cache-Control": "private, no-store"})


def model_asset(name: str, request: Request, *, enabled: bool, environment: str):
    if not permitted_model_request(request, enabled=enabled, environment=environment) or private_model_path(MODEL_NAME) is None:
        raise HTTPException(404, "Private model unavailable")
    path = private_model_path(name)
    if path is None:
        raise HTTPException(404, "Private model unavailable")
    return FileResponse(path, media_type="model/gltf-binary" if name == MODEL_NAME else "image/png",
                        headers={"Cache-Control": "private, no-store",
                                 "X-Content-Type-Options": "nosniff",
                                 "Cross-Origin-Resource-Policy": "same-origin"})
