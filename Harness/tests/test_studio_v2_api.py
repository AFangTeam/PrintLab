import hashlib
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from printlab import core
from printlab.api import app

BASE = "http://127.0.0.1:8018"
PROMOTE = "/api/favorites/vase/promote"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "ROOT", tmp_path)
    client = TestClient(app, base_url=BASE)
    client.headers["Origin"] = BASE
    yield client
    client.close()


def authorize(client):
    token = client.get("/api/prepared/session").json()["csrf_token"]
    client.headers["X-PrintLab-CSRF"] = token


@pytest.fixture
def catalog(client):
    path = core.ROOT / "Library/References/favorites.json"
    core.write_json(path, {"version": 3, "items": [
        {"id": "vase", "title": "陶瓷花瓶", "category": "艺术造型", "reason": "曲面",
         "material_suggestion": "PLA", "source_url": "https://example.org/vase", "source_author": "Artist"},
        {"id": "tray", "title": "收纳托盘"}]})
    return path


def test_star(client):
    core.new_project("桌面支架")
    route = "/api/projects/P001/star"
    assert client.get("/api/projects/P001").json()["starred"] is False
    client.get("/api/prepared/session")
    assert client.post(route, json={"starred": True}).status_code == 403
    authorize(client)
    assert client.post(route, json={"starred": True}, headers={"Origin": "https://example.org"}).status_code == 403
    assert client.post(route, json={"starred": True, "status": "completed"}).status_code == 422
    assert client.post("/api/projects/P999/star", json={"starred": True}).status_code == 404
    for value in (True, False):
        response = client.post(route, json={"starred": value})
        assert response.status_code == 200
        data = core.read_json(core.project_path("P001") / "project.json")
        assert "starred" not in data
        data = client.get("/api/stars").json()
        assert response.json() == {"ok": True, "id": "P001", "starred": value, "updated_at": data["updated_at"]}
        for path in ("/api/overview", "/api/projects"):
            assert client.get(path).json()["projects"][0]["starred"] is value
        assert client.get("/api/projects/P001").json()["starred"] is value


def test_promote(client, catalog):
    original = catalog.read_bytes()
    client.get("/api/prepared/session")
    assert client.post(PROMOTE, json={}).status_code == 403
    authorize(client)
    assert client.post(PROMOTE, json={}, headers={"Origin": "https://example.org"}).status_code == 403
    assert client.post(PROMOTE, json={"starred": False}).status_code == 422
    assert client.post("/api/favorites/unknown/promote", json={}).status_code == 404
    first = client.post(PROMOTE, json={})
    assert first.status_code == 201
    result = first.json()
    assert result["ok"] and not result["already_promoted"] and result["favorite_id"] == "vase"
    project = result["project"]
    assert project["id"] == "P001" and project["starred"] is True
    assert project["name"] == "陶瓷花瓶" and project["kind"] == "sculpture"
    assert "曲面" in project["summary"] and "PLA" in project["summary"]
    folder = core.project_path("P001")
    brief = (folder / "brief.md").read_text()
    assert "https://example.org/vase" in brief and "Artist" in brief
    saved = core.read_json(catalog)
    assert catalog.read_bytes() == original
    assert "starred" not in core.read_json(folder / "project.json")
    assert client.get("/api/stars").json()["projects"] == ["P001"]
    assert client.get("/api/favorites").json()["items"][0]["project_exists"] is True
    replay = client.post(PROMOTE)
    assert replay.status_code == 200 and replay.json() == {**result, "already_promoted": True}
    assert len(core.list_projects()) == 1
    # Simulate a dangling reference while keeping the old metadata for inspection.
    folder.rename(core.ROOT / "removed")
    assert client.get("/api/favorites").json()["items"][0]["project_exists"] is False
    assert core.read_json(catalog) == saved
    overrides = {"name": "新花瓶", "kind": "functional", "summary": "防水"}
    new = client.post(PROMOTE, json=overrides)
    assert new.status_code == 201 and overrides.items() <= new.json()["project"].items()
    assert catalog.read_bytes() == original
    assert client.get("/api/favorites").json()["items"][0]["project_exists"] is True


