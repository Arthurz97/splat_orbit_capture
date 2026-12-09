"""Camera rig generation for splat_orbit_capture."""

import math

import bpy
import numpy as np
from mathutils import Vector

CAMERA_COLLECTION = "SplatCapture_Cameras"
TARGET_NAME = "SplatCapture_Target"


def _ring(azimuth_count, elevation_deg, distance):
    pts = []
    el = math.radians(elevation_deg)
    for i in range(azimuth_count):
        az = (2.0 * math.pi * i) / max(azimuth_count, 1)
        pts.append(Vector((
            math.cos(el) * math.cos(az),
            math.cos(el) * math.sin(az),
            math.sin(el),
        )) * distance)
    return pts


def rings_positions(
    per_ring,
    rings,
    elev_min_deg,
    elev_max_deg,
    add_top_pole,
    add_bottom_pole,
    distance,
    stagger_rings=False,
):
    """Discrete rings evenly spread between `elev_min_deg` and `elev_max_deg`.

    `stagger_rings` offsets odd rings by exactly half an azimuth step. The caller
    decides which poles to add, so a hemisphere never gets a camera below the
    horizon.
    """
    lo = math.radians(elev_min_deg)
    hi = math.radians(elev_max_deg)
    pts = []
    if rings == 1:
        elevations = [(lo + hi) * 0.5]
    else:
        step = (hi - lo) / (rings - 1)
        elevations = [lo + step * i for i in range(rings)]

    for ring_index, el in enumerate(elevations):
        az_offset = (ring_index % 2) * (math.pi / max(per_ring, 1)) if stagger_rings else 0.0
        for i in range(per_ring):
            az = (2.0 * math.pi * i) / per_ring + az_offset
            pts.append(Vector((
                math.cos(el) * math.cos(az),
                math.cos(el) * math.sin(az),
                math.sin(el),
            )) * distance)

    eps = 1e-5
    if add_top_pole:
        pts.append(Vector((eps, 0.0, 1.0)).normalized() * distance)
    if add_bottom_pole:
        pts.append(Vector((eps, 0.0, -1.0)).normalized() * distance)
    return pts


def elevation_range(settings):
    """Elevation bounds in degrees for the sphere elevation band."""
    max_deg = float(settings.elevation_limit)
    min_deg = float(settings.elevation_min)
    if min_deg > max_deg:
        min_deg = max_deg
    return min_deg, max_deg


def fibonacci_elevation_range(settings):
    """Elevation bounds for the Fibonacci spiral (its own defaults: +-89.9)."""
    max_deg = float(settings.fibonacci_elevation_limit)
    min_deg = float(settings.fibonacci_elevation_min)
    if min_deg > max_deg:
        min_deg = max_deg
    return min_deg, max_deg


def _pole_flags(settings, min_deg, max_deg):
    """Add a pole only on the sides the elevation band actually reaches.

    A band above the horizon gets the top pole only, a band below gets the
    bottom pole only, and the full sphere gets both.
    """
    if not settings.add_poles:
        return False, False
    return max_deg > 1e-6, min_deg < -1e-6


def rings_camera_count(settings):
    min_deg, max_deg = elevation_range(settings)
    top, bottom = _pole_flags(settings, min_deg, max_deg)
    return settings.per_ring * settings.rings + int(top) + int(bottom)


def _cube_bounds(settings, min_deg, max_deg):
    """Cube-shell filter: cut only a hemisphere the band excludes.

    A band that crosses the horizon keeps the full shell; an upper or lower
    band keeps that half of the shell.
    """
    if min_deg >= -1e-6 and max_deg > 1e-6:  # upper hemisphere
        return math.sin(math.radians(min_deg)), None
    if max_deg <= 1e-6 and min_deg < -1e-6:  # lower hemisphere
        return None, math.sin(math.radians(max_deg))
    return None, None


