bl_info = {
    "name": "Blender MCP Bridge",
    "author": "panppppp",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "Edit > Preferences > Add-ons",
    "description": "Localhost JSON-line bridge for a local MCP server",
    "category": "System",
}

import bpy
import json
import math
import queue
import socketserver
import threading
import traceback

HOST = "127.0.0.1"
PORT = 9876
_REQUESTS = queue.Queue()
_SERVER = None
_SERVER_THREAD = None
_STOP_EVENT = threading.Event()


class _BridgeHandler(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            raw = self.rfile.readline(2_000_001)
            if not raw or len(raw) > 2_000_000:
                self.wfile.write(b'{"ok":false,"error":"Invalid or oversized request"}\\n')
                return
            request = json.loads(raw.decode("utf-8"))
            if not isinstance(request, dict):
                raise ValueError("Request must be a JSON object")
            if request.get("op") == "status":
                response = {"ok": True, "blender_version": bpy.app.version_string,
                            "scene": bpy.context.scene.name}
            else:
                item = {"request": request, "event": threading.Event(), "response": None}
                _REQUESTS.put(item)
                if not item["event"].wait(30):
                    response = {"ok": False, "error": "Blender main thread did not respond within 30 seconds"}
                else:
                    response = item["response"] or {"ok": False, "error": "No response"}
            self.wfile.write((json.dumps(response, ensure_ascii=False) + "\\n").encode("utf-8"))
        except Exception as exc:
            response = {"ok": False, "error": str(exc)}
            try:
                self.wfile.write((json.dumps(response, ensure_ascii=False) + "\\n").encode("utf-8"))
            except Exception:
                pass


class _ThreadedTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def _vector3(value, label):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(label + " must contain exactly 3 numbers")
    result = [float(v) for v in value]
    if not all(math.isfinite(v) for v in result):
        raise ValueError(label + " must contain finite numbers")
    return result


def _execute(request):
    op = request.get("op")

    if op == "list_objects":
        objects = []
        for obj in bpy.context.scene.objects:
            objects.append({
                "name": obj.name,
                "type": obj.type,
                "location": [round(float(v), 4) for v in obj.location],
            })
        return {"ok": True, "objects": objects}

    if op == "create_object":
        kind = request.get("object_type")
        location = _vector3(request.get("location", [0, 0, 0]), "location")
        size = float(request.get("size", 2.0))
        if not math.isfinite(size) or not 0.01 <= size <= 1000:
            raise ValueError("size must be between 0.01 and 1000")
        operators = {
            "cube": lambda: bpy.ops.mesh.primitive_cube_add(size=size, location=location),
            "uv_sphere": lambda: bpy.ops.mesh.primitive_uv_sphere_add(radius=size / 2, location=location),
            "ico_sphere": lambda: bpy.ops.mesh.primitive_ico_sphere_add(radius=size / 2, location=location),
            "cylinder": lambda: bpy.ops.mesh.primitive_cylinder_add(radius=size / 2, depth=size, location=location),
            "cone": lambda: bpy.ops.mesh.primitive_cone_add(radius1=size / 2, depth=size, location=location),
            "plane": lambda: bpy.ops.mesh.primitive_plane_add(size=size, location=location),
            "torus": lambda: bpy.ops.mesh.primitive_torus_add(location=location, major_radius=size / 2, minor_radius=size / 10),
        }
        if kind not in operators:
            raise ValueError("Unsupported primitive type")
        operators[kind]()
        obj = bpy.context.object
        if request.get("name"):
            obj.name = str(request["name"])[:128]
        return {"ok": True, "name": obj.name, "type": obj.type}

    if op == "set_transform":
        name = str(request.get("name", ""))
        obj = bpy.data.objects.get(name)
        if obj is None:
            raise ValueError("Object not found: " + name)
        if request.get("location") is not None:
            obj.location = _vector3(request["location"], "location")
        if request.get("rotation_degrees") is not None:
            values = _vector3(request["rotation_degrees"], "rotation_degrees")
            obj.rotation_euler = [math.radians(v) for v in values]
        if request.get("scale") is not None:
            values = _vector3(request["scale"], "scale")
            if any(abs(v) < 0.0001 or abs(v) > 10000 for v in values):
                raise ValueError("scale values must have absolute values between 0.0001 and 10000")
            obj.scale = values
        return {"ok": True, "name": obj.name}

    if op == "delete_object":
        name = str(request.get("name", ""))
        obj = bpy.data.objects.get(name)
        if obj is None:
            raise ValueError("Object not found: " + name)
        bpy.data.objects.remove(obj, do_unlink=True)
        return {"ok": True, "deleted": name}

    if op == "create_text":
        body = str(request.get("body", ""))
        if not body or len(body) > 2000:
            raise ValueError("Text must contain 1 to 2000 characters")
        location = _vector3(request.get("location", [0, 0, 0]), "location")
        size = float(request.get("size", 1.0))
        extrude = float(request.get("extrude", 0.02))
        if not math.isfinite(size) or not 0.01 <= size <= 100:
            raise ValueError("size must be between 0.01 and 100")
        if not math.isfinite(extrude) or not 0 <= extrude <= 10:
            raise ValueError("extrude must be between 0 and 10")
        curve = bpy.data.curves.new(str(request.get("name", "MCP_Text"))[:128], type="FONT")
        curve.body = body
        curve.size = size
        curve.extrude = extrude
        obj = bpy.data.objects.new(curve.name, curve)
        bpy.context.collection.objects.link(obj)
        obj.location = location
        return {"ok": True, "name": obj.name, "type": "FONT"}

    if op == "save":
        filepath = str(request.get("filepath", ""))
        if not filepath.lower().endswith(".blend"):
            raise ValueError("Only .blend paths are accepted")
        bpy.ops.wm.save_as_mainfile(filepath=filepath)
        return {"ok": True, "filepath": filepath}

    raise ValueError("Unsupported operation: " + str(op))


def _process_queue():
    # This timer runs on Blender's main thread, where bpy operations are safe.
    while True:
        try:
            item = _REQUESTS.get_nowait()
        except queue.Empty:
            break
        try:
            item["response"] = _execute(item["request"])
        except Exception as exc:
            item["response"] = {"ok": False, "error": str(exc)}
            print("[Blender MCP Bridge] " + traceback.format_exc())
        finally:
            item["event"].set()
    return 0.05 if not _STOP_EVENT.is_set() else None


def _start_server():
    global _SERVER, _SERVER_THREAD
    if _SERVER is not None:
        return
    _STOP_EVENT.clear()
    try:
        _SERVER = _ThreadedTCPServer((HOST, PORT), _BridgeHandler)
    except OSError as exc:
        print("[Blender MCP Bridge] Could not listen on %s:%s: %s" % (HOST, PORT, exc))
        _SERVER = None
        return
    _SERVER_THREAD = threading.Thread(target=_SERVER.serve_forever, name="BlenderMCPBridge", daemon=True)
    _SERVER_THREAD.start()
    if not bpy.app.timers.is_registered(_process_queue):
        bpy.app.timers.register(_process_queue, first_interval=0.05, persistent=True)
    print("[Blender MCP Bridge] Listening on %s:%s" % (HOST, PORT))


def _stop_server():
    global _SERVER, _SERVER_THREAD
    _STOP_EVENT.set()
    if _SERVER is not None:
        _SERVER.shutdown()
        _SERVER.server_close()
        _SERVER = None
    _SERVER_THREAD = None
    if bpy.app.timers.is_registered(_process_queue):
        bpy.app.timers.unregister(_process_queue)
    print("[Blender MCP Bridge] Stopped")


def register():
    _start_server()


def unregister():
    _stop_server()


if __name__ == "__main__":
    register()
