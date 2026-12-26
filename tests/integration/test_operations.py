"""Analyst chat, models, monitoring, anomalies, explanations, system status and generic errors."""

from __future__ import annotations

import datetime as dt

import pytest

from backend.core.config import get_backend_settings
from backend.core.errors import Unavailable
from backend.core.middleware import RequestContextMiddleware
from shared.config import get_settings
from shared.db.models import Anomaly, ModelVersion
from tests.integration.seed import NEW, OZIL, SEASON_ID

API = "/api/v1"


@pytest.fixture
def ask(client, auth_headers):
    def send(content="Who won the league?", expected=200, session_id=None):
        session_id = session_id or client.post(f"{API}/analyst/sessions", headers=auth_headers).json()["id"]
        answer = client.post(f"{API}/analyst/sessions/{session_id}/messages", headers=auth_headers,
                             json={"content": content})
        assert answer.status_code == expected, answer.text
        return session_id, answer.json()

    return send


def test_chat_keeps_the_conversation(client, auth_headers, ask, fake_engine):
    histories = []

    def answer(question, history):
        histories.append([(h["role"], h["content"]) for h in history])
        return {"content": f"About: {question}", "citations": [{"id": "s1", "title": "Standings", "kind": "query",
                                                                "excerpt": "e", "link": None}],
                "tools_used": ["standings"], "provider": "grounded_fallback", "is_fallback": True, "grounded": True}

    fake_engine("nlp_engine.chatbot.analyst", answer=answer)
    session_id, first = ask("Who won the league?")
    assert (first["role"], first["content"]) == ("assistant", "About: Who won the league?")
    ask("And second?", session_id=session_id)
    assert histories == [[], [("user", "Who won the league?"), ("assistant", "About: Who won the league?")]]
    chat = client.get(f"{API}/analyst/sessions/{session_id}", headers=auth_headers).json()
    assert [m["role"] for m in chat["messages"]] == ["user", "assistant"] * 2
    assert client.get(f"{API}/analyst/sessions", headers=auth_headers).json()[0]["title"] == "Who won the league?"
    assert client.delete(f"{API}/analyst/sessions/{session_id}", headers=auth_headers).status_code == 204
    assert client.get(f"{API}/analyst/sessions/{session_id}", headers=auth_headers).status_code == 404


def test_chat_validation_and_unavailable_engine(ask, fake_engine):
    def answer(*_):
        raise Unavailable("The analyst is not ready")

    fake_engine("nlp_engine.chatbot.analyst", answer=answer)
    ask("", 422)
    ask("   ", 422)
    ask("x" * 5000, 422)
    assert ask("Hello there", 503)[1]["detail"] == "The analyst is not ready"


def test_missing_engine_is_a_clear_503(ask, monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "nlp_engine.chatbot.analyst", None)  # as if it was not installed
    assert "nlp_engine.chatbot.analyst" in ask("Hello there", 503)[1]["detail"]


def test_anomalies_link_to_players_and_matches(client, auth_headers, db_session):
    db_session.add_all([
        Anomaly(entity_kind="player_match", player_id=OZIL, match_id=1, method="isolation_forest", score=0.9,
                direction="positive", summary="Outstanding", drivers=[], model_version="v"),
        Anomaly(entity_kind="match", player_id=None, match_id=2, method="isolation_forest", score=0.5,
                direction="mixed", summary="Odd match", drivers=[], model_version="v"),
    ])
    db_session.commit()
    page = client.get(f"{API}/anomalies", headers=auth_headers).json()
    assert page["total"] == 2 and "never evidence of wrongdoing" in page["disclaimer"]
    first, second = page["items"]
    assert (first["player"]["id"], first["player"]["name"]) == (SEASON_ID[OZIL], "Özil")
    assert first["match"]["season"] == NEW
    assert second["player"] is None and second["match"]["id"] == 2
    only = client.get(f"{API}/anomalies", headers=auth_headers, params={"entity_kind": "match"}).json()
    assert [i["summary"] for i in only["items"]] == ["Odd match"]
    assert client.get(f"{API}/anomalies", headers=auth_headers, params={"method": "guess"}).status_code == 422


