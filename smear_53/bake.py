# SPDX-FileCopyrightText: 2024 Jean Basset <jean.basset@inria.fr>
# SPDX-License-Identifier: CECILL-2.1
# Modified 2026-12 for Blender 5.3: paths are stored per pose (held frames share one), per shot, relative to the
# camera if asked, at the modifier's own place in the stack.  The ribbon method itself is from SMEAR 1.1.8.

import os

import bpy
import numpy as np

MOD = "Smear Control Panel"
TREE = "SMEAR 5.3"        # every version of the node group starts with this
NODES = "SMEAR 5.3.3"
PAD = 8                 # copies of a shot's first and last pose, more than a smear may reach (6, set in the nodes)
EPS = 1e-7
# modifiers that move points but never add, drop or reorder them
DEFORM = {"ARMATURE", "CORRECTIVE_SMOOTH", "SMOOTH", "LAPLACIANSMOOTH", "LATTICE", "CURVE", "CAST", "HOOK", "SHRINKWRAP",
          "SIMPLE_DEFORM", "SURFACE_DEFORM", "MESH_DEFORM", "DISPLACE", "WARP", "WAVE", "MESH_CACHE", "SOFT_BODY", "CLOTH",
          "VERTEX_WEIGHT_EDIT", "VERTEX_WEIGHT_MIX", "VERTEX_WEIGHT_PROXIMITY", "WEIGHTED_NORMAL", "NORMAL_EDIT", "UV_PROJECT", "UV_WARP"}


def fcurves(idb):
    ad = getattr(idb, "animation_data", None)
    if not ad or not ad.action or not ad.action_slot:
        return []
    out = []
    for layer in ad.action.layers:
        for strip in layer.strips:
            bag = strip.channelbag(ad.action_slot)
            if bag:
                out.extend(bag.fcurves)
    return out


def armature_of(obj):
    return next((m.object for m in obj.modifiers if m.type == "ARMATURE" and m.object), None)


def animated_range(obj, camera):
    keys = []
    todo, seen = [obj, armature_of(obj), camera], set()
    while todo:
        o = todo.pop()
        if o is None or o in seen:
            continue
        seen.add(o)
        todo.append(o.parent)
        shape = getattr(o.data, "shape_keys", None) if o.type == "MESH" else None
        for idb in (o, shape):
            for fc in fcurves(idb) if idb else ():
                if not fc.data_path.startswith("hide_") and len(fc.keyframe_points):
                    keys += [fc.keyframe_points[0].co[0], fc.keyframe_points[-1].co[0]]
    return (int(min(keys)), int(max(keys))) if keys else None


def insert_index(obj):
    """after the armature and whatever else only moves points: that is where the smear goes, and where paths are measured"""
    mods = [m for m in obj.modifiers if m.name != MOD]
    arm = next((i for i, m in enumerate(mods) if m.type == "ARMATURE"), -1)
    i = arm + 1
    while i < len(mods) and mods[i].type in DEFORM:
        i += 1
    return i


def shots(scene, a, b, use):
    cuts = [a]
    if use:
        last = None
        for m in sorted((m for m in scene.timeline_markers if m.camera), key=lambda m: m.frame):
            if last is not None and m.camera != last and a < m.frame <= b:
                cuts.append(m.frame)
            last = m.camera
    return [(s, e - 1) for s, e in zip(cuts, cuts[1:] + [b + 1])]


def measuring_copy(obj, coll):
    """the mesh as it is just before the smear modifier; shares the mesh, changes nothing on the original"""
    c = obj.copy()
    n = insert_index(obj)
    names = [m.name for m in obj.modifiers if m.name != MOD][:n]
    for m in list(c.modifiers):
        if m.name not in names:
            c.modifiers.remove(m)
    if any(f.data_path.startswith("hide_") for f in fcurves(c)):
        slot = c.animation_data.action_slot.identifier
        c.animation_data.action = c.animation_data.action.copy()
        c["smear53_action"] = True
        c.animation_data.action_slot = c.animation_data.action.slots[slot]
        for layer in c.animation_data.action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for f in [f for f in bag.fcurves if f.data_path.startswith("hide_")]:
                        bag.fcurves.remove(f)
    c.hide_viewport = c.hide_render = False
    coll.objects.link(c)
    c.hide_set(False)
    return c


