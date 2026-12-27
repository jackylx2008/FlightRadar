
import pytest
from fastapi.testclient import TestClient

from flows.modules.config_loader import load_context
from flows.web.app import create_app


def test_browser_strategy_lifecycle(context, strategy):
    with TestClient(create_app(context)) as client:
        assert client.get("/").status_code == 200
        assert client.get("/static/app.js").status_code == 200
        assert client.get("/api/status").status_code == 401
        client.headers["Authorization"] = "Bearer test-token"
        assert client.post("/api/strategies", json={}).status_code == 422
        response = client.post("/api/strategies", json=strategy.model_dump(mode="json"))
        assert response.status_code == 200
        sid = response.json()["id"]
        assert len(client.get("/api/strategies").json()) == 1
        client.post(f"/api/strategies/{sid}/run", json={}).raise_for_status()
        client.post("/api/nodes/heartbeat", json={"node_id": "worker", "channels": ["sample"]})
        task = client.post("/api/tasks/claim", json={"node_id": "worker"}).json()["task"]
        assert task
        response = client.post(f"/api/tasks/{task['id']}/result", json={
            "node_id": "worker", "lease": task["lease"], "error": "provider timeout"})
        assert response.status_code == 200
        assert client.get("/api/status").json()["tasks"][0]["state"] == "failed"
        strategy.enabled = False
        assert client.put(f"/api/strategies/{sid}", json=strategy.model_dump(mode="json")).status_code == 200
        assert client.post(f"/api/strategies/{sid}/run", json={}).json()["task_ids"] == []
    # 重建应用保留策略与失败任务。
    with TestClient(create_app(context)) as client:
        assert client.get("/api/strategies", headers={"Authorization": "Bearer test-token"}).json()[0]["body"]["enabled"] is False


def test_public_binding_requires_token(context):
    context.settings.host = "0.0.0.0"
    context.settings.api_token = ""
    with pytest.raises(ValueError, match="API_TOKEN"):
        create_app(context)


def test_env_expansion_keeps_yaml_strings(tmp_path, monkeypatch):
    (tmp_path / "common.env").write_text("SAMPLE_VALUE=local\n", encoding="utf-8")
    monkeypatch.setenv("SAMPLE_VALUE", "value: with quotes ' and slashes \\")
    path = tmp_path / "config.yaml"
    path.write_text("app:\n  database: data/测试.sqlite3\n  node_id: ${SAMPLE_VALUE}\n  port: ${MISSING_PORT:-8765}\n", encoding="utf-8")
    context = load_context(path)
    assert context.settings.node_id == "value: with quotes ' and slashes \\"
    assert context.settings.database == tmp_path / "data" / "测试.sqlite3"
