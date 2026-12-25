"""Export a verified revision STL as an AR Quick Look USDZ on macOS. Never prints."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from . import core


def _load_stl(path):
    data = Path(path).read_bytes()
    if len(data) < 84:
        raise core.WorkflowError("STL mesh must be a non-empty binary STL: " + Path(path).name)
    count = int(np.frombuffer(data, dtype="<u4", count=1, offset=80)[0])
    if count == 0 or len(data) != 84 + count * 50:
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
    normals = np.zeros_like(prepared)
    for index in range(3):
        np.add.at(normals, oriented[:, index], face_normals)
    lengths = np.linalg.norm(normals, axis=1)
    lengths[lengths == 0] = 1
    normals /= lengths[:, None]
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
    ]
    append_array(lines, "int[] faceVertexCounts", ["3"] * len(faces), 1000)
    append_array(lines, "int[] faceVertexIndices", [str(value) for value in faces.reshape(-1)], 1000)
    append_array(lines, "point3f[] points",
                 [f"({number(x)}, {number(y)}, {number(z)})" for x, y, z in vertices], 250)
    append_array(lines, "normal3f[] normals",
                 [f"({x:.4f}, {y:.4f}, {z:.4f})" for x, y, z in normals], 250)
    lines[-1] += " ("
    lines += [
        '            interpolation = "vertex"',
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