def test_concurrent_promote(client, catalog):
    authorize(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post("/api/favorites/tray/promote"), range(2)))
    assert sorted(r.status_code for r in responses) == [200, 201]
    assert [p["kind"] for p in core.list_projects()] == ["functional"]
    assert core.read_json(catalog)["version"] == 3


def test_retry_after_catalog_failure(client, catalog, monkeypatch):
    authorize(client)
    write = core.write_json

    def fail_catalog(path, value):
        if path.name == "stars.json":
            raise OSError("catalog unavailable")
        write(path, value)

    with monkeypatch.context() as patch:
        patch.setattr(core, "write_json", fail_catalog)
        assert client.post(PROMOTE).status_code == 409
    assert core.read_json(catalog)["version"] == 3
    assert client.post(PROMOTE).status_code == 201
    assert client.get("/api/favorites").json()["items"][0]["project_id"] == "P001"
    assert len(core.list_projects()) == 1


def test_empty_workspace(client):
    assert client.get("/api/favorites").json()["items"] == []
    overview = client.get("/api/overview").json()
    assert {"projects", "counts", "device", "inventory", "onboarding", "bambuddy_url",
            "updated_at", "library_count", "action_items"} <= overview.keys()
    assert {"designing", "awaiting_review", "printing", "completed", "total", "active"} <= overview["counts"].keys()
    device = client.get("/api/device").json()
    assert {"state", "message", "updated_at", "printer"} <= device.keys()
    assert device == overview["device"]


def test_lossless_stars(client):
    assert client.get("/api/stars").json()["projects"] == []
    core.new_project("支架")
    folder = core.project_path("P001")
    path = folder / "project.json"
    core.write_json(path, {**core.read_json(path), "starred": True, "archived": True,
                           "current_job_id": "legacy", "current_revision": "v001"})
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    for rel in ("Exports/v001", "Preview/v001", "Design/v002"):
        (folder / rel).mkdir()
    assert client.get("/api/stars").json()["projects"] == ["P001"]
    url = "/api/stars"
    body = dict(kind="project", key="P001", starred=True)
    assert client.post(url, json=body).status_code == 403
    authorize(client)
    assert client.post(url, json={**body, "extra": 1}).status_code == 422
    for kind, key, code in [("project", "P999", 404), ("revision", "P999:v002", 404),
                            ("project", "../", 422), ("revision", "P001:x", 422),
                            *(("print", k, 422) for k in ["", "a b", "x\x00", "x"*129])]:
        assert client.post(url, json=dict(kind=kind, key=key, starred=True)).status_code == code
    for value in (False, True, True, False):
        for kind, key in (("project", "P001"), ("revision", "P001:v001"), ("print", "run-99")):
            payload = dict(kind=kind, key=key, starred=value)
            response = client.post(url, json=payload)
            assert response.status_code == 200
            data = client.get(url).json()
            assert response.json() == dict(ok=True, **payload, stars=data)
            assert data[kind+"s"] == ([key] if value else [])
            assert hashlib.sha256(path.read_bytes()).hexdigest() == before
        overview = client.get("/api/overview").json()["projects"][0]
        assert overview["starred"] is value and overview["revision_count"] == 1
        detail = client.get("/api/projects/P001").json()
        assert detail["starred"] is value
        assert {r["revision"]: r["starred"] for r in detail["timeline"]} == {"v001": value, "v002": False}
        assert client.post("/api/projects/P001/star", json={"starred": not value}).status_code == 200
        assert hashlib.sha256(path.read_bytes()).hexdigest() == before


@pytest.fixture
def events(client):
    core.new_project("支架")
    folder = core.project_path("P001")
    path = folder / "project.json"
    core.write_json(path, {**core.read_json(path), "current_revision": "v002"})
    for rel in ("Exports/v001/model.glb", "Preview/v002/cover.png"):
        (folder / rel).parent.mkdir()
        (folder / rel).write_bytes(b"test")
    cache = core.ROOT / "Runtime/history/latest.json"
    core.write_json(cache, dict(printer_id=1, items=[
        dict(id="run-1", project_id="P001", name="old", is_print_event=True, started_at="2025-01-01",
             model_preview=dict(url="/preview", kind="model", revision="v001")),
        dict(id="run-2", name="小猫.gcode.3mf", is_print_event=True, started_at="2025-02-01",
             duration_seconds=123, reported_weight_grams=45, makerworld_url="https://example.org/cat"),
        dict(id="draft", is_print_event=False)]))
    core.write_json(core.ROOT / "Runtime/config.json", dict(printer_id=1))
    return cache


