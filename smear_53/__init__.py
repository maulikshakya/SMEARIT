# SPDX-FileCopyrightText: 2024 Jean Basset <jean.basset@inria.fr>
# SPDX-License-Identifier: CECILL-2.1
# Modified 2026-12: Blender 5.3 port, see README.md

from . import panel


def register():
    panel.register()


def unregister():
    panel.unregister()
