"""Derive smear_nodes_53.blend from the original SMEAR node file.
usage: Angelo --background --factory-startup --disable-autoexec --python make_nodes.py -- <original.blend> <out.blend>"""
import bpy, sys
src, out = sys.argv[sys.argv.index("--") + 1:][:2]
MAX = 6.0                       # poses a smear may reach; the bake pads every shot by more than this

with bpy.data.libraries.load(src) as (a, b):
    b.node_groups = ["Smear Frames Controler"]
    b.materials = ["Delta_Visualization", "MultipleTransparency"]
G = {g.name: g for g in bpy.data.node_groups}
top = G["Smear Frames Controler"]


def inp(tree, name, kind, default=None, after=None):
    s = tree.interface.new_socket(name, in_out="INPUT", socket_type=kind)
    if default is not None:
        s.default_value = default
    return s


def gi(tree, name):
    """a Group Input output socket by name"""
    n = next(n for n in tree.nodes if n.type == "GROUP_INPUT")
    return next(s for s in n.outputs if s.name == name)


def caller(tree, group):
    return [n for n in tree.nodes if n.type == "GROUP" and n.node_tree and n.node_tree.name == group]


def math(tree, op, x, y):
    n = tree.nodes.new("ShaderNodeMath")
    n.operation = op
    for s, v in zip(n.inputs, (x, y)):
        if isinstance(v, (int, float)):
            s.default_value = v
        else:
            tree.links.new(v, s)
    return n.outputs[0]


def clamp(tree, x):
    return math(tree, "MINIMUM", math(tree, "MAXIMUM", x, -MAX), MAX)


def reroute_input(tree, sock, make):
    """put make(old source) in front of an input"""
    old = sock.links[0].from_socket
    tree.links.new(make(old), sock)


# ------------------------------------------------ helper groups
def new_group(name, ins, outs):
    t = bpy.data.node_groups.new(name, "GeometryNodeTree")
    for n, k in ins:
        t.interface.new_socket(n, in_out="INPUT", socket_type=k)
    for n, k in outs:
        t.interface.new_socket(n, in_out="OUTPUT", socket_type=k)
    return t, t.nodes.new("NodeGroupInput"), t.nodes.new("NodeGroupOutput")


def sample(t, geo, attr, kind, index):
    na = t.nodes.new("GeometryNodeInputNamedAttribute")
    na.data_type = kind
    na.inputs["Name"].default_value = attr
    si = t.nodes.new("GeometryNodeSampleIndex")
    si.data_type, si.domain, si.clamp = kind, "POINT", True
    t.links.new(geo, si.inputs["Geometry"])
    t.links.new(next(s for s in na.outputs if s.name == "Attribute" and s.enabled), next(s for s in si.inputs if s.name == "Value" and s.enabled))
    t.links.new(index, si.inputs["Index"])
    return next(s for s in si.outputs if s.enabled)


def obj_geo(t, sock):
    oi = t.nodes.new("GeometryNodeObjectInfo")
    oi.transform_space = "ORIGINAL"
    t.links.new(sock, oi.inputs["Object"])
    return oi.outputs["Geometry"]


# frame -> pose: held frames share one pose
pose_t, i, o = new_group("smear53 pose at frame", [("Frame", "NodeSocketInt"), ("Track", "NodeSocketObject"), ("Bake Start", "NodeSocketInt")],
                         [("Pose", "NodeSocketInt")])
idx = math(pose_t, "MAXIMUM", math(pose_t, "SUBTRACT", i.outputs["Frame"], i.outputs["Bake Start"]), 0.0)
pose_t.links.new(sample(pose_t, obj_geo(pose_t, i.outputs["Track"]), "pose", "INT", idx), o.inputs["Pose"])

# baked space -> world, with the camera of the pose on screen
world_t, i, o = new_group("smear53 to world", [("Vector", "NodeSocketVector"), ("Track", "NodeSocketObject"), ("Pose", "NodeSocketInt")],
                          [("Vector", "NodeSocketVector")])
