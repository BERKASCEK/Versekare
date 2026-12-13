from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import Config
from .engine import Engine


class FitRequest(BaseModel):
    fit: Literal["cover", "contain"]


class BulkFitRequest(BaseModel):
    ids: list[int]
    fit: Literal["cover", "contain"]


def create_app(engine: Engine, cfg: Config) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await engine.start()
        try:
            yield
        finally:
            await engine.stop()

    app = FastAPI(title="Versekare", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True, "clients": engine.hub.count, "demo": engine.demo}

    @app.get("/api/state")
    async def api_state() -> dict:
        return engine.state

    @app.get("/api/peak/test")
    async def api_peak_test() -> dict:
        await engine.test_peak()
        return {"ok": True}

    def values(row: dict, key: str) -> list:
        try:
            value = json.loads(row.get(key) or "[]")
        except (TypeError, json.JSONDecodeError):
            return []
        return value if isinstance(value, list) else []

    @app.get("/api/photos")
    async def api_photos() -> dict:
        rows = engine.db.list_photos()
        return {
            "count": len(rows),
            "indexed": sum(1 for row in rows if row.get("indexed_at") and not row.get("error")),
            "failed": sum(1 for row in rows if row.get("error")),
            "photos": [
                {
                    "id": row["id"],
                    "name": Path(row["path"]).name,
                    "caption": row.get("caption") or "",
                    "description": row.get("description") or "",
                    "place": row.get("place") or "",
                    "time_of_day": row.get("time_of_day") or "",
                    "weather": row.get("weather") or "",
                    "season": row.get("season") or "",
                    "light": row.get("light") or "",
                    "setting": row.get("setting") or "",
                    "colors": values(row, "colors"),
                    "subjects": values(row, "subjects"),
                    "actions": values(row, "actions"),
                    "symbols": values(row, "symbols"),
                    "lyric_hooks": values(row, "lyric_hooks"),
                    "tags": values(row, "tags"),
                    "mood": values(row, "mood"),
                    "fit": row.get("fit") or "auto",
                    "error": row.get("error"),
                }
                for row in rows
            ],
        }

    @app.post("/api/photos/{photo_id}/fit")
    async def set_photo_fit(photo_id: int, body: FitRequest) -> dict:
        if not engine.matcher.set_photo_fit(photo_id, body.fit):
            raise HTTPException(status_code=404, detail="photo not found")
        return {"ok": True, "id": photo_id, "fit": body.fit}

    @app.post("/api/photos/fit")
    async def set_photos_fit(body: BulkFitRequest) -> dict:
        updated = engine.matcher.set_photos_fit(body.ids, body.fit)
        return {"ok": True, "updated": updated, "fit": body.fit}

    @app.get("/photos/{photo_id}")
    async def photo(photo_id: int) -> FileResponse:
        row = engine.db.get_photo(photo_id)
        if not row:
            raise HTTPException(status_code=404, detail="photo not found")
        thumb = Path(cfg.paths.data_dir) / "thumbs" / f"{photo_id}.jpg"
        path = thumb if thumb.exists() else Path(row["path"])
        if not path.exists():
            raise HTTPException(status_code=404, detail="file not found")
        return FileResponse(
            path,
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        await websocket.accept()
        await engine.hub.add(websocket)
        try:
            await websocket.send_json(engine.state)
            while True:
                raw = await websocket.receive_text()
                try:
                    message = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                if isinstance(message, dict):
                    engine.note_client_message(message)
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            engine.hub.discard(websocket)

    editor_dir = Path(__file__).resolve().parent.parent / "editor"
    if editor_dir.is_dir():

        @app.get("/editor")
        async def editor_index() -> RedirectResponse:
            return RedirectResponse(url="/editor/")

        app.mount(
            "/editor",
            StaticFiles(directory=str(editor_dir), html=True),
            name="editor",
        )

    app.mount(
        "/wallpaper",
        StaticFiles(directory=str(cfg.paths.wallpaper_dir), html=True),
        name="wallpaper",
    )

    @app.get("/")
    async def index() -> RedirectResponse:
        return RedirectResponse(url="/wallpaper/")

    return app
