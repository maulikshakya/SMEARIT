# SPDX-License-Identifier: CECILL-2.1
# Added 2026-12 to the Blender 5.3 copy of SMEAR: ready-made styles, see-through ghosts, a line material

import bpy

from . import bake

GHOST = " (ghost)"
TWIN = " (slot %d)"
OFF = {"Activate Elongated": False, "Activate Multiples": False, "Activate Lines": False}
STRETCH = {"Activate Elongated": True, "Smear Past Length": 1.0, "Smear Future Length": 0.0, "Weight by Speed": False,
           "Add Noise Pattern": False}
GHOSTS = {"Activate Multiples": True, "# Past Multiples": 3, "# Future Multiples": 0, "Past Displacement": 1.0,
          "Future Displacement": 1.0, "Past Opacity Factor": 1.6, "Future Opacity Factor": 1.6, "Overlap": False, "Whole Ghosts": False,
          "Multiple Speed Threshold": 0.05}
LINES = {"Activate Lines": True, "Lines Length": 2.0, "Lines Past Length": 1.0, "Lines Future Length": 0.0, "Lines Offset": 0.0,
         "Probability": 0.02, "Lines Speed threshold": 0.05, "Radius": 0.004, "Radius slope": 0.1}

# name, what it looks like, settings.  Smear Length is left alone: it is yours, and may be keyed per shot
STYLES = (
    ("Off", "No smear", {}),
    ("Trailing stretch", "The back edge drags behind the movement", STRETCH),
    ("Leading stretch", "The front edge reaches ahead of the movement", {**STRETCH, "Smear Past Length": 0.0, "Smear Future Length": 1.0}),
    ("Stretch both ways", "Drags behind and reaches ahead", {**STRETCH, "Smear Future Length": 1.0}),
    ("Speed stretch", "The faster a part moves, the longer it gets",
     {**STRETCH, "Weight by Speed": True, "Speed Factor": 6.0, "Smear Speed Threshold": 0.05}),
    ("Ragged stretch", "A broken, brushy trailing edge",
     {**STRETCH, "Smear Past Length": 1.6, "Add Noise Pattern": True, "Noise Scale": 30.0}),
    ("Ghost trail", "Three fading copies close behind", GHOSTS),
    ("Long echo", "Five copies spread over the last drawings", {**GHOSTS, "# Past Multiples": 5, "Past Displacement": 2.5}),
    ("Ghosts both sides", "Copies behind and ahead", {**GHOSTS, "# Future Multiples": 3}),
    ("Limb ghosts", "Two copies of the whole arm, leg and shoe",
     {**GHOSTS, "Whole Ghosts": True, "# Past Multiples": 2, "Past Opacity Factor": 0.6}),
    ("Limb blur", "Many faint copies, close to a motion blur",
     {**GHOSTS, "Whole Ghosts": True, "# Past Multiples": 12, "Past Opacity Factor": 0.22}),
    ("Motion lines", "Thin streaks along the path", LINES),
    ("Stretch and lines", "Trailing stretch with streaks", {**STRETCH, **LINES}),
    ("Everything", "Trailing stretch, ghosts and streaks", {**STRETCH, **GHOSTS, **LINES}),
)


def see_through(mat):
    """a copy of a material that fades with the ghost's own opacity"""
    name = mat.name + GHOST
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = mat.copy()
    m.name = name
    m.surface_render_method = "DITHERED"
    if not m.node_tree:
        return m
    nt = m.node_tree
    # an inverted-hull outline would show through as a black limb, so ghosts have none
    hull = mat.use_backface_culling or "outline" in mat.name.lower()
    for out in [n for n in nt.nodes if n.type == "OUTPUT_MATERIAL" and n.inputs["Surface"].is_linked]:
        old = out.inputs["Surface"].links[0].from_socket
        a = nt.nodes.new("ShaderNodeAttribute")
        a.attribute_name = "alpha"
        mix = nt.nodes.new("ShaderNodeMixShader")
        clear = nt.nodes.new("ShaderNodeBsdfTransparent")
        ray = nt.nodes.new("ShaderNodeLightPath")               # and ghosts cast no shadow
        seen = nt.nodes.new("ShaderNodeMath")
        seen.operation = "SUBTRACT"
        nt.links.new(a.outputs["Fac"], seen.inputs[0])
        nt.links.new(ray.outputs["Is Shadow Ray"], seen.inputs[1])
        seen.use_clamp = True
        if hull:
            mix.inputs[0].default_value = 0.0
        else:
            nt.links.new(seen.outputs[0], mix.inputs[0])
        nt.links.new(clear.outputs[0], mix.inputs[1])
        nt.links.new(old, mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
    return m


def separate_slots(obj):
    """joining geometry merges slots that hold the same material and shifts all after them, which would, for one, give an
    outline the next material's colour: so a repeat gets a copy of its own"""
    seen = set()
    for i, s in enumerate(obj.material_slots):
        m = s.material
        if m is None:
            continue
        if m in seen:
            twin = bpy.data.materials.get(m.name + TWIN % (i + 1))
            if twin is None:
                twin = m.copy()
                twin.name = m.name + TWIN % (i + 1)
                twin["smear53_twin_of"] = m.name
            s.material = m = twin
        seen.add(m)


def ghost_slots(obj):
    """after the mesh's own materials, the same again see-through; ghosts use the second set"""
    mats = obj.data.materials
    own = [s.material for s in obj.material_slots if not (s.material and s.material.name.endswith(GHOST))]
    n = len(own)
    if n and len(mats) == n:
        for m in own:
            mats.append(see_through(m) if m else None)
    return n


def line_material():
    m = bpy.data.materials.get("SMEAR Line")
    if m is None:
        m = bpy.data.materials.new("SMEAR Line")
        nt = m.node_tree
        nt.nodes.clear()
        e, out = nt.nodes.new("ShaderNodeEmission"), nt.nodes.new("ShaderNodeOutputMaterial")
        e.inputs["Color"].default_value = (0.86, 0.76, 0.86, 1.0)
        nt.links.new(e.outputs[0], out.inputs["Surface"])
    return m


def use(obj, name):
    mod = bake.refresh(obj)
    values = {**OFF, **next(v for n, _, v in STYLES if n == name)}
    if values["Activate Multiples"] or values["Activate Lines"]:
        separate_slots(obj)
    if values["Activate Multiples"]:
        bake.field(mod, "Ghost Slots").value = ghost_slots(obj)
    if values["Activate Lines"] and not bake.field(mod, "Line Material").value:
        bake.field(mod, "Line Material").value = line_material()
    for k, v in values.items():
        bake.field(mod, k).value = v
    obj.update_tag()


def remove_slots(obj):
    """take the see-through set and the copies away again"""
    mats = obj.data.materials
    while len(mats) and mats[-1] and mats[-1].name.endswith(GHOST):
        m = mats.pop(index=len(mats) - 1)
        if m.users == 0:
            bpy.data.materials.remove(m)
    for s in obj.material_slots:
        m = s.material
        own = bpy.data.materials.get(m.get("smear53_twin_of", "")) if m else None
        if own:
            s.material = own
            if m.users == 0:
                bpy.data.materials.remove(m)