def test_models(client, events, monkeypatch):
    from printlab import prepared
    authorize(client)
    for kind, key in (("project", "P001"), ("revision", "P001:v002"), ("print", "run-2")):
        assert client.post("/api/stars", json=dict(kind=kind, key=key, starred=True)).status_code == 200
    plate = dict(job_id="J1", title="盘一", revision="v002")
    monkeypatch.setattr(prepared, "catalogue", lambda: {"items": [
        dict(plate, project_id="P001", state=state) for state in ("prepared", "stale", "unavailable")]})
    before = {p: p.stat().st_mtime_ns for p in core.ROOT.rglob("*")}
    result = client.get("/api/models").json()
    assert before == {p: p.stat().st_mtime_ns for p in core.ROOT.rglob("*")}
    external, native = result["printed"]
    assert external["external"] and external["starred"] and external["name"] == "小猫"
    assert native["project_id"] == "P001" and native["name"] == "支架" and native["revision"] == "v001"
    current, old = result["revisions"]
    assert current["key"] == "P001:v002" and current["ready_plates"] == [plate] and current["starred"]
    assert old["project_id"] == "P001" and old["revision"] == "v001" and not old["ready_plates"]
    assert result["print_counts_by_project"] == {"P001": 1}
    assert result["counts"] == dict(printed=2, printed_linked=1, printed_external=1, revisions=2,
                                    starred_projects=1, starred_revisions=1, starred_prints=1)


def test_adopt(client, events):
    url = "/api/models/adopt"
    body = {"print_id": "run-2"}
    before = events.read_bytes()
    assert client.post(url, json=body).status_code == 403
    authorize(client)
    assert client.post(url, json=dict(body, extra=1)).status_code == 422
    for key in ("unknown", "draft"):
        assert client.post(url, json={"print_id": key}).status_code == 404
    assert client.post(url, json={"print_id": "run-1"}).json()["already_adopted"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(pool.map(lambda _: client.post(url, json=body), range(2)), key=lambda r: r.status_code)
    replay, first = results
    assert first.status_code == 201 and not first.json()["already_adopted"]
    assert replay.status_code == 200 and replay.json() == {**first.json(), "already_adopted": True}
    assert len(core.list_projects()) == 2
    brief = (core.project_path("P002") / "brief.md").read_text()
    assert all(s in brief for s in ("run-2", "2025-02-01", "123", "45", "https://example.org/cat"))
    links = core.read_json(core.ROOT / "Library/References/adopted-prints.json")
    assert links["items"]["run-2"]["project_id"] == "P002"
    row = client.get("/api/models").json()["printed"][0]
    assert row["project_id"] == "P002" and row["adopted"] and not row["external"]
    assert events.read_bytes() == before


def test_retry_adoption_after_failed_link(client, events, monkeypatch):
    authorize(client)
    body = dict(print_id="run-2", name="小猫摆件", kind="sculpture", summary="桌面装饰")
    write = core.write_json

    def interrupted(path, value):
        if path.name == "adopted-prints.json":
            raise OSError("unavailable")
        write(path, value)

    with monkeypatch.context() as patch:
        patch.setattr(core, "write_json", interrupted)
        assert client.post("/api/models/adopt", json=body).status_code == 409
    result = client.post("/api/models/adopt", json=body)
    assert result.status_code == 201
    assert result.json()["project"]["id"] == "P002" and len(core.list_projects()) == 2
    assert result.json()["project"]["kind"] == "sculpture"


def test_parallel_stars(client):
    authorize(client)
    keys = ["run-7", "run-2", "run-4", "run-7"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda key: client.post(
            "/api/stars", json=dict(kind="print", key=key, starred=True)), keys))
    assert all(result.status_code == 200 for result in results)
    assert client.get("/api/stars").json()["prints"] == sorted(set(keys))


