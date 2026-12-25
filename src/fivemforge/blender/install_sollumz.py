"""Second step of the Sollumz install: fetch szio (MIT) and leave PyMateria out, whose licence a person has to accept.

Run plainly it installs; through blend.run(..., {"check": True}) it reports whether the add-on is usable. The add-on
loads a new dependency only in the next Blender process.
"""
import bpy

if __name__ == "__forge__":
    from forge_bl import done
    done({"ready": hasattr(bpy.types, "SOLLUMZ_OT_export_assets")})
else:
    print("RESULT", bpy.ops.sollumz.install_dependencies(optional_dependencies=(False,)))
