"""Property definitions for splat_orbit_capture."""

import bpy

from .splat import is_splat


def _splat_poll(_self, obj):
    return is_splat(obj)


def _sync_resolution_x(self, context):
    scene = context.scene
    scene.render.resolution_x = self.resolution_x
    scene.render.resolution_percentage = 100


def _sync_resolution_y(self, context):
    scene = context.scene
    scene.render.resolution_y = self.resolution_y
    scene.render.resolution_percentage = 100


def _curve_poll(_self, obj):
    return obj.type == "CURVE"


VOLUME_SOURCE = [
    ("AUTO", "Auto", "Generate a wireframe volume from splat bounds"),
    ("EXISTING", "Existing Object", "Use an existing empty or mesh as the volume"),
]

VOLUME_TYPE = [
    ("BOX", "Box", "Box volume"),
    ("SPHERE", "Sphere", "Sphere / ellipsoid volume"),
    ("CYLINDER", "Cylinder", "Cylinder volume"),
]

STRATEGY = [
    ("SPHERE", "Sphere", "Cameras on a sphere, optionally restricted to an elevation band"),
    ("ORBIT", "Orbit", "Single ring around the volume"),
    ("GRID", "Grid", "Top-down grid for large scenes"),
    ("CURVE", "Curve", "Cameras along a curve path"),
    ("MANUAL", "Manual", "Only render cameras you place"),
]

SPHERE_MODE = [
    ("RINGS", "Fixed Intervals", "Discrete rings; N = per_ring x rings (+ poles)"),
    ("FIBONACCI", "Fibonacci", "Uniform golden-spiral; any count"),
    ("CUBE_SHELL", "Cube Shell", "Cube-sphere shells; fixed counts (a cut band keeps the matching half)"),
]

ENGINE = [
    ("BLENDER_EEVEE", "EEVEE", "Fast, recommended for splats"),
    ("CYCLES", "Cycles", "Slower, no denoise; usually unnecessary for splats"),
]

BACKGROUND = [
    ("ALPHA", "Transparent", "RGBA output, usable as photogrammetry mask"),
    ("SOLID", "Solid", "Uniform background color"),
]

FIT_PER_CAMERA_MODE = [
    ("VOLUME", "Volume Box", "Fit each camera using the 8 corners of the capture volume"),
    ("SPLAT_POINTS", "Splat Points", "Fit each camera using the actual splat points inside the volume"),
]

PASS_MODE = [
    ("FLAT", "Flat", "Remove the SH bands: consistent color across views. Good for geometry, also usable as texture"),
    ("LIT", "Lit", "Keep the SH bands: view-dependent color. Best for texture"),
    ("BOTH", "Both", "Render Flat and Lit in two passes"),
]

MASK_PASS = [
    ("FLAT", "Flat", "Write the masks only in the Flat folder"),
    ("LIT", "Lit", "Write the masks only in the Lit folder"),
    ("BOTH", "Both", "Write the masks in both folders"),
]