def cube_shell_positions(shells, distance, z_min=None, z_max=None):
    """Cube-sphere: surface points of a k-cube projected onto the sphere.

    `z_min` / `z_max` (unit-sphere Z) optionally clip the shell to an elevation
    band; `None` keeps that side untouched. Clipping a cube shell leaves gaps
    near the cut, so it is an approximation of a cut sphere.
    """
    k = max(1, int(shells))
    raw = set()
    for i in range(-k, k + 1):
        for j in range(-k, k + 1):
            raw.add((i, j, k))
            raw.add((i, j, -k))
            raw.add((i, k, j))
            raw.add((i, -k, j))
            raw.add((k, i, j))
            raw.add((-k, i, j))

    eps = 1e-6
    pts = []
    seen = set()
    for p in raw:
        length = math.sqrt(p[0] * p[0] + p[1] * p[1] + p[2] * p[2])
        if length <= 1e-9:
            continue
        n = (round(p[0] / length, 6), round(p[1] / length, 6), round(p[2] / length, 6))
        if z_min is not None and n[2] < z_min - eps:
            continue
        if z_max is not None and n[2] > z_max + eps:
            continue
        if n in seen:
            continue
        seen.add(n)
        pts.append(Vector(n) * distance)
    return pts


def sphere_camera_count(settings):
    """Camera count for discrete sphere modes; None for FIBONACCI."""
    if settings.strategy != "SPHERE":
        return None
    mode = getattr(settings, "sphere_mode", "RINGS")
    if mode == "RINGS":
        return rings_camera_count(settings)
    if mode == "CUBE_SHELL":
        z_min, z_max = _cube_bounds(settings, *elevation_range(settings))
        return len(cube_shell_positions(settings.shells, 1.0, z_min, z_max))
    return None


def sphere_positions(count, elev_min_deg, elev_max_deg, distance):
    """`count` Fibonacci-spiral points, `z` uniform inside the elevation band."""
    count = max(1, int(count))
    z_min = math.sin(math.radians(elev_min_deg))
    z_max = math.sin(math.radians(elev_max_deg))
    if z_min > z_max:
        z_min = z_max
    phi = math.pi * (3.0 - math.sqrt(5.0))
    pts = []
    for i in range(count):
        z = z_min + (z_max - z_min) * (i + 0.5) / count
        radius = math.sqrt(max(0.0, 1.0 - z * z))
        theta = phi * i
        pts.append(Vector((math.cos(theta) * radius, math.sin(theta) * radius, z)) * distance)
    return pts


def ring_order(directions):
    """Order spiral directions into latitude bands, azimuth inside each band.

    The cameras are the same; only their order (and so the rendered numbering)
    changes, so the sequence sweeps around the object band by band instead of
    jumping along the spiral.
    """
    count = len(directions)
    if count < 3:
        return list(directions)
    size = max(1, int(round(math.sqrt(2.0 * count))))
    ordered = []
    for start in range(0, count, size):
        ordered.extend(
            sorted(directions[start:start + size], key=lambda d: math.atan2(d.y, d.x))
        )
    return ordered


def _basis(direction):
    """Orthonormal (right, up) for a camera looking along `direction`."""
    d = direction.normalized() if direction.length > 1e-9 else Vector((0.0, 0.0, 1.0))
    ref = Vector((0.0, 0.0, 1.0))
    if abs(d.dot(ref)) > 1.0 - 1e-6:
        ref = Vector((1.0, 0.0, 0.0))
    right = ref.cross(d)
    if right.length < 1e-9:
        right = Vector((1.0, 0.0, 0.0)).cross(d)
    right.normalize()
    up = d.cross(right)
    if up.length > 1e-9:
        up.normalize()
    return right, up


def compute_framed_distance(directions, corners, center, fov_x, fov_y, margin, fallback):
    """Smallest uniform distance keeping all `corners` inside every camera frustum."""
    if not corners or not directions:
        return fallback
    half_x = math.tan(fov_x / 2.0)
    half_y = math.tan(fov_y / 2.0)
    if half_x <= 1e-9 or half_y <= 1e-9:
        return fallback

    distance = 0.0
    center = Vector(center)
    for direction in directions:
        d = direction.normalized() if direction.length > 1e-9 else Vector((0.0, 0.0, 1.0))
        right, up = _basis(d)
        for corner in corners:
            p = Vector(corner) - center
            z_offset = p.dot(d)
            dx = abs(p.dot(right))
            dy = abs(p.dot(up))
            need = z_offset + max(dx * margin / half_x, dy * margin / half_y)
            distance = max(distance, need)
    return max(distance, 1e-4)


