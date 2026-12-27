"""small test scene: does it bake on 5.3, is zero smear exact, do holds, cuts, a following camera and odd modifiers work?"""
import bpy, sys, os, math
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(sys.argv[sys.argv.index("--python") + 1]))))
import smear_53
from smear_53 import bake, panel
smear_53.register()
sc = bpy.context.scene
for o in list(sc.objects): bpy.data.objects.remove(o)
sc.frame_start, sc.frame_end = 1, 40
def key(o, f, loc):
    o.location = loc; o.keyframe_insert("location", frame=f)
def const(o):
    for fc in bake.fcurves(o):
        for k in fc.keyframe_points: k.interpolation = "CONSTANT"
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.3); ball = bpy.context.object
ball.rotation_euler, ball.scale = (0.3, 0.5, 0.2), (1.2, 1, 0.8)
cams = []
for n in (0, 1):
    c = bpy.data.objects.new("cam%d" % n, bpy.data.cameras.new("c")); sc.collection.objects.link(c); cams.append(c)
    c.rotation_euler = (math.radians(90), 0, math.radians(90) + n)
sc.camera = cams[0]
for f in range(1, 41):
    h = 1 + 2 * ((f - 1) // 2)                       # held on twos
    x = h * 0.3 - (20 if f > 20 else 0)              # jump back at the cut
    key(ball, f, (0, x, 0.6 * math.sin(h * 0.5)))
    for n, c in enumerate(cams): key(c, f, (6, x, 0.5 * n))
for o in (ball, *cams): const(o)
for f, c in ((1, cams[0]), (21, cams[1])):
    m = sc.timeline_markers.new("m", frame=f); m.camera = c
ball.modifiers.new("solid", "SOLIDIFY"); ball.modifiers.new("sub", "SUBSURF")
def ev(f):
    sc.frame_set(f); dg = bpy.context.evaluated_depsgraph_get(); e = ball.evaluated_get(dg); me = e.to_mesh()
    a = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", a); W = np.array(e.matrix_world)
    r = a.reshape(-1, 3) @ W[:3, :3].T + W[:3, 3]; e.to_mesh_clear(); return r
def extra(f):
    """ghosts and streaks travel as instances, which to_mesh does not see"""
    sc.frame_set(f); out = [np.empty((0, 3))]
    for i in bpy.context.evaluated_depsgraph_get().object_instances:
        if i.is_instance and i.object.type == "MESH":
            me = i.object.data; a = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", a); W = np.array(i.matrix_world)
            out.append(a.reshape(-1, 3) @ W[:3, :3].T + W[:3, 3])
    return np.concatenate(out)
plain = {f: ev(f) for f in range(1, 41)}
for relative in (False, True):
    bake.bake(bpy.context, [ball], relative=relative, skip_held=False, log=lambda s: print("LOG", s))
    m = bake.modifier(ball)
    print("LOG stack", [x.name for x in ball.modifiers], "errors", [w.message for w in m.node_warnings])
    err = max(np.abs(ev(f) - plain[f]).max() for f in plain)
    print("LOG relative", relative, "| no effect on: worst error %.6f m" % err)
    bake.field(m, "Activate Elongated").value = True
    r = {f: ev(f) for f in plain}
    d = {f: np.abs(r[f] - plain[f]).max() for f in plain}
    print("LOG   elongated moves up to (m):", [round(d[f], 2) for f in (3, 4, 9, 10, 19, 20, 21, 22, 30, 39, 40)], "nan", any(np.isnan(v).any() for v in r.values()))
    print("LOG   held pairs identical:", max(np.abs(r[f] - r[f + 1]).max() for f in range(1, 40, 2)))
    bake.field(m, "Activate Elongated").value = False
    for t in ("Activate Multiples", "Activate Lines"):
        bake.field(m, t).value = True
        if t == "Activate Lines":
            bake.field(m, "Probability").value = 0.3
        own = max(np.abs(ev(f) - plain[f]).max() for f in (11, 12))
        p = extra(11); q = extra(12)
        ok = len(p) > 0 and own < 1e-5 and not np.isnan(p).any() and p.shape == q.shape and np.abs(p - q).max() < 1e-4
        print("LOG  ", t, "extra points", len(p), "own mesh moved %.6f" % own, "span", np.round(p.max(0) - p.min(0), 2), "OK" if ok else "FAILED")
        assert ok
        bake.field(m, t).value = False
assert len(extra(11)) == 0, "something left on"
n_obj = len(bpy.data.objects)
bake.unbake(ball)
print("LOG unbaked: objects", n_obj, "->", len(bpy.data.objects), [o.name for o in bpy.data.objects], "mods", [x.name for x in ball.modifiers], "same", max(np.abs(ev(f) - plain[f]).max() for f in plain))
# through the operators, as the buttons do
bpy.context.view_layer.objects.active = ball; ball.select_set(True)
print("LOG operator", bpy.ops.object.smear53_bake(), bpy.ops.object.smear53_bake(), len(bpy.data.objects), bpy.ops.object.smear53_unbake(), len(bpy.data.objects))
# skip held: everything here is on twos, so nothing may move
bake.bake(bpy.context, [ball], log=lambda s: None); m = bake.modifier(ball); bake.field(m, "Activate Elongated").value = True
print("LOG skip held: worst move", max(np.abs(ev(f) - plain[f]).max() for f in plain))
f = bake.field(m, "Smear Length"); f.value = 1; f.keyframe_insert("value", frame=1); f.value = 0; f.keyframe_insert("value", frame=20)
sc.frame_set(10); print("LOG keyed length at frame 10:", round(f.value, 2), [c.data_path for c in bake.fcurves(ball)][-1])
bake.bake(bpy.context, [ball], skip_held=False, log=lambda s: None)
print("LOG rebake keeps settings:", bake.field(m, "Activate Elongated").value, len(bake.fcurves(ball)))
# save and reopen
import tempfile
p = os.path.join(tempfile.gettempdir(), "smear53_t.blend"); a = ev(12); bpy.ops.wm.save_as_mainfile(filepath=p); bpy.ops.wm.open_mainfile(filepath=p)
ball = bpy.data.objects["Sphere"]; sc = bpy.context.scene; print("LOG after reopening: difference", np.abs(ev(12) - a).max()); os.remove(p)
smear_53.unregister()
