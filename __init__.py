"""splat_orbit_capture — render orbit/grid views of Gaussian splats for photogrammetry."""

import bpy

from . import operators, panel, progress, properties, render

__all__ = ["register", "unregister"]

_CLASSES = (
    operators.SPLATCAP_OT_create_volume,
    operators.SPLATCAP_OT_refit_volume,
    operators.SPLATCAP_OT_generate_cameras,
    operators.SPLATCAP_OT_add_camera_from_view,
    operators.SPLATCAP_OT_clear_cameras,
    render.SPLATCAP_OT_render,
    panel.SPLATCAP_PT_panel,
)


def _reset_progress(*_args):
    """Drop a progress bar left behind when a file is loaded mid-batch."""
    progress.end()


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    properties.register()
    if _reset_progress not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_reset_progress)


def unregister():
    if _reset_progress in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_reset_progress)
    try:
        properties.unregister()
    except Exception:  # noqa: BLE001 - already removed
        pass
    for cls in reversed(_CLASSES):
        try:
            bpy.utils.unregister_class(cls)
        except Exception:  # noqa: BLE001 - not registered
            pass
