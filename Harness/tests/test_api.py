from concurrent.futures import ThreadPoolExecutor
import uuid

import pytest
import httpx

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from printlab import core, bambuddy
from printlab.api import app


def test_api_file_boundaries(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    core.new_project("API fixture")
    core.write_json(tmp_path / "Runtime/private/bambuddy.json", {"write_api_key": "hidden-sentinel"})
    (tmp_path / "Library").mkdir()
    (tmp_path / "Library/untrusted.html").write_text("<script>alert('untrusted')</script>")
    (tmp_path / "Library/key.txt").symlink_to(tmp_path / "Runtime/private/bambuddy.json")
    client = TestClient(app)
    assert client.get("/api/health").json()["read_only"] is False
    assert client.get("/api/projects").json()["projects"][0]["id"] == "P001"
    assert client.get("/api/projects/P001").status_code == 200
    for path in ["/api/documents/Runtime/private/bambuddy.json", "/api/documents/Library/key.txt", "/api/files/P001/Preview/%2e%2e/%2e%2e/%2e%2e/Runtime/private/bambuddy.json"]:
        r = client.get(path)
        assert r.status_code == 404
        assert "hidden-sentinel" not in r.text
    r = client.get("/api/documents/Library/untrusted.html")
    assert r.headers["content-type"].startswith("text/plain")
    assert "sandbox" in r.headers["content-security-policy"]
    assert client.post("/api/projects").status_code == 422
    assert len(core.list_projects()) == 1


def test_unconfigured_is_not_live(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    result = TestClient(app).get("/api/device").json()
    assert result["state"] == "unconfigured"
    assert result["printer"] is None
    assert result["updated_at"] is None


@pytest.mark.parametrize(
    ('configured', 'reachable', 'expected'),
    [
        (bambuddy.DEFAULT_URL, {'8000'}, 'http://127.0.0.1:8000'),
        (bambuddy.DEFAULT_URL, {'8000', '8017'}, bambuddy.DEFAULT_URL),
        ('http://localhost:8016/custom', {'8016'}, 'http://localhost:8016/custom'),
        ('http://localhost:8016/custom', {'8000'}, None),
        (bambuddy.DEFAULT_URL, set(), None),
    ],
)
def test_print_manager_discovers_only_the_default_local_fallback(monkeypatch, configured, reachable, expected):
    def probe(request):
        assert "X-API-Key" not in request.headers
        assert request.method == "GET"
        if str(request.url.port) not in reachable:
            raise httpx.ConnectError("Unavailable")
        return httpx.Response(200, text="<title>Bambuddy</title>", headers={"content-type": "text/html"})

    client = httpx.Client(transport=httpx.MockTransport(probe))
    monkeypatch.setattr(bambuddy.httpx, "Client", lambda **kwargs: client)
    assert bambuddy.print_manager_url(configured) == expected


@pytest.mark.parametrize("value", [
    None, [], "http://", "http://[invalid", "http://127.0.0.1:99999/",
    "http://@localhost:8017/", "http://user:private-value@localhost/",
    "http://localhost:8017/?key=private-value", "https://host/#private-value",
    "http://localhost\\@example.org/", "http://host\nname/",
])
def test_invalid_manager_config_does_not_break_or_leak_into_workbench(tmp_path, monkeypatch, value):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    core.write_json(tmp_path / "Runtime/config.json", {"printer_id": 3, "bambuddy_url": value})
    client = TestClient(app, follow_redirects=False)
    response = client.get("/api/overview")
    assert response.status_code == 200 and "private-value" not in response.text
    data = response.json()
    assert data["print_manager_url"] is None and data["bambuddy_url"] is None
    assert data["device"]["state"] == "offline"
    assert client.get("/api/print-manager/home").headers["location"] == "/#/device"


def test_unrelated_local_web_server_is_not_bambuddy(monkeypatch):
    def probe(request):
        return httpx.Response(200, text="<title>Another app</title>Bambuddy", headers={"content-type": "text/html"})

    client = httpx.Client(transport=httpx.MockTransport(probe))
    monkeypatch.setattr(bambuddy.httpx, "Client", lambda **kwargs: client)
    assert bambuddy.print_manager_url(bambuddy.DEFAULT_URL) is None


def test_create_project_requires_session_and_saves_the_brief_once(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    base = "http://127.0.0.1:8018"
    client = TestClient(app, base_url=base)
    data = {"name": "  Headphone stand 耳机架  ", "summary": "Desk stand", "kind": "functional",
            "brief": "Keep 25 mm clear.\n保留原文", "request_id": str(uuid.uuid4())}
    route = "/api/projects"
    assert client.post(route, json=data).status_code == 403
    token = client.get("/api/prepared/session").json()["csrf_token"]
    headers = {"Origin": base, "X-PrintLab-CSRF": token}
    for invalid in ({"Origin": base}, {**headers, "Origin": "https://example.org"},
                    {**headers, "Sec-Fetch-Site": "cross-site"}):
        assert client.post(route, json=data, headers=invalid).status_code == 403
    for invalid in ({"kind": "unknown"}, {"name": "a\nb"}, {"brief": "x" * 6003},
                    {"request_id": "invalid"}, {"print_authorized": True}):
        assert client.post(route, json={**data, **invalid}, headers=headers).status_code == 422
    assert client.post(route, json={**data, "name": "../"}, headers=headers).status_code == 409
    assert not core.list_projects()
    with ThreadPoolExecutor(max_workers=2) as pool:
        def save(_):
            return client.post(route, json=data, headers=headers)
        results = list(pool.map(save, range(2)))
    for response in results:
        assert response.status_code == 201
        assert response.json() == {"id": "P001"}
    assert client.post(route, json={**data, "brief": "different"}, headers=headers).status_code == 409
    assert len(core.list_projects()) == 1
    detail = client.get("/api/projects/P001").json()
    assert detail["name"] == "Headphone stand 耳机架"
    assert detail["summary"] == data["summary"]
    assert data["brief"] in detail["brief"]
    assert detail["status"] == "designing" and not detail["prints"]
    assert not (tmp_path / "Runtime/private/bambuddy.json").exists()


def test_interrupted_project_creation_leaves_no_partial_record(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    template = tmp_path / "Templates/Project/brief.md"
    template.parent.mkdir(parents=True)
    template.write_bytes(b"\xff")
    with pytest.raises(UnicodeDecodeError):
        core.new_project("Incomplete")
    assert not list((tmp_path / "Project").iterdir())
    template.write_text("# {{project_name}}", encoding="utf-8")
    assert core.new_project("Retry")["id"] == "P001"


@pytest.mark.parametrize("section", ["home", "inventory", "queue", "archives"])
def test_print_manager_rechecks_on_click_and_keeps_the_base_path(tmp_path, monkeypatch, section):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    client = TestClient(app, base_url="http://127.0.0.1:8018", follow_redirects=False)
    manager = "http://127.0.0.1:8000/my/bambuddy"
    monkeypatch.setattr(bambuddy, "print_manager_url", lambda _: manager)
    path = "/api/print-manager/" + section
    response = client.get(path)
    assert response.status_code == 307
    assert response.headers["location"] == manager + "/" + ("" if section == "home" else section)
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    monkeypatch.setattr(bambuddy, "print_manager_url", lambda _: None)
    assert client.get(path).headers["location"] == "/#/device"
    assert client.get("/api/print-manager/other").status_code == 422


def test_print_manager_links_only_use_the_configured_remote_host(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    core.write_json(tmp_path / "Runtime/config.json", {"tailscale_ip": "100.64.0.1"})
    monkeypatch.setattr(bambuddy, "print_manager_url", lambda _: "http://127.0.0.1:8000/prefix")
    client = TestClient(app, follow_redirects=False)
    path = "/api/print-manager/inventory"
    ok = client.get(path, headers={"host": "100.64.0.1:8018"})
    assert ok.headers["location"] == "http://100.64.0.1:8000/prefix/inventory"
    unknown = client.get(path, headers={"host": "example.org:8018"})
    assert unknown.headers["location"] == "/#/device"
