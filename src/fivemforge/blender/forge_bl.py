"""Entry point inside Blender: runs one forge script with its arguments and prints its result for blend.py.

A script does:   from forge_bl import args, done
                 ...
                 done({"files": [...]})
"""
import json
import runpy
import sys
import traceback

MARK = "@@forge "
args = {}
_sent = False


def done(result):
    global _sent
    _sent = True
    print(MARK + json.dumps({"result": result}), flush=True)


def gltf(path):
    """Opens a .glb or .gltf without the ball the importer adds to show bones: it is a mesh like any other, and stood in cars and clothes."""
    import bpy

    bpy.ops.import_scene.gltf(filepath=str(path))
    for o in list(bpy.data.objects):
        if any("glTF_not_exported" in c.name for c in o.users_collection):
            bpy.data.objects.remove(o)


def main():
    script, job = sys.argv[sys.argv.index("--") + 1:][:2]
    with open(job, encoding="utf-8") as f:
        data = json.load(f)
    sys.path.insert(0, data["lib"])
    sys.modules["forge_bl"] = sys.modules["__main__"]
    args.update(data["args"])
    try:
        runpy.run_path(script, run_name="__forge__")
        if not _sent:
            done({})
    except BaseException as e:  # noqa: BLE001 - everything must reach the caller as data
        text = str(e) or type(e).__name__
        print(MARK + json.dumps({"error": f"{type(e).__name__}: {text}"[:600], "trace": traceback.format_exc().splitlines()[-12:]}), flush=True)


if __name__ == "__main__":
    main()
