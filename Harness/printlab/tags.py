"""Standalone Studio labels. Inheritance is resolved only at read time."""
import argparse
import re
import unicodedata
from collections import Counter

from . import core, models

VOCAB = "拍摄器材 桌面数码 家居壁挂 宠物 工作室 磁吸 壁挂 多色 PETG 免支撑 含五金 已验证好打 常重打 试模 收纳 支架 高迭代".split()
GROUPS = ("projects", "revisions", "prints")
SLOTS = ("user", "ai", "muted_ai")


def _path():
    return core.safe_path(core.ROOT, "Library/References/tags.json", require_file=False)


def normalize(tag):
    if any(not c.isprintable() and unicodedata.category(c) != "Zs" for c in tag):
        raise ValueError("Invalid tag character")
    tag = re.sub(r"^[#\s]+", "", tag).strip()
    if not 1 <= len(tag) <= 24:
        raise ValueError("Invalid tag length")
    return tag


def _names(values):
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise core.WorkflowError("Invalid tags list")
    return list(dict.fromkeys(map(normalize, values)))


def read():
    data = core.read_json(_path(), dict(schema_version=1, updated_at=None, vocab=VOCAB.copy()))
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise core.WorkflowError("Invalid tags schema")
    data["vocab"] = _names(data.get("vocab", VOCAB))
    for group in GROUPS:
        rows = data.setdefault(group, {})
        if not isinstance(rows, dict):
            raise core.WorkflowError("Invalid tags group")
        for row in rows.values():
            if not isinstance(row, dict):
                raise core.WorkflowError("Invalid tags entry")
            for slot in SLOTS:
                row[slot] = _names(row.get(slot, []))
    return data


def effective_tags(kind, key, parent_project_id=None, *, data=None):
    if data is None:
        data = read()
    row = data[kind + "s"].get(key, {})
    seen = set()
    result = []
    for source in ("user", "ai"):
        if source == "ai":
            seen.update(row.get("muted_ai", []))
        for name in row.get(source, []):
            if name not in seen:
                result.append(dict(name=name, source=source, inherited=False))
                seen.add(name)
    if parent_project_id and kind != "project":
        result.extend(dict(tag, inherited=True)
                      for tag in effective_tags("project", parent_project_id, data=data)
                      if tag["name"] not in seen)
    return result


def counts(rows):
    return dict(Counter(t["name"] for row in rows for t in row["tags"]).most_common())


def _save(data):
    data["updated_at"] = core.now()
    core.write_json(_path(), data)


def _entry(data, kind, key):
    return data[kind + "s"].setdefault(key, {slot: [] for slot in SLOTS})


def add_ai_tag(kind, key, tag):
    tag = normalize(tag)
    with core.lock("tags"):
        data = read()
        row = _entry(data, kind, key)
        if any(tag in row[slot] for slot in SLOTS):
            return False
        row["ai"].append(tag)
        _save(data)
        return True


def update(kind, key, action, tag):
    tag = normalize(tag)
    with core.lock("tags"):
        data = read()
        row = _entry(data, kind, key)
        if action in ("add_user", "confirm_ai"):
            if tag not in row["user"]:
                row["user"].append(tag)
            if tag not in data["vocab"]:
                data["vocab"].append(tag)
            remove = ("ai", "muted_ai")
        elif action == "mute_ai":
            if tag not in row["muted_ai"]:
                row["muted_ai"].append(tag)
            remove = ("ai",)
        elif action == "remove_user":
            remove = ("user",)
        else:
            raise ValueError("Invalid tag action")
        for slot in remove:
            if tag in row[slot]:
                row[slot].remove(tag)
        _save(data)
        return data


# Prefer concrete objects and uses over generic production attributes.
RULES = (
    ("拍摄器材", "(?<!实时)相机|camera|镜头|冷靴|phone-cage|口播|拍摄|遮光罩|FZ100|影石|Racer4D|翼骨成对握把"),
    ("磁吸", "磁吸|MagSafe(?!3)"),
    ("宠物", "homerunpet|喂食|猫砂"),
    ("机器人", "beni|机器人"),
    ("桌面数码", "watch|homepod|iphone|笔记本电脑|macbook|M4龙虾|真力|双折|桌面拍摄"),
    ("家居壁挂", "壁挂|贴墙|86遮丑盒"),
    ("家居", "花器|花瓶|水暖毯|water-pump|工学椅"),
    ("工作室", "工作室|桌面拍摄|真力|X2D"),
    ("托盘", "收纳盘|托盘"),
    ("收纳", "收纳|电池盒|绕线|置物架|卡槽|card-album|垃圾桶"),
    ("支架", "支架|(?<![a-z])stand(?![a-z])|mount|dock|底座|置物架|灯座"),
    ("壁挂", "壁挂|贴墙"),
    ("保护壳", "保护壳|创客壳|潮玩壳"),
    ("转接件", "转接|adapter"),
    ("充电", "充电|watch-dock"),
    ("标志", "周年标志|Apple50"),
    ("摆件", "花器|花瓶|周年标志|拼装玩具"),
    ("改装", "改装|遮丑盒"),
    ("握把", "握把|手柄"),
    ("防护", "防折|导水|遮光罩"),
    ("挂钩", "挂钩"),
    ("PETG", "PETG"),
    ("试模", "试装件|试装，"),
    ("夹持", "夹持|夹片"),
    ("配件", "配件|闪电耳|醒狮套装|耳挂|冷靴|双端转接盒|mount|phone-cage"),
    ("卡册", "card-album|卡册"),
    ("空间复原", "工作室复原"),
    ("多色", "多色|三色|四色|双色"),
)


def suggestions(name, project=None, prints=0):
    text = name
    if project:
        text += " " + (project.get("summary") or "")
        if not project.get("summary"):
            brief = core.project_path(project["id"]) / "brief.md"
            if brief.is_file() and not brief.is_symlink():
                text += " " + brief.read_text()[:500].partition("## Initial Requirements")[2].split("\n- ")[0]
    labels = [label for label, pattern in RULES if re.search(pattern, text, re.I)]
    if not project:
        return labels[:3] or ["外部成品"]
    if project["shop"]["count"]:
        labels.append("有配件清单")
    metrics = []
    if prints >= 4:
        metrics.append("常重打")
    if project["revision_count"] >= 10:
        metrics.append("高迭代")
    return labels[:3 - len(metrics)] + metrics


def bootstrap_ai_tags(apply=True):
    projects = core.list_projects()
    inventory = models.catalogue(projects=projects)
    totals = inventory["print_counts_by_project"]
    candidates = [("project", p["id"], suggestions(p["name"], p, totals[p["id"]])) for p in projects]
    candidates.extend(("print", r["id"], suggestions(r["name"])) for r in inventory["printed"] if r["external"])
    with core.lock("tags"):
        data = read()
        changed = not _path().exists()
        for kind, key, names in candidates:
            if not names:
                continue
            row = _entry(data, kind, key)
            for name in names:
                if any(name in row[s] for s in SLOTS):
                    continue
                row["ai"].append(name)
                if name not in data["vocab"]:
                    data["vocab"].append(name)
                changed = True
        if apply and changed:
            _save(data)
        return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["bootstrap"])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    result = bootstrap_ai_tags(apply=not args.dry_run)
    print({group: len(result[group]) for group in GROUPS})
