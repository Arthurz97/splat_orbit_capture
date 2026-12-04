"""splat_orbit_capture — render orbit/grid views of Gaussian splats for photogrammetry."""

import bpy

from . import operators, panel, properties, render

__all__ = ["register", "unregister"]

_CLASSES = (
    operators.SPLATCAP_OT_create_volume,
    operators.SPLATCAP_OT_generate_cameras,
    operators.SPLATCAP_OT_add_camera_from_view,
    operators.SPLATCAP_OT_clear_cameras,
    render.SPLATCAP_OT_render,
    panel.SPLATCAP_PT_panel,
)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    properties.register()


def unregister():
    try:
        properties.unregister()
    except Exception:  # noqa: BLE001 - already removed
        pass
    for cls in reversed(_CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:  # noqa: BLE001 - not registered
            pass