geo = obj_geo(world_t, i.outputs["Track"])
sep = world_t.nodes.new("ShaderNodeSeparateXYZ")
world_t.links.new(i.outputs["Vector"], sep.inputs[0])
acc = sample(world_t, geo, "cam_o", "FLOAT_VECTOR", i.outputs["Pose"])
for ax in "xyz":
    sc = world_t.nodes.new("ShaderNodeVectorMath")
    sc.operation = "SCALE"
    world_t.links.new(sample(world_t, geo, "cam_" + ax, "FLOAT_VECTOR", i.outputs["Pose"]), sc.inputs[0])
    world_t.links.new(sep.outputs[ax.upper()], sc.inputs["Scale"])
    ad = world_t.nodes.new("ShaderNodeVectorMath")
    ad.operation = "ADD"
    world_t.links.new(acc, ad.inputs[0])
    world_t.links.new(sc.outputs[0], ad.inputs[1])
    acc = ad.outputs[0]
world_t.links.new(acc, o.inputs["Vector"])

# each vertex's place along the motion, for this pose
delta_t, i, o = new_group("smear53 delta at pose", [("Geometry", "NodeSocketGeometry"), ("Aggregated", "NodeSocketObject"), ("Pose", "NodeSocketInt")],
                          [("Delta", "NodeSocketFloat")])
ds = delta_t.nodes.new("GeometryNodeAttributeDomainSize")
delta_t.links.new(i.outputs["Geometry"], ds.inputs["Geometry"])
ix = delta_t.nodes.new("GeometryNodeInputIndex")
idx = math(delta_t, "ADD", math(delta_t, "MULTIPLY", ds.outputs["Point Count"], i.outputs["Pose"]), ix.outputs[0])
delta_t.interface.new_socket("Live", in_out="OUTPUT", socket_type="NodeSocketFloat")
agg = obj_geo(delta_t, i.outputs["Aggregated"])
delta_t.links.new(sample(delta_t, agg, "delta", "FLOAT", idx), o.inputs["Delta"])
delta_t.links.new(sample(delta_t, agg, "live", "FLOAT", idx), o.inputs["Live"])


def call(tree, group, **ins):
    n = tree.nodes.new("GeometryNodeGroup")
    n.node_tree = group
    for k, v in ins.items():
        tree.links.new(v, n.inputs[k.replace("_", " ")])
    return n.outputs[0]


# ------------------------------------------------ top level: poses, deltas, new inputs
inp(top, "Track", "NodeSocketObject")
inp(top, "Bake Start", "NodeSocketInt", 1)
s = inp(top, "Smear Speed Threshold", "NodeSocketFloat", 0.0)
s.min_value = 0.0
timing = caller(top, "animationTiming")[0]
users = [l.to_socket for l in timing.outputs[0].links]
pose = call(top, pose_t, Frame=timing.outputs[0], Track=gi(top, "Track"), Bake_Start=gi(top, "Bake Start"))
for u in users:
    top.links.new(pose, u)

store = next(n for n in top.nodes if n.bl_idname == "GeometryNodeStoreNamedAttribute")
targets = [l.to_socket for l in store.outputs["Geometry"].links]
keep = top.nodes.new("GeometryNodeStoreNamedAttribute")
keep.data_type, keep.domain = "FLOAT", "POINT"
keep.inputs["Name"].default_value = "smear_delta"
top.links.new(store.outputs["Geometry"], keep.inputs["Geometry"])
found = call(top, delta_t, Geometry=store.outputs["Geometry"], Aggregated=gi(top, "Aggregated"), Pose=pose)
top.links.new(found, next(s for s in keep.inputs if s.name == "Value" and s.enabled))
live = top.nodes.new("GeometryNodeStoreNamedAttribute")
live.data_type, live.domain = "FLOAT", "POINT"
live.inputs["Name"].default_value = "smear_live"
top.links.new(keep.outputs["Geometry"], live.inputs["Geometry"])
top.links.new(found.node.outputs["Live"], next(s for s in live.inputs if s.name == "Value" and s.enabled))
for u in targets:
    top.links.new(live.outputs["Geometry"], u)


def named_delta(tree):
    na = tree.nodes.new("GeometryNodeInputNamedAttribute")
    na.data_type = "FLOAT"
    na.inputs["Name"].default_value = "smear_delta"
    return next(s for s in na.outputs if s.name == "Attribute" and s.enabled)


