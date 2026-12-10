"""Bereitet das KI-Modell fuers Riggen vor: alle Teile zu einem Mesh vereinen,
auf eine Ziel-Dreieckszahl reduzieren, Transformationen anwenden, auf den Boden
stellen. Texturen bleiben erhalten (Decimate aendert die UVs nur geringfuegig).

Aufruf:
    blender -b -P prep_mesh.py -- --in model.glb --out model_prep.glb --faces 60000
"""
import argparse, sys
import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
p = argparse.ArgumentParser()
p.add_argument("--in", dest="inp", required=True)
p.add_argument("--out", required=True)
p.add_argument("--faces", type=int, default=60000)
a = p.parse_args(argv)

bpy.ops.wm.read_factory_settings(use_empty=True)
if a.inp.lower().endswith(".obj"):
    bpy.ops.wm.obj_import(filepath=a.inp)
else:
    bpy.ops.import_scene.gltf(filepath=a.inp)
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
if not meshes:
    raise SystemExit("Kein Mesh gefunden")
for o in bpy.data.objects:
    o.select_set(o in meshes)
bpy.context.view_layer.objects.active = meshes[0]
# Eltern loesen, damit die Weltlage in die Vertices wandert
bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
if len(meshes) > 1:
    bpy.ops.object.join()
obj = bpy.context.view_layer.objects.active
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
print(f"Dreiecke vorher: {tris}")
if tris > a.faces:
    m = obj.modifiers.new("dec", "DECIMATE")
    m.ratio = a.faces / tris
    bpy.ops.object.modifier_apply(modifier=m.name)
tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
print(f"Dreiecke nachher: {tris}")

# Fuesse auf z = 0, mittig ueber dem Ursprung
zs = [v.co.z for v in obj.data.vertices]
xs = [v.co.x for v in obj.data.vertices]
ys = [v.co.y for v in obj.data.vertices]
off = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, min(zs))
for v in obj.data.vertices:
    v.co.x -= off[0]; v.co.y -= off[1]; v.co.z -= off[2]
print(f"Hoehe: {max(zs) - min(zs):.3f} Einheiten")

for o in list(bpy.data.objects):
    if o != obj:
        bpy.data.objects.remove(o, do_unlink=True)
obj.select_set(True)
bpy.ops.export_scene.gltf(filepath=a.out, export_format="GLB", use_selection=True)
print(f"geschrieben: {a.out}")
# bpy kann beim Beenden des Interpreters abstuerzen (Segfault beim Aufraeumen);
# Ergebnis ist da schon geschrieben, daher hart und sauber beenden.
sys.stdout.flush(); sys.stderr.flush()
import os; os._exit(0)