def record(context, objs, frames, relative):
    """one pass over the frames for every mesh: points, bone ends, and the camera each frame is seen from"""
    scene = context.scene
    coll = bpy.data.collections.new("SMEAR_TEMP")
    scene.collection.children.link(coll)
    copies = {}
    points = {o: {} for o in objs}
    arms = {a for a in map(armature_of, objs) if a}
    joints = {a: {} for a in arms}
    cams, weights = {}, {}
    wm = context.window_manager
    wm.progress_begin(0, len(frames))
    try:
        for o in objs:
            copies[o] = measuring_copy(o, coll)
        for n, f in enumerate(frames):
            scene.frame_set(f)
            wm.progress_update(n)
            dg = context.evaluated_depsgraph_get()
            M = np.eye(4)
            if relative and scene.camera:
                M = np.array(scene.camera.evaluated_get(dg).matrix_world.normalized())
            cams[f] = M
            R, C = M[:3, :3], M[:3, 3]
            into = lambda p: (p - C) @ R                    # world -> camera (R is orthonormal)
            for o in objs:
                ev = copies[o].evaluated_get(dg)
                me = ev.data
                co = np.empty(len(me.vertices) * 3, dtype=np.float32)
                me.vertices.foreach_get("co", co)
                W = np.array(ev.matrix_world)
                p = co.reshape(-1, 3).astype(np.float64) @ W[:3, :3].T + W[:3, 3]
                points[o][f] = into(p)
                if o not in weights:
                    groups = {}
                    for v in me.vertices:
                        for g in v.groups:
                            if g.weight > 0.0:
                                ids, ws = groups.setdefault(g.group, ([], []))
                                ids.append(v.index)
                                ws.append(g.weight)
                    weights[o] = {g: (np.array(i), np.array(w)) for g, (i, w) in groups.items()}
            for a in arms:
                ea = a.evaluated_get(dg)
                W = np.array(ea.matrix_world)
                bones = ea.pose.bones
                ends = np.array([[*b.head, *b.tail] for b in bones]).reshape(-1, 2, 3)
                ends = ends @ W[:3, :3].T + W[:3, 3]
                joints[a][f] = dict(zip((b.name for b in bones), into(ends)))
    finally:
        wm.progress_end()
        for c in copies.values():
            act = c.animation_data.action if c.get("smear53_action") and c.animation_data else None
            bpy.data.objects.remove(c, do_unlink=True)
            if act and act.users == 0:
                bpy.data.actions.remove(act)
        bpy.data.collections.remove(coll)
    return points, joints, cams, weights


def poses(frames, still, max_hold):
    """[[frames of pose 0], ...]: a run of identical frames up to max_hold long is one held pose"""
    runs = [[frames[0]]]
    for f in frames[1:]:
        if still(f - 1, f):
            runs[-1].append(f)
        else:
            runs.append([f])
    out = []
    for r in runs:
        out += [r] if len(r) <= max_hold else [[f] for f in r]      # longer than a hold: he really is standing still
    return out


def unit(v):
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return np.divide(v, n, out=np.zeros_like(v), where=n > EPS)


def smooth_step(x):
    x = np.clip(x, 0, 1)
    return 3 * x ** 2 - 2 * x ** 3


def kept_parents(arm, discard):
    """bone name -> the bone it moves with after pruning"""
    out = {}
    for b in arm.data.bones:
        k = b
        while k.name in discard and k.parent:
            k = k.parent
        out[b.name] = k
    return out


