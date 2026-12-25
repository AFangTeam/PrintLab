"""Studio preferences. Never persist derived fields back into project metadata."""
from . import core

GROUPS = ("projects", "revisions", "prints", "unstarred_projects")


def _path():
    return core.safe_path(core.ROOT, "Library/References/stars.json", require_file=False)


def read():
    data = core.read_json(_path(), {"schema_version": 1, "updated_at": None})
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise core.WorkflowError("Invalid stars schema")
    for group in GROUPS:
        values = data.get(group, [])
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise core.WorkflowError("Invalid stars list")
        data[group] = sorted(set(values))
    return data


def selected(data, project):
    pid = project["id"]
    return pid in data["projects"] or (project.get("starred") is True and pid not in data["unstarred_projects"])


def effective(data):
    projects = set(data["projects"])
    for path in (core.ROOT / "Project").glob("P*-*/project.json"):
        if path.is_symlink() or path.parent.is_symlink():
            continue
        try:
            project = core.read_json(path)
            if selected(data, project):
                projects.add(project["id"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return {**data, "projects": sorted(projects)}


def update(kind, key, value, *, favorite=None):
    with core.lock("stars"):
        data = read()
        group = kind + "s"
        keys = set(data[group])
        (keys.add if value else keys.discard)(key)
        data[group] = sorted(keys)
        if kind == "project":
            excluded = set(data["unstarred_projects"])
            (excluded.discard if value else excluded.add)(key)
            data["unstarred_projects"] = sorted(excluded)
        if favorite is not None:
            data.setdefault("favorite_links", {})[favorite] = key
        data["updated_at"] = core.now()
        core.write_json(_path(), data)
        return data
