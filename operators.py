"""Operators for splat_orbit_capture."""

import bpy

from . import cameras, splat, volume


class SPLATCAP_OT_create_volume(bpy.types.Operator):
    bl_idname = "splat_capture.create_volume"
    bl_label = "Create Capture Volume"
    bl_description = "Create or rebuild the wireframe capture volume from the splat bounds"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        settings = scene.splat_capture
        splat_obj = splat.find_splat(context, settings.splat_object)
        if splat_obj is None:
            self.report({"ERROR"}, "Pick the splat to capture in the Splat field")
            return {"CANCELLED"}

        # Existing objects are never created or rebuilt here; only validated.
        if settings.volume_source == "EXISTING":
            if settings.volume_object is None:
                self.report({"ERROR"}, "Pick the object to use as the capture volume")
                return {"CANCELLED"}
            self.report({"INFO"}, f"Using {settings.volume_object.name} as capture volume")
            return {"FINISHED"}

        # AUTO always refits so volume_type / padding changes apply; the rotation
        # of an existing volume is preserved.
        vol = volume.create_volume(
            splat_obj,
            source="AUTO",
            volume_type=settings.volume_type,
            padding=settings.padding,
            bounds_percentile=settings.bounds_percentile,
            name=volume.VOLUME_NAME,
        )
        settings.volume_object = vol
        self.report({"INFO"}, "Capture volume ready")
        return {"FINISHED"}


class SPLATCAP_OT_refit_volume(bpy.types.Operator):
    bl_idname = "splat_capture.refit_volume"
    bl_label = "Refit Volume"
    bl_description = "Recenter and resize the generated capture volume using its current rotation"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.splat_capture
        splat_obj = splat.find_splat(context, settings.splat_object)
        if splat_obj is None:
            self.report({"ERROR"}, "Pick the splat to capture in the Splat field")
            return {"CANCELLED"}

        vol = volume.active_volume(settings)
        if vol is None:
            self.report({"ERROR"}, "Create the capture volume first (Create Capture Volume)")
            return {"CANCELLED"}
        if not vol.get("splat_capture_helper"):
            self.report({"ERROR"}, "Refit only works on the generated capture volume")
            return {"CANCELLED"}

        volume.fit_volume(vol, splat_obj, settings.padding, settings.bounds_percentile)
        self.report({"INFO"}, "Capture volume refit")
        return {"FINISHED"}


class SPLATCAP_OT_generate_cameras(bpy.types.Operator):
    bl_idname = "splat_capture.generate_cameras"
    bl_label = "Generate Cameras"
    bl_description = "Generate capture cameras from the current strategy and framing settings"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        settings = scene.splat_capture

        # sync viewport framing with configured render resolution
        scene.render.resolution_x = settings.resolution_x
        scene.render.resolution_y = settings.resolution_y
        scene.render.resolution_percentage = 100

        splat_obj = splat.find_splat(context, settings.splat_object)
        if splat_obj is None:
            self.report({"ERROR"}, "Pick the splat to capture in the Splat field")
            return {"CANCELLED"}

        vol = volume.active_volume(settings)
        if vol is None:
            if settings.volume_source == "EXISTING":
                self.report({"ERROR"}, "Pick the object to use as the capture volume")
            else:
                self.report({"ERROR"}, "Create the capture volume first (Create Capture Volume)")
            return {"CANCELLED"}

        center = volume.volume_world_center(vol)
        radius = volume.volume_radius(vol)

        fit_points = None
        if settings.fit_per_camera and settings.fit_per_camera_mode == "SPLAT_POINTS":
            fit_points = splat.points_for_framing(
                splat_obj, vol, clip_to_volume=settings.clip_splats
            )

        made = cameras.generate_cameras(
            scene, settings, center, radius,
            corners=volume.volume_world_corners(vol),
            fit_points=fit_points,
        )
        self.report({"INFO"}, f"Generated {len(made)} cameras")
        return {"FINISHED"}


class SPLATCAP_OT_add_camera_from_view(bpy.types.Operator):
    bl_idname = "splat_capture.add_camera_from_view"
    bl_label = "Add Camera from View"
    bl_description = "Add a camera at the current 3D viewport position and orientation"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        coll = bpy.data.collections.get(cameras.CAMERA_COLLECTION)
        if coll is None:
            coll = bpy.data.collections.new(cameras.CAMERA_COLLECTION)
            scene.collection.children.link(coll)

        name = f"cam_manual_{len(coll.objects) + 1:04d}"
        cam_data = bpy.data.cameras.new(name)
        cam = bpy.data.objects.new(name, cam_data)
        coll.objects.link(cam)

        rv3d = None
        if context.space_data and context.space_data.type == "VIEW_3D":
            rv3d = context.space_data.region_3d
        if rv3d is not None:
            cam.matrix_world = rv3d.view_matrix.inverted()
        elif scene.camera is not None:
            cam.matrix_world = scene.camera.matrix_world.copy()

        cam_data.lens = scene.splat_capture.lens
        cam_data.sensor_width = 36.0
        cam["enabled"] = True
        cam["splat_capture_helper"] = True
        self.report({"INFO"}, f"Added {name}")
        return {"FINISHED"}


class SPLATCAP_OT_clear_cameras(bpy.types.Operator):
    bl_idname = "splat_capture.clear_cameras"
    bl_label = "Clear Cameras"
    bl_description = "Delete all capture cameras and their collection"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        cameras.clear_cameras(context.scene)
        self.report({"INFO"}, "Cleared capture cameras")
        return {"FINISHED"}


CLASSES = [
    SPLATCAP_OT_create_volume,
    SPLATCAP_OT_refit_volume,
    SPLATCAP_OT_generate_cameras,
    SPLATCAP_OT_add_camera_from_view,
    SPLATCAP_OT_clear_cameras,
]