def test_explanations(client, auth_headers, fake_engine):
    def global_explanation(name):
        return {"model": name, "label": "Expected goals", "algorithm": "lightgbm", "version": "v1", "method": "SHAP",
                "importances": [], "dependence": [], "limitations": []}

    fake_engine("ml_engine.explainability.global_importance", explainable_models=lambda: ["xg"],
                global_explanation=global_explanation)
    assert client.get(f"{API}/explain/models", headers=auth_headers).json() == [{"name": "xg", "label": "Expected goals"}]
    assert client.get(f"{API}/explain/models/xg", headers=auth_headers).status_code == 200
    assert client.get(f"{API}/explain/models/other", headers=auth_headers).status_code == 404


@pytest.fixture
def versions(db_session, isolated_storage) -> list[int]:
    from shared.config import REPO_ROOT, get_settings

    rows = []
    for n in (1, 2, 3):
        path = get_settings().models_dir / "xg" / f"v{n}" / "model.joblib"
        if n < 3:  # the files of the third version are gone
            path.parent.mkdir(parents=True)
            path.write_bytes(b"x")
        rows.append(ModelVersion(name="xg", version=f"v{n}", algorithm="lightgbm", task="xg", metrics={}, params={},
                                 report={}, artifact_path=str(path), data_version="d", is_active=n == 1,
                                 trained_at=dt.datetime(2026, 1, n, tzinfo=dt.UTC)))
    assert REPO_ROOT not in path.parents
    db_session.add_all(rows)
    db_session.commit()
    return [r.id for r in rows]


def test_model_activation(client, admin_headers, versions):
    def active() -> list[str]:
        return [m["version"] for m in client.get(f"{API}/models", headers=admin_headers).json() if m["is_active"]]

    assert active() == ["v1"]
    changed = client.post(f"{API}/models/{versions[1]}/activate", headers=admin_headers)
    assert (changed.status_code, changed.json()["is_active"], active()) == (200, True, ["v2"])
    assert client.post(f"{API}/models/{versions[2]}/activate", headers=admin_headers).status_code == 409
    assert client.post(f"{API}/models/999999/activate", headers=admin_headers).status_code == 404
    assert active() == ["v2"]


def test_training_and_drift_are_queued_once(client, admin_headers):
    first = client.post(f"{API}/models/train", headers=admin_headers, json={"pipeline": "xg"})
    assert (first.status_code, first.json()["kind"], first.json()["status"]) == (202, "training", "queued")
    assert client.post(f"{API}/models/train", headers=admin_headers, json={"pipeline": "players"}).status_code == 409
    assert client.post(f"{API}/models/train", headers=admin_headers, json={"pipeline": "rm -rf"}).status_code == 422
    assert client.post(f"{API}/monitoring/drift", headers=admin_headers).status_code == 202
    assert client.post(f"{API}/monitoring/drift", headers=admin_headers).status_code == 409


def test_monitoring_before_anything_was_computed(client, auth_headers, fake_engine):
    from shared.registry import ModelNotTrained

    def untrained():
        raise ModelNotTrained("none")

    fake_engine("mlops.drift", latest_drift_report=lambda: None)
    fake_engine("ml_engine.evaluation.monitoring", monthly_performance=untrained)
    answer = client.get(f"{API}/monitoring", headers=auth_headers)
    assert answer.status_code == 200
    body = answer.json()
    assert body["drift"] is None and body["performance"] == []


def test_system_status_hides_secrets(client, auth_headers):
    from shared.config import get_settings

    answer = client.get(f"{API}/system/status", headers=auth_headers)
    assert answer.status_code == 200
    names = {c["name"] for c in answer.json()["components"]}
    assert {"Database", "Job worker"} <= names
    settings = get_settings()
    for secret in (settings.jwt_secret, settings.database_url):
        assert secret not in answer.text


