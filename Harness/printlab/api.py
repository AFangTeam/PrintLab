"""Studio server with same-origin, explicitly confirmed prepared-print controls."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal
from contextlib import asynccontextmanager, suppress
import asyncio
import logging
import re

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, UUID4
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, bambuddy, core, shop, history, models, stars, tags
from .prepared_api import router as prepared_router, _session
from . import project_delete, color_api, monitor_api

@asynccontextmanager
async def lifespan(app):
    from . import workbench
    workbench.recover_operations()
    async def observe():
        while True:
            try:
                await asyncio.to_thread(bambuddy.reconcile_active_jobs)
            except Exception:
                logging.getLogger("printlab").exception("Read-only reconciliation failed")
            await asyncio.sleep(30)
    task = asyncio.create_task(observe())
    async def sync_history():
        while True:
            try:
                await asyncio.to_thread(history.view)
            except Exception:
                logging.getLogger('printlab').exception('Read-only history sync failed')
            await asyncio.sleep(60)
    history_task = asyncio.create_task(sync_history())
    try:
        yield
    finally:
        task.cancel()
        history_task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        with suppress(asyncio.CancelledError):
            await history_task


app = FastAPI(title="PrintLab Studio", version=__version__, docs_url=None, redoc_url=None, lifespan=lifespan)


@app.exception_handler(core.WorkflowError)
async def workflow_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=404)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    # Embedding in the local Bambuddy panel is intentional. Never allow scripts in user documents.
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/prepared") else "no-cache"
    if request.url.path.startswith("/api/prepared"):
        response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api/monitor"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    return response


@app.get("/api/health")
def health():
    return {"ok": True, "version": __version__, "read_only": False,
            "features": ["native-observation-v2", "material-slots-v2", "confirmation-card", "traceable-retry", "print-history-v1", "prepared-print-v1", "project-delete-v1", "native-emmc-sender-v1", "color-design-v1", "project-create-v1", "model-timeline-v1", "live-monitor-v1", "monitor-machine-v2"]}


@app.get("/api/native/health")
def native_health(probe: bool = False):
    """Read-only local plugin, TCP and optional Node MQTT safety-status diagnostic for X2D native eMMC route; never prints."""
    import json
    import socket
    import os
    import subprocess
    toolchain = core.read_json(core.ROOT / "Harness/native-toolchain.json", {})
    helper = toolchain.get("helper_path")
    node = toolchain.get("node", {}).get("path")
    plugin_ok = False
    plugin_output = ""
    if helper and Path(helper).is_file():
        try:
            proc = subprocess.run([helper, "--check-plugin"], capture_output=True, text=True, timeout=10)
            plugin_output = "plugin=ok" if "plugin=ok" in (proc.stdout or "") else "unavailable"
            plugin_ok = proc.returncode == 0 and "plugin=ok" in plugin_output
        except Exception as exc:
            plugin_output = type(exc).__name__
    secret = core.read_json(core.ROOT / "Runtime/private/printer-discovery.json", {})
    ip = secret.get("ip_address")
    tcp_8883 = False
    tcp_error = None
    if isinstance(ip, str) and ip.strip():
        try:
            with socket.create_connection((ip.strip(), 8883), timeout=3):
                tcp_8883 = True
        except OSError as exc:
            tcp_error = type(exc).__name__
    result = {
        "ok": plugin_ok and tcp_8883,
        "read_only": True,
        "plugin_ok": plugin_ok,
        "plugin_output": plugin_output,
        "tcp_8883_reachable": tcp_8883,
        "tcp_error": tcp_error,
        "node_available": bool(node and Path(node).is_file()),
    }
    if probe and node and Path(node).is_file():
        script = (
            'import {pathToFileURL} from "node:url"; import fs from "node:fs"; import path from "node:path"; '
            'const root = process.env.PRINTLAB_ROOT || process.cwd(); '
            'const s = JSON.parse(fs.readFileSync(path.join(root, "Runtime/private/printer-discovery.json"), "utf8")); '
            'const {BambuImplementation} = await import(pathToFileURL(path.join(root, "Runtime/vendor/bambu-printer-mcp/dist/printers/bambu.js"))); '
            'const p = new BambuImplementation(); '
            'try { const live = await p.getSafetyStatus(s.ip_address, s.serial, s.access_code); '
            'console.log(JSON.stringify({ok: true, gcode_state: live.raw?.gcode_state, hms_count: (live.raw?.hms || []).length, print_error: live.raw?.print_error})); '
            '} finally { await p.disconnectAll(); }'
        )
        try:
            proc = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True,
                                  env={**os.environ, "PRINTLAB_ROOT": str(core.ROOT)}, timeout=20)
            lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
            parsed = json.loads(lines[-1]) if proc.returncode == 0 and lines else None
            result["node_mqtt_probe"] = parsed if parsed else {"ok": False, "error": f"exit {proc.returncode}"}
        except Exception as exc:
            result["node_mqtt_probe"] = {"ok": False, "error": type(exc).__name__}
        result["ok"] = result["ok"] and bool(result["node_mqtt_probe"].get("ok"))
    return result


@app.get('/api/history')
def print_history():
    return history.view()


@app.get("/api/about")
def about():
    def document_url(name):
        path = core.ROOT / name
        return f"/api/documents/{name}" if path.is_file() and not path.is_symlink() else None

    package = core.read_json(Path(__file__).resolve().parents[1] / "studio/package.json", {})
    repository = "https://github.com/AFangTeam/PrintLab"
    return {
        "name": "PrintLab", "version": package.get("version", __version__),
        "author": "AFangTeam / 阿方 (Eric)",
        "copyright": "Copyright (c) 2026 AFangTeam / 阿方 (Eric)",
        "repository_url": repository, "issues_url": repository + "/issues",
        "license_name": "PolyForm Noncommercial License 1.0.0",
        "license_url": "https://polyformproject.org/licenses/noncommercial/1.0.0",
        "license_doc_url": document_url("LICENSE.md"), "notice_doc_url": document_url("NOTICE.txt"),
        "third_party": [
            {"name": name, "license": license_name, "url": "https://github.com/" + repo}
            for name, license_name, repo in (
                ("Text-to-CAD", "MIT", "earthtojake/text-to-cad"),
                ("Bambuddy", "AGPL-3.0", "maziggy/bambuddy"),
                ("Bambu Studio", None, "bambulab/BambuStudio"),
                ("React", "MIT", "facebook/react"),
                ("Three.js", "MIT", "mrdoob/three.js"),
                ("Lucide", "ISC", "lucide-icons/lucide"),
            )
        ],
    }


@app.get("/api/bambuddy/status")
def bambuddy_status():
    return bambuddy.probe_service()


def _device_status():
    # Keep permission errors fatal in CLI, planning and approval workflows.
    try:
        return bambuddy.device()
    except bambuddy.PrivateConfigDenied as error:
        return dict(state="offline", printer=None, updated_at=None, access_denied=True, message=str(error))


def _inventory_status():
    try:
        return bambuddy.inventory()
    except bambuddy.PrivateConfigDenied as error:
        return dict(state="unavailable", items=[], updated_at=None, access_denied=True, message=str(error))


@app.get('/api/onboarding')
def onboarding_status():
    from . import onboarding
    with ThreadPoolExecutor(max_workers=2) as pool:
        device = pool.submit(_device_status)
        inventory = pool.submit(_inventory_status)
        return {**onboarding.view(device.result(), inventory.result()), "default_language": onboarding.get_ui_language()}


@app.get("/api/projects")
def projects():
    rows = _tagged_projects(tags.read())
    return {"projects": rows, "tag_counts": tags.counts(rows)}


class CreateProject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID4
    name: str = Field(min_length=1, max_length=120, pattern=r"^[^\x00-\x1f]+$")
    kind: Literal["functional", "sculpture"]
    summary: str = Field(max_length=2000)
    brief: str = Field(max_length=2000 + 2 + 4000)  # Purpose, paragraph break and notes


@app.post("/api/projects", status_code=201)
def create_project(body: CreateProject, request: Request):
    _session(request, write=True)
    try:
        project = core.new_project(body.name.strip(), body.kind, body.brief, body.summary,
                                   request_id=str(body.request_id))
    except core.WorkflowError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (OSError, ValueError):
        logging.getLogger("printlab").exception("Could not save a new project")
        raise HTTPException(409, "Could not save the project. Check workspace permissions and templates.") from None
    return {"id": project["id"]}


@app.get("/api/projects/{pid}")
def project(pid: str):
    result = core.detail(pid)
    data = tags.read()
    pid = result["id"]
    result["tags"] = tags.effective_tags("project", pid, data=data)
    for row in result["timeline"]:
        row["tags"] = tags.effective_tags("revision", f"{pid}:{row['revision']}", pid, data=data)
    result["tag_counts"] = tags.counts(result["timeline"])
    return result


class StarProject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    starred: bool


@app.post("/api/projects/{pid}/star")
def star_project(pid: str, body: StarProject, request: Request):
    _session(request, write=True)
    if not re.fullmatch(r"P[0-9]{3,}", pid):
        raise HTTPException(404, "Project not found")
    result = _save_star("project", pid, body.starred)
    return {"ok": True, "id": pid, "starred": body.starred, "updated_at": result["updated_at"]}


class Star(StarProject):
    kind: Literal["project", "revision", "print"]
    key: str


def _save_star(kind, key, value):
    if kind == "print":
        if not key or len(key) > 128 or not key.isprintable() or re.search(r"\s", key):
            raise HTTPException(422, "Invalid print key")
    else:
        if not re.fullmatch(r"P[0-9]{3,}" if kind == "project" else r"P[0-9]+:v[0-9]+", key):
            raise HTTPException(422, "Invalid star key")
        pid = key.split(":")[0]
        if len(pid) < 4:
            raise HTTPException(404, "Project not found")
        with core.project_write_lock(core.project_path(pid)):
            return stars.update(kind, key, value)
    return stars.update(kind, key, value)


@app.get("/api/stars")
def get_stars():
    return stars.effective(stars.read())


@app.post("/api/stars")
def set_star(body: Star, request: Request):
    _session(request, write=True)
    data = _save_star(body.kind, body.key, body.starred)
    return {"ok": True, **body.model_dump(), "stars": stars.effective(data)}


def _tagged_projects(data):
    rows = core.list_projects()
    for row in rows:
        row["tags"] = tags.effective_tags("project", row["id"], data=data)
    return rows


def _tagged_models(data, projects=None):
    inventory = models.catalogue(projects=projects)
    for group, kind, field in (("printed", "print", "id"), ("revisions", "revision", "key")):
        for row in inventory[group]:
            row["tags"] = tags.effective_tags(kind, row[field], row["project_id"], data=data)
    return inventory


@app.get("/api/models")
def get_models():
    data = tags.read()
    result = _tagged_models(data)
    result["tag_counts"] = {g: tags.counts(result[g]) for g in ("printed", "revisions")}
    result["vocab"] = data["vocab"]
    return result


@app.get("/api/tags")
def get_tags():
    data = tags.read()
    projects = _tagged_projects(data)
    inventory = _tagged_models(data, projects)
    rows = inventory["printed"] + inventory["revisions"]
    return dict(schema_version=1, updated_at=data["updated_at"], vocab=data["vocab"], tags=data,
                counts=dict(all=tags.counts(projects + rows), projects=tags.counts(projects),
                            models=tags.counts(rows)))


class TagEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["project", "revision", "print"]
    key: str
    action: Literal["add_user", "remove_user", "confirm_ai", "mute_ai"]
    tag: str


@app.post("/api/tags")
def edit_tag(body: TagEdit, request: Request):
    _session(request, write=True)
    kind, key = body.kind, body.key
    try:
        name = tags.normalize(body.tag)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if kind == "print":
        if not key or len(key) > 128 or not key.isprintable() or re.search(r"\s", key):
            raise HTTPException(422, "Invalid print key")
        parent = next((r["project_id"] for r in models.catalogue()["printed"] if r["id"] == key), None)
        data = tags.update(kind, key, body.action, name)
    else:
        pattern = r"P[0-9]{3,}" if kind == "project" else r"P[0-9]+:v[0-9]+"
        if not re.fullmatch(pattern, key):
            raise HTTPException(422, "Invalid tag key")
        pid = key.split(":")[0]
        if len(pid) < 4:
            raise HTTPException(404, "Project not found")
        parent = pid if kind == "revision" else None
        with core.project_write_lock(core.project_path(pid)):
            data = tags.update(kind, key, body.action, name)
    return dict(ok=True, kind=kind, key=key, action=body.action, tag=name, vocab=data["vocab"],
                effective_tags=tags.effective_tags(kind, key, parent, data=data))


def _favorites():
    path = core.safe_path(core.ROOT, "Library/References/favorites.json", require_file=False)
    catalog = core.read_json(path, {"schema_version": 1, "version": 0, "items": []})
    if (not isinstance(catalog, dict) or type(catalog.get("version", 0)) is not int
            or not isinstance(catalog.get("items"), list)
            or not all(isinstance(item, dict) for item in catalog["items"])):
        raise HTTPException(409, "Invalid favorites catalog")
    links = stars.read().get("favorite_links", {})
    for item in catalog["items"]:
        if item.get("id") in links and not _linked_project(item):
            item["project_id"] = links[item["id"]]
    return path, catalog


def _linked_project(item):
    pid = item.get("project_id")
    if isinstance(pid, str) and re.fullmatch(r"P[0-9]{3,}", pid):
        with suppress(core.WorkflowError):
            return core.project_path(pid)
    return None


@app.get("/api/favorites")
def favorites():
    _, catalog = _favorites()
    for item in catalog["items"]:
        if "project_id" in item:
            item["project_exists"] = _linked_project(item) is not None
    return catalog


class PromoteFavorite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(None, min_length=1, max_length=120, pattern=r"^[^\x00-\x1f]+$")
    kind: Literal["functional", "sculpture"] | None = None
    summary: str | None = Field(None, max_length=2000)


class AdoptPrint(PromoteFavorite):
    print_id: str = Field(min_length=1, max_length=128)


@app.post("/api/models/adopt", status_code=201)
def adopt_print(body: AdoptPrint, request: Request):
    _session(request, write=True)
    try:
        existing, project = models.adopt(**body.model_dump())
    except OSError as exc:
        raise HTTPException(409, "Could not link print. Retry with the same details.") from exc
    return JSONResponse(dict(ok=True, already_adopted=existing, print_id=body.print_id, project=project),
                        status_code=200 if existing else 201)


@app.post("/api/favorites/{fav_id}/promote", status_code=201)
def promote_favorite(fav_id: str, request: Request, body: PromoteFavorite = PromoteFavorite()):
    _session(request, write=True)
    # Deletion also edits this catalog under the workflow lock.
    with core.lock():
        _, catalog = _favorites()
        item = next((row for row in catalog["items"] if row.get("id") == fav_id), None)
        if item is None:
            raise HTTPException(404, "Favorite not found")
        folder = _linked_project(item)
        if folder:
            return JSONResponse({"ok": True, "already_promoted": True, "favorite_id": fav_id,
                                 "project": core.summary(folder)})

        name = (body.name or item.get("title") or "").strip()
        kind = body.kind or ("sculpture" if "造型" in (item.get("category") or "") else "functional")
        summary = body.summary
        if summary is None:
            summary = " · ".join(filter(None, (item.get("reason"), item.get("material_suggestion"))))
        brief = "\n\n".join(filter(None, (summary, item.get("source_url"), item.get("source_author"))))
        try:
            # Recover an already published project if the catalog write failed.
            metadata = core._new_project_locked(name, kind, brief, summary,
                                                request_id=f"favorite:{fav_id}")
        except core.WorkflowError as exc:
            raise HTTPException(409, str(exc)) from exc
        try:
            stars.update("project", metadata["id"], True, favorite=fav_id)
        except OSError as exc:
            raise HTTPException(409, "Project saved. Retry with the same details to link the favorite.") from exc
        return {"ok": True, "already_promoted": False, "favorite_id": fav_id,
                "project": core.summary(core.project_path(metadata["id"]))}


class PrepareRevision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID4
    expected_current: str | None = Field(pattern=r"^v[0-9]{3,}$")
    expected_job_id: str | None = Field(pattern=r"^J[\w-]+$")
    build_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


@app.post("/api/projects/{pid}/revisions/{revision}/prepare", status_code=201)
def prepare_revision(pid: str, revision: str, body: PrepareRevision, request: Request):
    from . import revisions
    _session(request, write=True)
    try:
        return revisions.prepare(pid, revision, **body.model_dump(mode='json'))
    except core.WorkflowError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(409, '不能安全准备这个版本，请先检查原件和版本记录。') from exc


class DeleteProject(BaseModel):
    model_config = ConfigDict(extra='forbid')
    confirm_id: str


@app.delete("/api/projects/{pid}")
def delete_project(pid: str, body: DeleteProject, request: Request):
    _session(request, write=True)
    try:
        return project_delete.delete(pid, body.confirm_id, studio_origin=str(request.base_url).rstrip('/'))
    except project_delete.ProjectMissing as exc:
        raise HTTPException(404, str(exc)) from exc
    except core.WorkflowError as exc:
        raise HTTPException(409, str(exc)) from exc
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        logging.getLogger("printlab").exception("Project %s cleanup failed", pid)
        raise HTTPException(409, '清理未完成，请检查文件占用、工作区权限和本地记录后重试') from exc


@app.get("/api/projects/{pid}/confirmation")
def confirmation_card(pid: str, job: str | None = None):
    from . import confirmation
    card = confirmation.card(pid, job)
    if card.get("job_id"):
        directory = core.job_path(pid, card["job_id"])
        card["validation_alerts"] = core.read_json(directory / "validation-alerts.json", [])
    return card


@app.get("/api/library")
def library():
    return core.library()


@app.get("/api/shop")
def shopping(project: str | None = None):
    return shop.view(project)


@app.get("/api/device")
def device():
    return _device_status()


@app.get("/api/overview")
def overview():
    from . import onboarding
    projects = _tagged_projects(tags.read())
    with ThreadPoolExecutor(max_workers=2) as pool:
        a, b = pool.submit(_device_status), pool.submit(_inventory_status)
        device, inventory = a.result(), b.result()
    counts = {s: sum(p.get("status") == s for p in projects) for s in ("designing", "awaiting_review", "printing", "completed")}
    counts["total"] = len(projects)
    counts["active"] = sum(p.get("status") in {"preparing", "running", "printing", "paused", "dispatching", "submitted"} for p in projects)
    actions = [{"title": p["name"], "detail": "模型待确认" if p["status"] == "awaiting_review" else "打印结束，等待实物检查", "project_id": p["id"]} for p in projects if p.get("status") in {"awaiting_review", "awaiting_physical_review"}]
    if device["state"] != "online" or device.get("stale"):
        actions.append({"title": "设备连接待核验", "detail": device["message"]})
    return {"projects": projects, "tag_counts": tags.counts(projects), "counts": counts, "device": device, "inventory": inventory,
            "onboarding": onboarding.view(device, inventory),
            "default_language": onboarding.get_ui_language(),
            "bambuddy_url": bambuddy.service_url(core.config().get("bambuddy_url", bambuddy.DEFAULT_URL)),
            "updated_at": core.now(), "library_count": len(core.library()["documents"]), "action_items": actions}


def artifact_response(path: Path):
    inline = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".glb": "model/gltf-binary", ".pdf": "application/pdf"}
    if path.suffix.lower() in inline:
        return FileResponse(path, media_type=inline[path.suffix.lower()])
    if path.suffix.lower() in {".md", ".txt", ".json", ".py", ".svg", ".html", ".js"}:
        return FileResponse(path, media_type="text/plain", headers={"Content-Security-Policy": "default-src 'none'; sandbox"})
    return FileResponse(path, media_type="application/octet-stream", filename=path.name)


@app.get("/api/files/{pid}/{relative:path}")
def project_file(pid: str, relative: str):
    return artifact_response(core.public_project_file(pid, relative))


@app.get("/api/documents/{relative:path}")
def document(relative: str):
    return artifact_response(core.public_document(relative))


app.include_router(prepared_router)
app.include_router(color_api.router)
app.include_router(monitor_api.router)

# Mount last so a SPA route cannot shadow an API endpoint.
dist = core.ROOT / "Harness/studio/dist"
if dist.is_dir():
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}")
    def frontend(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        target = core.safe_path(dist, path or "index.html", require_file=False)
        if not target.is_file():
            target = dist / "index.html"
        return FileResponse(target)
