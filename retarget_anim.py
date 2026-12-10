"""Uebertraegt eine Mixamo-Animation (FBX) auf ein automatisch geriggtes Modell
(z. B. UniRig-Ausgabe als GLB) und exportiert das Ergebnis als GLB fuer Babylon.

Aufruf (Blender 4.2+ oder 5.x, ohne Oberflaeche):
    blender -b -P retarget_anim.py -- \
        --target model_rigged.glb \
        --anim   Walking.fbx \
        --out    model_walk.glb

Optional:
    --map mapping.json   eigene Zuordnung {"Hips": "bone_0", "LeftArm": "bone_12", ...}
    --name Walk          Name der Animation im GLB
    --report             nur die erkannte Knochen-Zuordnung ausgeben, nichts exportieren

Warum ein eigenes Skript: UniRig vergibt neutrale Knochennamen (bone_0, bone_1 ...).
Das Skript erkennt Becken, Wirbelsaeule, Kopf, Arme und Beine an ihrer Lage im
Raum und ordnet sie den Mixamo-Knochen zu. Die Bewegung wird pro Knochen als
Drehung im Weltraum uebertragen, bereinigt um die unterschiedliche Ruhepose
(Mixamo T-Pose, Zielmodell z. B. Arme unten).
"""
import argparse, json, sys
import bpy
from mathutils import Matrix, Vector, Quaternion

MIXAMO = ["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head",
          "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
          "RightShoulder", "RightArm", "RightForeArm", "RightHand",
          "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
          "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"]


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser()
    p.add_argument("--target", required=True)
    p.add_argument("--anim", required=True)
    p.add_argument("--out")
    p.add_argument("--map")
    p.add_argument("--name", default="Walk")
    p.add_argument("--report", action="store_true")
    a = p.parse_args(argv)
    if not a.report and not a.out:
        p.error("--out fehlt")
    return a


def import_file(path):
    before = set(bpy.data.objects)
    if path.lower().endswith((".glb", ".gltf")):
        bpy.ops.import_scene.gltf(filepath=path)
    elif path.lower().endswith(".fbx"):
        bpy.ops.import_scene.fbx(filepath=path, automatic_bone_orientation=False)
    else:
        raise SystemExit(f"Unbekanntes Format: {path}")
    new = [o for o in bpy.data.objects if o not in before]
    arms = [o for o in new if o.type == "ARMATURE"]
    if not arms:
        raise SystemExit(f"Kein Skelett in {path} gefunden")
    return max(arms, key=lambda o: len(o.data.bones)), new


# ---------- Geometrie-Helfer (alles im Weltraum, Ruhepose) ----------

def rest_world(arm, bone):
    return arm.matrix_world @ bone.matrix_local

def head_w(arm, b):
    return arm.matrix_world @ b.head_local

def tail_w(arm, b):
    return arm.matrix_world @ b.tail_local

def blen(arm, b):
    return (tail_w(arm, b) - head_w(arm, b)).length

def chain_to(b, stop=None):
    """Knochen von b bis (exkl.) stop nach oben, Ergebnis von oben nach unten."""
    out = []
    while b is not None and b != stop:
        out.append(b)
        b = b.parent
    return list(reversed(out))

def common_ancestor(a, b):
    anc = set()
    x = a
    while x:
        anc.add(x); x = x.parent
    x = b
    while x and x not in anc:
        x = x.parent
    return x


