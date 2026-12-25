"""Export a verified revision STL as an AR Quick Look USDZ on macOS. Never prints."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from . import core, revisions

USDZIP = "/usr/bin/usdzip"
USDCHECKER = "/usr/bin/usdchecker"


def _load_stl(path):
    data = Path(path).read_bytes()
    if len(data) < 84:
        raise core.WorkflowError("STL mesh must be a non-empty binary STL: " + Path(path).name)
    count = int(np.frombuffer(data, dtype="<u4", count=1, offset=80)[0])
    if count == 0 or len(data) < 84 + count * 50:
        raise core.WorkflowError("STL mesh must be a non-empty binary STL: " + Path(path).name)
    dtype = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    triangles = np.frombuffer(data, dtype=dtype, count=count, offset=84)["v"].astype(np.float64)
    if not np.isfinite(triangles).all():
        raise core.WorkflowError("STL mesh contains non-finite coordinates: " + Path(path).name)
    vertices, inverse = np.unique(triangles.reshape(-1, 3), axis=0, return_inverse=True)
    return vertices, inverse.reshape(-1, 3).astype(np.int64)


def _prepare_mesh(vertices, faces):
    prepared = vertices.copy()
    minimum = prepared.min(axis=0)
    maximum = prepared.max(axis=0)
    dimensions = maximum - minimum
    prepared[:, 0] -= (minimum[0] + maximum[0]) / 2
    prepared[:, 1] -= (minimum[1] + maximum[1]) / 2
    prepared[:, 2] -= minimum[2]
    oriented = faces.copy()
    triangles = prepared[oriented]
    face_normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    signed_volume = np.einsum("ij,ij->i", triangles[:, 0], np.cross(triangles[:, 1], triangles[:, 2])).sum() / 6.0
    if signed_volume < 0:
        oriented = oriented[:, ::-1].copy()
        face_normals = -face_normals
    lengths = np.linalg.norm(face_normals, axis=1)
    lengths[lengths == 0] = 1
    face_normals /= lengths[:, None]
    normals = np.repeat(face_normals, 3, axis=0)
    return prepared, oriented, normals, dimensions


def _write_usda(path, prim, vertices, faces, normals, source_label):
    minimum = vertices.min(axis=0)
    maximum = vertices.max(axis=0)

    def number(value):
        return f"{value:.5f}".rstrip("0").rstrip(".") or "0"

    def append_array(lines, header, items, per_line, indent=8):
        lines.append(" " * indent + header + " = [")
        rows = [", ".join(items[index:index + per_line]) for index in range(0, len(items), per_line)]
        for index, row in enumerate(rows):
            lines.append(" " * (indent + 4) + row + ("," if index < len(rows) - 1 else ""))
        lines.append(" " * indent + "]")

    lines = [
        "#usda 1.0",
        "(",
        f'    defaultPrim = "{prim}"',
        "    metersPerUnit = 0.001",
        '    upAxis = "Z"',
        f'    doc = "PrintLab AR preview exported from {source_label}"',
        ")",
        "",
        f'def Xform "{prim}" (',
        '    kind = "component"',
        ")",
        "{",
        '    def Mesh "Mesh" (',
        '        prepend apiSchemas = ["MaterialBindingAPI"]',
        "    )",
        "    {",
        "        uniform bool doubleSided = 1",
        '        uniform token subdivisionScheme = "none"',
    ]
    append_array(lines, "int[] faceVertexCounts", ["3"] * len(faces), 1000)
    append_array(lines, "int[] faceVertexIndices", [str(value) for value in faces.reshape(-1)], 1000)
    append_array(lines, "point3f[] points",
                 [f"({number(x)}, {number(y)}, {number(z)})" for x, y, z in vertices], 250)
    append_array(lines, "normal3f[] normals",
                 [f"({x:.4f}, {y:.4f}, {z:.4f})" for x, y, z in normals], 250)
    lines[-1] += " ("
    lines += [
        '            interpolation = "faceVarying"',
        "        )",
        f"        float3[] extent = [({number(minimum[0])}, {number(minimum[1])}, {number(minimum[2])}), "
        f"({number(maximum[0])}, {number(maximum[1])}, {number(maximum[2])})]",
        f"        rel material:binding = </{prim}/Materials/Mat>",
        "    }",
        "",
        '    def Scope "Materials"',
        "    {",
        '        def Material "Mat"',
        "        {",
        f"            token outputs:surface.connect = </{prim}/Materials/Mat/PreviewSurface.outputs:surface>",
        "",
        '            def Shader "PreviewSurface"',
        "            {",
        '                uniform token info:id = "UsdPreviewSurface"',
        "                color3f inputs:diffuseColor = (0.72, 0.78, 0.92)",
        "                float inputs:roughness = 0.42",
        "                float inputs:metallic = 0.15",
        "                token outputs:surface",
        "            }",
        "        }",
        "    }",
        "}",
        "",
    ]
    Path(path).write_text("\n".join(lines), encoding="utf-8")


def _prim_name(name):
    value = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if not value or not value[0].isalpha():
        value = "P_" + value
    return value


def _require_tools():
    if sys.platform != "darwin":
        raise core.WorkflowError("AR export requires macOS with Xcode command-line tools (usdzip and usdchecker).")
    for tool in (USDZIP, USDCHECKER):
        if not os.access(tool, os.X_OK):
            raise core.WorkflowError(f"AR export requires Xcode command-line tools; missing executable: {tool}")
    return USDZIP, USDCHECKER


def _run(command, label):
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise core.WorkflowError(f"{label} failed: {exc}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()[-1000:]
        raise core.WorkflowError(f"{label} failed: {detail}")


def _pack(usda, output):
    usdzip, usdchecker = _require_tools()
    _run([usdzip, "--arkitAsset", str(usda), str(output)], "usdzip")
    _run([usdchecker, "--arkit", str(output)], "usdchecker --arkit")
    if not Path(output).is_file() or not Path(output).stat().st_size:
        raise core.WorkflowError("usdzip did not produce a non-empty USDZ file")


def export(project, revision=None, *, force=False):
    p = core.project_path(project)
    pid = core.read_json(p / "project.json").get("id")
    with core.project_write_lock(p):
        revision = revision or core.read_json(p / "project.json").get("current_revision")
        if not revision:
            raise core.WorkflowError("Project has no current revision to export")
        if not re.fullmatch(r"v\d{3,}", str(revision)):
            raise core.WorkflowError("Choose a vNNN model revision first.")
        manifest = core.safe_path(p, f"Exports/{revision}/build.json", require_file=False)
        if not manifest.is_file():
            raise core.WorkflowError("A verified build of the selected revision is required.")
        revisions.source(p, revision)
        source = core.safe_path(p, f"Exports/{revision}/model.stl")
        relative = f"Preview/{revision}/model.usdz"
        output = core.safe_path(p, relative, require_file=False)
        if output.exists():
            if not output.is_file():
                raise core.WorkflowError("Existing AR export path is not a regular file")
            if not force:
                raise core.WorkflowError("AR export already exists for this revision; use --force to replace only model.usdz")
        vertices, faces = _load_stl(source)
        prepared, faces, normals, dimensions = _prepare_mesh(vertices, faces)
        with tempfile.TemporaryDirectory(dir=p, prefix=".ar-") as directory:
            staged = Path(directory)
            usda = staged / "model.usda"
            usdz = staged / "model.usdz"
            _write_usda(usda, _prim_name(source.stem), prepared, faces, normals, f"{pid}/{revision}/model.stl")
            _pack(usda, usdz)
            if not usdz.is_file() or not usdz.stat().st_size:
                raise core.WorkflowError("AR conversion produced no output")
            output.parent.mkdir(parents=True, exist_ok=True)
            os.replace(usdz, output)
        return {
            "project_id": pid,
            "revision": revision,
            "path": relative,
            "url": core.file_url(pid, relative),
            "dimensions_mm": [round(float(value), 3) for value in dimensions],
            "vertices": int(len(prepared)),
            "triangles": int(len(faces)),
            "size_bytes": output.stat().st_size,
            "usdchecker": "ok",
        }