for tree, grp in ((top, "getFloatAttributeAtFrame"), (G["generate_multiples.001"], "getFloatAttributeAtFrame.012")):
    for n in caller(tree, grp):
        for l in list(n.outputs[0].links):
            tree.links.new(named_delta(tree), l.to_socket)
        tree.nodes.remove(n)

# the old camera correction goes: baked paths already carry the camera
fix = caller(top, "CorrectCameraPosition")[0]
src_sock = fix.inputs["Geometry"].links[0].from_socket
for l in list(fix.outputs[0].links):
    top.links.new(src_sock, l.to_socket)
top.nodes.remove(fix)
for name in ("Camera", "Camera POV"):
    top.interface.remove(next(x for x in top.interface.items_tree if x.name == name))


def thread(outer, inner_name, name, kind, source=None):
    """add an input to a group and feed it from the calling tree"""
    inner = G[inner_name]
    if not any(x.item_type == "SOCKET" and x.in_out == "INPUT" and x.name == name for x in inner.interface.items_tree):
        inp(inner, name, kind)
    for n in caller(outer, inner_name):
        outer.links.new(source or gi(outer, name), n.inputs[name])


# speed: the larger of the step to the next pose and the span from the previous pose to the next, so the jump out of a
# held drawing counts.  ("near" below picks the next pose, not this one; every style is tuned to that, so it stays)
SP = G["getSpeed"]
fwd = caller(SP, "displaceAndClamp")[0]
rng = next(l.to_node for l in fwd.outputs[0].links)
far = next(l.to_node for l in rng.outputs[0].links)
near = next(n for n in SP.nodes if n.bl_idname == "GeometryNodeSampleIndex" and n.data_type == "FLOAT_VECTOR" and n is not far)
twins = {}
for n in (fwd, rng, far):
    c = SP.nodes.new(n.bl_idname)
    if n.type == "GROUP":
        c.node_tree = n.node_tree
    else:
        c.data_type, c.domain, c.clamp = n.data_type, n.domain, n.clamp
    twins[n] = c
    for i, s in enumerate(n.inputs):
        if s.is_linked:
            src_node = s.links[0].from_node
            SP.links.new(twins[src_node].outputs[0] if src_node in twins else s.links[0].from_socket, c.inputs[i])
        elif s.enabled and hasattr(s, "default_value"):
            c.inputs[i].default_value = s.default_value
next(s for s in twins[fwd].inputs if s.name == "offset").default_value = -1
gap = SP.nodes.new("ShaderNodeVectorMath")
gap.operation = "DISTANCE"
on = lambda n: next(s for s in n.outputs if s.enabled)
SP.links.new(on(near), gap.inputs[0])
SP.links.new(on(twins[far]), gap.inputs[1])
end = next(n for n in SP.nodes if n.type == "GROUP_OUTPUT")
reroute_input(SP, end.inputs[0], lambda q: math(SP, "MAXIMUM", q, gap.outputs["Value"]))

# ------------------------------------------------ elongated
E, EA = G["Elongated In-Between"], G["applyDeltas - elongated"]
thread(top, E.name, "Track", "NodeSocketObject")
thread(E, EA.name, "Track", "NodeSocketObject")
thread(top, E.name, "Smear Speed Threshold", "NodeSocketFloat")
SF = G["speedFactor"]
thread(E, SF.name, "Smear Speed Threshold", "NodeSocketFloat")
sp = caller(SF, "getSpeed")[0]
for l in list(sp.outputs[0].links):
    t = l.to_socket
    SF.links.new(math(SF, "MAXIMUM", math(SF, "SUBTRACT", sp.outputs[0], gi(SF, "Smear Speed Threshold")), 0.0), t)
sp_ = next(n for n in EA.nodes if n.bl_idname == "GeometryNodeSetPosition" and any(l.to_node.type == "GROUP_OUTPUT" for l in n.outputs[0].links))
reroute_input(EA, sp_.inputs["Position"], lambda q: call(EA, world_t, Vector=q, Track=gi(EA, "Track"), Pose=gi(EA, "Frame")))
add = next(n for n in EA.nodes if n.type == "MATH" and n.operation == "ADD" and n.inputs[0].is_linked and n.inputs[0].links[0].from_socket.name == "Deltas")
reroute_input(EA, add.inputs[0], lambda q: clamp(EA, q))

