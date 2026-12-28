"""MCP stdio server for the local Blender 5.1 bridge.

The server communicates with the Blender add-on over localhost using JSON lines.
"""
from __future__ import annotations

import json
import os
import socket
from typing import Any

from mcp.server.fastmcp import FastMCP

HOST = "127.0.0.1"
PORT = 9876
TIMEOUT_SECONDS = 30

mcp = FastMCP("Blender 5.1")


def blender_request(payload: dict[str, Any]) -> dict[str, Any]:
    """Send one JSON request to the Blender add-on and return its response."""
    data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
    try:
        with socket.create_connection((HOST, PORT), timeout=5) as conn:
            conn.settimeout(TIMEOUT_SECONDS)
            conn.sendall(data)
            chunks = bytearray()
            while not chunks.endswith(b"\n"):
                part = conn.recv(65536)
                if not part:
                    raise RuntimeError("Blender closed the connection before replying")
                chunks.extend(part)
                if len(chunks) > 2_000_000:
                    raise RuntimeError("Response from Blender exceeded 2 MB")
    except OSError as exc:
        raise RuntimeError(
            "无法连接 Blender。请先打开 Blender 5.1 并启用 Blender MCP Bridge 插件 "
            f"（{HOST}:{PORT}）：{exc}"
        ) from exc

    try:
        result = json.loads(chunks.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Blender 返回了无效响应：{exc}") from exc
    if not isinstance(result, dict):
        raise RuntimeError("Blender 返回格式错误")
    if not result.get("ok", False):
        raise RuntimeError(str(result.get("error", "Blender 操作失败")))
    return result


@mcp.tool()
def blender_status() -> str:
    """检查 Blender 5.1 是否已启动并连接桥接插件。"""
    return json.dumps(blender_request({"op": "status"}), ensure_ascii=False)


@mcp.tool()
def blender_list_objects() -> str:
    """列出当前 Blender 场景中的物体名称、类型和位置。"""
    return json.dumps(blender_request({"op": "list_objects"}), ensure_ascii=False)


@mcp.tool()
def blender_create_object(
    object_type: str,
    name: str = "",
    location: list[float] | None = None,
    size: float = 2.0,
) -> str:
    """创建 cube、uv_sphere、ico_sphere、cylinder、cone、plane 或 torus。"""
    allowed = {"cube", "uv_sphere", "ico_sphere", "cylinder", "cone", "plane", "torus"}
    kind = object_type.lower().strip()
    if kind not in allowed:
        raise ValueError(f"object_type 必须是以下之一：{', '.join(sorted(allowed))}")
    if not (0.01 <= float(size) <= 1000):
        raise ValueError("size 必须在 0.01 到 1000 之间")
    loc = location if location is not None else [0.0, 0.0, 0.0]
    if len(loc) != 3:
        raise ValueError("location 必须包含 3 个数字")
    return json.dumps(
        blender_request({"op": "create_object", "object_type": kind, "name": name,
                         "location": loc, "size": float(size)}),
        ensure_ascii=False,
    )


@mcp.tool()
def blender_set_transform(
    name: str,
    location: list[float] | None = None,
    rotation_degrees: list[float] | None = None,
    scale: list[float] | None = None,
) -> str:
    """设置指定物体的位置、欧拉旋转角度（度）和缩放；未提供的属性保持不变。"""
    if not name.strip():
        raise ValueError("必须指定物体名称")
    for label, value in (("location", location), ("rotation_degrees", rotation_degrees), ("scale", scale)):
        if value is not None and len(value) != 3:
            raise ValueError(f"{label} 必须包含 3 个数字")
    if location is None and rotation_degrees is None and scale is None:
        raise ValueError("至少提供 location、rotation_degrees 或 scale 其中一项")
    return json.dumps(
        blender_request({"op": "set_transform", "name": name,
                         "location": location, "rotation_degrees": rotation_degrees,
                         "scale": scale}),
        ensure_ascii=False,
    )


@mcp.tool()
def blender_delete_object(name: str) -> str:
    """删除场景中名称完全匹配的单个物体，不会清空场景。"""
    if not name.strip():
        raise ValueError("必须指定物体名称")
    return json.dumps(blender_request({"op": "delete_object", "name": name}), ensure_ascii=False)


@mcp.tool()
def blender_create_text(
    body: str,
    name: str = "MCP_Text",
    location: list[float] | None = None,
    size: float = 1.0,
    extrude: float = 0.02,
) -> str:
    """在场景中创建 3D 文字，可设置内容、位置、字号和挤出厚度。"""
    if not body:
        raise ValueError("文字内容不能为空")
    if len(body) > 2000:
        raise ValueError("文字内容不能超过 2000 个字符")
    loc = location if location is not None else [0.0, 0.0, 0.0]
    if len(loc) != 3:
        raise ValueError("location 必须包含 3 个数字")
    if not (0.01 <= float(size) <= 100):
        raise ValueError("size 必须在 0.01 到 100 之间")
    if not (0 <= float(extrude) <= 10):
        raise ValueError("extrude 必须在 0 到 10 之间")
    return json.dumps(
        blender_request({"op": "create_text", "body": body, "name": name,
                         "location": loc, "size": float(size), "extrude": float(extrude)}),
        ensure_ascii=False,
    )


@mcp.tool()
def blender_save(filepath: str) -> str:
    """将当前 Blender 工程保存到明确指定的 .blend 绝对路径。"""
    if not os.path.isabs(filepath) or not filepath.lower().endswith(".blend"):
        raise ValueError("filepath 必须是 .blend 文件的绝对路径")
    return json.dumps(blender_request({"op": "save", "filepath": filepath}), ensure_ascii=False)


if __name__ == "__main__":
    # FastMCP uses stdout for the MCP protocol. Keep diagnostics off stdout.
    mcp.run(transport="stdio")
