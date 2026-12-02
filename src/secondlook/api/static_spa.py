"""Optional same-origin SPA from a built web dist (ATHENA_SERVE_WEB_DIST)."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response


class _ImmutableAssets(StaticFiles):
    async def get_response(self, path: str, scope):  # type: ignore[override]
        response: Response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def _dist_dir() -> Path | None:
    raw = os.environ.get("ATHENA_SERVE_WEB_DIST", "").strip()
    if not raw:
        return None
    path = Path(raw).expanduser().resolve()
    if not path.is_dir():
        raise RuntimeError(f"ATHENA_SERVE_WEB_DIST is not a directory: {path}")
    return path


def mount_workspace_spa(app: FastAPI) -> None:
    """Serve the workspace SPA at / when configured; never shadows /api routes."""
    dist = _dist_dir()
    if dist is None:
        return

    index = dist / "index.html"
    if not index.is_file():
        raise RuntimeError(f"ATHENA_SERVE_WEB_DIST missing index.html: {index}")

    assets = dist / "assets"
    if assets.is_dir():
        app.mount(
            "/assets",
            _ImmutableAssets(directory=str(assets)),
            name="workspace-assets",
        )

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(request: Request, full_path: str):  # noqa: ARG001
        if full_path.startswith("api/") or full_path == "api":
            from fastapi import HTTPException

            raise HTTPException(status_code=404)
        # Resolve and require the file to sit inside dist: an encoded "../" in the
        # URL must never reach files outside the built web app.
        candidate = (dist / full_path).resolve()
        inside = candidate == dist or dist in candidate.parents
        if full_path and inside and candidate.is_file():
            return FileResponse(
                candidate,
                headers=(
                    {"Cache-Control": "public, max-age=31536000, immutable"}
                    if full_path.startswith("assets/")
                    else None
                ),
            )
        return FileResponse(index, media_type="text/html", headers={"Cache-Control": "no-cache"})