def compute_framed_distance_points(directions, points, center, fov_x, fov_y, margin, fallback):
    """Smallest uniform distance keeping all `points` inside every camera frustum."""
    if points is None or len(points) == 0 or not directions:
        return fallback
    half_x = math.tan(fov_x / 2.0)
    half_y = math.tan(fov_y / 2.0)
    if half_x <= 1e-9 or half_y <= 1e-9:
        return fallback

    pts = np.asarray(points, dtype=np.float32)
    p = pts - np.array(tuple(center), dtype=np.float32)
    distance = 0.0
    for direction in directions:
        d = direction.normalized() if direction.length > 1e-9 else Vector((0.0, 0.0, 1.0))
        right, up = _basis(d)
        d_np = np.array(tuple(d), dtype=np.float32)
        right_np = np.array(tuple(right), dtype=np.float32)
        up_np = np.array(tuple(up), dtype=np.float32)
        z_off = p @ d_np
        dx = np.abs(p @ right_np)
        dy = np.abs(p @ up_np)
        need = z_off + np.maximum(dx * margin / half_x, dy * margin / half_y)
        distance = max(distance, float(need.max()))
    return max(distance, 1e-4)


def auto_view_count(radius, distance, fov_rad, overlap, floor=8):
    """Camera count for ~uniform coverage.

    `theta` and `step` are radians; full turn is 2*pi. `fov_rad` is accepted
    (radians) for callers; coverage currently derives from object angular size.
    """
    if distance <= 1e-9:
        return floor
    theta = 2.0 * math.asin(min(1.0, radius / distance))
    step = max(theta * (1.0 - overlap), 1e-4)
    return max(floor, int(math.ceil((2.0 * math.pi) / step)))


