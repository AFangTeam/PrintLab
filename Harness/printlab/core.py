from __future__ import annotations

import contextlib
import datetime as dt
import portalocker
from . import platforms
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
import xml.etree.ElementTree as ET
import math
from pathlib import Path
from urllib.parse import quote, urlparse

ROOT = Path(os.environ.get("PRINTLAB_ROOT", Path(__file__).resolve().parents[2])).expanduser().resolve()
PROJECT_DIRS = ("Sources", "Design", "Exports", "Preview", "Print", "Review", "Sessions")
PUBLIC_DIRS = {"Sources", "Design", "Exports", "Preview", "Print", "Review", "Sessions"}


class WorkflowError(ValueError):
    pass


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def read_json(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def digest(path: Path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


@contextlib.contextmanager
def lock(name="workflow"):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        name = hashlib.sha256(name.encode()).hexdigest()
    d = ROOT / "Runtime" / "locks"
    d.mkdir(parents=True, exist_ok=True)
    with (d / f"{name}.lock").open("a") as f:
        portalocker.lock(f, portalocker.LOCK_EX)
        try:
            yield
        finally:
            portalocker.unlock(f)


def config():
    return read_json(ROOT / "Runtime/config.json", {})


def fts_declaration():
    confirmed = read_json(ROOT / "Library/Devices/X2D/device.json", {}).get("user_confirmed", {})
    value = confirmed.get("fts_installed")
    # A missing/null machine field alone never establishes that hardware is absent.
    if type(value) is not bool or not confirmed.get("fts_confirmation_quote") or not confirmed.get("fts_confirmation_date"):
        return None
    return value


def safe_path(base: Path, rel: str, require_file=True):
    if not rel or "\x00" in rel or Path(rel).is_absolute():
        raise WorkflowError("Invalid relative path")
    lexical = base / rel
    if base.is_symlink() or any(item.is_symlink() for item in [lexical, *lexical.parents] if item == base or item.is_relative_to(base)):
        raise WorkflowError("Symbolic links are not served as workspace artifacts")
    p = lexical.resolve()
    if not p.is_relative_to(base.resolve()):
        raise WorkflowError("Path escapes allowed directory")
    if require_file and not p.is_file():
        raise WorkflowError("File not found")
    return p


def project_path(pid: str):
    if not re.fullmatch(r"P\d{3,}", pid):
        matches = []
        for candidate in (ROOT / "Project").glob("P*-*/project.json"):
            if candidate.is_symlink() or candidate.parent.is_symlink():
                continue
            data = read_json(candidate, {})
            if pid.strip() in {data.get("name"), data.get("slug"), candidate.parent.name}:
                matches.append(candidate)
        paths = matches
    else:
        paths = list((ROOT / "Project").glob(f"{pid}-*/project.json"))
    if len(paths) != 1:
        raise WorkflowError("Project not found or ambiguous; use a unique project name, slug, or P001-style ID")
    if paths[0].is_symlink() or paths[0].parent.is_symlink():
        raise WorkflowError("Project metadata must not be a symbolic link")
    p = paths[0].parent.resolve()
    if not p.is_relative_to((ROOT / "Project").resolve()):
        raise WorkflowError("Project path escapes workspace")
    return p


@contextlib.contextmanager
def project_write_lock(project):
    """A writer waiting behind deletion must never recreate the project tree."""
    project_id = project.name.split("-", 1)[0]
    with lock(project_id):
        if project_path(project_id) != project or read_json(project / "project.json", {}).get("id") != project_id:
            raise WorkflowError("The selected project changed before writing")
        yield project_id


def public_project_file(pid, rel):
    return _public_file(project_path(pid), rel)


def _public_file(p, rel):
    """Check a file under an already resolved project without repeating the project lookup."""
    first = Path(rel).parts[0] if Path(rel).parts else ""
    if first not in PUBLIC_DIRS and rel not in {"brief.md", "decisions.md", "project.json"}:
        raise WorkflowError("File is not a project artifact")
    file = safe_path(p, rel)
    # Resolve again against the category so a symlink cannot expose another project or private files.
    if first in PUBLIC_DIRS and not file.is_relative_to((p / first).resolve()):
        raise WorkflowError("Artifact crosses category boundary")
    return file


def public_document(rel):
    first = Path(rel).parts[0] if Path(rel).parts else ""
    if first not in {"Library", "Context"} and rel not in {"README.md", "AGENTS.md", "LICENSE.md", "NOTICE.txt"}:
        raise WorkflowError("Document is not public workspace context")
    p = safe_path(ROOT, rel)
    if first in {"Library", "Context"} and not p.is_relative_to((ROOT / first).resolve()):
        raise WorkflowError("Document crosses category boundary")
    return p


def file_url(pid, relative):
    return f"/api/files/{pid}/{quote(relative, safe='/')}"


def artifact_url(p, revision, directory, filename):
    if not revision:
        return None
    rel = f"{directory}/{revision}/{filename}"
    return file_url(read_json(p / "project.json")["id"], rel) if (p / rel).is_file() else None


def summary(p, preferences=None):
    from . import shop, stars
    data = read_json(p / "project.json")
    rev = data.get("current_revision")
    from . import timeline
    build = timeline._read(p, f'Exports/{rev}/build.json') if rev else {}
    data.update(starred=stars.selected(preferences or stars.read(), data),
                revision_count=len(timeline.revisions(p, ("Exports", "Preview"))),
                cover_url=artifact_url(p, rev, "Preview", "cover.png"),
                model_url=artifact_url(p, rev, "Exports", "model.glb"),
                dimensions_mm=build.get("dimensions_mm"),
                verification=build.get("checks", {}), shop=shop.project_summary(data["id"]))
    return data


def list_projects(*, preferences=None):
    from . import stars
    preferences = preferences or stars.read()
    rows = []
    for path in sorted((ROOT / "Project").glob("P*-*/project.json")):
        try:
            p = project_path(read_json(path)["id"])
            rows.append(summary(p, preferences))
        except (ValueError, KeyError, OSError):
            continue
    return rows


def texts(directory):
    return [{"name": p.name, "text": p.read_text(encoding="utf-8")[:50000]}
            for p in sorted(directory.glob("*.md"), reverse=True) if not p.is_symlink()][:30]


def current_attempt(p, project=None, jobs=None):
    """A durable explicit pointer wins; old projects fall back to creation time."""
    p = p if isinstance(p, Path) else project_path(p)
    project = project if project is not None else read_json(p / "project.json")
    if jobs is None:
        from . import timeline
        jobs = timeline.jobs(p, include_receipts=False)
    jobs = [j for j in jobs if j.get("revision") == project.get("current_revision")
            and j.get("project_id") == project.get("id")]
    selected = project.get("current_job_id")
    if selected:
        return next((j for j in jobs if j.get("id") == selected), None)
    return max(jobs,key=lambda j:(j.get("created_at", ""),j.get("id", "")),default=None)


def is_current_attempt(p, job):
    p = p if isinstance(p, Path) else project_path(p)
    project = read_json(p / "project.json")
    current = current_attempt(p, project)
    return (project.get("status") not in {"archived", "completed"} and current is not None
            and current.get("id") == job.get("id") and project.get("current_revision") == job.get("revision"))


def detail(pid):
    p = project_path(pid)
    from . import stars
    preferences = stars.read()
    data = summary(p, preferences)
    data["brief"] = (p / "brief.md").read_text(encoding="utf-8") if (p / "brief.md").exists() else ""
    data["decisions"] = (p / "decisions.md").read_text(encoding="utf-8") if (p / "decisions.md").exists() else ""
    data["files"] = []
    for d in PROJECT_DIRS:
        for f in sorted((p / d).rglob("*")):
            if f.is_file() and not f.is_symlink() and not any(x.startswith(".") for x in f.relative_to(p).parts):
                rel = f.relative_to(p).as_posix()
                try:
                    _public_file(p, rel)
                except WorkflowError:
                    continue
                data["files"].append({"name": f.name, "path": rel, "category": d,
                                      "size": f.stat().st_size, "url": file_url(data['id'], rel)})
    rev = data.get("current_revision")
    from . import timeline
    data["build"] = timeline._read(p, f'Exports/{rev}/build.json') if rev else None
    data["prints"] = timeline.jobs(p)
    data["current_attempt"] = current_attempt(p, data, data["prints"])
    data["timeline"] = timeline.timeline(p, data, data["prints"])
    starred = set(preferences["revisions"])
    for row in data["timeline"]:
        row["starred"] = f"{data['id']}:{row['revision']}" in starred
    data["reviews"] = texts(p / "Review")
    data["sessions"] = texts(p / "Sessions")
    return data


def project_id_floor():
    path = safe_path(ROOT, "Project/.id-high-water.json", require_file=False)
    value = read_json(path, 0)
    if type(value) is not int or value < 0:
        raise WorkflowError("Project ID counter is invalid")
    return value


def reserve_project_id(number):
    # Caller holds the workflow lock across allocation or deletion.
    if number > project_id_floor():
        write_json(ROOT / "Project/.id-high-water.json", number)


def _project_folders(base):
    """Reserve IDs on disk even when a project's gallery summary cannot load."""
    folders = {}
    for folder in base.iterdir():
        match = re.match(r"P([0-9]{3,})-", folder.name, re.IGNORECASE)
        if not match or not (folder.is_symlink() or folder.is_dir()):
            continue
        number = int(match.group(1))
        if number in folders:
            raise WorkflowError(f"Multiple folders use P{number:03}. Resolve the duplicate project ID first.")
        folders[number] = folder
    return folders


def new_project(name, kind="functional", brief="", summary_text="", *, request_id=None):
    with lock():
        return _new_project_locked(name, kind, brief, summary_text, request_id=request_id)


def _new_project_locked(name, kind, brief, summary_text, *, request_id=None):
    """Caller holds the workflow lock through allocation and any catalogue update."""
    if kind not in {"functional", "sculpture"}:
        raise WorkflowError("Invalid project kind")
    slug = re.sub(r"[^\w\-\u4e00-\u9fff]+", "-", name.strip()).strip("-_")[:64]
    if not slug:
        raise WorkflowError("Project name required")
    base = safe_path(ROOT, "Project", require_file=False)
    base.mkdir(parents=True, exist_ok=True)
    folders = _project_folders(base)
    creation = None
    if request_id:
        # A browser may lose the response after the project reaches disk.
        # Replay the same save without allocating a second project ID.
        payload = json.dumps([name, kind, brief, summary_text]).encode("utf-8")
        creation = {"id": request_id, "sha256": hashlib.sha256(payload).hexdigest()}
        for folder in folders.values():
            metadata = folder / "project.json"
            if folder.is_symlink() or metadata.is_symlink() or metadata.resolve() != metadata:
                continue
            project = read_json(metadata, {})
            if not isinstance(project, dict):
                raise WorkflowError("Invalid project metadata. Check Projects.")
            previous = project.get("creation_request")
            if isinstance(previous, dict) and previous.get("id") == request_id:
                if previous != creation:
                    raise WorkflowError("This request already saved a different project brief. Check Projects.")
                if project.get("id") != folder.name.split("-", 1)[0]:
                    raise WorkflowError("The saved project ID differs from its folder. Check Projects.")
                return project
    number = max(project_id_floor(), max(folders, default=0)) + 1
    pid = f"P{number:03}"
    destination = base / f"{pid}-{slug}"
    if destination.exists() or destination.is_symlink():
        raise WorkflowError("The new project folder already exists. Check Projects.")
    # Publish only complete projects. A failed template copy leaves no
    # partial record for the gallery or the next CLI invocation to read.
    with tempfile.TemporaryDirectory(prefix=".creating-", dir=base) as stage:
        folder = Path(stage) / "project"
        folder.mkdir()
        data = _initialize_project(folder, pid, name, slug, kind, brief, summary_text, creation)
        folder.rename(destination)
    return data


def _initialize_project(p, pid, name, slug, kind, brief, summary_text, creation):
    for d in PROJECT_DIRS:
        (p / d).mkdir()
    stamp = now()
    data = {"id": pid, "name": name, "slug": slug, "status": "designing", "kind": kind,
            "created_at": stamp, "updated_at": stamp, "current_revision": None,
            "bambuddy_project_id": None, "summary": summary_text, "latest_session": "Sessions/handoff.md"}
    if creation:
        data["creation_request"] = creation
    write_json(p / "project.json", data)
    template = ROOT / "Templates/Project"
    for source in template.rglob("*.md"):
        rel = source.relative_to(template)
        if rel.as_posix() not in {"brief.md", "decisions.md"} and rel.parts[0] not in PROJECT_DIRS:
            continue
        text = safe_path(template, rel.as_posix()).read_text(encoding="utf-8").replace("{{project_name}}", name)
        target = p / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    if not (p / "brief.md").exists():
        (p / "brief.md").write_text(f"# {name}\n\nRecord the intended use, measured dimensions, materials, and acceptance criteria.\n", encoding="utf-8")
    if brief:
        path = p / "brief.md"
        template_text = path.read_text(encoding="utf-8")
        title, _, rest = template_text.partition("\n")
        if not title.startswith("# "):
            # Preserve custom front matter and heading-free templates.
            title, rest = template_text, ""
        rest = rest.lstrip("\n")
        path.write_text(f"{title}\n\n## Initial Requirements\n\n{brief}\n\n{rest}", encoding="utf-8")
    if not (p / "decisions.md").exists():
        (p / "decisions.md").write_text("# Confirmed Decisions\n\nDesign and print approvals are pending.\n", encoding="utf-8")
    (p / "Sessions" / "handoff.md").write_text("# Initial Handoff\n\nProject created. Confirm the requirements before modeling, slicing, and requesting print approval.\n", encoding="utf-8")
    choice_example = template / "Review/taste-choice.example.json"
    if choice_example.is_file():
        write_json(p / "Review/taste-choice.example.json", read_json(safe_path(template, "Review/taste-choice.example.json")))
    publication_template = template / "Review/Publication/record.json"
    if publication_template.is_file():
        write_json(p / "Review/Publication/record.json", read_json(safe_path(template, "Review/Publication/record.json")))
    return data


def context(pid=None):
    from . import shop, bambuddy
    paths = [ROOT / x for x in ["AGENTS.md", "Context/profile.md", "Context/workflow.md", "Library/Devices/X2D/device.json", "Library/Devices/X2D/installed.md", "Context/lessons.md"]]
    for rel in ("Context/image-to-print.md", "Context/agent-policy.json", "Context/taste.md", "Context/team.md", "Context/onboarding.json"):
        if (ROOT / rel).is_file():
            paths.append(ROOT / rel)
    if (ROOT / "Library/Shopping/README.md").is_file():
        paths.append(ROOT / "Library/Shopping/README.md")
    if (ROOT / "Library/Materials/README.md").is_file():
        paths.append(ROOT / "Library/Materials/README.md")
    if (ROOT / "Library/Publishing/README.md").is_file():
        paths.append(ROOT / "Library/Publishing/README.md")
    if pid:
        p = project_path(pid)
        paths += [p / "project.json", p / "brief.md", p / "decisions.md"]
        for rel in ("Review/design-target.json", "Review/manufacturing-context.json", "Review/model-routing.md", "Review/model-routing.json", "Review/remix-plan.md", "Review/team.md"):
            if (p / rel).is_file():
                paths.append(p / rel)
        pointer = read_json(p / "project.json").get("latest_session")
        if pointer is not None:
            if not isinstance(pointer, str) or not pointer.startswith("Sessions/") or Path(pointer).suffix.lower() != ".md" or Path(pointer).name.lower() == "readme.md":
                raise WorkflowError("latest_session must identify a Markdown handoff inside Sessions")
            paths.append(safe_path(p / "Sessions", pointer[len("Sessions/"):]))
        else:
            sessions = sorted((x for x in (p / "Sessions").glob("*.md") if x.name.lower() != "readme.md" and not x.is_symlink()), key=lambda x: x.stat().st_mtime, reverse=True)
            paths += sessions[:1]
    result = {"project_id": read_json(p / "project.json")["id"] if pid else None, "loaded": [], "missing": [], "documents": [],
              "shopping": shop.view(pid), "materials": bambuddy.inventory()}
    from . import onboarding
    result['onboarding'] = onboarding.view(inventory=result['materials'])
    from . import taste
    result["taste"] = taste.summary(pid)
    if pid:
        from . import timeline
        project = read_json(p/'project.json')
        result['timeline'] = [{key: row[key] for key in (
            'revision', 'is_current', 'source_revision', 'geometry_revision', 'summary', 'built_at',
            'status', 'model_url', 'cover_url', 'color_name', 'reference_only', 'job_ids', 'attempt_id')}
            for row in timeline.timeline(p, project, timeline.jobs(p))]
    if pid and safe_path(p, 'Review/colors.json', require_file=False).is_file():
        from . import colors
        design_colors = colors.get(pid, with_palette=False)
        result['colors'] = {k:v for k,v in design_colors.items() if k != 'history'}
    for p in paths:
        rel = p.relative_to(ROOT).as_posix()
        if p.is_file():
            result["loaded"].append(rel)
            result["documents"].append({"path": rel, "sha256": digest(p), "text": p.read_text(encoding="utf-8")[:24000]})
        else:
            result["missing"].append(rel)
    if pid:
        from . import constraints
        result['manufacturing_context'] = constraints.view(pid, result['materials'])
        from . import publication
        try:
            result['publication'] = publication.check(pid)
            guide = ROOT / publication.OPS_GUIDE
            if (result["publication"]["status"] != "not_requested"
                    and guide.is_file() and not guide.is_symlink()):
                result["loaded"].append(publication.OPS_GUIDE)
                result["documents"].append({"path": publication.OPS_GUIDE, "sha256": digest(guide),
                                            "text": guide.read_text(encoding="utf-8")[:24000]})
        except (WorkflowError, OSError, ValueError) as exc:
            result['publication'] = {'status': 'awaiting_evidence', 'error': str(exc),
                                     'upload_authorized': False, 'uploaded': False}
    return result


def build(pid, revision, engine, note=''):
    p = project_path(pid)
    if not re.fullmatch(r"v\d{3,}", revision):
        raise WorkflowError("Revision must be v001-style")
    if engine not in {"cadquery", "blender"}:
        raise WorkflowError("Unsupported model engine")
    from . import design
    design.require_if_configured(pid, "views")
    if not (p / "Design" / revision / "model.py").is_file():
        raise WorkflowError("Design revision is missing model.py")
    out = p / "Exports" / revision / "build.json"
    if out.exists():
        raise WorkflowError("Built revisions are immutable; create a new revision")
    cfg = config()
    python = cfg.get("cad_python") or sys.executable
    from . import constraints
    envelope = constraints.build_envelope(pid)
    command = [python, str(Path(__file__).resolve().parents[1] / "build_model.py"), "--project", str(p),
               "--revision", revision, "--engine", engine, '--build-envelope', json.dumps(envelope)]
    if note:
        command.extend(['--note', note.strip()[:240]])
    with project_write_lock(p) as project_id:
        if out.exists():
            raise WorkflowError("Built revisions are immutable; create a new revision")
        result = subprocess.run(command, capture_output=True, text=True, timeout=600,
                                env={**os.environ, 'PRINTLAB_ROOT': str(ROOT)})
        evidence = ROOT / "Runtime/evidence" / f"{project_id}-{revision}-build.log"
        evidence.parent.mkdir(parents=True, exist_ok=True)
        evidence.write_text(result.stdout + "\n" + result.stderr, encoding="utf-8")
        if result.returncode != 0 or not out.exists():
            raise WorkflowError(f"Model build failed; see {evidence}")
        manifest = read_json(out)
        if not (p / "Exports" / revision / "model.stl").is_file():
            raise WorkflowError("Build did not produce model.stl")
        checks = manifest.get("checks", {})
        if manifest.get("verified") is not True or not checks or any(v is not True for v in checks.values()):
            raise WorkflowError("Model build has failing validation checks")
        validate_build_lineage(p, revision, manifest)
        data = read_json(p / "project.json")
        data.pop("current_job_id", None)
        data.update(current_revision=revision, status="awaiting_review", updated_at=now())
        write_json(p / "project.json", data)
        return manifest


def revision_files(p, revision):
    entries = {}
    for category in ("Design", "Exports"):
        d = p / category / revision
        if not d.is_dir():
            raise WorkflowError(f"Missing {category} revision")
        for f in sorted(d.rglob("*")):
            if f.is_symlink():
                raise WorkflowError("Revision files must not be symlinks")
            if f.is_file() and "__pycache__" not in f.parts and not f.name.startswith("."):
                entries[f.relative_to(p).as_posix()] = digest(f)
    return entries


def revision_matches(p, revision, expected):
    current = revision_files(p, revision)
    # A subsequently restored display asset is not a change to an old slice input.
    optional = f"Exports/{revision}/model.glb"
    if optional not in expected:
        current.pop(optional, None)
    return current == expected


def validate_3mf(path, plate=1):
    try:
        with zipfile.ZipFile(path) as z:
            key = f"Metadata/plate_{plate}.gcode"
            if key not in z.namelist() or z.getinfo(key).file_size == 0:
                raise WorkflowError("A non-empty sliced plate G-code is required")
    except (zipfile.BadZipFile, OSError) as exc:
        raise WorkflowError("Invalid sliced 3MF") from exc


def validate_build_lineage(p, revision, manifest):
    source = manifest.get("source_sha256")
    artifacts = manifest.get("artifacts")
    if not isinstance(source, dict) or not source or not isinstance(artifacts, dict) or not artifacts:
        raise WorkflowError("Build manifest lacks source and artifact provenance")
    current = {}
    for f in (p / "Design" / revision).rglob("*"):
        if f.is_symlink():
            raise WorkflowError("Source symlinks are not supported")
        if f.is_file() and "__pycache__" not in f.parts and not f.name.startswith("."):
            current[f.relative_to(p).as_posix()] = digest(f)
    if current != source:
        raise WorkflowError("Design changed since build; create a new revision and rebuild before slicing")
    required = f"Exports/{revision}/model.stl"
    if required not in artifacts:
        raise WorkflowError("Build manifest does not identify the model STL")
    for rel, expected in artifacts.items():
        if (not isinstance(rel, str) or '..' in Path(rel).parts
                or not (rel.startswith(f"Exports/{revision}/") or rel.startswith(f"Preview/{revision}/"))):
            raise WorkflowError("Build artifact provenance crosses revision boundary")
        if digest(safe_path(p, rel)) != expected:
            raise WorkflowError("Build output changed since validation; create a new revision and rebuild")


def slice_metadata(path, plate=1):
    validate_3mf(path, plate)
    try:
        with zipfile.ZipFile(path) as z:
            settings = json.loads(z.read("Metadata/project_settings.config"))
            xml = ET.fromstring(z.read("Metadata/slice_info.config"))
        plates = [p for p in xml.findall(".//plate") if any(m.get("key") == "index" and m.get("value") == str(plate) for m in p.findall("metadata"))]
        if len(plates) != 1:
            raise ValueError("Selected plate metadata is missing or ambiguous")
        metadata = {m.attrib["key"]: m.get("value") for m in plates[0].findall("metadata")}
        def number(key):
            value = metadata.get(key)
            if value is None:
                return None
            v = float(value)
            return v if math.isfinite(v) and v >= 0 else None
        return {"curr_bed_type": settings.get("curr_bed_type"),
                "nozzle_volume_types": settings.get("nozzle_volume_type"),
                "estimates": {"prediction_seconds": number("prediction"), "weight_grams": number("weight"),
                              "kind": "slicer_estimate", "source": "Metadata/slice_info.config"},
                "sliced_printer_model": settings.get("printer_model"), "sliced_filament_types": settings.get("filament_type")}
    except (KeyError, ValueError, ET.ParseError) as exc:
        raise WorkflowError("Cannot read sliced plate metadata: " + str(exc)) from exc


def print_configuration_issues(job):
    from . import machine_profiles, model_queue
    issues = []
    mapping = job.get("mapping", {})
    if model_queue.is_queue_mapping(mapping):
        if job.get("printer_id") is not None:
            issues.append("模型队列任务不得绑定具体打印机；请重新切片")
        target = model_queue.normalize_target_model(job.get("sliced_printer_model"))
        if not target:
            issues.append("当前机型不在模型队列适配范围")
        elif job.get("target_model") != target:
            issues.append("队列目标机型未绑定或与切片不一致")
        if mapping.get("use_ams") is not True:
            issues.append("模型队列仅支持 AMS 供料")
        try:
            model_queue.validate_requirements(job.get("filament_requirements"))
        except WorkflowError as exc:
            issues.append(str(exc))
    else:
        if job.get("printer_id") is None:
            issues.append("未绑定实际打印机")
        if mapping.get("routing_verified") is not True or not mapping.get("ams_mapping") or not mapping.get("extruder_mapping"):
            issues.append("实际耗材和挤出机路线尚未核验")
        if not machine_profiles.single_nozzle_model(job.get('sliced_printer_model')) and (mapping.get("fts_installed") is not False or fts_declaration() is not False):
            issues.append("直连路线需绑定用户明确确认的无 FTS 配置")
        card = read_json(ROOT / 'Library/Devices/X2D/device.json', {})
        model = card.get('user_confirmed', {}).get('model') or card.get('model')
        if model and job.get('sliced_printer_model') and machine_profiles.model_id(model) != machine_profiles.model_id(job['sliced_printer_model']):
            issues.append('切片机型与已选设备档案不一致')
    if not job.get("requested_bed_type"):
        issues.append("未明确确认实际打印板；切片中的板型仅为试算配置")
    elif job.get("curr_bed_type") != job["requested_bed_type"]:
        issues.append("切片板型与明确指定的打印板不一致")
    requested_nozzle = job.get("requested_nozzle_volume_type")
    if requested_nozzle and job.get("nozzle_volume_types") != [requested_nozzle]:
        issues.append("切片喷嘴流量类型与指定配置不一致")
    return issues


def inspect_slice(pid, jid, refresh=False):
    with lock("printer"):
        jd = job_path(pid, jid)
        job = read_json(jd / "job.json")
        artifact = safe_path(jd, job["artifact"])
        if job.get("artifact_sha256") != digest(artifact):
            raise WorkflowError("Sliced artifact changed; cannot refresh metadata")
        metadata = slice_metadata(artifact, job.get("plate", 1))
        inspected = {**job, **metadata}
        issues = print_configuration_issues(inspected)
        inspected.update(trial_only=bool(issues), configuration_issues=issues)
        if refresh:
            if job.get("state") not in {"awaiting_approval", "awaiting_configuration"} or (jd / "approval.json").exists() or (jd / "dispatch.json").exists():
                raise WorkflowError("Cannot change metadata of an approved or dispatched task")
            inspected.update(state="awaiting_configuration" if issues else "awaiting_approval", updated_at=now())
            write_json(jd / "job.json", inspected)
        return inspected


def _record_setup_failure(jd, pending):
    # Only applies before the slice worker receives a pending job. Preserve the
    # partial snapshots for diagnosis and allocate a fresh ID on the next try.
    if read_json(jd/'job.json') == pending and any(f.name != 'job.json' for f in jd.iterdir()):
        write_json(jd/'job.json', dict(pending, state='slice_failed', updated_at=now(),
                                     error='准备切片输入失败，请核对配置与模型后重新切片。'))


def checked_profile_sources(profiles):
    """Check candidate bytes and every bundled source against this Studio installation."""
    provenance = {}
    official_profiles = platforms.profile_directory(config()).resolve()
    for profile in profiles:
        sidecar = profile.with_suffix(".sources.json")
        if sidecar.exists():
            if sidecar.is_symlink():
                raise WorkflowError("Profile provenance cannot be a symbolic link")
            record = read_json(sidecar, {})
            if record.get("output_sha256") != digest(profile):
                raise WorkflowError("Profile differs from its resolved-source manifest")
            if not isinstance(record.get("source_files"), list) or not record["source_files"]:
                raise WorkflowError("Profile provenance must list its official source files")
            for dependency in record["source_files"]:
                source_file = Path(dependency.get("path", "")).resolve()
                if not source_file.is_relative_to(official_profiles) or source_file.suffix != ".json" or not source_file.is_file() or digest(source_file) != dependency.get("sha256"):
                    raise WorkflowError("Official profile dependency changed or escaped the bundled profile directory")
            provenance[profile] = sidecar
    return provenance


def _record_slice_metadata(jd, job, out, plate, queue_module=None):
    metadata = slice_metadata(out, plate)
    job.update(artifact_sha256=digest(out), **metadata)
    if queue_module is not None:
        job["target_model"] = queue_module.normalize_target_model(job.get("sliced_printer_model"))
        job["filament_requirements"] = queue_module.filament_requirements(out, plate)
    issues = print_configuration_issues(job)
    stamp = now()
    job.update(sliced_at=stamp, updated_at=stamp, estimates=metadata["estimates"],
               trial_only=bool(issues), configuration_issues=issues,
               state="awaiting_configuration" if issues else "awaiting_approval")
    write_json(jd / "job.json", job)
    return job


def slice_project(pid, machine, process, filaments, revision=None, plate=1, mapping=None, bed_type=None, input_3mf=None, preserve_layout=False, nozzle_volume_type=None):
    p = project_path(pid)
    revision = revision or read_json(p / "project.json").get("current_revision")
    if not revision:
        raise WorkflowError("Build a model first")
    from . import design
    design.require_if_configured(pid, "release", revision=revision)
    source = p / "Exports" / revision / "model.stl"
    if not source.is_file():
        raise WorkflowError("Model STL is missing")
    manifest = read_json(p / "Exports" / revision / "build.json", {})
    if manifest.get("verified") is not True or not manifest.get("checks") or any(v is not True for v in manifest["checks"].values()):
        raise WorkflowError("Slice requires a verified build with passing checks")
    validate_build_lineage(p, revision, manifest)
    from . import ingest
    ingest.require_preview(p, revision)
    from . import color_binding
    if manifest.get('color_design') and input_3mf is None:
        input_3mf = f'Exports/{revision}/parts.3mf'
    color_binding.require_input(p, revision, manifest, input_3mf, len(filaments))
    input_inspection = None
    if preserve_layout and input_3mf is None:
        raise WorkflowError("Preserving layout requires a manifest-bound controlled 3MF")
    if input_3mf is not None:
        rel = str(input_3mf)
        if not rel.startswith(f"Exports/{revision}/") or Path(rel).suffix.lower() != ".3mf":
            raise WorkflowError("Controlled 3MF must be an artifact inside the selected revision's Exports directory")
        source = safe_path(p, rel)
        if manifest.get("artifacts", {}).get(rel) != digest(source):
            raise WorkflowError("3MF source must be registered in the verified build manifest")
        from . import three_mf
        if pid == "P009" and revision == "v047" and rel == "Exports/v047/model.3mf":
            input_inspection = three_mf.inspect_reviewed_shoulder(source, len(filaments))
        else:
            input_inspection = three_mf.inspect(source, len(filaments))
    if plate != 1:
        raise WorkflowError("The single-model slice path supports plate 1 only")
    profiles = [Path(machine).resolve(), Path(process).resolve()] + [Path(x).resolve() for x in filaments]
    provenance = checked_profile_sources(profiles)
    if not filaments:
        raise WorkflowError("At least one explicit full filament profile is required")
    for f in profiles:
        d = read_json(f)
        if not isinstance(d, dict) or d.get("inherits") or d.get("include"):
            raise WorkflowError("Use complete exported profiles; unresolved inheritance/include is not accepted")
    machine_data = read_json(profiles[0])
    if not machine_data.get('printer_model'):
        raise WorkflowError('Machine profile must identify its target printer model')
    for field in ("machine_start_gcode", "machine_end_gcode", "printable_area"):
        if field not in machine_data:
            raise WorkflowError(f"Incomplete machine profile: missing {field}")
    from . import slicer_guard
    if nozzle_volume_type is not None and nozzle_volume_type not in slicer_guard.NOZZLE_VOLUME_TYPES:
        raise WorkflowError("Unsupported nozzle volume type")
    startup_issues = slicer_guard.template_issues(machine_data)
    if startup_issues:
        raise WorkflowError('; '.join(startup_issues))
    slicer = config().get("slicer_path", platforms.tool_defaults()["slicer_path"])
    if not Path(slicer).is_file():
        raise WorkflowError("Bambu Studio executable not available")
    with project_write_lock(p), contextlib.ExitStack() as setup:
        if read_json(p/'Exports'/revision/'build.json') != manifest:
            raise WorkflowError("Build changed while preparing the slice")
        validate_build_lineage(p, revision, manifest)
        color_binding.require_input(p, revision, manifest, input_3mf, len(filaments))
        metadata = read_json(p / "project.json")
        if manifest.get('revision_kind') in ('color', 'reprint') and metadata.get('current_revision') != revision:
            raise WorkflowError("Select the revision explicitly before slicing")
        pending = current_attempt(p, metadata) if manifest.get('revision_kind') == 'reprint' else None
        if pending and pending.get('state') == 'awaiting_slice':
            jid = pending['id']
            jd = job_path(pid, jid)
            if (jd.name != jid or metadata.get('current_job_id') != jid or not pending.get('preparation')
                    or {file.name for file in jd.iterdir()} != {'job.json'}
                    or revision_files(p, revision) != pending.get('source_hashes')):
                raise WorkflowError('Selected preparation changed; inspect the job before slicing')
            setup.callback(_record_setup_failure, jd, pending)
        else:
            pending = None
            jid = "J" + dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
            jd = safe_path(p, f"Print/{jid}", require_file=False)
            jd.mkdir(parents=True)
        (jd / "Profiles").mkdir()
        copied = []
        for i, f in enumerate(profiles):
            target = jd / "Profiles" / f"{i:02}-{f.name}"
            shutil.copy2(f, target)
            if i == 1 and bed_type:
                profile = read_json(target)
                profile["curr_bed_type"] = bed_type
                write_json(target, profile)
            copied.append(target)
            if f in provenance:
                shutil.copy2(provenance[f], target.with_suffix(".sources.json"))
        source_relative = source.relative_to(p).as_posix()
        input_hashes = {}
        if input_inspection is not None:
            snapshot = jd / "Input/model.3mf"
            snapshot.parent.mkdir()
            shutil.copy2(source, snapshot)
            if digest(snapshot) != manifest["artifacts"][source_relative] or digest(snapshot) != digest(source):
                raise WorkflowError("3MF source changed while snapshotting")
            input_hashes = {"Input/model.3mf": digest(snapshot)}
            source = snapshot
        manual_evidence = None
        if (mapping or {}).get('manual_studio_project') is True:
            if input_inspection is None or read_json(p / 'project.json')['id'] != 'P009' or revision != 'v033':
                raise WorkflowError('Manual project route only supports the explicitly reviewed P009 v033 geometry')
            from . import manual_project
            derived = jd / 'Input/manual-project.3mf'
            manual_evidence = manual_project.prepare(p, revision, profiles, mapping, derived)
            if manual_evidence.get('process_overrides'):
                # Fixed reviewed subset overrides; original export profiles stay immutable.
                process_copy = read_json(copied[1])
                process_copy.update(manual_evidence['process_overrides'])
                write_json(copied[1], process_copy)
                provenance_copy = copied[1].with_suffix('.sources.json')
                if provenance_copy.exists():
                    derived_provenance = read_json(provenance_copy)
                    derived_provenance.update(output_sha256=digest(copied[1]),
                        parent_profile_sha256=digest(profiles[1]),
                        plate_variant_overrides=manual_evidence['process_overrides'])
                    write_json(provenance_copy, derived_provenance)
            input_hashes['Input/manual-project.3mf'] = digest(derived)
            source = derived
        out = jd / "job.gcode.3mf"
        command = [slicer, "--load-settings", ";".join(map(str, copied[:2])), "--load-filaments", ";".join(map(str, copied[2:]))]
        if nozzle_volume_type:
            command += ["--nozzle-volume-type", nozzle_volume_type]
        command += ["--arrange", "0" if preserve_layout else "1", "--slice", "1", "--export-3mf", str(out), str(source)]
        from . import model_queue
        queue_route = (mapping or {}).get('transport') == model_queue.TRANSPORT
        job = {"id": jid, "project_id": read_json(p / "project.json")["id"], "revision": revision, "state": "slicing", "created_at": now(), "plate": plate, "mapping": mapping or {}, "source_hashes": revision_files(p, revision), "profile_hashes": {x.relative_to(jd).as_posix(): digest(x) for x in (jd / "Profiles").iterdir()}, "slicer_path": slicer, "slicer_sha256": digest(Path(slicer)), "printer_id": None if queue_route else config().get("printer_id"), "bambuddy_url": config().get("bambuddy_url"), "artifact": "job.gcode.3mf"}
        if queue_route:
            job["force_color_match"] = model_queue.saved_defaults()["force_color_match"]
        if pending:
            job.update(preparation=pending['preparation'], created_at=pending['created_at'])
        job["requested_bed_type"] = bed_type
        job["requested_nozzle_volume_type"] = nozzle_volume_type
        job["preserve_layout"] = preserve_layout
        if input_inspection is not None:
            job["input_hashes"] = input_hashes
            job["slice_input"] = {"source":source_relative,"sha256":input_hashes["Input/model.3mf"],**input_inspection}
            if manual_evidence is not None:
                job["slice_input"]["manual_project"] = manual_evidence
        write_json(jd / "job.json", job)
        setup.pop_all()
        try:
            r = subprocess.run(command, capture_output=True, text=True, timeout=900)
            (jd / "slicing.log").write_text(r.stdout + "\n" + r.stderr, encoding="utf-8")
            if r.returncode:
                raise WorkflowError("Slicer returned a failure; inspect slicing.log")
            validate_3mf(out, plate)
            job['startup_audit'] = slicer_guard.assert_safe_archive(out, plate)
            if input_inspection is not None:
                output_inspection = input_inspection
                if manual_evidence and manual_evidence.get('selected_object_filament_assignments'):
                    output_inspection = {**input_inspection, 'object_filament_assignments': manual_evidence['selected_object_filament_assignments']}
                three_mf.validate_slice_output(out, output_inspection, plate)
                color_binding.require_output(out, manifest, plate)
                if preserve_layout:
                    import xml.etree.ElementTree as ET
                    with zipfile.ZipFile(source) as archive:
                        source_model = ET.fromstring(archive.read('3D/3dmodel.model'))
                    expected_count = len(source_model.find('{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}build'))
                    three_mf.validate_plate_object_count(out, expected_count, plate)
            if manual_evidence is not None:
                job['manual_project_audit'] = manual_project.validate_output(out, plate, variant=manual_evidence['plate_variant'])
            validate_build_lineage(p, revision, manifest)
            if not revision_matches(p, revision, job["source_hashes"]):
                raise WorkflowError("Source files changed during slicing; output is not approvable")
        except Exception as e:
            job.update(state="slice_failed", error=str(e), updated_at=now())
            write_json(jd / "job.json", job)
            raise
        _record_slice_metadata(jd, job, out, plate, model_queue if queue_route else None)
        if manifest.get('revision_kind') == 'reprint':
            metadata.update(current_job_id=jid, status=job['state'], updated_at=now())
            write_json(p/'project.json', metadata)
        return job


def job_path(pid, jid):
    if not re.fullmatch(r"J[\w-]+", jid):
        raise WorkflowError("Invalid print job ID")
    return safe_path(project_path(pid) / "Print", f"{jid}/job.json").parent


def job_fingerprint(p, jd, job):
    return _fingerprint_for_project(p, jd, job, read_json(p / 'project.json'))


def _fingerprint_for_project(p, jd, job, metadata):
    from . import machine_profiles, model_queue
    if (job.get('id') != jd.name or job.get('project_id') != metadata.get('id')
            or job.get('state') == 'awaiting_slice'):
        raise WorkflowError("A bound, sliced job is required before approval")
    if metadata.get("current_revision") != job["revision"]:
        raise WorkflowError("Project revision changed; previous approval is stale")
    queue_route = model_queue.is_queue_mapping(job.get("mapping", {}))
    if not queue_route and not machine_profiles.single_nozzle_model(job.get('sliced_printer_model')) and (job.get("mapping", {}).get("fts_installed") is not False or fts_declaration() is not False):
        raise WorkflowError("FTS hardware declaration changed or is unconfirmed; previous route approval is invalid")
    validate_3mf(jd / job["artifact"], job.get("plate", 1))
    current_source = revision_files(p, job["revision"])
    if not revision_matches(p, job["revision"], job["source_hashes"]):
        raise WorkflowError("Source or model changed; re-slice and request new approval")
    for rel, expected in job["profile_hashes"].items():
        if digest(safe_path(jd, rel.replace("\\", "/"))) != expected:
            raise WorkflowError("Slicing profile changed; approval is stale")
    for rel, expected in job.get("input_hashes", {}).items():
        norm = rel.replace("\\", "/")
        if not norm.startswith("Input/") or digest(safe_path(jd, norm)) != expected:
            raise WorkflowError("Controlled slice input snapshot changed; approval is stale")
    actual_sha = digest(safe_path(jd, job["artifact"]))
    if actual_sha != job.get("artifact_sha256"):
        raise WorkflowError("Sliced file changed; approval is stale")
    if queue_route:
        if job.get("printer_id") is not None:
            raise WorkflowError("Model queue jobs must not bind a specific printer; re-slice and request new approval")
        target = model_queue.normalize_target_model(job.get("sliced_printer_model"))
        if not target or job.get("target_model") != target:
            raise WorkflowError("Queue target model changed or is unsupported; re-slice and request new approval")
        try:
            requirements = model_queue.validate_requirements(job.get("filament_requirements"))
        except WorkflowError as exc:
            raise WorkflowError("Queue filament requirements are incomplete; re-slice and request new approval") from exc
        if type(job.get("force_color_match")) is not bool:
            raise WorkflowError("Queue approval must bind force_color_match")
        if job.get("mapping", {}).get("use_ams") is not True:
            raise WorkflowError("Model queue route requires AMS feeding")
        if not job.get("bambuddy_url"):
            raise WorkflowError("Bambuddy service endpoint must be configured before queue approval")
    else:
        if job.get("printer_id") != config().get("printer_id"):
            raise WorkflowError("Target printer changed; re-slice for the current device")
        requirements = None
    if job.get("bambuddy_url") != config().get("bambuddy_url"):
        raise WorkflowError("Printer service endpoint changed; approval is stale")
    value = {"source": current_source, "profiles": job["profile_hashes"], "artifact": actual_sha,
             "bambuddy_url": job.get("bambuddy_url"), "mapping": job["mapping"], "plate": job["plate"], "revision": job["revision"], "slicer_sha256": job.get("slicer_sha256"), "requested_bed_type": job.get("requested_bed_type"), "curr_bed_type": job.get("curr_bed_type")}
    if queue_route:
        value.update(target_model=job["target_model"], filament_requirements=requirements,
                     force_color_match=job["force_color_match"])
    else:
        value["printer_id"] = job["printer_id"]
    # Preserve the pre-1.1 approval payload for default Standard jobs.
    types = job.get("nozzle_volume_types")
    standard = isinstance(types, list) and types and all(t == "Standard" for t in types)
    if (job.get("requested_nozzle_volume_type") not in (None, "Standard")
            or (types is not None and not standard)):
        for key in ("requested_nozzle_volume_type", "nozzle_volume_types"):
            if key in job:
                value[key] = job[key]
    if job.get("input_hashes"):
        value["inputs"] = job["input_hashes"]
        value["slice_input"] = job.get("slice_input")
    manifest = read_json(p / 'Exports' / job['revision'] / 'build.json', {})
    if manifest.get('revision_kind') in ('color', 'reprint'):
        if metadata.get('current_job_id') != job['id']:
            raise WorkflowError('Current print job changed; previous approval is stale')
        from . import color_binding
        color_binding.validate_ready(p, jd, job, manifest)
        value['job_id'] = job['id']
        value['project_id'] = job['project_id']
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def approve(pid, jid, confirmation="", plate_clear=False, confirmation_event_id=None, force_color_match=None):
    from . import model_queue
    from . import confirmation as confirmation_module
    p, jd = project_path(pid), job_path(pid, jid)
    job = read_json(jd / "job.json")
    queue_route = model_queue.is_queue_job(job)
    confirmation_facts = None
    if confirmation_event_id:
        if not re.fullmatch(r"C[0-9a-f]{32}", confirmation_event_id):
            raise WorkflowError("Invalid confirmation event ID")
        confirmation_facts = confirmation_module.approval_facts(
            pid, jid, confirmation_event_id, require_plate_clear=not queue_route)
        confirmation = confirmation_facts["print_authorized"]["quote"]
        if not queue_route:
            plate_clear = True
    if queue_route:
        if not confirmation_facts and (not confirmation or not any(
                t in confirmation.lower() for t in ("确认打印", "开始打印", "approve print", "start print"))):
            raise WorkflowError("Record the user's explicit print confirmation, not design approval")
        if not job.get("bambuddy_url") or job.get("bambuddy_url") != config().get("bambuddy_url"):
            raise WorkflowError("Bambuddy service endpoint must be configured and unchanged before queue approval")
        with lock("printer"):
            if confirmation_event_id:
                confirmation_facts = confirmation_module.approval_facts(
                    pid, jid, confirmation_event_id, require_plate_clear=False)
                confirmation = confirmation_facts["print_authorized"]["quote"]
            job = read_json(jd / "job.json")
            resolved_force = model_queue.approve_force_color_match(force_color_match)
            job["force_color_match"] = resolved_force
            if job.get("trial_only") or print_configuration_issues(job):
                raise WorkflowError("Queue slice lacks a supported target model, AMS route, or filament requirements; configure then re-slice before approval")
            if job["state"] not in {"awaiting_approval", "approved"} or (jd / "dispatch.json").exists():
                raise WorkflowError("Only a fresh sliced job can be approved")
            from . import slicer_guard
            slicer_guard.assert_safe_archive(safe_path(jd, job["artifact"]), job.get("plate", 1))
            receipt = {"job_id": jid, "approved_at": now(), "confirmation": confirmation,
                       "plate_clear": "delegated_to_bambuddy", "force_color_match": resolved_force,
                       "fingerprint": job_fingerprint(p, jd, job)}
            if confirmation_facts:
                receipt["recorded_at"] = receipt["approved_at"]
                receipt["print_authorized_at"] = confirmation_facts["print_authorized"]["recorded_at"]
                receipt["confirmation_facts"] = confirmation_facts
                receipt["confirmation_event_id"] = confirmation_event_id
            previous = read_json(jd / "approval.json")
            if previous:
                write_json(jd / "ApprovalHistory" / (uuid.uuid4().hex + ".json"), previous)
            write_json(jd / "approval.json", receipt)
            write_json(jd / "ApprovalHistory" / (uuid.uuid4().hex + ".json"), receipt)
            job.update(state="approved", updated_at=now())
            write_json(jd / "job.json", job)
            return receipt
    if not plate_clear:
        raise WorkflowError("Explicit build-plate-clear confirmation is required")
    if not confirmation_facts and (not confirmation or not any(
            t in confirmation.lower() for t in ("确认打印", "开始打印", "approve print", "start print"))):
        raise WorkflowError("Record the user's explicit print confirmation, not design approval")
    if config().get("printer_id") is None:
        raise WorkflowError("Configure and verify the target printer before approval")
    with lock("printer"):
        if confirmation_event_id:
            confirmation_facts = confirmation_module.approval_facts(pid, jid, confirmation_event_id)
            confirmation = confirmation_facts["print_authorized"]["quote"]
        p = project_path(pid)
        jd = job_path(pid, jid)
        job = read_json(jd / "job.json")
        if job.get("trial_only") or print_configuration_issues(job):
            raise WorkflowError("Trial slice lacks verified device/mapping/plate configuration; configure then re-slice before approval")
        if job["state"] not in {"awaiting_approval", "approved"} or (jd / "dispatch.json").exists():
            raise WorkflowError("Only a fresh sliced job can be approved")
        from . import slicer_guard
        slicer_guard.assert_safe_archive(safe_path(jd, job['artifact']), job.get('plate', 1))
        receipt = {"job_id": jid, "approved_at": now(), "confirmation": confirmation,
                   "plate_clear": True, "fingerprint": job_fingerprint(p, jd, job)}
        if confirmation_facts:
            receipt["recorded_at"] = receipt["approved_at"]
            receipt["plate_clear_confirmed_at"] = confirmation_facts["plate_clear"]["recorded_at"]
            receipt["print_authorized_at"] = confirmation_facts["print_authorized"]["recorded_at"]
            receipt["approved_at"] = min(confirmation_facts[k]["recorded_at"] for k in ("print_authorized", "plate_clear"))
            receipt["confirmation_facts"] = confirmation_facts
            receipt["confirmation_event_id"] = confirmation_event_id
        previous = read_json(jd / "approval.json")
        if previous:
            write_json(jd / "ApprovalHistory" / (uuid.uuid4().hex + ".json"), previous)
        write_json(jd / "approval.json", receipt)
        job.update(state="approved", updated_at=now())
        write_json(jd / "job.json", job)
        return receipt


def has_terminal_observation(directory, receipt):
    observation = read_json(directory / "observation.json", {})
    queue = observation.get("queue", {})
    if (receipt.get("queue_id") is not None and queue.get("id") == receipt["queue_id"]
            and queue.get("status") in {"failed", "cancelled", "completed"}):
        return True
    native = read_json(directory / "native-observation.json", {})
    return (native.get("matching_task") is True and native.get("fresh") is True
            and native.get("device", {}).get("state") in {"FAILED", "FINISH", "CANCELLED"})


def retry_job(pid, jid, note, mapping=None):
    """Prepare a new attempt from exact sliced bytes; never approves or submits."""
    if not isinstance(note, str) or not note.strip():
        raise WorkflowError("Record why this new attempt is needed")
    terminal = {"failed", "cancelled", "awaiting_physical_review", "completed"}
    active = {"dispatching", "submitted", "printing", "running", "preparing", "paused", "dispatch_unknown", "staged_requires_reconciliation", "staged_awaiting_manual_start"}
    with lock("printer"):
        p, old_dir = project_path(pid), job_path(pid, jid)
        project = read_json(p / "project.json")
        if project.get("status") == "archived":
            raise WorkflowError("Explicitly reopen an archived project before preparing another attempt")
        old = read_json(old_dir / "job.json")
        if old.get("state") not in terminal:
            raise WorkflowError("Only an explicitly failed, cancelled or completed attempt can be retried; reconcile unknown/active tasks first")
        from . import model_queue
        queue_route = model_queue.is_queue_mapping(old.get("mapping", {}))
        if not queue_route:
            for other_project in list_projects():
                for path in (project_path(other_project["id"]) / "Print").glob("*/job.json"):
                    if read_json(path, {}).get("state") in active:
                        raise WorkflowError("Another active or uncertain attempt must be reconciled before preparing a retry")
        receipt = read_json(old_dir / "dispatch.json", {})
        if receipt.get("state") == "unknown" and not has_terminal_observation(old_dir, receipt):
            raise WorkflowError("Unknown dispatch has no matching terminal observation; no retry prepared")
        original_fingerprint = job_fingerprint(p, old_dir, old)
        from . import slicer_guard
        slicer_guard.assert_safe_archive(safe_path(old_dir, old['artifact']), old.get('plate', 1))
        new_id = "J" + dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        new_dir = p / "Print" / new_id
        new_dir.mkdir()
        artifact = safe_path(old_dir, old["artifact"])
        target = new_dir / old["artifact"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(artifact, target)
        for field, prefix in (("profile_hashes", "Profiles/"), ("input_hashes", "Input/")):
            category_dir = (old_dir / prefix.rstrip("/")).resolve()
            for rel, expected in old.get(field, {}).items():
                norm = rel.replace("\\", "/")
                if not norm.startswith(prefix):
                    raise WorkflowError("Attempt snapshot crosses its allowed category")
                source = safe_path(old_dir, norm)
                if not source.is_relative_to(category_dir):
                    raise WorkflowError("Attempt snapshot crosses its allowed category")
                if digest(source) != expected:
                    raise WorkflowError("Original attempt snapshot changed")
                copied = new_dir / norm
                copied.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, copied)
        if digest(target) != old["artifact_sha256"]:
            raise WorkflowError("Sliced bytes changed while copying retry")
        preserve = {key:old[key] for key in ("project_id", "revision", "plate", "source_hashes", "profile_hashes", "slicer_path", "slicer_sha256", "printer_id", "bambuddy_url", "artifact", "artifact_sha256", "requested_bed_type", "curr_bed_type", "requested_nozzle_volume_type", "nozzle_volume_types", "estimates", "sliced_printer_model", "sliced_filament_types", "target_model", "filament_requirements", "force_color_match", "input_hashes", "slice_input") if key in old}
        job = {**preserve, "id":new_id, "created_at":now(), "updated_at":now(), "mapping":mapping if mapping is not None else old.get("mapping", {}),
               "retry_of":{"job_id":jid,"artifact_sha256":old["artifact_sha256"],"fingerprint":original_fingerprint,"reason":note.strip()},
               "root_attempt_id":old.get("root_attempt_id",jid)}
        if not isinstance(job["mapping"], dict):
            raise WorkflowError("Retry mapping must be an object")
        issues = print_configuration_issues(job)
        job.update(state="awaiting_configuration" if issues else "awaiting_approval", trial_only=bool(issues), configuration_issues=issues)
        # Validate the candidate against the exact metadata about to be committed.
        project.update(current_job_id=new_id, status=job["state"], updated_at=now())
        _fingerprint_for_project(p, new_dir, job, project)
        write_json(new_dir / "job.json", job)
        write_json(p / "project.json", project)
        return job


def review(pid, note, outcome, job_id=None):
    if outcome not in {"passed", "failed", "needs_changes"}:
        raise WorkflowError("Review outcome must be passed, failed, or needs_changes")
    if not note.strip():
        raise WorkflowError("A physical review note is required")
    p = project_path(pid)
    with project_write_lock(p), lock('printer'):
        data = read_json(p / "project.json")
        if data.get("status") == "archived":
            raise WorkflowError("Archived projects remain archived; explicitly reopen before review")
        from . import timeline
        revision = data.get("current_revision")
        attempts = [j for j in timeline.jobs(p) if j['revision'] == revision]
        selected = job_id or data.get('current_job_id')
        job = next((j for j in attempts if j['id'] == selected), None) if selected else (
            attempts[0] if len(attempts) == 1 else None)
        if job_id and (not job or job != current_attempt(p, data, attempts)):
            raise WorkflowError("Physical review must identify the current revision and attempt")
        if outcome == "passed":
            if (not job or job.get("state") != "awaiting_physical_review" or job.get("receipt_conflict")
                    or job.get("receipt_unresolved") or not timeline.artifact_matches(p, job) or not job.get("source_hashes")
                    or not revision_matches(p, revision, job["source_hashes"])):
                raise WorkflowError("A confirmed completed print of the current revision and exact job is required before physical acceptance")
            from . import ingest
            ingest.require_preview(p, revision)
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
        at = now()
        rel = f"Review/{stamp}.md"
        path = safe_path(p, rel, require_file=False)
        with path.open("x", encoding="utf-8") as handle:
            handle.write(f"# 实物复盘\n\n日期：{at}\n版本：{revision or '未知'}\n任务：{job['id'] if job else '未知'}\n结果：{outcome}\n\n{note}\n")
        if job and job.get("artifact_sha256"):
            record = safe_path(p, f"Review/{revision}/physical-{stamp}.json", require_file=False)
            write_json(record, dict(project_id=data['id'], revision=revision, job_id=job['id'],
                artifact_sha256=job['artifact_sha256'], at=at, outcome=outcome, note_path=rel, note_sha256=digest(path),
                model_sha256=job.get('source_hashes', {}).get(f'Exports/{revision}/model.glb')))
        data.update(status="completed" if outcome == "passed" else "needs_changes", updated_at=now())
        write_json(p / "project.json", data)
        return {"project_id": pid, "outcome": outcome}


def handoff(pid, note):
    if not note.strip():
        raise WorkflowError("Handoff text is required")
    p = project_path(pid)
    with project_write_lock(p):
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
        path = p / "Sessions" / f"{stamp}.md"
        with path.open("x", encoding="utf-8") as f:
            f.write(f"# 会话交接\n\n{now()}\n\n{note}\n")
            f.flush()
            os.fsync(f.fileno())
        project = read_json(p / "project.json")
        project.update(latest_session=path.relative_to(p).as_posix(), updated_at=now())
        write_json(p / "project.json", project)
        return {"path": str(path), "latest_session": project["latest_session"]}


def library():
    rows = []
    for base in (ROOT / "Library", ROOT / "Context"):
        for p in sorted(base.rglob("*")):
            if p.is_file() and not p.is_symlink() and p.suffix.lower() in {".md", ".pdf", ".json", ".txt", ".html"}:
                rel = p.relative_to(ROOT).as_posix()
                try:
                    public_document(rel)
                except WorkflowError:
                    continue
                title = p.stem
                if p.suffix == ".md":
                    first = p.read_text(encoding="utf-8").splitlines()
                    if first and first[0].startswith("# "):
                        title = first[0][2:]
                rows.append({"path": rel, "title": title, "category": "/".join(p.relative_to(ROOT).parts[:3]), "url": "/api/documents/" + quote(rel, safe="/")})
    card = ROOT / "Library/Devices/X2D/installed.md"
    return {"documents": rows, "device_card": card.read_text(encoding="utf-8") if card.exists() else "本机配置尚未核验。"}


def modeling_status(cfg):
    """Report dependencies without executing a configured external interpreter."""
    from importlib.util import find_spec
    modules = ('numpy', 'trimesh', 'scipy', 'networkx', 'lxml', 'PIL')
    missing = [name for name in modules if find_spec(name) is None]
    cadquery = find_spec('cadquery') is not None
    internal = Path(cfg.get('cad_python') or sys.executable).absolute() == Path(sys.executable).absolute()
    setup = 'scripts/setup.ps1' if sys.platform == 'win32' else 'bash scripts/setup.sh'
    fixes = []
    if not cadquery:
        fixes.append(setup + ' --models')
    elif missing:
        fixes.append(setup)
    if not internal:
        fixes.append('Check dependencies in the separate cad_python interpreter before building.')
    blender_found = platforms.tool_file_status(cfg.get('blender_path')) == 'found'
    if not blender_found:
        fixes.append('Install Blender separately and set blender_path in Runtime/config.json.')
    return {'verification': 'module_discovery_and_file_presence_only',
            'missing_mesh_modules': missing, 'cadquery_in_workspace': cadquery,
            'build_python': 'workspace' if internal else 'external_unchecked',
            'blender_found': blender_found, 'next_steps': fixes}


def doctor():
    cfg = config()
    required = {"builder": ROOT / "Harness/build_model.py", "slicer": Path(cfg.get("slicer_path") or platforms.tool_defaults()["slicer_path"])}
    for k in ("cad_python", "blender_path"):
        required[k] = Path(cfg[k]) if cfg.get(k) else None
    from . import inspection
    try:
        inspector = inspection.self_test()
    except (WorkflowError, OSError) as error:
        inspector = {"available": False, "error": str(error), "fix": "Run the workspace Python with scripts/install_inspector.py", "executed": False}
    tools = {}
    for key, path in required.items():
        status = platforms.tool_file_status(path)
        tools[key] = {"path": str(path) if path else None, "available": status == "found",
                      "verification": "file_exists_only", "status": status}
    workspace = context()
    return {"root": str(ROOT), "tools": tools, "offline_inspector": inspector, "modeling": modeling_status(cfg),
            "printer_configured": cfg.get("printer_id") is not None,
            "context": workspace.get("loaded"), "missing_context": workspace.get("missing")}