def whole_deltas(P):
    """place along the motion of the whole object, -1 at the back to 1 at the front"""
    out = []
    for i, p in enumerate(P):
        a, b = (p, P[i + 1]) if i + 1 < len(P) else (P[i - 1], p) if i else (p, p)
        d = (p - p.mean(0)) @ unit(b.mean(0) - a.mean(0))
        m = np.abs(d).max()
        out.append(d / m if m > EPS else np.zeros(len(p)))
    return out


def bone_deltas(obj, arm, P, J, weights, kept):
    """the same per limb: across the ribbon each bone sweeps (section 3.2 of the paper)"""
    names = {g.index: g.name for g in obj.vertex_groups if g.name in arm.data.bones}
    out = []
    for i, p in enumerate(P):
        a, b = (i, i + 1) if i + 1 < len(P) else (i - 1, i) if i else (0, 0)
        total = np.zeros(len(p))
        part, at_joint = {}, {}
        for g, bone in names.items():
            ids, ws = weights.get(g, (None, None))
            if ids is None:
                continue
            k = kept[bone]
            J0 = J[i][k.name]
            v = J[b][k.name] - J[a][k.name]
            if np.abs(v).max() < 1e-6:
                continue
            length = np.linalg.norm(J0[1] - J0[0])
            if length < EPS:
                continue
            axis = (J0[1] - J0[0]) / length
            u = unit(v)
            q = p[ids]
            along = (q - J0[0]) @ axis
            w0 = smooth_step(1.0 - along / length)
            w1 = 1.0 - w0
            omega = np.arccos(np.clip(u[0] @ u[1], -1, 1)) if u.any(axis=1).all() else 0.0
            if np.sin(omega) > 0.1:
                vel = (np.sin(w0 * omega)[:, None] * u[0] + np.sin(w1 * omega)[:, None] * u[1]) / np.sin(omega)
            else:
                vel = w0[:, None] * u[0] + w1[:, None] * u[1]
            lengthwise = vel @ axis
            normal = unit(vel - lengthwise[:, None] * axis)
            d = ((q - J0[0]) * normal).sum(1)
            m = np.abs(d).max()
            parent = k.parent.name if k.parent else "_"
            for j in {parent, k.name}:
                at_joint.setdefault(j, {})
                at_joint[j][k.name] = max(at_joint[j].get(k.name, 0.0), m)
            part[g] = (ids, ws, d, w0, w1, np.clip(1 - lengthwise ** 2, 0, 1), k, parent)
        # original: an average over all child bones.  A long foot then all but switches off the thin ankle above it,
        # so take the thinnest limb that meets at the joint; the cap below holds the thick one at 1
        thin = {j: min(v.values()) for j, v in at_joint.items()}
        for ids, ws, d, w0, w1, sideways, k, parent in part.values():
            size = w0 * thin[parent] + w1 * thin[k.name]
            total[ids] += sideways * ws * np.divide(d, size, out=np.zeros_like(d), where=size > EPS)
        total = np.clip(total, -1.0, 1.0)
        out.append(total)
    return out


def smoothed(D, n):
    """over neighbouring poses of the same shot"""
    w = np.array([(1 - (k / (n + 1)) ** 2) ** 2 for k in range(-n, n + 1)])
    D = np.array(D)
    idx = np.clip(np.arange(len(D))[:, None] + np.arange(-n, n + 1), 0, len(D) - 1)
    return np.einsum("pkv,k->pv", D[idx], w) / w.sum()


def planted(P, cc):
    """1 where a point travels, 0 where it stays on the ground while the camera moves past it"""
    if len(P) < 2:
        return np.ones((1, len(P[0])))
    seen = np.linalg.norm(np.diff(np.array(P), axis=0), axis=2)
    W = np.array([p @ c[:3, :3].T + c[:3, 3] for p, c in zip(P, cc)])
    real = np.linalg.norm(np.diff(W, axis=0), axis=2)
    ratio = np.divide(real, real + seen, out=np.ones_like(real), where=real + seen > EPS)
    step = smooth_step((ratio - 0.12) / 0.25)
    return np.minimum(np.concatenate([step[:1], step]), np.concatenate([step, step[-1:]]))      # arriving and leaving


