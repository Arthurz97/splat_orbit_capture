"""Modal render operator for splat_orbit_capture."""

import json
import os
import time

import bpy

from . import compositor, gn_clip, progress, splat, volume

REPORT_NAME = "capture_report.json"


def _tag_redraw(context):
    """Force the UI (panel and status bar) to repaint between frames."""
    for window in context.window_manager.windows:
        screen = window.screen
        if screen is None:
            continue
        for area in screen.areas:
            area.tag_redraw()


def _set_status(context, text):
    """Show (or clear with None) a message in the status bar."""
    workspace = getattr(context, "workspace", None)
    if workspace is None:
        return
    try:
        workspace.status_text_set(text)
    except Exception:  # noqa: BLE001 - status bar may be unavailable
        pass


def _world_background_node(world):
    if world is None or world.node_tree is None:
        return None
    for node in world.node_tree.nodes:
        if node.bl_idname == "ShaderNodeBackground":
            return node
    return None


def _world_bg_color(world):
    node = _world_background_node(world)
    if node is not None and "Color" in node.inputs:
        return tuple(node.inputs["Color"].default_value)
    return None


def _apply_world_color(world, color):
    rgba = (color[0], color[1], color[2], 1.0)
    world.color = (color[0], color[1], color[2])
    node = _world_background_node(world)
    if node is not None and "Color" in node.inputs:
        node.inputs["Color"].default_value = rgba


def _restore_world_bg(world, color):
    if color is None:
        return
    node = _world_background_node(world)
    if node is not None and "Color" in node.inputs:
        node.inputs["Color"].default_value = tuple(color)


def _timestamp():
    return time.strftime("%Y%m%d-%H%M%S")


def _enabled_cameras(scene, name="SplatCapture_Cameras"):
    coll = bpy.data.collections.get(name)
    if coll is None:
        return []
    cams = [o for o in coll.objects if o.type == "CAMERA" and o.get("enabled", True)]
    cams.sort(key=lambda o: o.name)
    return cams