class SplatCaptureSettings(bpy.types.PropertyGroup):
    splat_object: bpy.props.PointerProperty(
        type=bpy.types.Object,
        poll=_splat_poll,
        name="Splat",
        description="Gaussian splat to capture (empty = use the active or first splat in the scene)",
    )

    volume_source: bpy.props.EnumProperty(
        name="Volume Source",
        items=VOLUME_SOURCE,
        default="AUTO",
        description="Where the capture volume comes from",
    )
    volume_type: bpy.props.EnumProperty(
        name="Volume Type",
        items=VOLUME_TYPE,
        default="BOX",
        description="Shape of the capture volume, also used to clip an existing object",
    )
    volume_object: bpy.props.PointerProperty(
        type=bpy.types.Object,
        name="Volume Object",
        description="Object used as the capture volume when Volume Source is Existing Object",
    )
    padding: bpy.props.FloatProperty(
        name="Padding",
        default=1.1,
        min=1.0,
        max=4.0,
        description="Extra space around the splat bounds when generating the auto volume (1.1 = 10% larger)",
    )
    bounds_percentile: bpy.props.FloatProperty(
        name="Bounds Percentile",
        default=0.1,
        min=0.0,
        max=5.0,
        description="Percent of extreme points ignored per axis when computing the auto capture volume (0.0 keeps the full min/max extent; increase to ignore distant floaters)",
    )
    clip_splats: bpy.props.BoolProperty(
        name="Clip Splats",
        default=True,
        description="Render only the splat points inside the capture volume",
    )

    strategy: bpy.props.EnumProperty(
        name="Strategy",
        items=STRATEGY,
        default="SPHERE",
        description="Camera placement pattern",
    )
    sphere_mode: bpy.props.EnumProperty(
        name="Sphere Mode",
        items=SPHERE_MODE,
        default="RINGS",
        description="How the sphere positions are distributed",
    )
    rings: bpy.props.IntProperty(
        name="Rings",
        default=11,
        min=1,
        max=1000,
        description="Number of rings evenly spread between Elevation Min and Elevation Max",
    )
    per_ring: bpy.props.IntProperty(
        name="Per Ring",
        default=24,
        min=3,
        max=360,
        description="Cameras per ring, evenly spaced in azimuth",
    )
    add_poles: bpy.props.BoolProperty(
        name="Add Poles",
        default=True,
        description="Add a camera at the top and bottom poles; with a cut elevation range only the poles the range reaches are added",
    )
    stagger_rings: bpy.props.BoolProperty(name="Stagger Rings", default=True, description="Offset odd rings by half an azimuth step")
    shells: bpy.props.IntProperty(
        name="Shells",
        default=1,
        min=1,
        max=50,
        description="Cube-sphere resolution; higher values add more cameras around the sphere",
    )
    views_auto: bpy.props.BoolProperty(
        name="Auto Views",
        default=True,
        description="Derive the camera count from Overlap instead of using Views",
    )
    views: bpy.props.IntProperty(
        name="Views",
        default=120,
        min=1,
        max=10000,
        description="Camera count used when Auto Views is off",
    )
    overlap: bpy.props.FloatProperty(
        name="Overlap",
        default=0.7,
        min=0.0,
        max=0.95,
        description="Frame overlap between neighboring views; higher values add more cameras",
    )
    elevation_min: bpy.props.FloatProperty(
        name="Elevation Min",
        default=-80.0,
        min=-89.9,
        max=0.0,
        description="Lowest camera elevation (0 = horizon, negative = below); keep it at -Elevation Max for a full sphere",
    )
    elevation_limit: bpy.props.FloatProperty(
        name="Elevation Max",
        default=80.0,
        min=0.0,
        max=89.9,
        description="Highest camera elevation above the horizon, in degrees",
    )
    fibonacci_elevation_min: bpy.props.FloatProperty(
        name="Elevation Min",
        default=-89.9,
        min=-89.9,
        max=0.0,
        description="Lowest Fibonacci camera elevation (0 = horizon, negative = below); with Auto Views off, set it to -Elevation Max to reach the pole (Fibonacci has no pole camera)",
    )
    fibonacci_elevation_limit: bpy.props.FloatProperty(
        name="Elevation Max",
        default=89.9,
        min=0.0,
        max=89.9,
        description="Highest Fibonacci camera elevation above the horizon, in degrees; Fibonacci has no pole camera, so 89.9 reaches the pole",
    )
    orbit_elevation: bpy.props.FloatProperty(
        name="Orbit Elevation",
        default=15.0,
        min=-89.0,
        max=89.0,
        description="Camera height for the Orbit strategy, in degrees (0 = horizon, negative = below)",
    )
    margin: bpy.props.FloatProperty(
        name="Margin",
        default=1.05,
        min=0.4,
        max=5.0,
        description="Framing scale around the target bounds (~0.9 works well for Volume Box due to box corners/padding; use >= 1.05 for Splat Points because it fits directly to the real splat points)",
    )
    fit_per_camera: bpy.props.BoolProperty(
        name="Fit Per Camera",
        default=False,
        description="Compute framing distance individually for each camera instead of using one uniform distance for all views; slower to generate",
    )
    fit_per_camera_mode: bpy.props.EnumProperty(
        name="Fit Mode",
        items=FIT_PER_CAMERA_MODE,
        default="SPLAT_POINTS",
        description="Geometry source used when Fit Per Camera is enabled",
    )
    lens: bpy.props.FloatProperty(
        name="Lens",
        default=50.0,
        min=1.0,
        max=300.0,
        description="Focal length in mm on a 36 mm sensor (lower = wider view, closer cameras)",
    )

    curve_object: bpy.props.PointerProperty(
        type=bpy.types.Object,
        poll=_curve_poll,
        name="Curve Object",
        description="Curve the cameras follow (empty = first curve found in the scene)",
    )
    curve_samples: bpy.props.IntProperty(
        name="Curve Samples",
        default=60,
        min=1,
        max=10000,
        description="Number of cameras sampled along the curve",
    )
    curve_offset: bpy.props.FloatProperty(
        name="Curve Offset",
        default=0.0,
        description="Vertical offset added to every camera on the curve",
    )
    curve_trim_start: bpy.props.FloatProperty(
        name="Trim Start",
        default=0.0,
        min=0.0,
        max=1.0,
        description="Skip this fraction of the curve at the start",
    )
    curve_trim_end: bpy.props.FloatProperty(
        name="Trim End",
        default=1.0,
        min=0.0,
        max=1.0,
        description="Stop at this fraction of the curve (1.0 = the end)",
    )

    grid_pass: bpy.props.EnumProperty(
        name="Grid Pass",
        items=[("SINGLE", "Single", "Nadir only"), ("DOUBLE", "Double", "Nadir + oblique")],
        default="DOUBLE",
        description="Capture passes for the Grid strategy",
    )
    grid_tilt: bpy.props.FloatProperty(
        name="Grid Tilt",
        default=35.0,
        min=0.0,
        max=80.0,
        description="Forward tilt of the oblique pass, in degrees",
    )
    grid_altitude: bpy.props.FloatProperty(
        name="Grid Altitude",
        default=0.0,
        min=0.0,
        description="Camera height above the volume center (0 = derived from the volume)",
    )

    engine: bpy.props.EnumProperty(
        name="Engine",
        items=ENGINE,
        default="BLENDER_EEVEE",
        description="Render engine used for the capture batch",
    )
    background: bpy.props.EnumProperty(
        name="Background",
        items=BACKGROUND,
        default="SOLID",
        description="Output background: transparent alpha or a solid color",
    )
    bg_color: bpy.props.FloatVectorProperty(
        name="Background Color",
        subtype="COLOR",
        default=(0.18, 0.18, 0.18),
        min=0.0,
        max=1.0,
        description="Background color used when Background is Solid",
    )
    export_masks_solid: bpy.props.BoolProperty(
        name="Export Masks",
        default=True,
        description="Write a binary .mask.png next to each Solid view (white = splat, black = background)",
    )
    export_masks_alpha: bpy.props.BoolProperty(
        name="Export Masks",
        default=False,
        description="Write a binary .mask.png next to each Alpha view (white = splat, black = background)",
    )
    alpha_threshold: bpy.props.FloatProperty(
        name="Alpha Threshold",
        default=0.5,
        min=0.0,
        max=1.0,
        description="Discard coverage at or below this value from the color and from the mask (0.0 keeps every covered pixel)",
    )
    pass_mode: bpy.props.EnumProperty(
        name="Passes",
        items=PASS_MODE,
        default="FLAT",
        description="Which appearance passes the capture batch renders",
    )
    mask_pass: bpy.props.EnumProperty(
        name="Masks in",
        items=MASK_PASS,
        default="FLAT",
        description="Which pass writes the .mask.png files (Both mode only)",
    )
    resolution_x: bpy.props.IntProperty(
        name="Resolution X",
        default=2048,
        min=16,
        max=8192,
        update=_sync_resolution_x,
        description="Output width in pixels for each view",
    )
    resolution_y: bpy.props.IntProperty(
        name="Resolution Y",
        default=2048,
        min=16,
        max=8192,
        update=_sync_resolution_y,
        description="Output height in pixels for each view",
    )
    samples: bpy.props.IntProperty(name="Samples", default=64, min=1, max=4096, description="Render samples per view")
    color_depth: bpy.props.EnumProperty(
        name="Color Bits",
        items=[
            ("8", "8", "8-bit PNG, ready for reconstruction"),
            ("16", "16", "16-bit PNG, for post-processing the renders"),
        ],
        default="8",
        description="Bit depth of the color PNG; masks are always 8-bit. Use 16 when adjusting the renders in post",
    )
    isolate_splat: bpy.props.BoolProperty(
        name="Isolate Splat",
        default=True,
        description="Hide every other object during the batch so only the splat is captured",
    )
    output_dir: bpy.props.StringProperty(
        name="Output",
        subtype="DIR_PATH",
        default="//render/",
        description="Folder that receives one timestamped subfolder per batch",
    )


def register():
    bpy.utils.register_class(SplatCaptureSettings)
    bpy.types.Scene.splat_capture = bpy.props.PointerProperty(type=SplatCaptureSettings)


def unregister():
    del bpy.types.Scene.splat_capture
    bpy.utils.unregister_class(SplatCaptureSettings)