# --------------------------------------------------------------------------- cross-cutting ---
def test_errors_are_json_with_a_request_id(_app, client, auth_headers, monkeypatch):
    from fastapi.testclient import TestClient

    from backend.services import dashboard

    def explode(*_args, **_kwargs):
        raise RuntimeError("password=hunter2 in the traceback")

    monkeypatch.setattr(dashboard, "summary", explode)
    quiet = TestClient(_app, raise_server_exceptions=False)
    answer = quiet.get(f"{API}/dashboard/summary", headers=auth_headers)
    assert answer.status_code == 500
    assert "hunter2" not in answer.text and "Traceback" not in answer.text
    assert answer.json() == {"detail": "Internal server error", "request_id": answer.headers["X-Request-ID"]}
    assert client.get(f"{API}/nowhere").json() == {"detail": "Not Found"}
    assert "detail" in client.put(f"{API}/health").json()


def test_security_headers_and_cors(client):
    answer = client.get(f"{API}/health")
    assert answer.headers["X-Content-Type-Options"] == "nosniff"
    assert answer.headers["X-Frame-Options"] == "DENY"
    allowed = client.get(f"{API}/health", headers={"Origin": "http://localhost:5173"})
    assert allowed.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
    refused = client.get(f"{API}/health", headers={"Origin": "https://evil.example"})
    assert "Access-Control-Allow-Origin" not in refused.headers


def test_a_client_cannot_inject_a_request_id(client):
    answer = client.get(f"{API}/health", headers={"X-Request-ID": 'x" injected="1'})
    assert "injected" not in answer.headers["X-Request-ID"]
    assert RequestContextMiddleware is not None


def test_validation_errors_do_not_echo_the_input(client):
    answer = client.post(f"{API}/auth/register", json={"email": "a@example.com", "display_name": "Abc", "password": "hunter2"})
    assert answer.status_code == 422
    assert [e["loc"] for e in answer.json()["detail"]] == [["body", "password"]]
    assert "hunter2" not in answer.text


def test_not_a_number_is_a_validation_error(client, auth_headers):
    answer = client.post(f"{API}/players/rank", headers=auth_headers | {"Content-Type": "application/json"},
                         content='{"weights": {"xa_p90": NaN}, "limit": NaN}')
    assert answer.status_code == 422


def test_phones_learn_the_address_and_get_the_app(client, monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "runtime_dir", tmp_path)
    # Only this computer can open the default address, so there is none for a phone.
    assert client.get(f"{API}/public/phone").json() == {"address": None, "android_app": None}
    assert client.get(f"{API}/public/phone/android").status_code == 404

    monkeypatch.setattr(get_backend_settings(), "public_url", "http://192.168.1.20:5173/")
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "sentinel-ai.apk").write_bytes(b"PK-the-app")
    answer = client.get(f"{API}/public/phone").json()
    assert answer["address"] == "http://192.168.1.20:5173"
    assert answer["android_app"]["size_bytes"] == 10
    app = client.get(f"{API}/public/phone/android")
    assert app.content == b"PK-the-app"
    assert app.headers["content-type"] == "application/vnd.android.package-archive"
    assert "sentinel-ai.apk" in app.headers["content-disposition"]


def test_the_address_for_phones_follows_the_network(client, monkeypatch):
    monkeypatch.setattr(get_backend_settings(), "public_url", "http://{lan}:5173")
    for current, shown in (("10.0.0.7", "http://10.0.0.7:5173"), ("192.168.1.20", "http://192.168.1.20:5173"), (None, None)):
        monkeypatch.setattr("backend.core.config.lan_address", lambda current=current: current)
        assert client.get(f"{API}/public/phone").json()["address"] == shown


def test_the_phone_app_may_call_the_api_from_its_own_origin(client):
    asked = {"Origin": "http://localhost", "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "authorization"}
    assert client.options(f"{API}/auth/me", headers=asked).headers["access-control-allow-origin"] == "http://localhost"
    stranger = client.options(f"{API}/auth/me", headers={**asked, "Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in stranger.headers