# ------------------------------------------------ motion lines
ML, MA = G["Motion Lines"], G["applyDeltas - motionLines"]
thread(top, ML.name, "Track", "NodeSocketObject")
thread(ML, MA.name, "Track", "NodeSocketObject")
sp_ = next(n for n in MA.nodes if n.bl_idname == "GeometryNodeSetPosition")
frame_sock = next(s for n in MA.nodes if n.type == "GROUP_INPUT" for s in n.outputs if s.name == "Frame")
reroute_input(MA, sp_.inputs["Position"], lambda q: call(MA, world_t, Vector=q, Track=gi(MA, "Track"), Pose=frame_sock))
add = next(n for n in MA.nodes if n.type == "MATH" and n.operation == "ADD" and n.inputs[0].is_linked and n.inputs[0].links[0].from_socket.name == "Frame")
reroute_input(MA, add.inputs[1], lambda q: clamp(MA, q))

# ------------------------------------------------ multiples
MU, GM = G["Multiple In-Betweens"], G["generate_multiples.001"]
thread(top, MU.name, "Track", "NodeSocketObject")
thread(top, MU.name, "Pose", "NodeSocketInt", pose)
thread(MU, GM.name, "Track", "NodeSocketObject")
thread(MU, GM.name, "Pose", "NodeSocketInt")
for tree in (MU, GM):
    for n in [n for n in tree.nodes if n.bl_idname == "GeometryNodeInputSceneTime"]:
        for l in [l for s in n.outputs for l in s.links]:
            tree.links.new(gi(tree, "Pose"), l.to_socket)
        tree.nodes.remove(n)
q_node = caller(GM, "catmullRomInterp.012")[0]
to = [l.to_socket for l in q_node.outputs[0].links]
for t in to:
    GM.links.new(call(GM, world_t, Vector=q_node.outputs[0], Track=gi(GM, "Track"), Pose=gi(GM, "Pose")), t)
add = next(n for n in GM.nodes if n.type == "MATH" and n.operation == "ADD" and n.inputs[1].is_linked and n.inputs[1].links[0].from_socket.name == "Pose")
reroute_input(GM, add.inputs[0], lambda q: clamp(GM, q))

# ------------------------------------------------ ghosts and lines obey the manual weights; ghosts can use see-through materials
s = inp(top, "Ghost Slots", "NodeSocketInt", 0)
s.min_value = 0
pick = top.nodes.new("GeometryNodeSwitch")
pick.input_type = "FLOAT"
top.links.new(gi(top, "Manual Weights"), pick.inputs["Switch"])
pick.inputs["False"].default_value = 1.0
top.links.new(gi(top, "Manual Weights Group"), pick.inputs["True"])
weight = pick.outputs[0]
thread(top, MU.name, "Weight", "NodeSocketFloat", weight)
thread(MU, GM.name, "Weight", "NodeSocketFloat")
thread(top, ML.name, "Weight", "NodeSocketFloat", weight)
thread(ML, MA.name, "Weight", "NodeSocketFloat")
thread(top, MU.name, "Ghost Slots", "NodeSocketInt")
alpha = next(n for n in GM.nodes if n.bl_idname == "GeometryNodeStoreNamedAttribute" and n.inputs["Name"].default_value == "alpha")
reroute_input(GM, next(s for s in alpha.inputs if s.name == "Value" and s.enabled), lambda q: math(GM, "MULTIPLY", q, gi(GM, "Weight")))
inp(top, "Whole Ghosts", "NodeSocketBool", False)
thread(top, MU.name, "Whole Ghosts", "NodeSocketBool")
thread(MU, GM.name, "Whole Ghosts", "NodeSocketBool")


def attr(tree, name, kind="FLOAT"):
    n = tree.nodes.new("GeometryNodeInputNamedAttribute")
    n.data_type = kind
    n.inputs["Name"].default_value = name
    return next(s for s in n.outputs if s.name == "Attribute" and s.enabled)


