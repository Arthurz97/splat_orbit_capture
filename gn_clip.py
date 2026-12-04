"""Geometry Nodes clip applied to a shared-data copy of the splat."""

import bpy

CLIP_SUFFIX = "_capture_clip"
CLIP_GROUP = "SplatCaptureClip"


def _build_clip_group(name, volume_obj, sh_names, volume_kind="BOX"):
    group = bpy.data.node_groups.new(name, "GeometryNodeTree")
    group.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    group.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")

    nodes = group.nodes
    links = group.links

    group_in = nodes.new("NodeGroupInput")
    group_out = nodes.new("NodeGroupOutput")

    info = nodes.new("GeometryNodeObjectInfo")
    info.inputs["Object"].default_value = volume_obj
    info.transform_space = "RELATIVE"

    invert = nodes.new("FunctionNodeInvertMatrix")
    position = nodes.new("GeometryNodeInputPosition")
    to_local = nodes.new("FunctionNodeTransformPoint")
    links.new(info.outputs["Transform"], invert.inputs["Matrix"])
    links.new(position.outputs["Position"], to_local.inputs["Vector"])
    links.new(invert.outputs["Matrix"], to_local.inputs["Transform"])

    inside = None

    if volume_kind == "SPHERE":
        length = nodes.new("ShaderNodeVectorMath")
        length.operation = "LENGTH"
        links.new(to_local.outputs["Vector"], length.inputs[0])
        compare = nodes.new("FunctionNodeCompare")
        compare.data_type = "FLOAT"
        compare.operation = "LESS_THAN"
        compare.inputs[1].default_value = 0.5
        links.new(length.outputs["Value"], compare.inputs[0])
        inside = compare.outputs["Result"]
    elif volume_kind == "CYLINDER":
        separate0 = nodes.new("ShaderNodeSeparateXYZ")
        links.new(to_local.outputs["Vector"], separate0.inputs[0])
        combine = nodes.new("ShaderNodeCombineXYZ")
        links.new(separate0.outputs["X"], combine.inputs[0])
        links.new(separate0.outputs["Y"], combine.inputs[1])
        length = nodes.new("ShaderNodeVectorMath")
        length.operation = "LENGTH"
        links.new(combine.outputs["Vector"], length.inputs[0])
        radial = nodes.new("FunctionNodeCompare")
        radial.data_type = "FLOAT"
        radial.operation = "LESS_THAN"
        radial.inputs[1].default_value = 0.5
        links.new(length.outputs["Value"], radial.inputs[0])
        absz = nodes.new("ShaderNodeMath")
        absz.operation = "ABSOLUTE"
        links.new(separate0.outputs["Z"], absz.inputs[0])
        vert = nodes.new("FunctionNodeCompare")
        vert.data_type = "FLOAT"
        vert.operation = "LESS_THAN"
        vert.inputs[1].default_value = 0.5
        links.new(absz.outputs["Value"], vert.inputs[0])
        and_node = nodes.new("FunctionNodeBooleanMath")
        and_node.operation = "AND"
        links.new(radial.outputs["Result"], and_node.inputs[0])
        links.new(vert.outputs["Result"], and_node.inputs[1])
        inside = and_node.outputs["Boolean"]
    else:  # BOX
        absolute = nodes.new("ShaderNodeVectorMath")
        absolute.operation = "ABSOLUTE"
        links.new(to_local.outputs["Vector"], absolute.inputs[0])
        separate = nodes.new("ShaderNodeSeparateXYZ")
        links.new(absolute.outputs["Vector"], separate.inputs[0])
        for axis in ("X", "Y", "Z"):
            compare = nodes.new("FunctionNodeCompare")
            compare.data_type = "FLOAT"
            compare.operation = "LESS_THAN"
            compare.inputs[1].default_value = 0.5
            links.new(separate.outputs[axis], compare.inputs[0])
            if inside is None:
                inside = compare.outputs["Result"]
            else:
                and_node = nodes.new("FunctionNodeBooleanMath")
                and_node.operation = "AND"
                links.new(inside, and_node.inputs[0])
                links.new(compare.outputs["Result"], and_node.inputs[1])
                inside = and_node.outputs["Boolean"]

    not_inside = nodes.new("FunctionNodeBooleanMath")
    not_inside.operation = "NOT"
    links.new(inside, not_inside.inputs[0])

    delete = nodes.new("GeometryNodeDeleteGeometry")
    delete.domain = "POINT"
    links.new(group_in.outputs["Geometry"], delete.inputs["Geometry"])
    links.new(not_inside.outputs["Boolean"], delete.inputs["Selection"])

    tail = delete.outputs["Geometry"]
    for sh_name in sh_names:
        remove = nodes.new("GeometryNodeRemoveAttribute")
        remove.inputs["Name"].default_value = sh_name
        links.new(tail, remove.inputs["Geometry"])
        tail = remove.outputs["Geometry"]

    set_type = nodes.new("GeometryNodePointsSetType")
    set_type.inputs["Type"].default_value = "3D Gaussian Splat"
    links.new(tail, set_type.inputs["Points"])
    tail = set_type.outputs["Points"]

    links.new(tail, group_out.inputs["Geometry"])
    return group


def make_clipped_copy(splat, volume, sh_names, diffuse_only, volume_kind="BOX", suffix=CLIP_SUFFIX):
    """Duplicate `splat` sharing the same data-block and add a clip modifier."""
    copy_name = splat.name + suffix

    existing = bpy.data.objects.get(copy_name)
    if existing is not None:
        bpy.data.objects.remove(existing, do_unlink=True)

    copy = splat.copy()
    copy.name = copy_name
    copy.data = splat.data  # share the same point cloud, no duplication
    copy.matrix_world = splat.matrix_world.copy()
    copy.hide_render = False
    copy.hide_viewport = False
    copy["splat_capture_helper"] = True

    for coll in list(copy.users_collection):
        coll.objects.unlink(copy)
    target_coll = bpy.data.collections.get("SplatCapture_Clipped")
    if target_coll is None:
        target_coll = bpy.data.collections.new("SplatCapture_Clipped")
        bpy.context.scene.collection.children.link(target_coll)
    target_coll.objects.link(copy)

    group_name = f"{CLIP_GROUP}.{volume_kind}"
    old = bpy.data.node_groups.get(group_name)
    if old is not None:
        bpy.data.node_groups.remove(old)
    group = _build_clip_group(group_name, volume, sh_names if diffuse_only else [], volume_kind)

    modifier = copy.modifiers.new("SplatCaptureClip", "NODES")
    modifier.node_group = group
    return copy, modifier


def clear_clip(obj):
    for mod in list(obj.modifiers):
        if mod.type == "NODES":
            obj.modifiers.remove(mod)