def test_tag_validation(client):
    url = "/api/tags"
    body = dict(kind="project", key="P001", tag="支架", action="add_user")
    assert client.get(url).json()["counts"] == dict(all={}, projects={}, models={})
    assert client.post(url, json=body).status_code == 403
    authorize(client)
    assert client.post(url, json=body, headers={"Origin": "https://example.org"}).status_code == 403
    for change in (dict(extra=1), dict(action="delete"), dict(kind="bad"), dict(key="../"),
                   dict(kind="revision", key="P001:v"), *(dict(kind="print", key=k)
                   for k in ("", "a b", "x"*129, "a\x00")), *(dict(tag=t)
                   for t in ("", " # # ", "a"*25, "\nx", "a\t", "x\u2028y", "x\x00"))):
        assert client.post(url, json={**body, **change}).status_code == 422
    for kind, key in (("project", "P999"), ("revision", "P999:v001")):
        assert client.post(url, json=dict(body, kind=kind, key=key)).status_code == 404
    assert not (core.ROOT / "Library/References/tags.json").exists()


def test_lossless_tags(client, catalog, events):
    from printlab import tags
    path = catalog.with_name("tags.json")
    files = [core.project_path("P001") / "project.json", catalog, events]

    def hashes():
        return [hashlib.sha256(f.read_bytes()).hexdigest() for f in files]

    before = hashes()
    authorize(client)

    def edit(action, tag, kind="project", key="P001"):
        response = client.post("/api/tags", json=dict(kind=kind, key=key, action=action, tag=tag))
        assert response.status_code == 200
        return response.json()

    assert tags.bootstrap_ai_tags(False)["projects"]["P001"]["ai"] == ["支架"]
    assert not path.exists()
    tags.bootstrap_ai_tags()
    result = edit("add_user", "  ## 自定义  ")
    assert result["tag"] == "自定义" and result["vocab"].count("自定义") == 1
    assert edit("add_user", "自定义") == result
    for url in ("/api/overview", "/api/projects"):
        assert client.get(url).json()["projects"][0]["tags"] == result["effective_tags"]
    detail = client.get("/api/projects/P001").json()
    assert detail["tags"] == result["effective_tags"]
    inherited = [dict(name="自定义", source="user", inherited=True),
                 dict(name="支架", source="ai", inherited=True)]
    assert all(r["tags"] == inherited for r in detail["timeline"])
    models = client.get("/api/models").json()
    assert models["printed"][1]["tags"] == inherited
    assert all(r["tags"] == inherited for r in models["revisions"])
    assert models["tag_counts"]["printed"]["支架"] == 1
    assert models["tag_counts"]["revisions"]["支架"] == 2
    assert models["vocab"] == result["vocab"]
    assert client.get("/api/tags").json()["counts"]["all"]["支架"] == 4
    assert edit("mute_ai", "支架", "revision", "P001:v001")["effective_tags"] == inherited[:1]
    assert edit("mute_ai", "支架", "print", "run-1")["effective_tags"] == inherited[:1]
    initial = path.read_bytes()
    tags.bootstrap_ai_tags()
    assert initial == path.read_bytes()
    assert client.get("/api/tags").json()["counts"]["models"]["支架"] == 1
    assert edit("confirm_ai", "支架", "print", "run-1")["effective_tags"] == [
        dict(name="支架", source="user", inherited=False), inherited[0]]
    assert edit("remove_user", "自定义")["effective_tags"] == [
        dict(name="支架", source="ai", inherited=False)]
    edit("mute_ai", "支架")
    data = tags.bootstrap_ai_tags()
    assert data["projects"]["P001"] == dict(user=[], ai=[], muted_ai=["支架"])
    assert data["prints"]["run-1"] == dict(user=["支架"], ai=[], muted_ai=[])
    edit("confirm_ai", "支架")
    assert tags.bootstrap_ai_tags()["projects"]["P001"] == dict(user=["支架"], ai=[], muted_ai=[])
    assert hashes() == before


