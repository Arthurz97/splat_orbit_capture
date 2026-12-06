"""Compositor effect for the alpha threshold and binary photogrammetry masks.

The effect is built only while a capture batch needs it:

* ``export_masks_solid`` / ``export_masks_alpha`` need a transparent render so
  the mask can be taken from the render coverage; in ``SOLID`` the solid color
  is composed back with an ``Alpha Over`` node.
* ``alpha_threshold`` above zero needs the same coverage to discard faint
  splat pixels before saving the color image.

With neither active the render keeps the original pipeline untouched.
"""

import bpy

EFFECT_NAME = "SplatCapture_Compositor"
GROUP_NAME = "SplatCapture_Compositor"
MASK_ITEM_NAME = "mask"


def masks_enabled(settings):
    """Whether the active background mode writes a .mask.png."""
    attr = "export_masks_solid" if settings.background == "SOLID" else "export_masks_alpha"
    return bool(getattr(settings, attr, False))


def is_needed(settings, export_mask=None):
    """Return True when a render pass has to go through the compositor.

    ``export_mask`` overrides the background master when a pass decides on its
    own whether it writes a mask (Both mode); ``None`` falls back to the master.
    """
    if float(getattr(settings, "alpha_threshold", 0.0)) > 0.0:
        return True
    if export_mask is None:
        export_mask = masks_enabled(settings)
    return bool(export_mask)


class CompositorSetup:
    """Handle to the temporary effect, kept so it can be removed afterwards."""

    def __init__(self, effect_name, tree_name, output_file, mask_enabled, disabled_effects):
        self.effect_name = effect_name
        self.tree_name = tree_name
        self.output_file = output_file
        self.mask_enabled = mask_enabled
        self.disabled_effects = disabled_effects


def _remove_existing(scene):
    """Drop an effect/node group left behind by an interrupted batch."""
    effect = scene.compositor_effects.get(EFFECT_NAME)
    if effect is not None:
        scene.compositor_effects.remove(effect)
    tree = bpy.data.node_groups.get(GROUP_NAME)
    if tree is not None:
        bpy.data.node_groups.remove(tree)


def build(scene, background, bg_color, threshold, export_mask):
    """Create the temporary scene effect and return its handle."""
    _remove_existing(scene)

    tree = bpy.data.node_groups.new(GROUP_NAME, "CompositorNodeTree")
    tree.interface.new_socket("Image", in_out="INPUT", socket_type="NodeSocketColor")
    tree.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")

    effect = scene.compositor_effects.new(EFFECT_NAME)
    effect.node_group = tree
    effect.enable_for_preview = False
    effect.enable_for_render = True

    # Disable every other effect so the mask always reads the raw coverage.
    disabled = []
    for other in scene.compositor_effects:
        if other.name == effect.name:
            continue
        disabled.append((other.name, other.enable_for_render))
        other.enable_for_render = False

    nodes, links = tree.nodes, tree.links
    group_in = nodes.new("NodeGroupInput")
    group_out = nodes.new("NodeGroupOutput")
    separate = nodes.new("CompositorNodeSeparateColor")
    threshold_node = nodes.new("ShaderNodeMath")
    mix = nodes.new("ShaderNodeMix")
    alpha_over = nodes.new("CompositorNodeAlphaOver")
    combine = nodes.new("CompositorNodeCombineColor")

    group_in.location = (-700, 0)
    separate.location = (-500, 120)
    threshold_node.location = (-300, 120)
    mix.location = (-60, 0)
    alpha_over.location = (160, 0)
    group_out.location = (380, 0)
    combine.location = (-60, -220)

    # Coverage -> binary cut (GREATER_THAN keeps every pixel above the threshold)
    links.new(group_in.outputs["Image"], separate.inputs["Image"])
    links.new(separate.outputs["Alpha"], threshold_node.inputs[0])
    threshold_node.operation = "GREATER_THAN"
    threshold_node.inputs[1].default_value = float(threshold)

    # Color: keep the render where the mask is white, transparent where black
    mix.data_type = "RGBA"
    mix.blend_type = "MIX"
    links.new(threshold_node.outputs[0], mix.inputs[0])
    mix.inputs[6].default_value = (0.0, 0.0, 0.0, 0.0)
    links.new(group_in.outputs["Image"], mix.inputs[7])

    if background == "SOLID":
        alpha_over.inputs[0].default_value = (
            float(bg_color[0]),
            float(bg_color[1]),
            float(bg_color[2]),
            1.0,
        )
        alpha_over.inputs[2].default_value = 1.0
        links.new(mix.outputs[2], alpha_over.inputs[1])
        links.new(alpha_over.outputs["Image"], group_out.inputs["Image"])
    else:
        links.new(mix.outputs[2], group_out.inputs["Image"])

    output_file = None
    if export_mask:
        output_file = nodes.new("CompositorNodeOutputFile")
        output_file.location = (160, -260)
        item = output_file.file_output_items.new("RGBA", MASK_ITEM_NAME)
        links.new(threshold_node.outputs[0], combine.inputs["Red"])
        links.new(threshold_node.outputs[0], combine.inputs["Green"])
        links.new(threshold_node.outputs[0], combine.inputs["Blue"])
        combine.inputs["Alpha"].default_value = 1.0
        links.new(combine.outputs["Image"], output_file.inputs[0])

        output_file.use_file_extension = True
        # Store the mask as data: no view transform, no dithering.
        output_file.save_as_render = False
        item.save_as_render = False
        output_file.format.media_type = "IMAGE"
        output_file.format.file_format = "PNG"
        output_file.format.color_mode = "RGB"
        output_file.format.color_depth = "8"
        output_file.format.compression = 15

    return CompositorSetup(
        effect_name=effect.name,
        tree_name=tree.name,
        output_file=output_file,
        mask_enabled=output_file is not None,
        disabled_effects=disabled,
    )


def set_mask_target(setup, directory, basename):
    """Point the File Output node at ``<directory>/<basename>.mask.png``."""
    if setup is None or setup.output_file is None:
        return
    setup.output_file.directory = directory
    setup.output_file.file_name = basename + "."


def remove(scene, setup):
    """Remove the temporary effect and restore the effects disabled by build()."""
    if setup is None:
        return
    for name, enabled in setup.disabled_effects:
        effect = scene.compositor_effects.get(name)
        if effect is not None:
            effect.enable_for_render = enabled
    effect = scene.compositor_effects.get(setup.effect_name)
    if effect is not None:
        scene.compositor_effects.remove(effect)
    tree = bpy.data.node_groups.get(setup.tree_name)
    if tree is not None:
        bpy.data.node_groups.remove(tree)