def hidden_mesh(name, coords, scene, attrs):
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(coords))
    me.vertices.foreach_set("co", np.asarray(coords, dtype=np.float32).ravel())
    for key, (kind, data) in attrs.items():
        at = me.attributes.new(key, kind, "POINT")
        dtype = np.int32 if kind == "INT" else np.float32
        at.data.foreach_set("vector" if kind == "FLOAT_VECTOR" else "value", np.asarray(data, dtype=dtype).ravel())
    me.update()
    o = bpy.data.objects.new(name, me)
    o["smear53"] = True
    scene.collection.objects.link(o)
    o.hide_viewport = o.hide_render = True
    return o


def node_tree():
    t = bpy.data.node_groups.get(NODES)
    if t is None:
        path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "smear_nodes_53.blend")
        with bpy.data.libraries.load(path) as (src, dst):
            dst.node_groups = [NODES]
        t = dst.node_groups[0]
    return t


def modifier(obj):
    m = obj.modifiers.get(MOD)
    return m if m and m.type == "NODES" and m.node_group and m.node_group.name.startswith(TREE) else None


def field(mod, name):
    """a modifier input by its label (Blender 5.2 moved these out of mod["Socket_n"])"""
    s = next(i for i in mod.node_group.interface.items_tree if i.item_type == "SOCKET" and i.in_out == "INPUT" and i.name == name)
    return getattr(mod.properties.inputs, s.identifier)


def refresh(obj):
    """newest nodes; and ghosts, which skip the modifiers after this one, are told what those would have done"""
    m = modifier(obj)
    if not m.node_group.name.startswith(NODES):         # baked with an older version: same inputs, newer nodes
        m.node_group = node_tree()
    mods = list(obj.modifiers)
    mask = next((x for x in mods[mods.index(m):] if x.type == "MASK" and x.mode == "VERTEX_GROUP" and x.show_render
                 and x.vertex_group in obj.vertex_groups), None)
    field(m, "Use Mask").value = mask is not None
    if mask:
        f = field(m, "Mask Group")
        f.type, f.attribute_name = "ATTRIBUTE", mask.vertex_group
        field(m, "Mask Threshold").value = mask.threshold
        field(m, "Mask Invert").value = mask.invert_vertex_group
    # ghosts are not subdivided or thickened (that made them heavy), only placed as if they were
    after = [x for x in mods[mods.index(m):] if x.show_render]
    field(m, "Follow Subdivision").value = any(x.type == "SUBSURF" and x.subdivision_type == "CATMULL_CLARK" and x.render_levels for x in after)
    shell = next((x for x in after if x.type == "SOLIDIFY" and not x.use_flip_normals and not x.material_offset), None)     # not an ink outline
    field(m, "Shell Outer").value = shell.thickness * (shell.offset + 1) / 2 if shell else 0.0
    field(m, "Shell Inner").value = shell.thickness * (shell.offset - 1) / 2 if shell else 0.0
    return m


def drop_data(mod):
    for name in ("Aggregated", "Track"):
        o = field(mod, name).value
        if o and o.get("smear53"):
            field(mod, name).value = None
            if o.users_collection and not any(
                    x is not mod and modifier(ob) is x and field(x, name).value == o
                    for ob in bpy.data.objects if ob.type == "MESH" for x in ob.modifiers if x.name == MOD):
                me = o.data
                bpy.data.objects.remove(o, do_unlink=True)
                if me.users == 0:
                    bpy.data.meshes.remove(me)


def unbake(obj):
    m = modifier(obj)
    if m:
        drop_data(m)
        obj.modifiers.remove(m)
        return True
    return False