def auto_map(arm):
    """Ordnet Knochen eines beliebigen Humanoid-Skeletts den Mixamo-Namen zu."""
    bones = list(arm.data.bones)
    leaves = [b for b in bones if not b.children]
    lowest = lambda b: min(head_w(arm, b).z, tail_w(arm, b).z)
    # Fuesse: tiefste Blaetter links (+X) und rechts (-X)
    lf = min([b for b in leaves if tail_w(arm, b).x > 0], key=lowest, default=None)
    rf = min([b for b in leaves if tail_w(arm, b).x < 0], key=lowest, default=None)
    if not lf or not rf:
        raise SystemExit("Beine nicht erkannt; bitte --map angeben")
    hips = common_ancestor(lf, rf)
    m = {"Hips": hips}

    def map_leg(leaf, side):
        path = chain_to(leaf, hips)
        longest = sorted(path, key=lambda b: blen(arm, b), reverse=True)[:2]
        up, low = sorted(longest, key=lambda b: path.index(b))
        m[side + "UpLeg"], m[side + "Leg"] = up, low
        rest = path[path.index(low) + 1:]
        if rest:
            m[side + "Foot"] = rest[0]
        if len(rest) > 1:
            m[side + "ToeBase"] = rest[1]
    map_leg(lf, "Left"); map_leg(rf, "Right")

    # Kopf: hoechstes Blatt, das nicht im Bein-Teilbaum liegt
    leg_bones = set(chain_to(lf, hips)) | set(chain_to(rf, hips))
    top = max([b for b in leaves if b not in leg_bones], key=lambda b: tail_w(arm, b).z)
    spine = chain_to(top, hips)  # ohne Hips

    # Arme: aeusserste Blaetter links/rechts, die vom Rumpf abzweigen
    def outer(sign):
        cands = [b for b in leaves if b not in leg_bones and b not in spine
                 and sign * tail_w(arm, b).x > 0]
        return max(cands, key=lambda b: sign * tail_w(arm, b).x, default=None)
    branch = None
    for sign, side in ((1, "Left"), (-1, "Right")):
        leaf = outer(sign)
        if leaf is None:
            raise SystemExit("Arme nicht erkannt; bitte --map angeben")
        anc = leaf
        while anc.parent and anc.parent not in spine and anc.parent != hips:
            anc = anc.parent
        branch = anc.parent if anc.parent in spine else branch
        path = chain_to(leaf, anc.parent)
        # Hand = erster Knochen mit mehreren Kindern oder vorletzter Abschnitt
        cut = next((i for i, b in enumerate(path) if len(b.children) > 1), len(path) - 1)
        armpart = path[:cut]
        hand = path[cut] if cut < len(path) else path[-1]
        longest = sorted(armpart, key=lambda b: blen(arm, b), reverse=True)[:2]
        if len(longest) < 2:
            raise SystemExit("Armkette zu kurz; bitte --map angeben")
        up, fore = sorted(longest, key=lambda b: path.index(b))
        m[side + "Arm"], m[side + "ForeArm"], m[side + "Hand"] = up, fore, hand
        if path.index(up) > 0:
            m[side + "Shoulder"] = path[path.index(up) - 1]

    # Wirbelsaeule: bis zur Abzweigung der Arme -> Spine/Spine1/Spine2, danach Neck/Head
    bi = spine.index(branch) if branch in spine else max(0, len(spine) - 3)
    lower, upper = spine[:bi + 1], spine[bi + 1:]
    names = ["Spine", "Spine1", "Spine2"]
    for k, b in enumerate(lower):
        m[names[min(2, round(k * 2 / max(1, len(lower) - 1)))] if len(lower) > 1 else "Spine"] = b
    if upper:
        m["Neck"] = upper[0]
    if len(upper) > 1:
        m["Head"] = upper[1]
    return {k: v.name for k, v in m.items()}


def source_map(arm):
    by_short = {b.name.split(":")[-1]: b.name for b in arm.data.bones}
    return {k: by_short[k] for k in MIXAMO if k in by_short}


# ---------- Retargeting ----------

def rot_of(mat):
    return mat.to_3x3().normalized().to_quaternion()

def ydir(mat):
    return (mat.to_3x3().normalized() @ Vector((0, 1, 0))).normalized()