def _curve_polyline(obj, samples):
    """Sample a curve object into an ordered, arc-length-uniform polyline."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        verts = [obj.matrix_world @ v.co for v in mesh.vertices]
        adj = {i: [] for i in range(len(verts))}
        for edge in mesh.edges:
            a, b = edge.vertices[0], edge.vertices[1]
            adj[a].append(b)
            adj[b].append(a)

        if not verts:
            return []

        starts = [i for i in range(len(verts)) if len(adj[i]) == 1] or [0]
        order = []
        prev = -1
        cur = starts[0]
        while len(order) <= len(verts) + 1:
            order.append(cur)
            nxts = [x for x in adj[cur] if x != prev]
            if not nxts:
                break
            nxt = nxts[0]
            prev, cur = cur, nxt
            if cur == starts[0]:
                break
        points = [verts[i] for i in order]
    finally:
        evaluated.to_mesh_clear()

    if len(points) < 2:
        return points * samples if points else []

    # cumulative arc length
    lengths = [0.0]
    for i in range(1, len(points)):
        lengths.append(lengths[-1] + (points[i] - points[i - 1]).length)
    total = lengths[-1]
    if total <= 1e-9:
        return [points[0]] * samples

    result = []
    seg = 0
    for i in range(samples):
        target = total * (i / samples)
        while seg < len(lengths) - 2 and lengths[seg + 1] < target:
            seg += 1
        seg_len = lengths[seg + 1] - lengths[seg]
        t = 0.0 if seg_len <= 1e-9 else (target - lengths[seg]) / seg_len
        result.append(points[seg].lerp(points[seg + 1], t))
    return result


def _ensure_target(scene, center, name=TARGET_NAME):
    target = bpy.data.objects.get(name)
    if target is None:
        target = bpy.data.objects.new(name, None)
        scene.collection.objects.link(target)
    target.location = tuple(center)
    target["splat_capture_helper"] = True
    return target


def _ensure_camera_collection(scene, name=CAMERA_COLLECTION):
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        scene.collection.children.link(coll)
    return coll


def _track_to(obj, target):
    for con in obj.constraints:
        if con.name == "SplatCapture_TrackTo":
            obj.constraints.remove(con)
    con = obj.constraints.new("TRACK_TO")
    con.name = "SplatCapture_TrackTo"
    con.target = target
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    return con


def clear_cameras(scene, name=CAMERA_COLLECTION):
    coll = bpy.data.collections.get(name)
    if coll is None:
        return
    for obj in list(coll.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def _make_camera(scene, coll, name, location, lens, target, shared_data=None, radius=0.0):
    if shared_data is None:
        cam_data = bpy.data.cameras.new(name)
    else:
        cam_data = shared_data
    cam_data.lens = lens
    cam_data.sensor_width = 36.0
    cam_data.sensor_fit = "AUTO"
    cam = bpy.data.objects.new(name, cam_data)
    cam.location = tuple(location)
    coll.objects.link(cam)
    _track_to(cam, target)

    # clip planes proportional to distance/radius
    dist = (Vector(location) - Vector(target.location)).length
    cam_data.clip_start = max(1e-3, min(0.1, dist * 0.01))
    cam_data.clip_end = max(1000.0, dist + radius * 4.0)

    cam["enabled"] = True
    cam["splat_capture_helper"] = True
    return cam


def generate_cameras(scene, settings, center, radius, target_name=TARGET_NAME, corners=None, fit_points=None):
    """Create a camera collection according to `settings.strategy`.

    `corners` (optional, world space): 8 volume corners used to fit distance
    so the whole volume stays inside every generated camera frustum.
    """
    strategy = settings.strategy
    if strategy == "MANUAL":
        return []

    clear_cameras(scene)

    lens = settings.lens
    sensor = 36.0
    aspect = max(settings.resolution_x, 1) / max(settings.resolution_y, 1)
    if aspect >= 1.0:
        fov_x = 2.0 * math.atan((sensor / 2.0) / max(lens, 1.0))
        fov_y = 2.0 * math.atan((sensor / 2.0) / (max(lens, 1.0) * aspect))
    else:
        fov_y = 2.0 * math.atan((sensor / 2.0) / max(lens, 1.0))
        fov_x = 2.0 * math.atan((sensor / 2.0) * aspect / max(lens, 1.0))
    min_fov = min(fov_x, fov_y)

    margin = settings.margin
    fallback_distance = radius / math.sin(min_fov / 2.0) * margin if radius > 1e-9 else margin
    fallback_distance = max(1e-4, fallback_distance)
    center = Vector(center)

    target = _ensure_target(scene, center, target_name)
    coll = _ensure_camera_collection(scene)

    auto = settings.views_auto
    overlap = settings.overlap
    requested = max(1, settings.views)

    cameras = []
    distances = []
    shared = bpy.data.cameras.get("SplatCapture_Lens") or bpy.data.cameras.new("SplatCapture_Lens")
    shared.sensor_fit = "AUTO"
    fit_per_camera = getattr(settings, "fit_per_camera", False)
    fit_mode = getattr(settings, "fit_per_camera_mode", "VOLUME")
    use_points = (
        fit_per_camera
        and fit_mode == "SPLAT_POINTS"
        and fit_points is not None
        and len(fit_points) > 0
    )

    def add(name, location):
        cameras.append(_make_camera(scene, coll, name, location, lens, target, shared, radius))
        distances.append((Vector(location) - center).length)

    def framed(directions):
        if use_points:
            return compute_framed_distance_points(
                directions, fit_points, center, fov_x, fov_y, margin, fallback_distance
            )
        if corners:
            return compute_framed_distance(directions, corners, center, fov_x, fov_y, margin, fallback_distance)
        return fallback_distance

    def place(direction, uniform_distance):
        """Position distance for one direction: per-camera fit or the uniform one."""
        d = direction.normalized()
        cam_dist = framed([d]) if fit_per_camera else uniform_distance
        return center + d * cam_dist

    def fitted(build, count):
        """Build directions for `count`, then refine the count from the real framed distance."""
        directions = build(count)
        distance = framed(directions)
        if auto and (corners or use_points):
            refined = auto_view_count(radius, distance, min_fov, overlap)
            if refined != count:
                directions = build(refined)
                distance = framed(directions)
        return directions, distance

    def initial_count():
        return auto_view_count(radius, fallback_distance, min_fov, overlap) if auto else requested

    if strategy == "SPHERE":
        mode = getattr(settings, "sphere_mode", "RINGS")
        min_deg, max_deg = elevation_range(settings)
        if mode == "RINGS":
            top, bottom = _pole_flags(settings, min_deg, max_deg)
            directions = rings_positions(
                settings.per_ring, settings.rings, min_deg, max_deg,
                top, bottom, 1.0, settings.stagger_rings,
            )
            distance = framed(directions)
        elif mode == "CUBE_SHELL":
            z_min, z_max = _cube_bounds(settings, min_deg, max_deg)
            directions = cube_shell_positions(settings.shells, 1.0, z_min, z_max)
            distance = framed(directions)
        else:  # FIBONACCI
            fib_min, fib_max = fibonacci_elevation_range(settings)
            directions, distance = fitted(
                lambda n: ring_order(sphere_positions(n, fib_min, fib_max, 1.0)),
                initial_count(),
            )
        for i, direction in enumerate(directions):
            add(f"cam_{i + 1:04d}", place(direction, distance))

    elif strategy == "ORBIT":
        directions, distance = fitted(
            lambda n: _ring(n, settings.orbit_elevation, 1.0),
            initial_count(),
        )
        for i, direction in enumerate(directions):
            add(f"cam_{i + 1:04d}", place(direction, distance))

    elif strategy == "GRID":
        _generate_grid(scene, settings, center, radius, fallback_distance, add)

    elif strategy == "CURVE":
        _generate_curve(scene, settings, center, add)

    # All cameras share one camera data-block: derive clip planes from the
    # full distance range so the last camera does not override the others.
    if distances:
        min_dist = min(distances)
        max_dist = max(distances)
        shared.clip_start = max(1e-3, min(0.1, min_dist * 0.01))
        shared.clip_end = max(1000.0, max_dist + radius * 4.0)

    return cameras


def _generate_grid(scene, settings, center, radius, distance, add):
    altitude = settings.grid_altitude if settings.grid_altitude > 0.0 else distance
    tilt = math.radians(settings.grid_tilt)
    covered = 2.0 * altitude * math.tan(math.atan(18.0 / max(settings.lens, 1.0)))
    spacing = max(covered * (1.0 - settings.overlap), 1e-3)

    extent = max(radius, 1e-3)
    cols = max(1, int(math.ceil((extent * 2.0) / spacing)) + 1)
    rows = cols

    def emit(pass_name, tilt_angle, index_start):
        index = index_start
        for r in range(rows):
            for c in range(cols):
                fx = (c - (cols - 1) / 2.0) * spacing
                fy = (r - (rows - 1) / 2.0) * spacing
                # simple nadir grid: camera above the point, tilted forward
                pos = Vector((center.x + fx, center.y + fy, center.z + altitude))
                # tilt rotation around local X; look-at constraint handles aim,
                # tilt shifts the camera toward the scan direction.
                if tilt_angle != 0.0:
                    pos.y -= altitude * math.tan(tilt_angle) * 0.5
                add(f"cam_{pass_name}_{index:04d}", pos)
                index += 1
        return index

    n = emit("nadir", 0.0, 1)
    if settings.grid_pass == "DOUBLE":
        emit("oblique", tilt, n)


def _generate_curve(scene, settings, center, add):
    curve_obj = settings.curve_object if settings.curve_object else None
    if curve_obj is None:
        for obj in scene.objects:
            if obj.type == "CURVE":
                curve_obj = obj
                break
    if curve_obj is None:
        return

    count = max(1, settings.curve_samples)
    points = _curve_polyline(curve_obj, count)
    trim0 = max(0.0, min(1.0, settings.curve_trim_start))
    trim1 = max(trim0 + 0.001, min(1.0, settings.curve_trim_end))

    start = int(len(points) * trim0)
    end = max(start + 1, int(len(points) * trim1))
    points = points[start:end]

    for i, pt in enumerate(points):
        location = Vector(pt)
        location.z += settings.curve_offset
        add(f"cam_{i + 1:04d}", location)
