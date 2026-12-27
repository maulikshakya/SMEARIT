# SMEAR for Blender 5.3 (unofficial)

A modified copy of [SMEAR](https://github.com/MoStyle/SMEAR) 1.1.8 (commit 0dba837), the smear-frame add-on by
Jean Basset, Pierre Bénard and Pascal Barla (Inria, MoStyle project). This is **not** the official add-on: for Blender 4.2
use the original. Please cite their paper, [SMEAR: Stylized Motion Exaggeration with ARt-direction](https://hal.science/hal-04576817v1/document), SIGGRAPH 2024.

Tested with Blender 5.3.1 (as shipped in Angelo) on Windows.

![Styles](images/styles.gif)

## Install

Download `smear_53-1.4.0.zip` from this fork's Releases page, then Edit > Preferences > Add-ons > arrow menu > Install from Disk.

## What changed

- Works on Blender 5.3: modifier inputs are read and keyed the new way. Every setting can be keyframed.
- Motion is stored per drawing, not per frame: held frames share one, so stepped animation bakes without gaps or broken points.
- Relative to Camera: motion is measured as the camera sees it, so a camera that follows a runner does not smear the whole runner.
- Keep Planted Feet Sharp: no smear on what stands still on the ground.
- No Smear on Held Drawings: only drawings shown for one frame smear.
- Stop at Camera Cuts: no smear reaches across a camera marker.
- The modifier sits after the armature and before mask, solidify and subdivision, and paths are measured there, so those no longer break it.
- Speed counts arriving at a pose as well as leaving it. New: Smear Speed Threshold.
- Where limbs meet, a limb is scaled by the thinnest one, so a long foot no longer switches off the ankle; values never pass 1.
- Several meshes bake in one go; settings can be copied between them. Node file 21 MB -> 0.2 MB.

- Styles: fourteen ready-made looks, one click each (`styles.py`).
- Ghosts are see-through in the object's own colours, without outline or shadow, and follow the manual weights, as do the lines.
  Whole Ghosts shows the full limb; the original shows only the part that trails.
- Repeated materials on a mesh get a copy each while ghosts or lines are on, because Blender merges them otherwise. Unbake restores them.

- Lighter (1.4.0): ghosts and lines leave the modifier as instances, so subdivision, thickness and outline no longer multiply them.
  Ghosts are placed where the subdivided surface would be, parts that cannot show are dropped before copying, and lines have 8 sides, not 32.

## Use

Object Mode, select the meshes, sidebar (N) > SMEAR > Bake Smears. Then switch on an effect in the panels below.
For shoes and other rigid pieces tick Ignore Skeleton. For a trailing smear: Past Length 1, Future Length 0.
Bake again after changing the animation, the camera or its markers. Unbake removes everything it added.

## Limits

- Meshes only. A modifier above the smear that changes the number of points (array, generated geometry) is not supported.
- A smear reaches at most 6 drawings.
- Limb blur draws twelve copies and is still the heaviest style. Lower # Past Multiples if you need more speed.
- Ghosts and lines are instances: to turn them into real geometry use Object > Apply > Visual Geometry to Mesh, not Apply Modifier.
- Of the modifiers after the smear, ghosts follow one Mask (by vertex group), one Solidify and Catmull-Clark subdivision. Others do not reach them.
  Changed one of those? Click the style again.
- Baked with an older version? Click a style, or press Bake Smears again.
- "Speed" is the larger of the step to the next drawing and the span from the previous drawing to the next, so it reads up to
  twice the plain step. The styles are tuned to that.

## Only on some frames

Every setting can be keyframed. In N > SMEAR, right-click an effect's checkbox > Insert Keyframe: on where the smear
starts, off after it ends. Keyed values win over the Styles buttons. A smear shows only on fast drawings held for one frame.

## Development

    blender --background --factory-startup --python-exit-code 1 --python tests/test_small_scene.py
    git show 0dba837:smear_frames_nodes.blend > original.blend
    blender --background --factory-startup --disable-autoexec --python tools/make_nodes.py -- original.blend smear_53/smear_nodes_53.blend
    blender --command extension build --source-dir smear_53

The node file is generated from the original by `tools/make_nodes.py`.

## Licence

As the original: see [LICENSE.md](LICENSE.md) (CeCILL 2.1, in the file headers). The original's manifest declares
GPL-3.0-or-later, kept here. Original copyright 2024 Jean Basset; modifications made in December 2026.