# whole ghosts: the full limb, each copy fainter than the one before; the original shows only the part that trails
fall = math(GM, "SUBTRACT", 1.0, math(GM, "DIVIDE", math(GM, "SUBTRACT", attr(GM, "duplicate_index", "INT"), 1.0), gi(GM, "Amount")))
solid = math(GM, "MULTIPLY", math(GM, "MULTIPLY", fall, gi(GM, "Opacity")), math(GM, "MINIMUM", 1.0, math(GM, "MULTIPLY", gi(GM, "Weight"), 3.0)))
moving = math(GM, "MULTIPLY", attr(GM, "smear_live"), math(GM, "MINIMUM", 1.0, math(GM, "MULTIPLY", attr(GM, "speed"), 8.0)))
solid = math(GM, "MINIMUM", 1.0, math(GM, "MULTIPLY", solid, moving))


def whole(q):
    n = GM.nodes.new("GeometryNodeSwitch")
    n.input_type = "FLOAT"
    GM.links.new(gi(GM, "Whole Ghosts"), n.inputs["Switch"])
    GM.links.new(q, n.inputs["False"])
    GM.links.new(solid, n.inputs["True"])
    return n.outputs[0]


reroute_input(GM, next(s for s in alpha.inputs if s.name == "Value" and s.enabled), whole)
fast = next(n for n in MA.nodes if n.type == "COMPARE" and n.operation == "GREATER_EQUAL")
reroute_input(MA, next(s for s in fast.inputs if s.name == "A" and s.enabled),
              lambda q: math(MA, "SUBTRACT", q, math(MA, "LESS_THAN", gi(MA, "Weight"), 0.01)))
sw = next(n for n in MU.nodes if n.type == "SWITCH" and n.input_type == "GEOMETRY")
smi = MU.nodes.new("GeometryNodeSetMaterialIndex")
MU.links.new(sw.inputs["True"].links[0].from_socket, smi.inputs["Geometry"])
MU.links.new(math(MU, "ADD", MU.nodes.new("GeometryNodeInputMaterialIndex").outputs[0], gi(MU, "Ghost Slots")), smi.inputs["Material Index"])
# points nobody can see only cost time
dele = MU.nodes.new("GeometryNodeDeleteGeometry")
dele.domain = "FACE"
na = MU.nodes.new("GeometryNodeInputNamedAttribute")
na.data_type = "FLOAT"
na.inputs["Name"].default_value = "alpha"
MU.links.new(smi.outputs[0], dele.inputs["Geometry"])
MU.links.new(math(MU, "LESS_THAN", next(s for s in na.outputs if s.name == "Attribute" and s.enabled), 0.004), dele.inputs["Selection"])
MU.links.new(dele.outputs[0], sw.inputs["True"])

# stray viewer left in the noise group
for n in [n for n in G["smoothedVoronoiNoise"].nodes if n.type == "VIEWER"]:
    G["smoothedVoronoiNoise"].nodes.remove(n)

# ------------------------------------------------ lighter: 1.4.0
# 1. only what can show is copied.  Copies find their path by a stored index, so points may go before copying
def store_attr(tree, geo, name, kind, value):
    n = tree.nodes.new("GeometryNodeStoreNamedAttribute")
    n.data_type, n.domain = kind, "POINT"
    n.inputs["Name"].default_value = name
    tree.links.new(geo, n.inputs["Geometry"])
    tree.links.new(value, next(s for s in n.inputs if s.name == "Value" and s.enabled))
    return n.outputs["Geometry"]


def drop(tree, geo, chosen, domain):
    n = tree.nodes.new("GeometryNodeDeleteGeometry")
    n.domain = domain
    tree.links.new(geo, n.inputs["Geometry"])
    tree.links.new(chosen, n.inputs["Selection"])
    return n.outputs["Geometry"]


for name, kind, default in (("Use Mask", "NodeSocketBool", False), ("Mask Group", "NodeSocketFloat", 1.0),
                            ("Mask Threshold", "NodeSocketFloat", 0.5), ("Mask Invert", "NodeSocketBool", False)):
    inp(top, name, kind, default)
    thread(top, MU.name, name, kind)
    thread(MU, GM.name, name, kind)
