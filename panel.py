"""Viewport panel for splat_orbit_capture."""

import bpy

from . import cameras, compositor, progress, volume

CAMERA_COLLECTION = cameras.CAMERA_COLLECTION


class SPLATCAP_PT_panel(bpy.types.Panel):
    bl_label = "Splat Capture"
    bl_idname = "SPLATCAP_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Splat Capture"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        s = scene.splat_capture

        row = layout.row()
        row.prop(s, "splat_object")
        if s.splat_object is None:
            warn = layout.row()
            warn.alert = True
            warn.label(text="Pick the splat to capture", icon="ERROR")

        # --- capture volume ---
        box = layout.box()
        box.label(text="Capture Volume", icon="MESH_CUBE")
        box.prop(s, "volume_source")
        box.prop(s, "volume_type")
        if s.volume_source == "AUTO":
            box.prop(s, "padding")
            box.prop(s, "bounds_percentile")
        else:
            box.prop(s, "volume_object")
        row = box.row(align=True)
        row.prop(s, "clip_splats", toggle=True)
        box.operator("splat_capture.create_volume", icon="CUBE")
        vol = volume.active_volume(s)
        if vol is not None and vol.get("splat_capture_helper"):
            box.operator("splat_capture.refit_volume", icon="FILE_REFRESH")

        # --- cameras ---
        box = layout.box()
        box.label(text="Cameras", icon="CAMERA_DATA")
        # Same rule as the operators: EXISTING uses the picker, AUTO the named volume.
        if vol is None:
            warn = box.row()
            warn.alert = True
            warn.label(
                text=(
                    "Pick the object to use as the capture volume"
                    if s.volume_source == "EXISTING"
                    else "Create the capture volume first"
                ),
                icon="ERROR",
            )
        box.prop(s, "strategy")

        strategy = s.strategy
        discrete = False

        sphere_like = strategy == "SPHERE"
        if sphere_like:
            box.prop(s, "sphere_mode")
            if s.sphere_mode == "RINGS":
                discrete = True
                sub = box.box()
                sub.label(text="Fixed Intervals")
                sub.prop(s, "rings")
                sub.prop(s, "per_ring")
                sub.prop(s, "add_poles")
                sub.prop(s, "stagger_rings")
                n = cameras.rings_camera_count(s)
                sub.label(text=f"N cameras = {n}")
            elif s.sphere_mode == "CUBE_SHELL":
                discrete = True
                box.prop(s, "shells")
            else:  # FIBONACCI
                box.prop(s, "views_auto")
                if s.views_auto:
                    box.prop(s, "overlap")
                else:
                    box.prop(s, "views")

        simple = strategy in {"MANUAL", "CURVE", "GRID"}

        # views_auto / views / overlap: only where camera count is derived.
        if not simple and not discrete and not sphere_like:
            box.prop(s, "views_auto")
            if s.views_auto:
                box.prop(s, "overlap")
            else:
                box.prop(s, "views")

        # Elevation band: Sphere only; hidden for MANUAL/CURVE/GRID and ORBIT.
        # Fibonacci has its own band because it has no pole camera.
        if not simple and strategy != "ORBIT":
            if sphere_like and s.sphere_mode == "FIBONACCI":
                box.prop(s, "fibonacci_elevation_min")
                box.prop(s, "fibonacci_elevation_limit")
            else:
                box.prop(s, "elevation_min")
                box.prop(s, "elevation_limit")

        if strategy == "ORBIT":
            box.prop(s, "orbit_elevation")

        # margin: hidden for MANUAL/CURVE/GRID per strategy simplicity.
        if not simple:
            box.prop(s, "margin")
            box.prop(s, "fit_per_camera")
            if s.fit_per_camera:
                box.prop(s, "fit_per_camera_mode")

        if strategy != "MANUAL":
            box.prop(s, "lens")

        if s.strategy == "CURVE":
            sub = box.box()
            sub.label(text="Curve Path")
            sub.prop(s, "curve_object", text="Curve")
            sub.prop(s, "curve_samples")
            sub.prop(s, "curve_offset")
            row = sub.row(align=True)
            row.prop(s, "curve_trim_start")
            row.prop(s, "curve_trim_end")
        elif s.strategy == "GRID":
            sub = box.box()
            sub.label(text="Grid")
            sub.prop(s, "grid_pass")
            sub.prop(s, "grid_tilt")
            sub.prop(s, "grid_altitude")

        coll = bpy.data.collections.get(CAMERA_COLLECTION)
        active = sum(1 for o in coll.objects if o.type == "CAMERA" and o.get("enabled", True)) if coll else 0
        total = len([o for o in coll.objects if o.type == "CAMERA"]) if coll else 0
        box.label(text=f"Cameras: {active} active / {total}")

        row = box.row(align=True)
        row.operator("splat_capture.generate_cameras", icon="OUTLINER_OB_CAMERA")
        row.operator("splat_capture.add_camera_from_view", icon="ADD", text="")
        row.operator("splat_capture.clear_cameras", icon="TRASH", text="")

        # --- render ---
        box = layout.box()
        box.label(text="Render", icon="RENDER_STILL")
        box.prop(s, "engine")
        box.prop(s, "background")
        if s.background == "SOLID":
            box.prop(s, "bg_color")
            box.prop(s, "export_masks_solid")
        else:
            box.prop(s, "export_masks_alpha")
        box.prop(s, "alpha_threshold")
        box.label(text="Passes")
        row = box.row(align=True)
        row.prop(s, "pass_mode", expand=True)
        if s.pass_mode == "BOTH" and compositor.masks_enabled(s):
            box.label(text="Masks in")
            row = box.row(align=True)
            row.prop(s, "mask_pass", expand=True)
        row = box.row(align=True)
        row.prop(s, "resolution_x")
        row.prop(s, "resolution_y")
        box.prop(s, "samples")
        box.prop(s, "color_depth")
        box.prop(s, "isolate_splat")
        box.prop(s, "output_dir")
        state = progress.STATE
        row = box.row()
        row.enabled = not state["active"]
        row.operator("splat_capture.render", icon="RENDER_STILL")

        if state["active"]:
            total = state["total"]
            current = state["current"]
            factor = (current / total) if total else 0.0
            col = box.column(align=True)
            col.progress(
                factor=min(1.0, factor),
                text=f"Rendering {current}/{total}",
            )
            col.label(text="Press ESC to cancel", icon="INFO")

        if not bpy.data.filepath:
            layout.label(text="Save the .blend first", icon="ERROR")


CLASSES = [SPLATCAP_PT_panel]
