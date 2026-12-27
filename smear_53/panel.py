# SPDX-FileCopyrightText: 2024 Jean Basset <jean.basset@inria.fr>
# SPDX-License-Identifier: CECILL-2.1
# Modified 2026-12 for Blender 5.3

import bpy
from bpy.props import BoolProperty, IntProperty, PointerProperty, StringProperty

from . import bake, styles


def meshes(context):
    objs = [o for o in context.selected_objects if o.type == "MESH"]
    a = context.active_object
    return objs or ([a] if a and a.type == "MESH" else [])


class SmearSettings(bpy.types.PropertyGroup):
    full_body: BoolProperty(name="Ignore Skeleton", description="Smear along the motion of the whole object, not limb by limb")
    discard: StringProperty(name="Bones", description="Bones to prune, separated by commas. Their children move with them")
    window: IntProperty(name="Smoothing", description="Poses on each side used to calm the effect", default=2, min=0, max=10)
    relative: BoolProperty(name="Relative to Camera", default=True,
                           description="Measure motion as the camera sees it, so a camera that follows does not smear the whole body")
    keep_planted: BoolProperty(name="Keep Planted Feet Sharp", default=True,
                               description="With Relative to Camera: no smear on whatever stands still on the ground")
    skip_held: BoolProperty(name="No Smear on Held Drawings", default=True,
                            description="Smear only drawings shown for a single frame; a smear that stays on screen looks like a deformed limb")
    max_hold: IntProperty(name="Longest Hold", default=4, min=1, max=24,
                          description="Up to this many identical frames count as one held drawing; longer is standing still. 1 turns it off")
    cuts: BoolProperty(name="Stop at Camera Cuts", default=True, description="No smear reaches across a camera marker")


class SMEAR53_OT_bake(bpy.types.Operator):
    bl_idname = "object.smear53_bake"
    bl_label = "Bake Smears"
    bl_description = "Record the motion of the selected meshes and add the smear modifier"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and bool(meshes(context))

    def execute(self, context):
        s = context.scene.smear53
        names = {n.strip() for n in s.discard.split(",") if n.strip()}
        discard = set()
        for o in meshes(context):
            arm = bake.armature_of(o)
            for n in names if arm else ():
                if n in arm.data.bones:
                    discard |= {c.name for c in arm.data.bones[n].children_recursive}
        try:
            done = bake.bake(context, meshes(context), relative=s.relative, keep_planted=s.keep_planted, skip_held=s.skip_held, max_hold=s.max_hold, window=s.window,
                             full_body=s.full_body, discard=discard, cuts=s.cuts)
        except RuntimeError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        self.report({"INFO"}, "Baked %d mesh%s" % (len(done), "" if len(done) == 1 else "es"))
        return {"FINISHED"}


class SMEAR53_OT_unbake(bpy.types.Operator):
    bl_idname = "object.smear53_unbake"
    bl_label = "Unbake Smears"
    bl_description = "Remove the smear modifier and its recorded motion from the selected meshes"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        return any(bake.modifier(o) for o in meshes(context))

    def execute(self, context):
        n = 0
        for o in meshes(context):
            if bake.unbake(o):
                styles.remove_slots(o)
                n += 1
        self.report({"INFO"}, "Removed from %d" % n)
        return {"FINISHED"}


class SMEAR53_OT_copy(bpy.types.Operator):
    bl_idname = "object.smear53_copy_settings"
    bl_label = "Copy Settings to Selected"
    bl_description = "Give the other selected baked meshes the active mesh's smear settings"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        a = context.active_object
        return a and a.type == "MESH" and bake.modifier(a) and len(meshes(context)) > 1

    def execute(self, context):
        src = bake.modifier(context.active_object)
        for o in meshes(context):
            m = bake.modifier(o)
            if m and m is not src:
                for cls in EFFECTS:
                    for name in (cls.toggle, *cls.fields):
                        a, b = bake.field(src, name), bake.field(m, name)
                        b.value = a.value
                        if hasattr(a, "attribute_name"):
                            b.type, b.attribute_name = a.type, a.attribute_name
        return {"FINISHED"}