first = next(n for n in GM.nodes if n.bl_idname == "GeometryNodeStoreNamedAttribute" and n.inputs["Name"].default_value == "speed")
inst = next(n for n in GM.nodes if n.bl_idname == "GeometryNodeGeometryToInstance")
geo = store_attr(GM, first.outputs["Geometry"], "smear_id", "INT", GM.nodes.new("GeometryNodeInputIndex").outputs[0])
# skin a Mask modifier hides later: it keeps points above the threshold, or below when inverted
above = math(GM, "GREATER_THAN", gi(GM, "Mask Group"), gi(GM, "Mask Threshold"))
hidden = math(GM, "ABSOLUTE", math(GM, "SUBTRACT", math(GM, "SUBTRACT", 1.0, above), gi(GM, "Mask Invert")), 0.0)
geo = drop(GM, geo, math(GM, "MULTIPLY", hidden, gi(GM, "Use Mask")), "POINT")
# faces that would be fully see-through in every copy
side = math(GM, "MULTIPLY", attr(GM, "smear_delta"), math(GM, "SUBTRACT", 1.0, math(GM, "MULTIPLY", gi(GM, "Past"), 2.0)))
part = GM.nodes.new("GeometryNodeSwitch")
part.input_type = "FLOAT"
GM.links.new(gi(GM, "Whole Ghosts"), part.inputs["Switch"])
GM.links.new(math(GM, "MAXIMUM", side, 0.0), part.inputs["False"])
part.inputs["True"].default_value = 1.0
shown = math(GM, "MULTIPLY", math(GM, "MULTIPLY", gi(GM, "Weight"), attr(GM, "smear_live")), part.outputs[0])
geo = drop(GM, geo, math(GM, "LESS_THAN", shown, 1e-7), "FACE")
for l in list(inst.inputs["Geometry"].links):       # this input takes several wires, so the old one has to go
    GM.links.remove(l)
GM.links.new(geo, inst.inputs["Geometry"])
CM = G["catmullParametersAggregated_multiples.001"]
ids = next(n for n in CM.nodes if n.type == "MATH" and n.operation == "SUBTRACT" and n.inputs[0].is_linked and n.inputs[0].links[0].from_node.bl_idname == "GeometryNodeSampleIndex")
for l in list(ids.outputs[0].links):
    CM.links.new(attr(CM, "smear_id", "INT"), l.to_socket)

# ghosts skip the subdivision, but sit where the subdivided surface would: Catmull-Clark limit positions for quads,
# ((n - 3) * point + 4 * mean of face centres + 4 * mean of edge centres) / (n + 5), n faces around the point
for name, kind, default in (("Follow Subdivision", "NodeSocketBool", False), ("Shell Outer", "NodeSocketFloat", 0.0), ("Shell Inner", "NodeSocketFloat", 0.0)):
    inp(top, name, kind, default)
    thread(top, MU.name, name, kind)
    thread(MU, GM.name, name, kind)


def vec(tree, op, a, b=None, scale=None):
    n = tree.nodes.new("ShaderNodeVectorMath")
    n.operation = op
    tree.links.new(a, n.inputs[0])
    if b is not None:
        tree.links.new(b, n.inputs[1])
    if scale is not None:
        if isinstance(scale, float):
            n.inputs["Scale"].default_value = scale
        else:
            tree.links.new(scale, n.inputs["Scale"])
    return n.outputs[0]


def on_domain(tree, value, domain):
    n = tree.nodes.new("GeometryNodeFieldOnDomain")
    n.data_type, n.domain = "FLOAT_VECTOR", domain
    tree.links.new(value, next(s for s in n.inputs if s.enabled))
    return next(s for s in n.outputs if s.enabled)


end = next(n for n in GM.nodes if n.type == "GROUP_OUTPUT")
pos = GM.nodes.new("GeometryNodeInputPosition").outputs[0]
around = GM.nodes.new("GeometryNodeInputMeshVertexNeighbors").outputs["Face Count"]
edges = GM.nodes.new("GeometryNodeInputMeshVertexNeighbors").outputs["Vertex Count"]
total = vec(GM, "ADD", vec(GM, "ADD", vec(GM, "SCALE", on_domain(GM, pos, "FACE"), scale=4.0), vec(GM, "SCALE", on_domain(GM, pos, "EDGE"), scale=4.0)),
            vec(GM, "SCALE", pos, scale=math(GM, "SUBTRACT", around, 3.0)))