def bake(context, objs, *, relative=False, keep_planted=True, skip_held=True, max_hold=4, window=2, full_body=False, discard=(), cuts=True, log=print):
    scene = context.scene
    now = scene.frame_current
    spans = {o: animated_range(o, scene.camera if relative else None) for o in objs}
    objs = [o for o in objs if spans[o]]
    if not objs:
        raise RuntimeError("none of the selected meshes is animated")
    a = max(scene.frame_start, min(s[0] for s in spans.values() if s))
    b = min(scene.frame_end, max(s[1] for s in spans.values() if s))
    if b <= a:
        raise RuntimeError("no animation inside the scene's frame range")
    frames = list(range(a, b + 1))
    try:
        points, joints, cams, weights = record(context, objs, frames, relative)
    finally:
        scene.frame_set(now)
    for o in objs:
        arm = armature_of(o)
        P = points[o]
        # held means the whole character holds, not just a foot planted on the road
        body = {f: np.array(list(joints[arm][f].values())) for f in frames} if arm else P
        still = lambda f, g: np.abs(cams[f] - cams[g]).max() < 1e-5 and np.abs(body[f] - body[g]).max() < 1e-5
        kept = kept_parents(arm, set(discard)) if arm else None
        store_p, store_d, store_a, store_c, pose_of = [], [], [], [], {}
        drawn = 0
        for s, e in shots(scene, a, b, cuts):
            runs = poses(list(range(s, e + 1)), still, max(1, max_hold))
            drawn += len(runs)
            pp = [P[r[0]] for r in runs]
            if arm and not full_body:
                D = bone_deltas(o, arm, pp, [joints[arm][r[0]] for r in runs], weights[o], kept)
            else:
                D = whole_deltas(pp)
            D = np.nan_to_num(smoothed(D, max(0, window)))
            cc = [cams[r[0]] for r in runs]
            alive = np.ones_like(D)
            if relative and keep_planted:
                alive = alive * planted(pp, cc)
            if skip_held:
                alive = alive * np.array([[len(r) == 1] for r in runs])
            D = D * alive
            for k, r in enumerate(runs):
                for f in r:
                    pose_of[f] = len(store_p) + PAD + k
            zero = np.zeros_like(D[0])
            store_p += [pp[0]] * PAD + pp + [pp[-1]] * PAD
            store_d += [zero] * PAD + list(D) + [zero] * PAD
            store_a += [zero] * PAD + list(alive) + [zero] * PAD
            store_c += [cc[0]] * PAD + cc + [cc[-1]] * PAD
        cam = np.array(store_c)
        size = max(len(cam), len(frames))
        pad = lambda x: np.concatenate([x, np.repeat(x[-1:], size - len(x), axis=0)])
        old = modifier(o)
        if old:
            drop_data(old)
        paths = hidden_mesh("smear_paths_" + o.name, np.concatenate(store_p), scene, {
            "delta": ("FLOAT", np.concatenate(store_d)), "live": ("FLOAT", np.concatenate(store_a))})
        track = hidden_mesh("smear_track_" + o.name, np.zeros((size, 3)), scene, {
            "pose": ("INT", pad(np.array([pose_of[f] for f in frames]))),
            "cam_o": ("FLOAT_VECTOR", pad(cam[:, :3, 3])),
            **{"cam_" + ax: ("FLOAT_VECTOR", pad(cam[:, :3, i])) for i, ax in enumerate("xyz")}})
        m = old
        if m is None:
            m = o.modifiers.new(MOD, "NODES")
            m.node_group = node_tree()
            o.modifiers.move(len(o.modifiers) - 1, insert_index(o))
        refresh(o)
        for name, value in (("Object", o), ("Aggregated", paths), ("Track", track), ("Bake Start", a), ("First Frame", 0),
                            ("Last Frame", len(cam) - 1), ("Original", False)):
            field(m, name).value = value
        o.update_tag()
        log("SMEAR: %s, %d points, %d frames, %d poses" % (o.name, len(P[a]), len(frames), drawn))
    scene.frame_set(now)
    return objs