class SMEAR53_OT_style(bpy.types.Operator):
    bl_idname = "object.smear53_style"
    bl_label = "Use Style"
    bl_description = "Give the selected baked meshes this smear style. Smear Length stays as you set it"
    bl_options = {"UNDO"}

    style: StringProperty(options={"HIDDEN"})

    @classmethod
    def description(cls, context, props):
        return next((d for n, d, _ in styles.STYLES if n == props.style), cls.bl_description)

    @classmethod
    def poll(cls, context):
        return any(bake.modifier(o) for o in meshes(context))

    def execute(self, context):
        if self.style not in {n for n, _, _ in styles.STYLES}:
            self.report({"ERROR"}, "no style called %r" % self.style)
            return {"CANCELLED"}
        for o in meshes(context):
            if bake.modifier(o):
                styles.use(o, self.style)
        return {"FINISHED"}


class Base:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "SMEAR"


class VIEW3D_PT_smear53(Base, bpy.types.Panel):
    bl_label = "Smear frame generation"

    def draw(self, context):
        s, col = context.scene.smear53, self.layout.column()
        objs = meshes(context)
        col.label(text="Selected: %s" % (objs[0].name if len(objs) == 1 else "%d meshes" % len(objs)) if objs else "Select animated meshes")
        for p in ("relative", "keep_planted", "cuts", "skip_held", "max_hold", "window", "full_body", "discard"):
            col.prop(s, p)
        col.separator()
        col.operator(SMEAR53_OT_bake.bl_idname)
        col.operator(SMEAR53_OT_unbake.bl_idname)
        col.operator(SMEAR53_OT_copy.bl_idname)


class VIEW3D_PT_smear53_styles(Base, bpy.types.Panel):
    bl_label = "Styles"

    @classmethod
    def poll(cls, context):
        return any(bake.modifier(o) for o in meshes(context))

    def draw(self, context):
        grid = self.layout.grid_flow(columns=2, even_columns=True, align=True)
        for name, _, _ in styles.STYLES:
            grid.operator(SMEAR53_OT_style.bl_idname, text=name).style = name


class Effect(Base):
    fields = ()

    @classmethod
    def poll(cls, context):
        a = context.active_object
        return bool(a and a.type == "MESH" and bake.modifier(a))

    def draw_header(self, context):
        self.layout.prop(bake.field(bake.modifier(context.active_object), self.toggle), "value", text="")

    def draw(self, context):
        mod = bake.modifier(context.active_object)
        col = self.layout.column()
        col.active = bool(bake.field(mod, self.toggle).value)
        for name in self.fields:
            f = bake.field(mod, name)
            if name == "Manual Weights Group":
                col.prop_search(f, "attribute_name", context.active_object, "vertex_groups", text="Group")
            else:
                col.prop(f, "value", text=name)


class VIEW3D_PT_smear53_elongated(Effect, bpy.types.Panel):
    bl_label = "Elongated In-Betweens"
    toggle = "Activate Elongated"
    fields = ("Smear Length", "Smear Past Length", "Smear Future Length", "Weight by Speed", "Speed Factor", "Smear Speed Threshold",
              "Add Noise Pattern", "Noise Scale", "Manual Weights", "Manual Weights Group")


class VIEW3D_PT_smear53_multiples(Effect, bpy.types.Panel):
    bl_label = "Multiple In-Betweens"
    toggle = "Activate Multiples"
    fields = ("# Future Multiples", "# Past Multiples", "Future Opacity Factor", "Past Opacity Factor", "Future Displacement",
              "Past Displacement", "Overlap", "Number of Overlap", "Multiple Speed Threshold", "Whole Ghosts")


class VIEW3D_PT_smear53_lines(Effect, bpy.types.Panel):
    bl_label = "Motion Lines"
    toggle = "Activate Lines"
    fields = ("Lines Length", "Lines Past Length", "Lines Future Length", "Lines Offset", "Seed", "Probability",
              "Lines Speed threshold", "Radius", "Radius slope", "Line Material")


EFFECTS = (VIEW3D_PT_smear53_elongated, VIEW3D_PT_smear53_multiples, VIEW3D_PT_smear53_lines)
CLASSES = (SmearSettings, SMEAR53_OT_bake, SMEAR53_OT_unbake, SMEAR53_OT_copy, SMEAR53_OT_style, VIEW3D_PT_smear53, VIEW3D_PT_smear53_styles, *EFFECTS)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.smear53 = PointerProperty(type=SmearSettings)


def unregister():
    del bpy.types.Scene.smear53
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