limit = vec(GM, "SCALE", total, scale=math(GM, "DIVIDE", 1.0, math(GM, "ADD", around, 5.0)))
settle = GM.nodes.new("GeometryNodeSetPosition")
GM.links.new(end.inputs[0].links[0].from_socket, settle.inputs["Geometry"])
same = math(GM, "COMPARE", around, edges)
same.node.inputs[2].default_value = 0.1
inside = math(GM, "MULTIPLY", same, math(GM, "GREATER_THAN", around, 2.5))      # not on an open border
GM.links.new(math(GM, "MULTIPLY", inside, gi(GM, "Follow Subdivision")), settle.inputs["Selection"])
GM.links.new(limit, settle.inputs["Position"])
# a Solidify further down (a sock's thickness) becomes an inner and an outer copy
shells = GM.nodes.new("GeometryNodeJoinGeometry")
for name in ("Shell Outer", "Shell Inner"):
    move = GM.nodes.new("GeometryNodeSetPosition")
    GM.links.new(settle.outputs[0], move.inputs["Geometry"])
    GM.links.new(vec(GM, "SCALE", GM.nodes.new("GeometryNodeInputNormal").outputs["Normal"], scale=gi(GM, name)), move.inputs["Offset"])
    GM.links.new(move.outputs[0], shells.inputs[0])
thick = GM.nodes.new("GeometryNodeSwitch")
thick.input_type = "GEOMETRY"
GM.links.new(math(GM, "GREATER_THAN", math(GM, "ABSOLUTE", math(GM, "SUBTRACT", gi(GM, "Shell Outer"), gi(GM, "Shell Inner")), 0.0), 1e-7), thick.inputs["Switch"])
GM.links.new(settle.outputs[0], thick.inputs["False"])
GM.links.new(shells.outputs[0], thick.inputs["True"])
GM.links.new(thick.outputs[0], end.inputs[0])

# 2. a streak is a hair wide: eight sides, not thirty-two
circle = next(n for n in MA.nodes if n.bl_idname == "GeometryNodeCurvePrimitiveCircle")
circle.inputs["Resolution"].default_value = 8

# 3. ghosts and streaks leave as instances: subdivision, thickness and outline further down the stack pass over them
join = caller(top, MU.name)[0].outputs[0].links[0].to_node          # original, streaks and ghosts meet here
back = caller(top, "cancelTransform")[0]
near = back.inputs["Geometry"].links[0].from_node                   # stretched original and streaks meet here
streaks, ghosts = caller(top, ML.name)[0], caller(top, MU.name)[0]
assert near == join or near.bl_idname == "GeometryNodeJoinGeometry"
for src_, home in ((streaks, near), (ghosts, join)):
    l, = [l for s in src_.outputs for l in s.links]
    assert l.to_node == home                                        # nodes compare with ==, never with "is"
    geo = l.from_socket
    top.links.remove(l)
    if home != join:                                                # streaks need the same move back to the object's space
        c = top.nodes.new("GeometryNodeGroup")
        c.node_tree = back.node_tree
        top.links.new(back.inputs["Object"].links[0].from_socket, c.inputs["Object"])
        top.links.new(geo, c.inputs["Geometry"])
        geo = c.outputs[0]
    n = top.nodes.new("GeometryNodeGeometryToInstance")
    top.links.new(geo, n.inputs[0])
    top.links.new(n.outputs[0], join.inputs[0])

top.name = "SMEAR 5.3.3"
for g in bpy.data.node_groups:
    bad = [l for l in g.links if not l.is_valid]
    und = [n.name for n in g.nodes if n.bl_idname == "NodeUndefined"]
    if bad or und:
        print("LOG BAD", g.name, len(bad), und)
bpy.data.libraries.write(out, {top, bpy.data.materials["Delta_Visualization"], bpy.data.materials["MultipleTransparency"]}, fake_user=True, compress=True)
print("LOG wrote", out, [x.name for x in top.interface.items_tree if x.item_type == "SOCKET"][-5:])
