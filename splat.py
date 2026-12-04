"""Splat detection and robust bounds."""

import numpy as np
from mathutils import Vector

SPLAT_TYPES = {"GAUSSIAN_SPLAT", "POINTS"}


def is_splat(obj):
    return (
        obj is not None
        and obj.type == "POINTCLOUD"
        and getattr(obj.data, "type", None) in SPLAT_TYPES
    )


def find_splat(context, explicit=None):
    if explicit is not None and is_splat(explicit):
        return explicit
    active = context.active_object
    if is_splat(active):
        return active
    for obj in context.selected_objects:
        if is_splat(obj):
            return obj
    for obj in context.scene.objects:
        if is_splat(obj):
            return obj
    return None


def point_count(obj):
    return len(obj.data.points)


def world_positions(obj):
    data = obj.data
    count = len(data.points)
    if count == 0:
        return np.zeros((0, 3), dtype=np.float64)
    positions = np.empty(count * 3, dtype=np.float32)
    data.attributes["position"].data.foreach_get("vector", positions)
    positions = positions.reshape(-1, 3).astype(np.float64)
    matrix = np.array(obj.matrix_world, dtype=np.float64)
    return positions @ matrix[:3, :3].T + matrix[:3, 3]


def sh_attribute_names(obj):
    return [a.name for a in obj.data.attributes if a.name.startswith("radiance:sh_")]


def points_for_framing(obj, volume_obj=None, clip_to_volume=True):
    """World-space splat positions used to fit cameras, optionally clipped to a volume.

    Returns a float32 `(N, 3)` array, or `None` when no points survive so
    callers can fall back to the volume box.
    """
    points = world_positions(obj).astype(np.float32)
    if points.shape[0] == 0:
        return None

    if clip_to_volume and volume_obj is not None:
        matrix = np.array(volume_obj.matrix_world.inverted(), dtype=np.float64)
        local = points.astype(np.float64) @ matrix[:3, :3].T + matrix[:3, 3]
        kind = volume_obj.get("splat_capture_kind", "BOX")
        if kind == "SPHERE":
            inside = np.linalg.norm(local, axis=1) < 0.5
        elif kind == "CYLINDER":
            inside = (np.linalg.norm(local[:, :2], axis=1) < 0.5) & (np.abs(local[:, 2]) < 0.5)
        else:  # BOX
            inside = np.all(np.abs(local) < 0.5, axis=1)
        points = points[inside]
        if points.shape[0] == 0:
            return None

    return points


def robust_world_bounds(obj, percentile=1.0, margin=1.1):
    """Percentile-based bounds that ignore distant floaters."""
    world = world_positions(obj)
    if world.shape[0] == 0:
        return Vector((0.0, 0.0, 0.0)), Vector((1.0, 1.0, 1.0))
    lo = np.percentile(world, percentile, axis=0)
    hi = np.percentile(world, 100.0 - percentile, axis=0)
    lo = Vector(tuple(float(x) for x in lo))
    hi = Vector(tuple(float(x) for x in hi))
    center = (lo + hi) / 2.0
    half = (hi - lo) / 2.0
    half = Vector((max(half.x, 1e-4), max(half.y, 1e-4), max(half.z, 1e-4))) * margin
    return center - half, center + half