def retarget(src, tgt, smap, tmap, name):
    pairs = [(k, smap[k], tmap[k]) for k in MIXAMO if k in smap and k in tmap]
    sb, tb = src.data.bones, tgt.data.bones
    # Blickrichtung pruefen (Fuesse zeigen nach vorn); schaut das Modell andersherum
    # als die Mixamo-Figur, wird es um 180 Grad gedreht, sonst laeuft es rueckwaerts.
    def fwd(arm, m, bones):
        v = Vector((0, 0, 0))
        for k in ("LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase"):
            if k in m:
                b = bones[m[k]]
                d = tail_w(arm, b) - head_w(arm, b)
                v += Vector((d.x, d.y, 0))
        return v
    fs, ft = fwd(src, smap, sb), fwd(tgt, tmap, tb)
    if fs.length > 1e-6 and ft.length > 1e-6 and fs.dot(ft) < 0:
        print("Hinweis: Modell schaut entgegengesetzt, drehe es um 180 Grad")
        tgt.matrix_world = Matrix.Rotation(3.14159265, 4, "Z") @ tgt.matrix_world
        bpy.context.view_layer.update()
    # Seiten pruefen: Mixamo-"Left" muss auf derselben X-Seite liegen wie unser Left
    if "LeftArm" in smap and "LeftArm" in tmap:
        if (head_w(src, sb[smap["LeftArm"]]).x > 0) != (head_w(tgt, tb[tmap["LeftArm"]]).x > 0):
            print("Hinweis: Seiten vertauscht erkannt, tausche Left/Right")
            tmap = {(k.replace("Left", "#").replace("Right", "Left").replace("#", "Right")): v
                    for k, v in tmap.items()}
            pairs = [(k, smap[k], tmap[k]) for k in MIXAMO if k in smap and k in tmap]

    align = {}
    for k, s, t in pairs:
        align[k] = ydir(rest_world(tgt, tb[t])).rotation_difference(ydir(rest_world(src, sb[s])))
    s_rest = {k: rot_of(rest_world(src, sb[s])) for k, s, t in pairs}
    t_rest = {k: rot_of(rest_world(tgt, tb[t])) for k, s, t in pairs}

    # Reihenfolge Eltern vor Kindern
    depth = lambda b: len(chain_to(b))
    pairs.sort(key=lambda p: depth(tb[p[2]]))

    hips_ratio = 1.0
    if "Hips" in smap and "Hips" in tmap:
        hs = head_w(src, sb[smap["Hips"]]).z - min(head_w(src, b).z for b in sb)
        ht = head_w(tgt, tb[tmap["Hips"]]).z - min(head_w(tgt, b).z for b in tb)
        hips_ratio = ht / hs if hs > 1e-6 else 1.0

    act = src.animation_data.action if src.animation_data else None
    if act is None:
        raise SystemExit("Die FBX enthaelt keine Animation")
    f0, f1 = (int(x) for x in act.frame_range)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = f0, f1

    if tgt.animation_data:
        tgt.animation_data_clear()
    tgt.animation_data_create()
    out = bpy.data.actions.new(name)
    tgt.animation_data.action = out
    for pb in tgt.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.matrix_basis = Matrix.Identity(4)

    src_hip_rest = head_w(src, sb[smap["Hips"]]) if "Hips" in smap else None
    tgt_hip_rest = head_w(tgt, tb[tmap["Hips"]]) if "Hips" in tmap else None
    tinv = tgt.matrix_world.inverted()

    for f in range(f0, f1 + 1):
        scene.frame_set(f)
        for k, s, t in pairs:
            spb, tpb = src.pose.bones[s], tgt.pose.bones[t]
            s_pose = rot_of(src.matrix_world @ spb.matrix)
            want = (s_pose @ s_rest[k].inverted()) @ align[k] @ t_rest[k]
            cur = tgt.matrix_world @ tpb.matrix
            loc = cur.to_translation()
            if k == "Hips" and src_hip_rest is not None:
                d = (src.matrix_world @ spb.matrix).to_translation() - src_hip_rest
                loc = tgt_hip_rest + d * hips_ratio
            scale = cur.to_scale()
            tpb.matrix = tinv @ Matrix.LocRotScale(loc, want, scale)
            if k != "Hips":
                tpb.location = (0, 0, 0)
            bpy.context.view_layer.update()
            tpb.keyframe_insert("rotation_quaternion", frame=f)
            if k == "Hips":
                tpb.keyframe_insert("location", frame=f)
    return pairs


def main():
    a = parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tgt, tgt_objs = import_file(a.target)
    if tgt.animation_data:
        tgt.animation_data_clear()
    src, src_objs = import_file(a.anim)

    tmap = json.load(open(a.map)) if a.map else auto_map(tgt)
    smap = source_map(src)
    print("\nKnochen-Zuordnung (Mixamo -> Ziel):")
    for k in MIXAMO:
        print(f"  {k:14s} {smap.get(k, '-'):28s} -> {tmap.get(k, '-')}")
    missing = [k for k in ("Hips", "LeftUpLeg", "RightUpLeg", "LeftArm", "RightArm") if k not in tmap]
    if missing:
        raise SystemExit(f"Nicht erkannt: {missing}; bitte --map angeben")
    if a.report:
        return

    retarget(src, tgt, smap, tmap, a.name)

    for o in src_objs:
        bpy.data.objects.remove(o, do_unlink=True)
    # nur die neue Animation exportieren, Quell-Aktionen verwerfen
    keep = tgt.animation_data.action
    for act in list(bpy.data.actions):
        if act != keep:
            bpy.data.actions.remove(act)
    bpy.ops.object.select_all(action="DESELECT")
    for o in tgt_objs:
        if o.name in bpy.data.objects:
            o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=a.out, export_format="GLB", use_selection=True,
                              export_animations=True, export_animation_mode="ACTIONS")
    print(f"\ngeschrieben: {a.out}")


if __name__ == "__main__":
    main()
    # bpy kann beim Beenden abstuerzen; Ergebnis ist geschrieben, daher hart beenden
    import os
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(0)
