"""FastAPI application and JSON/SSE endpoints for the local control panel."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import __version__
from .config import APP_NAME
from .protocol import Action
from .service import BridgeService, ServiceError

STATIC = Path(__file__).parent / "static"


class ScanRequest(BaseModel):
    show_all: bool = False


class ConnectRequest(BaseModel):
    address: str | None = Field(default=None, max_length=120)
    name: str | None = Field(default=None, max_length=80)


class SettingsPatch(BaseModel):
    poll_interval: int | None = Field(default=None, ge=15, le=600)
    population_threshold: int | None = Field(default=None, ge=1, le=1000)
    reaction_cooldown: int | None = Field(default=None, ge=0, le=600)
    react_to_population: bool | None = None
    react_to_invasions: bool | None = None
    react_to_silly_meter: bool | None = None
    personality_follow: bool | None = None
    personality_mapping: str | None = Field(default=None, pattern="^(cycle|bands)$")
    personality_cycle_size: int | None = Field(default=None, ge=1, le=1000)
    paused: bool | None = None
    local_sync: bool | None = None
    local_poll_interval: int | None = Field(default=None, ge=2, le=30)
    furby_controller: bool | None = None
    auto_connect_address: str | None = Field(default=None, max_length=120)
    ttr_user_agent: str | None = Field(default=None, min_length=1, max_length=200)
    reaction_actions: dict[str, list[int]] | None = None

    @field_validator("reaction_actions")
    @classmethod
    def validate_reactions(cls, value: dict[str, list[int]] | None) -> dict[str, list[int]] | None:
        if value is None:
            return value
        for key, action in value.items():
            if not isinstance(action, list) or len(action) != 4:
                raise ValueError(f"{key} needs exactly four action bytes")
            if any(not isinstance(part, int) or not 0 <= part <= 255 for part in action):
                raise ValueError(f"{key} action bytes must be 0-255")
        return value


class PersonalityRequest(BaseModel):
    index: int = Field(ge=0, le=6)


class ActionRequest(BaseModel):
    input: int = Field(ge=0, le=255)
    index: int = Field(ge=0, le=255)
    subindex: int = Field(ge=0, le=255)
    specific: int = Field(ge=0, le=255)


class SlotRequest(BaseModel):
    slot: int = Field(ge=0, le=13)


class ReactionRequest(BaseModel):
    event: str


def create_app(service: BridgeService) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await service.start()
        try:
            yield
        finally:
            await service.stop()

    app = FastAPI(
        title=f"{APP_NAME} bridge",
        version=__version__,
        description="Local Bluetooth bridge between a Furby Connect and Toontown Rewritten.",
        lifespan=lifespan,
    )
    app.state.service = service

    @app.exception_handler(ServiceError)
    async def service_error_handler(_request: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/favicon.svg", include_in_schema=False)
    async def favicon() -> FileResponse:
        return FileResponse(STATIC / "favicon.svg")

    app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "ok": True,
            "demo": service.demo,
            "furby": service.connection,
            "local_game": service.local_status,
            "last_poll": service.last_poll,
        }

    @app.get("/api/state")
    async def state() -> dict[str, Any]:
        return service.snapshot()

    @app.post("/api/scan")
    async def scan(body: ScanRequest | None = None) -> dict[str, Any]:
        devices = await service.scan(show_all=bool(body and body.show_all))
        return {"ok": True, "devices": devices, "state": service.snapshot()}

    @app.post("/api/connect")
    async def connect(body: ConnectRequest | None = None) -> dict[str, Any]:
        await service.connect(
            body.address if body else None, body.name if body else None
        )
        return {"ok": True, "state": service.snapshot()}

    @app.post("/api/disconnect")
    async def disconnect() -> dict[str, Any]:
        await service.disconnect()
        return {"ok": True, "state": service.snapshot()}

    @app.post("/api/dlc/refresh")
    async def refresh_dlc() -> dict[str, Any]:
        await service.refresh_dlc(announce=True)
        return {"ok": True, "state": service.snapshot()}

    @app.post("/api/dlc/activate")
    async def activate_dlc(body: SlotRequest) -> dict[str, Any]:
        await service.activate_dlc(body.slot)
        return {"ok": True, "state": service.snapshot()}

    @app.post("/api/personality/test")
    async def test_personality(body: PersonalityRequest) -> dict[str, Any]:
        await service.test_personality(body.index)
        return {"ok": True, "state": service.snapshot()}

    @app.post("/api/reactions/test")
    async def test_reaction(body: ReactionRequest) -> dict[str, Any]:
        result = await service.test_reaction(body.event)
        return {"ok": True, "result": result, "state": service.snapshot()}

    @app.post("/api/reactions/reset")
    async def reset_reactions() -> dict[str, Any]:
        await service.reset_reactions()
        return {"ok": True, "state": service.snapshot()}

    @app.post("/api/actions/test")
    async def test_action(body: ActionRequest) -> dict[str, Any]:
        result = await service.test_action(
            Action(body.input, body.index, body.subindex, body.specific)
        )
        return {"ok": True, "result": result, "state": service.snapshot()}

    @app.post("/api/settings")
    async def update_settings(body: SettingsPatch) -> dict[str, Any]:
        settings = await service.update_settings(body.model_dump(exclude_none=True))
        return {"ok": True, "settings": settings, "state": service.snapshot()}

    @app.post("/api/activity/clear")
    async def clear_activity() -> dict[str, Any]:
        await service.clear_activity()
        return {"ok": True, "state": service.snapshot()}

    @app.get("/api/events")
    async def events(request: Request) -> StreamingResponse:
        queue = service.subscribe()

        async def stream():
            try:
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        snapshot = await asyncio.wait_for(queue.get(), timeout=15.0)
                    except TimeoutError:
                        yield ": ping\n\n"
                        continue
                    payload = json.dumps(snapshot, separators=(",", ":"))
                    yield f"event: state\ndata: {payload}\n\n"
            finally:
                service.unsubscribe(queue)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return app