def test_tag_rules_and_parallel_writes(client):
    from printlab import tags
    project = dict(summary="实时相机检查", shop={"count": 0}, revision_count=9)
    assert tags.suggestions("喂食器", project, 3) == ["宠物"]
    project["revision_count"] = 10
    assert tags.suggestions("喂食器", project, 4) == ["宠物", "常重打", "高迭代"]
    assert tags.suggestions("GuStand-mechanical-card-album") == ["收纳", "卡册"]
    assert tags.suggestions("job") == ["外部成品"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda name: tags.update("print", "run", "add_user", name), ["甲", "乙", "丙", "#甲"]))
    assert sorted(tags.read()["prints"]["run"]["user"]) == sorted("甲乙丙")


def test_about_and_notices(client):
    from pathlib import Path

    assert client.get("/api/about").json()["license_doc_url"] is None
    root = Path(__file__).resolve().parents[2]
    for name in ("LICENSE.md", "NOTICE.txt"):
        (core.ROOT / name).write_bytes((root / name).read_bytes())
    response = client.get("/api/about")
    assert response.status_code == 200
    data = response.json()
    assert data["version"] == core.read_json(root / "Harness/studio/package.json")["version"]
    assert data["repository_url"] == "https://github.com/AFangTeam/PrintLab"
    assert len(data["third_party"]) == 6
    for key, name, phrase in (("license", "LICENSE.md", "PolyForm Noncommercial License 1.0.0"),
                              ("notice", "NOTICE.txt", "Required Notice: Copyright (c) 2026 AFangTeam")):
        url = data[key + "_doc_url"]
        assert url == "/api/documents/" + name
        doc = client.get(url)
        assert doc.status_code == 200 and phrase in doc.text
        assert doc.content == (root / name).read_bytes()
    (core.ROOT / "other.txt").write_text("private")
    assert client.get("/api/documents/other.txt").status_code >= 400


def test_loaded_ams_and_multicolor(client, monkeypatch):
    from printlab import bambuddy, colors, tags

    core.new_project("双色支架")
    project = core.project_path("P001") / "project.json"
    original = hashlib.sha256(project.read_bytes()).digest()
    slot = dict(material="PLA", rgba="112233FF", state="loaded", fresh=True, reported_remaining_percent=0)
    modules = [
        dict(name="AMS A", slots=[dict(slot, slot_number=1, spool_id=7, assignment_matches=True),
                                  dict(slot, slot_number=2, tray_info_idx="GFS05"),
                                  dict(slot, slot_number=3, material_number="65102"),
                                  dict(slot, slot_number=4, material="Support for PLA")]),
        dict(name="AMS B", slots=[dict(slot, slot_number=1, rgba="CCDDEEFF", reported_remaining_percent=90),
                                  dict(slot, slot_number=2, fresh=False),
                                  dict(slot, slot_number=3, rgba="invalid"),
                                  dict(slot, slot_number=4, state="empty")])]
    monkeypatch.setattr(bambuddy, "device", lambda: dict(state="online", stale=False,
                                                        material_slots=dict(modules=modules)))
    monkeypatch.setattr(bambuddy, "inventory", lambda: dict(state="online", items=[
        dict(id=7, material="PLA", rgba="112233FF")]))
    data = client.get("/api/projects/P001/colors").json()
    live = data["loaded_ams"]
    assert data["palette"][:2] == live
    assert [(s["source"], s["loaded"], s["remain"]) for s in live] == [
        ("ams", "AMS B · 1", 90), ("stock", "AMS A · 1", 0)]
    assert len({s["slot_key"] for s in live}) == 2
    assert "spool_id" not in live[0] and live[1]["spool_id"] == 7

    def edit(action, **kwargs):
        return colors.edit("P001", dict(action=action, token=colors.get("P001", with_palette=False)["token"],
                                        **kwargs), actor="studio", swatches=live)

    edit("define", names=["顶", "底"])
    edit("paint", assignments={"p0": "#aabbcc", "p1": "#AABBCC"})
    assert not tags.effective_tags("project", "P001")
    painted = edit("paint", assignments={"p0": live[0]["id"], "p1": live[1]["id"]})
    assert "remain" not in painted["assignments"]["p0"]
    path = core.ROOT / "Library/References/tags.json"
    assert core.read_json(path)["projects"]["P001"]["ai"] == ["多色"]
    prior = path.read_bytes()
    edit("confirm")
    assert path.read_bytes() == prior
    tags.update("project", "P001", "mute_ai", "多色")
    prior = path.read_bytes()
    edit("snapshot", name="存档")
    edit("confirm")
    assert path.read_bytes() == prior
    tags.update("project", "P001", "add_user", "多色")
    assert not tags.add_ai_tag("project", "P001", "#多色")

    def unavailable(*args):
        raise OSError("tags unavailable")

    monkeypatch.setattr(tags, "add_ai_tag", unavailable)
    edit("paint", assignments={"p0": "#DDCCBB"})
    assert colors.get("P001", with_palette=False)["assignments"]["p0"]["hex"] == "#DDCCBB"
    assert hashlib.sha256(project.read_bytes()).digest() == original