class SPLATCAP_OT_render(bpy.types.Operator):
    bl_idname = "splat_capture.render"
    bl_label = "Render Capture Views"
    bl_description = "Render the selected pass(es) for every active capture camera (cancellable with ESC)"
    bl_options = {"REGISTER"}

    _timer = None

    def invoke(self, context, event):
        try:
            self._prepare(context)
        except Exception as exc:  # noqa: BLE001 - surface to UI
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self._timer = context.window_manager.event_timer_add(0.05, window=context.window)
        context.window_manager.modal_handler_add(self)
        context.window_manager.progress_begin(0, self._total_views)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        try:
            self._prepare(context)
        except Exception as exc:  # noqa: BLE001
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        try:
            while True:
                if self._index >= len(self._cameras):
                    self._end_pass(context)
                    if self._pass_index + 1 >= len(self._pass_plans):
                        break
                    self._pass_index += 1
                    self._start_pass(context)
                    continue
                self._render_next(context)
        except Exception as exc:  # noqa: BLE001
            self.report({"ERROR"}, f"Render failed: {exc}")
            self._finish(context, cancelled=True)
            return {"CANCELLED"}
        self._finish(context, cancelled=False)
        return {"FINISHED"}

    # -- setup ----------------------------------------------------------- #

    def _apply_render_settings(self, scene, config):
        """Apply the frozen capture settings (re-applied before every frame)."""
        scene.render.engine = config["engine"]
        scene.render.resolution_x = config["res_x"]
        scene.render.resolution_y = config["res_y"]
        scene.render.resolution_percentage = 100
        scene.render.film_transparent = config["background"] == "ALPHA" or self._use_compositor
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGBA"
        scene.render.image_settings.color_depth = config["color_depth"]
        scene.render.image_settings.compression = 15
        scene.render.use_motion_blur = False
        scene.render.use_compositing = self._use_compositor
        # Deterministic capture output: no dithering (it would also turn the
        # binary mask into 1/254 grays), no burned-in stamp, no border/crop,
        # and never route the frame through the sequencer.
        scene.render.dither_intensity = 0.0
        scene.render.use_stamp = False
        scene.render.use_border = False
        scene.render.use_crop_to_border = False
        scene.render.use_sequencer = False

        # render samples (+ no denoise for photogrammetry fidelity)
        samples = config["samples"]
        if config["engine"] == "BLENDER_EEVEE":
            scene.eevee.taa_render_samples = samples
            # Splat capture does not need shadow maps or screen-space
            # raytracing: both only cost GPU time and add view-dependent light.
            scene.eevee.use_shadows = False
            scene.eevee.use_raytracing = False
        elif config["engine"] == "CYCLES" and hasattr(scene, "cycles"):
            scene.cycles.samples = samples
            scene.cycles.use_denoising = False

        try:
            scene.view_settings.view_transform = "Standard"
            scene.view_settings.look = "None"
            scene.view_settings.exposure = 0.0
        except Exception:  # noqa: BLE001 - OCIO config may vary
            pass

    def _prepare(self, context):
        scene = context.scene
        settings = scene.splat_capture

        if not bpy.data.filepath:
            raise RuntimeError("Save the .blend before rendering (output uses a // path)")

        splat_obj = splat.find_splat(context, settings.splat_object)
        if splat_obj is None:
            raise RuntimeError("Pick the splat to capture in the Splat field")

        # Validate cameras before creating folders, volumes or clipped copies.
        self._cameras = _enabled_cameras(scene)
        if not self._cameras:
            raise RuntimeError("No active cameras in SplatCapture_Cameras (generate cameras first)")

        self._settings = settings
        self._original_splat = splat_obj
        self._sh_names = splat.sh_attribute_names(splat_obj)

        stamp = _timestamp()
        out_root = bpy.path.abspath(settings.output_dir or "//render/")
        self._batch_stamp = stamp
        self._batch_dir = os.path.join(out_root, stamp)
        os.makedirs(self._batch_dir, exist_ok=True)

        pass_names = self._pass_names(settings)
        self._pass_plans = []
        for name in pass_names:
            plan = {
                "name": name,
                "label": name.capitalize(),
                "strip_sh": name == "flat",
                "mask": self._mask_for_pass(settings, name),
                "out_dir": os.path.join(self._batch_dir, name),
                "copy_name": None,
            }
            os.makedirs(plan["out_dir"], exist_ok=True)
            self._pass_plans.append(plan)

        # The volume is only needed when a pass clips the splat or strips the SH
        # bands; a Lit pass without clipping renders the original object.
        needs_volume = any(
            self._pass_needs_volume(settings, plan["name"]) for plan in self._pass_plans
        )
        self._volume_obj = self._resolve_volume(settings) if needs_volume else None

        # snapshot scene state before any temporary object or setting is touched
        self._snapshot = {
            "camera": scene.camera,
            "filepath": scene.render.filepath,
            "engine": scene.render.engine,
            "film_transparent": scene.render.film_transparent,
            "res_x": scene.render.resolution_x,
            "res_y": scene.render.resolution_y,
            "res_pct": scene.render.resolution_percentage,
            "use_compositing": scene.render.use_compositing,
            "use_lock_interface": scene.render.use_lock_interface,
            "dither_intensity": scene.render.dither_intensity,
            "use_stamp": scene.render.use_stamp,
            "use_border": scene.render.use_border,
            "use_crop_to_border": scene.render.use_crop_to_border,
            "use_sequencer": scene.render.use_sequencer,
            "image_format": scene.render.image_settings.file_format,
            "image_color_mode": scene.render.image_settings.color_mode,
            "image_color_depth": scene.render.image_settings.color_depth,
            "image_compression": scene.render.image_settings.compression,
            "use_motion_blur": scene.render.use_motion_blur,
            "view_transform": scene.view_settings.view_transform,
            "look": scene.view_settings.look,
            "exposure": scene.view_settings.exposure,
            "hide_render": {o.name: o.hide_render for o in scene.objects},
            "world_color": tuple(scene.world.color) if scene.world else None,
            "world_bg_color": _world_bg_color(scene.world),
            "eevee_taa_render_samples": scene.eevee.taa_render_samples,
            "eevee_use_shadows": scene.eevee.use_shadows,
            "eevee_use_raytracing": scene.eevee.use_raytracing,
            "cycles_samples": scene.cycles.samples if hasattr(scene, "cycles") else None,
            "cycles_use_denoising": scene.cycles.use_denoising if hasattr(scene, "cycles") else None,
        }

        # scene.render settings: freeze the config so mid-batch edits cannot leak in
        self._render_config = {
            "engine": settings.engine,
            "res_x": settings.resolution_x,
            "res_y": settings.resolution_y,
            "background": settings.background,
            "samples": getattr(settings, "samples", 64),
            "color_depth": getattr(settings, "color_depth", "8"),
        }

        self._render_info = {
            "engine": settings.engine,
            "resolution": [settings.resolution_x, settings.resolution_y],
            "background": settings.background,
            "isolate_splat": settings.isolate_splat,
            "pass_mode": settings.pass_mode,
            "mask_pass": settings.mask_pass,
            "clip_splats": settings.clip_splats,
            "bounds_percentile": getattr(settings, "bounds_percentile", 0.1),
            "padding": settings.padding,
            "margin": settings.margin,
            "lens": settings.lens,
            "overlap": settings.overlap,
            "samples": getattr(settings, "samples", 64),
            "color_depth": getattr(settings, "color_depth", "8"),
            "fit_per_camera": getattr(settings, "fit_per_camera", False),
            "fit_per_camera_mode": getattr(settings, "fit_per_camera_mode", "VOLUME"),
            "alpha_threshold": float(getattr(settings, "alpha_threshold", 0.0)),
            "export_masks": compositor.masks_enabled(settings),
            "camera_count": len(self._cameras),
        }
        # world color for solid background (Blender 5.3 node-tree World)
        if scene.world and settings.background == "SOLID":
            _apply_world_color(scene.world, tuple(settings.bg_color))

        self._total_views = len(self._cameras) * len(self._pass_plans)
        self._pass_index = 0
        self._index = 0
        self._pass_rendered = 0
        self._rendered = 0
        self._started = time.perf_counter()
        self._timings = []
        self._timings_by_pass = {plan["name"]: [] for plan in self._pass_plans}
        self._rendered_by_pass = {plan["name"]: 0 for plan in self._pass_plans}
        self._current_pass = None
        self._cancelled_pass = None
        self._copy = None
        self._comp = None
        self._use_compositor = False

        # lock the UI so the viewport does not compete with the renderer
        scene.render.use_lock_interface = True

        progress.begin(self._total_views)
        context.window_manager.progress_begin(0, self._total_views)
        try:
            self._start_pass(context)
        except Exception:
            self._end_pass(context)
            raise

    def _pass_names(self, settings):
        """Return the passes to render, in order."""
        if settings.pass_mode == "FLAT":
            return ["flat"]
        if settings.pass_mode == "LIT":
            return ["lit"]
        if not self._sh_names:
            self.report({"WARNING"}, "Splat has no SH bands; Lit pass skipped")
            return ["flat"]
        return ["flat", "lit"]

    def _mask_for_pass(self, settings, pass_name):
        """Whether this pass writes a .mask.png."""
        if not compositor.masks_enabled(settings):
            return False
        if settings.pass_mode != "BOTH":
            return True
        return settings.mask_pass == "BOTH" or settings.mask_pass == pass_name.upper()

    def _pass_needs_volume(self, settings, pass_name):
        """A Flat pass also needs the volume to strip the SH bands."""
        return bool(settings.clip_splats) or (pass_name == "flat" and bool(self._sh_names))

    def _resolve_volume(self, settings):
        volume_obj = volume.active_volume(settings)
        if volume_obj is not None:
            return volume_obj
        if settings.volume_source == "EXISTING":
            raise RuntimeError("Pick the object to use as the capture volume")
        raise RuntimeError("Create the capture volume first (Create Capture Volume)")

    def _volume_kind(self, volume_obj, settings):
        if volume_obj is not None:
            kind = volume_obj.get("splat_capture_kind")
            if kind:
                return kind
        return settings.volume_type

    # -- passes ---------------------------------------------------------- #

    def _start_pass(self, context):
        scene = context.scene
        settings = self._settings
        plan = self._pass_plans[self._pass_index]
        self._current_pass = plan
        self._index = 0
        self._pass_rendered = 0
        self._timings = []

        kind = self._volume_kind(self._volume_obj, settings)
        if settings.clip_splats or (plan["strip_sh"] and self._sh_names):
            copy, _mod = gn_clip.make_clipped_copy(
                self._original_splat,
                self._volume_obj,
                self._sh_names,
                plan["strip_sh"],
                kind,
            )
            self._copy = copy
            plan["copy_name"] = copy.name
            hide_target = copy
        else:
            self._copy = None
            hide_target = self._original_splat

        self._hide_target = hide_target

        self._use_compositor = compositor.is_needed(settings, export_mask=plan["mask"])
        if self._use_compositor:
            self._comp = compositor.build(
                scene,
                background=settings.background,
                bg_color=tuple(settings.bg_color),
                threshold=float(getattr(settings, "alpha_threshold", 0.0)),
                export_mask=plan["mask"],
            )
        else:
            self._comp = None

        self._apply_render_settings(scene, self._render_config)
        self._apply_isolation(scene, settings, hide_target)
        _set_status(context, f"Rendering {plan['label']} 0/{len(self._cameras)} | ESC to cancel")
        _tag_redraw(context)

    def _apply_isolation(self, scene, settings, hide_target):
        if settings.isolate_splat:
            keep = {hide_target.name, "SplatCapture_Target"}
            for obj in scene.objects:
                if obj.type == "CAMERA":
                    continue
                obj.hide_render = obj.name not in keep
            hide_target.hide_render = False
        self._original_splat.hide_render = hide_target != self._original_splat

    def _end_pass(self, context):
        """Drop the temporary copy and compositor of the pass that just ended."""
        scene = context.scene
        compositor.remove(scene, getattr(self, "_comp", None))
        self._comp = None
        copy = getattr(self, "_copy", None)
        if copy is not None:
            try:
                bpy.data.objects.remove(copy, do_unlink=True)
            except Exception:  # noqa: BLE001 - already removed
                pass
            self._copy = None
        self._current_pass = None
        self._use_compositor = False

    # -- rendering ------------------------------------------------------- #

    def _render_next(self, context):
        scene = context.scene
        plan = self._current_pass
        self._apply_render_settings(scene, self._render_config)
        cam = self._cameras[self._index]
        scene.camera = cam
        stem = f"view_{self._pass_rendered + 1:04d}"
        filename = f"{stem}.png"
        scene.render.filepath = os.path.join(plan["out_dir"], filename)
        if self._comp is not None:
            compositor.set_mask_target(self._comp, plan["out_dir"], stem)
        started = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        elapsed = time.perf_counter() - started
        self._timings.append(elapsed)
        self._timings_by_pass[plan["name"]].append(elapsed)
        self._rendered += 1
        self._rendered_by_pass[plan["name"]] += 1
        self._pass_rendered += 1
        self._index += 1
        progress.update(self._rendered)
        context.window_manager.progress_update(self._rendered)
        _set_status(
            context,
            f"Rendering {plan['label']} {self._pass_rendered}/{len(self._cameras)} | ESC to cancel",
        )
        _tag_redraw(context)

    # -- modal ----------------------------------------------------------- #

    def modal(self, context, event):
        if event.type in {"ESC", "RIGHTMOUSE"}:
            self._finish(context, cancelled=True)
            return {"CANCELLED"}

        if event.type == "TIMER":
            try:
                if self._index >= len(self._cameras):
                    self._end_pass(context)
                    if self._pass_index + 1 >= len(self._pass_plans):
                        self._finish(context, cancelled=False)
                        return {"FINISHED"}
                    self._pass_index += 1
                    self._start_pass(context)
                    return {"PASS_THROUGH"}
                self._render_next(context)
            except Exception as exc:  # noqa: BLE001
                self.report({"ERROR"}, f"Render failed: {exc}")
                self._finish(context, cancelled=True)
                return {"CANCELLED"}

        return {"PASS_THROUGH"}

    # -- cleanup --------------------------------------------------------- #

    def _finish(self, context, cancelled):
        scene = context.scene
        snap = self._snapshot

        if getattr(self, "_current_pass", None) is not None and cancelled:
            self._cancelled_pass = self._current_pass["name"]
        self._end_pass(context)

        if self._timer is not None:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        context.window_manager.progress_end()
        progress.end()
        _set_status(context, None)
        _tag_redraw(context)

        scene.camera = snap["camera"]
        scene.render.filepath = snap["filepath"]
        scene.render.engine = snap["engine"]
        scene.render.film_transparent = snap["film_transparent"]
        scene.render.resolution_x = snap["res_x"]
        scene.render.resolution_y = snap["res_y"]
        scene.render.resolution_percentage = snap["res_pct"]
        scene.render.use_compositing = snap["use_compositing"]
        scene.render.use_lock_interface = snap["use_lock_interface"]
        scene.render.dither_intensity = snap["dither_intensity"]
        scene.render.use_stamp = snap["use_stamp"]
        scene.render.use_border = snap["use_border"]
        scene.render.use_crop_to_border = snap["use_crop_to_border"]
        scene.render.use_sequencer = snap["use_sequencer"]
        # restore image output settings (file_format first: it clamps the others)
        scene.render.image_settings.file_format = snap["image_format"]
        scene.render.image_settings.color_mode = snap["image_color_mode"]
        scene.render.image_settings.color_depth = snap["image_color_depth"]
        scene.render.image_settings.compression = snap["image_compression"]
        scene.render.use_motion_blur = snap["use_motion_blur"]
        # restore samples
        scene.eevee.taa_render_samples = snap["eevee_taa_render_samples"]
        scene.eevee.use_shadows = snap["eevee_use_shadows"]
        scene.eevee.use_raytracing = snap["eevee_use_raytracing"]
        if hasattr(scene, "cycles") and snap.get("cycles_samples") is not None:
            scene.cycles.samples = snap["cycles_samples"]
            scene.cycles.use_denoising = snap["cycles_use_denoising"]
        # restore world background
        if scene.world:
            if snap.get("world_color") is not None:
                scene.world.color = snap["world_color"]
            _restore_world_bg(scene.world, snap.get("world_bg_color"))
        try:
            scene.view_settings.view_transform = snap["view_transform"]
            scene.view_settings.look = snap["look"]
            scene.view_settings.exposure = snap["exposure"]
        except Exception:  # noqa: BLE001
            pass
        for name, hidden in snap["hide_render"].items():
            obj = bpy.data.objects.get(name)
            if obj is not None:
                obj.hide_render = hidden

        self._write_report(scene, cancelled=cancelled)

    def _write_report(self, scene, cancelled=False):
        elapsed = time.perf_counter() - self._started
        all_timings = [t for values in self._timings_by_pass.values() for t in values]
        timings = all_timings or [0.0]

        passes_report = {}
        for plan in self._pass_plans:
            pass_timings = self._timings_by_pass.get(plan["name"], [])
            passes_report[plan["name"]] = {
                "output_dir": plan["out_dir"],
                "views_rendered": self._rendered_by_pass.get(plan["name"], 0),
                "export_masks": plan["mask"],
                "clipped_copy": plan["copy_name"],
                "seconds_per_view": pass_timings,
                "mean_seconds_per_view": (
                    sum(pass_timings) / len(pass_timings) if pass_timings else 0.0
                ),
            }

        report = {
            "addon": "splat_orbit_capture",
            "blender": bpy.app.version_string,
            "timestamp": self._batch_stamp,
            "cancelled": cancelled,
            "cancelled_pass": self._cancelled_pass,
            "splat": self._original_splat.name,
            "splat_points": splat.point_count(self._original_splat),
            "views_rendered": self._rendered,
            "output_dir": self._batch_dir,
            "passes": passes_report,
            "render": self._render_info,
            "timing": {
                "total_seconds": elapsed,
                "seconds_per_view": timings,
                "mean_seconds_per_view": sum(timings) / len(timings),
            },
        }
        path = os.path.join(self._batch_dir, REPORT_NAME)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)

        self.report({"INFO"}, f"Rendered {self._rendered} views -> {self._batch_dir}")
