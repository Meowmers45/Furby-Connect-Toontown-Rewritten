from __future__ import annotations

import time

from fastapi.testclient import TestClient

from furby_toontown.app import create_app
from furby_toontown.localgame import LocalProbe
from furby_toontown.service import BridgeService
from tests.test_service import FakeLocalGame, FakeToontown


def test_api_state_and_settings(tmp_path) -> None:
    service = BridgeService(
        demo=True,
        settings_path=tmp_path / "config.json",
        toontown=FakeToontown(),
        local_game=FakeLocalGame([LocalProbe("offline")]),
    )
    app = create_app(service)
    with TestClient(app) as client:
        time.sleep(0.8)
        response = client.get("/api/state")
        assert response.status_code == 200
        state = response.json()
        assert state["app"]["demo"] is True
        assert len(state["reactions"]["events"]) == 21
        connect = client.post("/api/connect", json={"address": "DEMO-FURBY"})
        assert connect.status_code == 200
        state = client.get("/api/state").json()
        assert state["furby"]["swapofwa"]["found"] is True

        response = client.post(
            "/api/settings",
            json={
                "reaction_actions": {"population_up": [41, 0, 0, 0]},
                "reaction_cooldown": 5,
                "personality_cycle_size": 40,
            },
        )
        assert response.status_code == 200
        assert response.json()["state"]["settings"]["reaction_actions"]["population_up"] == [
            41,
            0,
            0,
            0,
        ]
        assert response.json()["state"]["settings"]["personality_cycle_size"] == 40

        response = client.post("/api/reactions/test", json={"event": "population_up"})
        assert response.status_code == 200
        assert response.json()["result"] == "played"

        response = client.post("/api/personality/test", json={"index": 9})
        assert response.status_code == 422


def test_index_and_health(tmp_path) -> None:
    service = BridgeService(
        demo=True,
        settings_path=tmp_path / "config.json",
        toontown=FakeToontown(),
        local_game=FakeLocalGame([LocalProbe("offline")]),
    )
    app = create_app(service)
    with TestClient(app) as client:
        index = client.get("/")
        assert index.status_code == 200
        assert "Reaction booth" in index.text
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["ok"] is True
