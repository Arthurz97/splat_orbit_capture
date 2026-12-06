"""Capture volume creation for splat_orbit_capture."""

import bpy
from mathutils import Vector

VOLUME_NAME = "SplatCapture_Volume"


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


def volume_world_size(obj):
    """World-space bounding size of any object."""
    if not obj or not obj.bound_box:
        return Vector((1.0, 1.0, 1.0))
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    lo = Vector((min(c.x for c in corners), min(c.y for c in corners), min(c.z for c in corners)))
    hi = Vector((max(c.x for c in corners), max(c.y for c in corners), max(c.z for c in corners)))
    return hi - lo


def volume_world_center(obj):
    if not obj or not obj.bound_box:
        return Vector((0.0, 0.0, 0.0))
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    return (sum(corners, Vector((0.0, 0.0, 0.0))) / len(corners))


def create_volume(splat_obj, source="AUTO", volume_type="BOX", padding=1.1, bounds_percentile=0.1, name=VOLUME_NAME):
    """Create a wireframe mesh volume object (regenerated; `EXISTING` is untouched)."""
    from .splat import robust_world_bounds

    if source == "EXISTING":
        return None

    # Rebuilding a generated volume must apply new volume_type / padding.
    existing = bpy.data.objects.get(name)
    if existing is not None:
        bpy.data.objects.remove(existing, do_unlink=True)

    # padding is applied once here; robust_world_bounds must not also pad.
    lo, hi = robust_world_bounds(splat_obj, percentile=bounds_percentile, margin=1.0)
    center = (lo + hi) / 2.0
    size = hi - lo

    size = Vector((max(size.x, 1e-4), max(size.y, 1e-4), max(size.z, 1e-4))) * padding

    if volume_type == "SPHERE":
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.5, location=tuple(center))
        obj = bpy.context.object
        obj.scale = tuple(size)
    elif volume_type == "CYLINDER":
        bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=1.0, location=tuple(center))
        obj = bpy.context.object
        obj.scale = tuple(size)
    else:  # BOX
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=tuple(center))
        obj = bpy.context.object
        obj.scale = tuple(size)

    obj.name = name
    obj.display_type = "WIRE"
    obj.hide_render = True
    obj.show_in_front = True
    obj.hide_select = False
    obj["splat_capture_helper"] = True
    obj["splat_capture_kind"] = "SPHERE" if volume_type == "SPHERE" else ("CYLINDER" if volume_type == "CYLINDER" else "BOX")
    # Push the new scale to the depsgraph so matrix_world is valid immediately.
    bpy.context.view_layer.update()
    return obj