@pytest.mark.parametrize("url", ["http://user:pass@localhost", "http://@localhost", "ftp://localhost",
                                 "http://localhost\n", "http://localhost:99999", "http://localhost?key=x"])
def test_invalid_service_url(url):
    from printlab import bambuddy
    assert bambuddy.service_url(url) is None


@pytest.mark.parametrize("host,port,alternate", [("127.0.0.1", 8017, 8000), ("[::1]", 8000, 8017),
                                                ("example.org", 8017, None)])
def test_probe_service(client, monkeypatch, host, port, alternate):
    from printlab import bambuddy
    import httpx

    base = f"http://{host}:{port}"
    config = core.ROOT / "Runtime/config.json"
    core.write_json(config, {"bambuddy_url": base})
    before = config.read_bytes()
    calls = []

    def check(url, **kwargs):
        assert kwargs == dict(timeout=1.5, trust_env=False, follow_redirects=False)
        calls.append(url)
        if url.startswith(base):
            raise httpx.ConnectError("offline")
        return httpx.Response(200)

    monkeypatch.setattr(httpx, "get", check)
    response = client.get("/api/bambuddy/status")
    assert response.status_code == 200
    data = response.json()
    assert data["configured_url"] == base and data["alternate_found"] == bool(alternate)
    assert data["reachable"] == bool(alternate)
    assert data["active_url"] == data["alternate_url"] == (f"http://{host}:{alternate}" if alternate else None)
    assert len(calls) == (2 if alternate else 1)
    assert config.read_bytes() == before


def test_language_defaults(client, monkeypatch):
    from printlab import bambuddy, cli, onboarding

    monkeypatch.setattr(bambuddy, "probe_service", lambda: pytest.fail("unexpected probe"))
    path = core.ROOT / onboarding.STATE
    assert client.get("/api/overview").json()["default_language"] is None
    assert not path.exists()
    core.write_json(core.ROOT / "Runtime/config.json", {"ui_language": "en-GB"})
    assert onboarding.get_ui_language() == "en-GB"
    assert onboarding.set_ui_language("zh-CN") == "zh-CN"
    before = path.read_bytes()
    assert client.get("/api/onboarding").json()["default_language"] == "zh-CN"
    assert client.get("/api/overview").json()["default_language"] == "zh-CN"
    assert cli.main(["onboarding", "language", "zh-CN"]) == 0
    assert path.read_bytes() == before
    for lang in ("en-GB", "auto"):
        assert cli.main(["onboarding", "language", lang]) == 0
        assert client.get("/api/overview").json()["default_language"] == (None if lang == "auto" else lang)
    with pytest.raises(core.WorkflowError):
        onboarding.set_ui_language("invalid")


def test_probe_configured_only(client, monkeypatch):
    from printlab import bambuddy
    import httpx

    calls = []

    def check(url, **kwargs):
        calls.append(url)
        return httpx.Response(404 if url.endswith("health") else 200)

    monkeypatch.setattr(httpx, "get", check)
    result = bambuddy.probe_service()
    assert result["active_url"] == bambuddy.DEFAULT_URL
    assert not result["alternate_found"] and result["alternate_url"] is None
    assert calls == [bambuddy.DEFAULT_URL + suffix for suffix in ("/api/v1/health", "/")]
    core.write_json(core.ROOT / "Runtime/config.json", {"bambuddy_url": "http://user:pass@localhost"})
    result = client.get("/api/bambuddy/status").json()
    assert not result["reachable"] and result["configured_url"] is None and len(calls) == 2
