"""Capture volume creation for splat_orbit_capture."""

import bpy
import numpy as np
from mathutils import Quaternion, Vector

VOLUME_NAME = "SplatCapture_Volume"
KIND_BY_TYPE = {"BOX": "BOX", "SPHERE": "SPHERE", "CYLINDER": "CYLINDER"}


def active_volume(settings):
    """The capture volume in use for the current source, or None.

    EXISTING uses the explicit pick (the only mode where the picker is visible);
    AUTO uses the object created by Create Capture Volume.
    """
    if settings.volume_source == "EXISTING":
        return settings.volume_object
    return bpy.data.objects.get(VOLUME_NAME)


def volume_world_corners(obj):
    """The 8 corners of `obj.bound_box` transformed to world space."""
    if obj is None or not obj.bound_box:
        return []
    return [obj.matrix_world @ Vector(c) for c in obj.bound_box]


def volume_world_center(obj):
    if not obj or not obj.bound_box:
        return Vector((0.0, 0.0, 0.0))
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    return (sum(corners, Vector((0.0, 0.0, 0.0))) / len(corners))


def volume_radius(obj):
    """Half-diagonal of the volume in its own frame.

    Using the object dimensions (scale included, rotation excluded) keeps the
    framing distance tied to the real volume instead of its world AABB, which
    grows when the volume is rotated.
    """
    if obj is None:
        return 0.0
    return obj.dimensions.length / 2.0


def world_rotation(obj):
    """World rotation of `obj` (no location or scale), identity when missing."""
    if obj is None:
        return Quaternion()
    return obj.matrix_world.to_quaternion()


def fit_volume(obj, splat_obj, padding=1.1, bounds_percentile=0.1):
    """Recenter and resize `obj` to the splat, measured along its own rotation.

    The splat points are expressed in the volume frame, so a rotated volume
    wraps a tilted object tightly instead of falling back to its world box.
    """
    from .splat import world_positions

    if obj is None or splat_obj is None:
        return obj

    # A rotation set just before this call is only reflected in matrix_world
    # after a depsgraph update.
    bpy.context.view_layer.update()

    rotation = world_rotation(obj)
    reference = obj.matrix_world.translation.copy()
    world = world_positions(splat_obj)
    if world.shape[0] == 0:
        obj.location = reference
        obj.scale = (1.0, 1.0, 1.0)
        bpy.context.view_layer.update()
        return obj

    matrix = np.array(rotation.to_matrix(), dtype=np.float64)
    local = (world - np.array(reference, dtype=np.float64)) @ matrix
    lo = np.percentile(local, bounds_percentile, axis=0)
    hi = np.percentile(local, 100.0 - bounds_percentile, axis=0)
    center = (lo + hi) / 2.0
    size = np.maximum(hi - lo, 1e-4) * padding

    obj.location = reference + rotation @ Vector(tuple(center))
    obj.scale = tuple(float(v) for v in size)
    bpy.context.view_layer.update()
    return obj


def _add_primitive(kind):
    """Add the unit primitive matching `kind` (origin at the geometric center)."""
    if kind == "SPHERE":
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5)
    elif kind == "CYLINDER":
        bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=1.0)
    else:  # BOX
        bpy.ops.mesh.primitive_cube_add(size=1.0)
    return bpy.context.object


def create_volume(splat_obj, source="AUTO", volume_type="BOX", padding=1.1, bounds_percentile=0.1, name=VOLUME_NAME):
    """Create or rebuild the wireframe capture volume (regenerated; `EXISTING` is untouched).

    A generated volume keeps its rotation: rebuilding only refits center and
    size, so a volume rotated to match the object survives Create and Refit.
    """
    if source == "EXISTING":
        return None

    kind = KIND_BY_TYPE.get(volume_type, "BOX")
    existing = bpy.data.objects.get(name)
    rotation = world_rotation(existing)

    if existing is not None and existing.get("splat_capture_kind") == kind:
        obj = existing
    else:
        if existing is not None:
            bpy.data.objects.remove(existing, do_unlink=True)
        obj = _add_primitive(kind)

    obj.rotation_mode = "XYZ"
    obj.rotation_euler = rotation.to_euler()
    obj.name = name
    obj.display_type = "WIRE"
    obj.hide_render = True
    obj.show_in_front = True
    obj.hide_select = False
    obj["splat_capture_helper"] = True
    obj["splat_capture_kind"] = kind

    return fit_volume(obj, splat_obj, padding, bounds_percentile)
