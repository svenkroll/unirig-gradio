"""Erzeugt kleine Testdateien fuer den Selbsttest:
- rigged_like.glb: Humanoid-Skelett mit neutralen Knochennamen (wie UniRig), Arme unten, Mesh geskinnt
- mixamo_like.fbx: Skelett mit mixamorig:-Namen in T-Pose und Laufbewegung
- mesh.glb: ungeriggtes Mesh
Aufruf: python make_assets.py <ausgabeordner>
"""
import os, sys
OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)
import bpy, math
from mathutils import Vector, Euler
def build(name, prefix, arms_down, scale, names=None):
    bpy.ops.object.armature_add(enter_editmode=True)
    arm=bpy.context.object; arm.name=name; ad=arm.data; eb=ad.edit_bones
    for b in list(eb): eb.remove(b)
    J={}
    def bone(n,h,t,parent=None,conn=False):
        b=eb.new(n); b.head=Vector(h)*scale; b.tail=Vector(t)*scale
        if parent: b.parent=J[parent]; b.use_connect=conn
        J[n]=b; return b
    bone('Hips',(0,0,1.0),(0,0,1.1))
    bone('Spine',(0,0,1.1),(0,0,1.25),'Hips',True)
    bone('Spine1',(0,0,1.25),(0,0,1.38),'Spine',True)
    bone('Spine2',(0,0,1.38),(0,0,1.5),'Spine1',True)
    bone('Neck',(0,0,1.5),(0,0,1.6),'Spine2',True)
    bone('Head',(0,0,1.6),(0,0,1.8),'Neck',True)
    for s,sx in (('Left',1),('Right',-1)):
        bone(s+'Shoulder',(0.03*sx,0,1.45),(0.15*sx,0,1.45),'Spine2')
        if arms_down:
            a=(0.15*sx,0,1.45); e=(0.20*sx,0,1.17); w=(0.24*sx,0,0.92); h=(0.25*sx,0,0.84)
        else:
            a=(0.15*sx,0,1.45); e=(0.43*sx,0,1.45); w=(0.68*sx,0,1.45); h=(0.76*sx,0,1.45)
        bone(s+'Arm',a,e,s+'Shoulder',True); bone(s+'ForeArm',e,w,s+'Arm',True); bone(s+'Hand',w,h,s+'ForeArm',True)
        bone(s+'UpLeg',(0.1*sx,0,0.95),(0.1*sx,0,0.5),'Hips')
        bone(s+'Leg',(0.1*sx,0,0.5),(0.1*sx,0,0.08),s+'UpLeg',True)
        bone(s+'Foot',(0.1*sx,0,0.08),(0.1*sx,-0.12,0.02),s+'Leg',True)
        bone(s+'ToeBase',(0.1*sx,-0.12,0.02),(0.1*sx,-0.2,0.02),s+'Foot',True)
        if names: # fingers for target to test hand detection
            bone(s+'F1',(h[0],0,h[2]),(h[0]+0.03*sx,0,h[2]-0.06),s+'Hand',True)
            bone(s+'F2',(h[0],0.02,h[2]),(h[0]+0.03*sx,0.02,h[2]-0.06),s+'Hand')
    bpy.ops.object.mode_set(mode='OBJECT')
    if names:
        for i,b in enumerate(sorted(ad.bones,key=lambda b:b.name)): b.name=f'bone_{i}'
    else:
        for b in ad.bones: b.name=prefix+b.name
    return arm
bpy.ops.wm.read_factory_settings(use_empty=True)
src=build('Src','mixamorig:',False,1.0)
bpy.ops.object.mode_set(mode='POSE')
act=bpy.data.actions.new('walk'); src.animation_data_create(); src.animation_data.action=act
P=src.pose.bones
for pb in P: pb.rotation_mode='XYZ'
for f in range(1,31):
    ph=math.sin((f-1)/30*2*math.pi)
    # thigh swing around X; arms down by -75deg (rotate around Y for T->down) + swing
    P['mixamorig:LeftUpLeg'].rotation_euler=(0.5*ph,0,0); P['mixamorig:RightUpLeg'].rotation_euler=(-0.5*ph,0,0)
    for n in ('mixamorig:LeftUpLeg','mixamorig:RightUpLeg'): P[n].keyframe_insert('rotation_euler',frame=f)
    P['mixamorig:LeftArm'].rotation_euler=(0.3*ph,0,-1.2); P['mixamorig:LeftArm'].keyframe_insert('rotation_euler',frame=f)
    P['mixamorig:RightArm'].rotation_euler=(-0.3*ph,0,1.2); P['mixamorig:RightArm'].keyframe_insert('rotation_euler',frame=f)
    P['mixamorig:LeftForeArm'].rotation_euler=(0,0,-0.4); P['mixamorig:LeftForeArm'].keyframe_insert('rotation_euler',frame=f)
    P['mixamorig:Hips'].location=(0,0.05*ph,0); P['mixamorig:Hips'].keyframe_insert('location',frame=f)
bpy.ops.object.mode_set(mode='OBJECT')
# arms down via world-ish: set later in test by checking. Keep simple.
bpy.ops.object.select_all(action='DESELECT'); src.select_set(True)
bpy.ops.export_scene.fbx(filepath=os.path.join(OUT,'mixamo_like.fbx'),use_selection=True,bake_anim=True,add_leaf_bones=False)
bpy.ops.wm.read_factory_settings(use_empty=True)
tgt=build('Tgt','',True,0.8,names=True)
bpy.ops.mesh.primitive_cube_add(size=0.1,location=(0,0,1.0)); cube=bpy.context.object
cube.parent=tgt; cube.parent_type='OBJECT'
mod=cube.modifiers.new('Arm','ARMATURE'); mod.object=tgt
vg=cube.vertex_groups.new(name=tgt.data.bones[0].name); vg.add([v.index for v in cube.data.vertices],1.0,'REPLACE')
bpy.ops.object.select_all(action='SELECT')
bpy.ops.export_scene.gltf(filepath=os.path.join(OUT,'rigged_like.glb'),export_format='GLB',use_selection=True)
# zusaetzlich ein ungeriggtes Mesh als Upload fuer den Riggen-Tab
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32)
bpy.ops.export_scene.gltf(filepath=os.path.join(OUT,'mesh.glb'), export_format='GLB')
print('assets ok')
sys.stdout.flush(); os._exit(0)
