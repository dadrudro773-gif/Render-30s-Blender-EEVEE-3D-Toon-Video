"""
What-If Studio v4.0 — Professional Blender 4.0 EEVEE 3D-Toon Cinema Renderer
- Built-in organic capsule/bevel Hero rig (zero detached limbs, zero shrinking subsurf cylinders).
- Supports drop-in external rigged 3D characters at assets/hero.glb or assets/hero.fbx.
- 3-tone anime cel-shader with real soft EEVEE shadows, ambient occlusion, warm rim light,
  procedural wood/tile/fabric surface detail, and crisp #1E0B4B inverted-hull outlines.
- Richly dressed Bedroom, Bathroom, and Living Room sets with windows, plants, props & practical lamps.
- Clean rule-of-thirds cinema framing across all 9 shots with smooth easing and lip-sync.
"""

import argparse
import json
import math
import os
import sys
import bpy
import bmesh
from mathutils import Vector, Euler, Matrix

# =========================================================================
# 0. CLI ARGS & LIP-SYNC DATA
# =========================================================================
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
parser = argparse.ArgumentParser()
parser.add_argument("--start", type=int, default=0)
parser.add_argument("--end", type=int, default=719)
parser.add_argument("--frames", type=str, default="", help="Optional comma-separated explicit frame list for QA preview")
parser.add_argument("--samples", type=int, default=16)
parser.add_argument("--res", type=str, default="1080p")
parser.add_argument("--out", type=str, default="out_frames")
args = parser.parse_args(argv)

FPS = 24
os.makedirs(args.out, exist_ok=True)

LIPSYNC = []
if os.path.exists("audio/lipsync_30s.json"):
    with open("audio/lipsync_30s.json", "r", encoding="utf-8") as fp:
        LIPSYNC = json.load(fp)


def smoothstep(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def lerp(a, b, t):
    return a + (b - a) * t


def lerp_vec(a, b, t):
    return tuple(lerp(a[i], b[i], t) for i in range(len(a)))


# =========================================================================
# 1. CLEAN SCENE & BLENDER 4.0 EEVEE SETUP
# =========================================================================
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"

if args.res == "1080p":
    W, H = 1920, 1080
elif args.res == "720p":
    W, H = 1280, 720
elif args.res == "preview":
    W, H = 960, 540
else:
    W, H = 1280, 720

scene.render.resolution_x = W
scene.render.resolution_y = H
scene.render.resolution_percentage = 100
scene.render.fps = FPS
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"

if hasattr(scene, "eevee"):
    ee = scene.eevee
    ee.taa_render_samples = args.samples
    if hasattr(ee, "use_gtao"):
        ee.use_gtao = True
        ee.gtao_distance = 0.75
        ee.gtao_factor = 1.2
    if hasattr(ee, "use_soft_shadows"):
        ee.use_soft_shadows = True
    if hasattr(ee, "shadow_cube_size"):
        ee.shadow_cube_size = "1024"
    if hasattr(ee, "shadow_cascade_size"):
        ee.shadow_cascade_size = "2048"
    if hasattr(ee, "use_bloom"):
        ee.use_bloom = True
        ee.bloom_intensity = 0.04
        ee.bloom_threshold = 1.05
        ee.bloom_radius = 4.5
    if hasattr(ee, "use_ssr"):
        ee.use_ssr = False

scene.view_settings.view_transform = "Standard"
scene.view_settings.look = "Medium High Contrast"
scene.view_settings.exposure = -0.05

# Subtle compositor polish (soft warmth + clean contrast)
scene.use_nodes = True
c_nt = scene.node_tree
c_nt.nodes.clear()
rl = c_nt.nodes.new("CompositorNodeRLayers")
cb = c_nt.nodes.new("CompositorNodeColorBalance")
cb.correction_method = "LIFT_GAMMA_GAIN"
cb.lift = (0.985, 0.98, 1.01)
cb.gamma = (1.01, 1.005, 0.995)
cb.gain = (1.03, 1.01, 0.98)
comp = c_nt.nodes.new("CompositorNodeComposite")
c_nt.links.new(rl.outputs["Image"], cb.inputs["Image"])
c_nt.links.new(cb.outputs["Image"], comp.inputs["Image"])

# World sky background
world = bpy.data.worlds.new("CinemaWorld")
scene.world = world
world.use_nodes = True
w_bg = world.node_tree.nodes.get("Background")
if w_bg:
    w_bg.inputs[0].default_value = (0.52, 0.72, 0.94, 1.0)
    w_bg.inputs[1].default_value = 0.45


# =========================================================================
# 2. COLOR & TOON SHADER FACTORY (INDEX-SAFE FOR BLENDER 4.0 & 4.2)
# =========================================================================
def hex_to_rgba(h, a=1.0):
    h = h.lstrip("#")
    r, g, b = tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))

    def lin(c):
        return ((c + 0.055) / 1.055) ** 2.4 if c > 0.04045 else c / 12.92

    return (lin(r), lin(g), lin(b), a)


def mix_rgba(nt, blend_type="MIX", fac=0.5, col_a=None, col_b=None):
    node = nt.nodes.new("ShaderNodeMix")
    node.data_type = "RGBA"
    node.blend_type = blend_type
    node.inputs[0].default_value = fac
    if col_a is not None:
        node.inputs[6].default_value = col_a
    if col_b is not None:
        node.inputs[7].default_value = col_b
    return node


def make_outline_mat(color_hex="#1E0B4B"):
    mat = bpy.data.materials.new("ToonOutline_Ink")
    mat.use_nodes = True
    mat.use_backface_culling = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs[0].default_value = hex_to_rgba(color_hex)
    em.inputs[1].default_value = 1.0
    nt.links.new(em.outputs[0], out.inputs[0])
    return mat


OUTLINE_MAT = make_outline_mat("#1E0B4B")


def make_emissive_mat(name, color_hex, strength=1.5):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs[0].default_value = hex_to_rgba(color_hex)
    em.inputs[1].default_value = strength
    nt.links.new(em.outputs[0], out.inputs[0])
    return mat


def make_toon_mat(name, base_hex, shadow_hex, deep_shadow_hex=None,
                  rim_strength=0.18, rim_hex="#FFF1D0",
                  pattern=None, pat_scale=6.0, pat_col_hex=None, pat_mix=0.22):
    """
    True 3-tone anime cel-shader that preserves EEVEE soft shadows and AO,
    adds controlled Fresnel rim lighting, and supports procedural textures.
    """
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    diff.inputs["Roughness"].default_value = 0.0

    s2rgb = nt.nodes.new("ShaderNodeShaderToRGB")
    nt.links.new(diff.outputs[0], s2rgb.inputs[0])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "EASE"
    if deep_shadow_hex is None:
        c = hex_to_rgba(shadow_hex)
        deep_col = (c[0] * 0.72, c[1] * 0.70, min(1.0, c[2] * 0.85), 1.0)
    else:
        deep_col = hex_to_rgba(deep_shadow_hex)

    e0 = ramp.color_ramp.elements[0]
    e0.position = 0.04
    e0.color = deep_col
    e1 = ramp.color_ramp.elements[1]
    e1.position = 0.42
    e1.color = hex_to_rgba(base_hex)
    e_mid = ramp.color_ramp.elements.new(0.24)
    e_mid.color = hex_to_rgba(shadow_hex)
    nt.links.new(s2rgb.outputs["Color"], ramp.inputs["Fac"])

    color_out = ramp.outputs["Color"]

    # Optional procedural pattern multiplied softly over cel-shaded base
    if pattern is not None and pat_col_hex is not None:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.inputs["Scale"].default_value = (pat_scale, pat_scale, pat_scale)
        nt.links.new(tc.outputs["Object"], mapping.inputs["Vector"])

        pat_fac_out = None
        if pattern == "wood":
            wave = nt.nodes.new("ShaderNodeTexWave")
            wave.wave_type = "BANDS"
            wave.bands_direction = "X"
            wave.inputs["Scale"].default_value = 1.6
            wave.inputs["Distortion"].default_value = 2.2
            wave.inputs["Detail"].default_value = 3.0
            nt.links.new(mapping.outputs["Vector"], wave.inputs["Vector"])
            pat_fac_out = wave.outputs["Fac"]
        elif pattern == "tile":
            mapping.inputs["Rotation"].default_value = (math.pi * 0.5, 0.0, 0.0)
            brick = nt.nodes.new("ShaderNodeTexBrick")
            brick.offset = 0.5
            brick.inputs["Scale"].default_value = 1.0
            brick.inputs["Mortar Size"].default_value = 0.035
            brick.inputs["Mortar Smooth"].default_value = 0.1
            brick.inputs["Brick Width"].default_value = 0.55
            brick.inputs["Row Height"].default_value = 0.28
            brick.inputs["Color1"].default_value = (0.0, 0.0, 0.0, 1.0)
            brick.inputs["Color2"].default_value = (0.14, 0.14, 0.14, 1.0)
            brick.inputs["Mortar"].default_value = (1.0, 1.0, 1.0, 1.0)
            nt.links.new(mapping.outputs["Vector"], brick.inputs["Vector"])
            pat_fac_out = brick.outputs["Color"]
        elif pattern == "checker":
            chk = nt.nodes.new("ShaderNodeTexChecker")
            chk.inputs["Scale"].default_value = 1.0
            chk.inputs["Color1"].default_value = (0.0, 0.0, 0.0, 1.0)
            chk.inputs["Color2"].default_value = (1.0, 1.0, 1.0, 1.0)
            nt.links.new(mapping.outputs["Vector"], chk.inputs["Vector"])
            pat_fac_out = chk.outputs["Fac"]
        elif pattern == "fabric":
            noise = nt.nodes.new("ShaderNodeTexNoise")
            noise.inputs["Scale"].default_value = 12.0
            noise.inputs["Detail"].default_value = 4.0
            noise.inputs["Roughness"].default_value = 0.6
            nt.links.new(mapping.outputs["Vector"], noise.inputs["Vector"])
            pat_fac_out = noise.outputs["Fac"]

        if pat_fac_out is not None:
            m_pat = mix_rgba(nt, "MIX", pat_mix)
            nt.links.new(color_out, m_pat.inputs[6])
            m_pat.inputs[7].default_value = hex_to_rgba(pat_col_hex)
            scale_fac = nt.nodes.new("ShaderNodeMath")
            scale_fac.operation = "MULTIPLY"
            scale_fac.inputs[1].default_value = pat_mix
            nt.links.new(pat_fac_out, scale_fac.inputs[0])
            nt.links.new(scale_fac.outputs[0], m_pat.inputs[0])
            color_out = m_pat.outputs[2]

    # Ambient occlusion crevice darkening
    ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao.samples = 8
    ao.inputs["Distance"].default_value = 0.35
    ao_ramp = nt.nodes.new("ShaderNodeValToRGB")
    ao_ramp.color_ramp.elements[0].position = 0.15
    ao_ramp.color_ramp.elements[0].color = (0.68, 0.65, 0.76, 1.0)
    ao_ramp.color_ramp.elements[1].position = 0.85
    ao_ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(ao.outputs["AO"], ao_ramp.inputs["Fac"])
    ao_mix = mix_rgba(nt, "MULTIPLY", 0.55)
    nt.links.new(color_out, ao_mix.inputs[6])
    nt.links.new(ao_ramp.outputs["Color"], ao_mix.inputs[7])
    color_out = ao_mix.outputs[2]

    # Controlled Fresnel rim highlight (subtle & warm)
    if rim_strength > 0.0:
        lw = nt.nodes.new("ShaderNodeLayerWeight")
        lw.inputs["Blend"].default_value = 0.28
        rr = nt.nodes.new("ShaderNodeValToRGB")
        rr.color_ramp.elements[0].position = 0.70
        rr.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        rr.color_ramp.elements[1].position = 0.88
        rr.color_ramp.elements[1].color = (rim_strength, rim_strength, rim_strength, 1.0)
        nt.links.new(lw.outputs["Facing"], rr.inputs["Fac"])
        rim_mix = mix_rgba(nt, "SCREEN", 1.0, col_b=hex_to_rgba(rim_hex))
        nt.links.new(rr.outputs["Color"], rim_mix.inputs[0])
        nt.links.new(color_out, rim_mix.inputs[6])
        color_out = rim_mix.outputs[2]

    # Output via Emission for crisp un-muddy toon look while keeping real shadow map response!
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs[1].default_value = 1.0
    nt.links.new(color_out, em.inputs[0])
    nt.links.new(em.outputs[0], out.inputs[0])
    return mat


# Shared Rich Material Palette
MAT_HOODIE = make_toon_mat("OliveHoodie", "#5E6B47", "#3D472D", "#28301D", rim_strength=0.22, pattern="fabric", pat_scale=4.0, pat_col_hex="#4A5438", pat_mix=0.22)
MAT_HOODIE_DARK = make_toon_mat("OliveHoodieDark", "#465134", "#2E3622", "#1E2415", rim_strength=0.16)
MAT_HOODIE_TRIM = make_toon_mat("HoodieTrim", "#7A8761", "#525C40", rim_strength=0.14)
MAT_DRAWSTRING = make_toon_mat("Drawstring", "#EFEAE0", "#BEB6A6", rim_strength=0.1)
MAT_JOGGER = make_toon_mat("CharcoalJogger", "#2D313B", "#1B1E26", "#111319", rim_strength=0.18, pattern="fabric", pat_scale=5.0, pat_col_hex="#20232B", pat_mix=0.2)
MAT_SNEAKER = make_toon_mat("WhiteSneaker", "#F4F3EE", "#C4C6CF", "#9DA1AF", rim_strength=0.14)
MAT_SNEAKER_SOLE = make_toon_mat("SneakerSole", "#D8D2C5", "#A49E90", rim_strength=0.06)
MAT_SKIN = make_toon_mat("WarmSkin", "#F7CEB4", "#DC9D7E", "#BE7D62", rim_strength=0.24, rim_hex="#FFEAD2")
MAT_SKIN_80 = make_toon_mat("WarmSkin80", "#EFC5AC", "#CF9174", "#B2745B", rim_strength=0.20, rim_hex="#FFE5C8")
MAT_CHEEK = make_toon_mat("CheekBlush", "#F19F92", "#D57D70", rim_strength=0.0)
MAT_HAIR_14 = make_toon_mat("ChestnutHair", "#3E261C", "#25150F", "#160C08", rim_strength=0.28, rim_hex="#FFE2BE")
MAT_HAIR_80 = make_toon_mat("SilverHair", "#CBD1DC", "#8F98A8", "#656D7D", rim_strength=0.28, rim_hex="#FFFFFF")
MAT_EYE_WHITE = make_toon_mat("EyeWhite", "#FFFFFF", "#DFE6F0", rim_strength=0.0)
MAT_IRIS = make_toon_mat("EyeIris", "#5B3A29", "#3B2418", rim_strength=0.0)
MAT_PUPIL = make_toon_mat("EyePupil", "#1A0D3A", "#110726", rim_strength=0.0)
MAT_EYELASH = make_toon_mat("Eyelash", "#1E0B4B", "#140636", rim_strength=0.0)
MAT_CATCHLIGHT = make_emissive_mat("Catchlight", "#FFFFFF", 1.35)
MAT_MOUTH = make_toon_mat("MouthInner", "#9D2B42", "#671728", rim_strength=0.0)
MAT_TONGUE = make_toon_mat("MouthTongue", "#E56B7A", "#B84958", rim_strength=0.0)
MAT_TEETH = make_toon_mat("Teeth", "#F8F6F2", "#D7D2C8", rim_strength=0.0)
MAT_GOLD = make_toon_mat("BrushedGold", "#E6B85C", "#B08230", "#7D581B", rim_strength=0.35, rim_hex="#FFF8DE")
MAT_CHROME = make_toon_mat("Chrome", "#DCE4EC", "#98A6B5", "#6B7888", rim_strength=0.40, rim_hex="#FFFFFF")
MAT_WRINKLE = make_toon_mat("WrinkleLine", "#C08269", "#9B624B", rim_strength=0.0)

# Set Materials
MAT_FLOOR_WOOD = make_toon_mat("FloorWood", "#C88E5B", "#9A653A", "#704523", rim_strength=0.04, pattern="wood", pat_scale=1.2, pat_col_hex="#8A5830", pat_mix=0.28)
MAT_DARK_WOOD = make_toon_mat("DarkWood", "#7A4C2C", "#54321B", "#3A200F", rim_strength=0.06, pattern="wood", pat_scale=2.0, pat_col_hex="#472914", pat_mix=0.25)
MAT_CREAM_WALL = make_toon_mat("CreamWall", "#F4E5CE", "#D7C1A1", "#BA9F7B", rim_strength=0.02)
MAT_WARM_WALL = make_toon_mat("WarmWall", "#EFE0C6", "#CFB795", "#B0946E", rim_strength=0.02)
MAT_BASEBOARD = make_toon_mat("Baseboard", "#FBF7F0", "#D5CEC0", rim_strength=0.04)
MAT_TEAL = make_toon_mat("TealFabric", "#397C89", "#24545E", "#163840", rim_strength=0.14, pattern="fabric", pat_scale=2.8, pat_col_hex="#235059", pat_mix=0.22)
MAT_TEAL_LIGHT = make_toon_mat("TealLight", "#4C94A2", "#316974", rim_strength=0.14)
MAT_CORAL = make_toon_mat("CoralAccent", "#DF6B45", "#AC4A2B", "#7A301A", rim_strength=0.12, pattern="fabric", pat_scale=3.0, pat_col_hex="#B54D2C", pat_mix=0.18)
MAT_MUSTARD = make_toon_mat("MustardAccent", "#E8AE42", "#B98324", "#875C14", rim_strength=0.12)
MAT_SAGE_TILE = make_toon_mat("SageTile", "#84B8AE", "#5D8F86", "#426C65", rim_strength=0.05, pattern="tile", pat_scale=1.6, pat_col_hex="#D9E8E4", pat_mix=0.45)
MAT_BATH_FLOOR = make_toon_mat("BathFloorTile", "#EDEBE4", "#C8C6BE", "#A8A69E", rim_strength=0.04, pattern="checker", pat_scale=1.4, pat_col_hex="#B8C8C4", pat_mix=0.35)
MAT_WHITE = make_toon_mat("CleanWhite", "#F8F6F1", "#D4D1C7", "#B5B0A3", rim_strength=0.05)
MAT_MIRROR_GLASS = make_toon_mat("MirrorGlass", "#AED6D9", "#7BA8B0", "#5D8A94", rim_strength=0.15, rim_hex="#FFFFFF")
MAT_MIRROR_SHEEN = make_emissive_mat("MirrorSheen", "#F2FBFF", 1.1)
MAT_PLANT = make_toon_mat("PlantGreen", "#4F8F4D", "#336332", "#1F4220", rim_strength=0.20, rim_hex="#C6F0A8")
MAT_POT = make_toon_mat("TerracottaPot", "#C96A49", "#94462C", rim_strength=0.10)
MAT_SKY_GLOW = make_emissive_mat("WindowSky", "#DFF2FF", 1.65)
MAT_SUN_GLOW = make_emissive_mat("LampBulbGlow", "#FFE6A3", 2.8)
MAT_LAMP_SHADE = make_toon_mat("LampShade", "#F2B84B", "#CA8F29", rim_strength=0.22, rim_hex="#FFF4C8")
MAT_ART_BLUE = make_toon_mat("ArtBlue", "#4A7FA8", "#315A7A", rim_strength=0.04)
MAT_ART_SUN = make_toon_mat("ArtSun", "#F08C4A", "#C4632B", rim_strength=0.04)
MAT_CLOCK_RED = make_toon_mat("ClockRed", "#D44B42", "#9A2F28", rim_strength=0.12)
MAT_SOAP = make_toon_mat("SoapTurq", "#58B5AE", "#378580", rim_strength=0.22)
MAT_BOOK_NAVY = make_toon_mat("BookNavy", "#2F486E", "#1C2E4A", rim_strength=0.08)
MAT_CURTAIN = make_toon_mat("CurtainSheer", "#FBF5EA", "#DDD1BC", rim_strength=0.12)


# =========================================================================
# 3. CLEAN GEOMETRY HELPERS (ZERO SHRUNKEN SUBSURF CYLINDERS!)
# =========================================================================
def add_outline(obj, thickness=0.0055):
    if obj.type != "MESH" or len(obj.data.materials) == 0:
        return
    obj.data.materials.append(OUTLINE_MAT)
    mod = obj.modifiers.new("ToonOutline", "SOLIDIFY")
    mod.thickness = thickness
    mod.offset = 1.0
    mod.use_flip_normals = True
    mod.use_rim = False
    mod.material_offset = len(obj.data.materials) - 1


def make_bevel_box(name, loc, scale, mat, parent, bevel_width=0.06, segs=3, outline=0.0055, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=2.0, location=loc, rotation=rot)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    if bevel_width > 0:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel_width, segments=segs, affect="EDGES", clamp_overlap=True)
        bm.to_mesh(obj.data)
        bm.free()
    bpy.ops.object.shade_smooth()
    if outline > 0:
        add_outline(obj, outline)
    obj.parent = parent
    return obj


def make_sphere(name, loc, scale, mat, parent, segs=24, rings=16, outline=0.005, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segs, ring_count=rings, radius=1.0, location=loc, rotation=rot)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    bpy.ops.object.shade_smooth()
    if outline > 0:
        add_outline(obj, outline)
    obj.parent = parent
    return obj


def make_capsule(name, loc, radius_top, radius_bot, length, mat, parent, segs=22, cap_rings=8, outline=0.005, rot=(0, 0, 0)):
    """Builds a smooth tapered capsule centered vertically along Z with rounded hemisphere ends."""
    bm = bmesh.new()
    half = length * 0.5
    rings = []

    # Bottom hemisphere
    for i in range(cap_rings + 1):
        ang = -math.pi * 0.5 + (math.pi * 0.5) * (i / cap_rings)
        z = -half + math.sin(ang) * radius_bot
        r = max(0.0008, math.cos(ang) * radius_bot)
        rings.append((z, r))
    # Mid cylinder rings for smooth shading
    for frac in (0.25, 0.5, 0.75):
        z = -half + length * frac
        r = lerp(radius_bot, radius_top, frac)
        rings.append((z, r))
    # Top hemisphere
    for i in range(cap_rings + 1):
        ang = (math.pi * 0.5) * (i / cap_rings)
        z = half + math.sin(ang) * radius_top
        r = max(0.0008, math.cos(ang) * radius_top)
        rings.append((z, r))

    vert_rings = []
    for z, r in rings:
        vr = []
        for s in range(segs):
            th = (2.0 * math.pi * s) / segs
            vr.append(bm.verts.new((math.cos(th) * r, math.sin(th) * r, z)))
        vert_rings.append(vr)

    for i in range(len(vert_rings) - 1):
        r0 = vert_rings[i]
        r1 = vert_rings[i + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))

    bm.faces.new(list(reversed(vert_rings[0])))
    bm.faces.new(vert_rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    obj.location = loc
    obj.rotation_euler = rot
    scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.use_smooth = True
    if outline > 0:
        add_outline(obj, outline)
    obj.parent = parent
    return obj


def make_torus(name, loc, major_r, minor_r, mat, parent, rot=(0, 0, 0), outline=0.004, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_torus_add(major_segments=28, minor_segments=14,
                                     major_radius=major_r, minor_radius=minor_r,
                                     location=loc, rotation=rot)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    bpy.ops.object.shade_smooth()
    if outline > 0:
        add_outline(obj, outline)
    obj.parent = parent
    return obj


def make_cone_frustum(name, loc, r1, r2, depth, mat, parent, segs=28, outline=0.005, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cone_add(vertices=segs, radius1=r1, radius2=r2, depth=depth, location=loc, rotation=rot)
    obj = bpy.context.active_object
    obj.name = name
    obj.data.materials.append(mat)
    bpy.ops.object.shade_smooth()
    if outline > 0:
        add_outline(obj, outline)
    obj.parent = parent
    return obj


def make_flat_plane(name, loc, scale, mat, parent, rot=(0, 0, 0), outline=0.0):
    bpy.ops.mesh.primitive_plane_add(size=2.0, location=loc, rotation=rot)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    if outline > 0:
        add_outline(obj, outline)
    obj.parent = parent
    return obj


def empty_node(name, loc=(0, 0, 0), parent=None):
    e = bpy.data.objects.new(name, None)
    e.location = loc
    if parent:
        e.parent = parent
    scene.collection.objects.link(e)
    return e


# =========================================================================
# 4. LIGHTING RIG (ADJUSTABLE PER ROOM FOR CINEMA MOOD)
# =========================================================================
sun_data = bpy.data.lights.new("SunKey", type="SUN")
sun_data.energy = 2.8
sun_data.angle = math.radians(4.5)
sun_data.color = (1.0, 0.92, 0.78)
sun_obj = bpy.data.objects.new("SunKey", sun_data)
sun_obj.rotation_euler = Euler((math.radians(52), math.radians(15), math.radians(-38)), "XYZ")
scene.collection.objects.link(sun_obj)

fill_data = bpy.data.lights.new("CoolFill", type="AREA")
fill_data.energy = 95.0
fill_data.size = 4.5
fill_data.color = (0.76, 0.88, 1.0)
fill_obj = bpy.data.objects.new("CoolFill", fill_data)
fill_obj.location = (2.8, -2.5, 2.8)
fill_obj.rotation_euler = Euler((math.radians(58), 0, math.radians(42)), "XYZ")
scene.collection.objects.link(fill_obj)

rim_data = bpy.data.lights.new("WarmRim", type="AREA")
rim_data.energy = 65.0
rim_data.size = 2.2
rim_data.color = (1.0, 0.93, 0.78)
rim_obj = bpy.data.objects.new("WarmRim", rim_data)
rim_obj.location = (-2.2, 1.8, 2.5)
rim_obj.rotation_euler = Euler((math.radians(50), 0, math.radians(-135)), "XYZ")
scene.collection.objects.link(rim_obj)


# =========================================================================
# 5. CONNECTED STYLIZED HERO RIG (14yo & 80yo TRANSFORMATION!)
# =========================================================================
def build_hero_rig():
    hero_root = empty_node("HeroRoot")

    # External GLB/FBX drop-in support
    for cand in ["assets/hero.glb", "assets/hero.gltf", "assets/hero.fbx"]:
        if os.path.exists(cand):
            before = set(bpy.data.objects)
            if cand.endswith(".fbx"):
                bpy.ops.import_scene.fbx(filepath=cand)
            else:
                bpy.ops.import_scene.gltf(filepath=cand)
            for obj in set(bpy.data.objects) - before:
                if obj.parent is None:
                    obj.parent = hero_root
                if obj.type == "MESH":
                    add_outline(obj, 0.005)
            return {"root": hero_root, "external": True}

    # Natural stylized standing height:
    # Floor = 0.0; Sneaker sole bottom = 0.0; Ankle = 0.11; Knee = 0.45; Hip/Pelvis = 0.80
    # Torso bottom = 0.76, Shoulder = 1.24, Neck top = 1.38, Head center = 1.56, Hair top = ~1.82
    pelvis = empty_node("Pelvis", (0, 0, 0.80), hero_root)

    # Hip/pelvis bridge so thighs NEVER float away from torso!
    make_sphere("PelvisBridge", (0, 0, 0.0), (0.185, 0.135, 0.115), MAT_JOGGER, pelvis, outline=0.005)

    spine = empty_node("Spine", (0, 0, 0.04), pelvis)

    # Sculpted oversized Olive Hoodie torso (tapered capsule, NOT shrinking cylinder!)
    torso = make_capsule("Torso", (0, 0, 0.25), 0.205, 0.215, 0.34, MAT_HOODIE, spine, outline=0.006)
    torso.scale = (1.06, 0.78, 1.0)
    # Ribbed bottom hem of hoodie
    make_torus("HoodieHem", (0, 0, 0.02), 0.195, 0.036, MAT_HOODIE_DARK, spine, scale=(1.08, 0.80, 0.85), outline=0.004)
    # Front kangaroo pocket (subtle rounded panel on -Y front)
    make_bevel_box("Pocket", (0, -0.155, 0.14), (0.125, 0.032, 0.072), MAT_HOODIE_DARK, spine, bevel_width=0.022, segs=3, outline=0.004)
    # Draped hood resting neatly behind neck/shoulders (leaves front face & chin clear!)
    make_sphere("HoodBack", (0, 0.075, 0.46), (0.195, 0.125, 0.11), MAT_HOODIE_DARK, spine, outline=0.005)
    make_torus("CollarRing", (0, 0.01, 0.475), 0.118, 0.036, MAT_HOODIE_TRIM, spine,
               rot=(math.radians(14), 0, 0), scale=(1.05, 1.0, 0.78), outline=0.004)
    # Two hoodie drawstrings
    for side in (-1, 1):
        make_capsule(f"Drawstring_{side}", (side * 0.048, -0.158, 0.355), 0.008, 0.008, 0.16,
                     MAT_DRAWSTRING, spine, segs=10, cap_rings=4, outline=0.0025,
                     rot=(math.radians(-6), side * math.radians(-4), 0))
        make_sphere(f"Aglet_{side}", (side * 0.053, -0.168, 0.270), (0.012, 0.012, 0.016),
                    MAT_GOLD, spine, segs=10, rings=8, outline=0.002)

    # Real skin neck connecting collar to head!
    neck_mesh = make_capsule("Neck", (0, 0.0, 0.545), 0.064, 0.072, 0.09, MAT_SKIN, spine, outline=0.004)

    # Head Pivot
    head = empty_node("Head", (0, 0, 0.72), spine)

    # Slightly stylized anime/Pixar head silhouette
    head_mesh = make_sphere("HeadMesh", (0, 0, 0.0), (0.205, 0.190, 0.212), MAT_SKIN, head, segs=28, rings=20, outline=0.006)
    # Soft ears on both sides
    ears = []
    for side in (-1, 1):
        ear = make_sphere(f"Ear_{side}", (side * 0.202, 0.01, -0.015), (0.034, 0.026, 0.048),
                          MAT_SKIN, head, segs=16, rings=12, outline=0.004)
        ears.append(ear)

    # Sculpted layered stylized hair (swept volume + bangs, NEVER hiding eyes!)
    hair_parts = []
    hair_parts.append(make_sphere("HairCap", (0, 0.030, 0.068), (0.220, 0.208, 0.172), MAT_HAIR_14, head, segs=26, rings=18, outline=0.0055))
    hair_parts.append(make_sphere("HairBack", (0, 0.105, -0.015), (0.195, 0.118, 0.140), MAT_HAIR_14, head, segs=20, rings=14, outline=0.0045))
    # Sideburns tucked near ears
    for side in (-1, 1):
        hair_parts.append(make_capsule(f"HairSide_{side}", (side * 0.186, -0.035, 0.038), 0.030, 0.018, 0.085,
                                       MAT_HAIR_14, head, segs=14, cap_rings=5, outline=0.0035,
                                       rot=(math.radians(8), side * math.radians(10), 0)))
    # Swept front bangs (positioned cleanly above brows)
    hair_parts.append(make_sphere("BangL", (-0.075, -0.105, 0.155), (0.115, 0.088, 0.062), MAT_HAIR_14, head,
                                  rot=(0, math.radians(-16), math.radians(12)), outline=0.004))
    hair_parts.append(make_sphere("BangC", (0.035, -0.112, 0.165), (0.110, 0.082, 0.058), MAT_HAIR_14, head,
                                  rot=(0, math.radians(14), math.radians(-8)), outline=0.004))
    hair_parts.append(make_sphere("BangR", (0.125, -0.082, 0.138), (0.078, 0.072, 0.055), MAT_HAIR_14, head,
                                  rot=(0, math.radians(26), math.radians(-14)), outline=0.004))

    # Expressive 3D Anime Eyes (Recessed lash line, sclera, iris, pupil, twin catchlights, eyelid!)
    pupils = []
    irises = []
    lids = []
    brows = []
    for side in (-1, 1):
        ex = side * 0.074
        # Upper dark lash arch
        make_bevel_box(f"Lash_{side}", (ex, -0.172, 0.044), (0.042, 0.018, 0.009),
                       MAT_EYELASH, head, bevel_width=0.005, segs=2, outline=0.0,
                       rot=(0, side * math.radians(5), 0))
        # White sclera
        make_sphere(f"EyeWhite_{side}", (ex, -0.166, 0.008), (0.041, 0.022, 0.044),
                    MAT_EYE_WHITE, head, segs=20, rings=14, outline=0.0025)
        # Iris
        iris = make_sphere(f"Iris_{side}", (ex, -0.184, 0.007), (0.024, 0.010, 0.028),
                           MAT_IRIS, head, segs=18, rings=12, outline=0.0)
        irises.append(iris)
        # Pupil
        pupil = make_sphere(f"Pupil_{side}", (ex, -0.190, 0.007), (0.015, 0.008, 0.018),
                            MAT_PUPIL, head, segs=16, rings=10, outline=0.0)
        pupils.append(pupil)
        # Twin glossy white catchlights
        make_sphere(f"CatchBig_{side}", (ex - 0.010, -0.196, 0.020), (0.0085, 0.004, 0.0095),
                    MAT_CATCHLIGHT, head, segs=10, rings=8, outline=0.0)
        make_sphere(f"CatchSmall_{side}", (ex + 0.009, -0.196, -0.004), (0.0045, 0.003, 0.0045),
                    MAT_CATCHLIGHT, head, segs=8, rings=6, outline=0.0)
        # Skin eyelid (scales down during blinks)
        lid = make_sphere(f"Lid_{side}", (ex, -0.172, 0.045), (0.044, 0.024, 0.006),
                          MAT_SKIN, head, segs=16, rings=10, outline=0.0)
        lids.append(lid)
        # Expressive Eyebrow
        brow = make_capsule(f"Brow_{side}", (ex, -0.178, 0.088), 0.012, 0.010, 0.056,
                            MAT_HAIR_14, head, segs=10, cap_rings=4, outline=0.002,
                            rot=(0, math.radians(90), 0))
        brows.append(brow)
        # Soft rosy cheek blush
        make_sphere(f"Blush_{side}", (side * 0.118, -0.156, -0.036), (0.030, 0.008, 0.018),
                    MAT_CHEEK, head, segs=14, rings=10, outline=0.0)

    # Subtle cute nose
    nose = make_sphere("Nose", (0, -0.194, -0.024), (0.016, 0.020, 0.015), MAT_SKIN, head, segs=14, rings=10, outline=0.0025)

    # Expressive mouth + teeth + tongue
    mouth_grp = empty_node("MouthGrp", (0, -0.180, -0.088), head)
    mouth_bg = make_sphere("MouthInner", (0, 0, 0), (0.040, 0.012, 0.024), MAT_MOUTH, mouth_grp, segs=18, rings=12, outline=0.0025)
    mouth_teeth = make_bevel_box("MouthTeeth", (0, -0.006, 0.014), (0.028, 0.006, 0.007), MAT_TEETH, mouth_grp, bevel_width=0.003, segs=2, outline=0.0)
    mouth_tongue = make_sphere("MouthTongue", (0, -0.006, -0.012), (0.022, 0.008, 0.010), MAT_TONGUE, mouth_grp, segs=12, rings=8, outline=0.0)

    # 80yo Grandpa Extra Details (hidden when age == 14!)
    old_group = empty_node("OldAgeDetails", (0, 0, 0), head)
    for side in (-1, 1):
        # Round gold-rimmed reading glasses
        make_torus(f"GlassRim_{side}", (side * 0.074, -0.200, 0.008), 0.048, 0.0045,
                   MAT_GOLD, old_group, rot=(math.radians(90), 0, 0), outline=0.0018)
        make_capsule(f"GlassArm_{side}", (side * 0.142, -0.115, 0.012), 0.0035, 0.0035, 0.175,
                     MAT_GOLD, old_group, segs=8, cap_rings=3, outline=0.001,
                     rot=(math.radians(90), 0, side * math.radians(-18)))
    make_capsule("GlassBridge", (0, -0.201, 0.014), 0.004, 0.004, 0.052,
                 MAT_GOLD, old_group, segs=8, cap_rings=3, outline=0.001, rot=(0, math.radians(90), 0))
    # Subtle laugh lines + forehead crease lines
    for i, fz in enumerate((0.108, 0.128)):
        make_capsule(f"ForeheadLine_{i}", (0, -0.175 + i * 0.010, fz), 0.0035, 0.0035, 0.10 - i * 0.02,
                     MAT_WRINKLE, old_group, segs=8, cap_rings=3, outline=0.0, rot=(0, math.radians(90), 0))
    # Charming silver mustache
    for side in (-1, 1):
        make_capsule(f"Mustache_{side}", (side * 0.032, -0.186, -0.056), 0.013, 0.009, 0.048,
                     MAT_HAIR_80, old_group, segs=12, cap_rings=4, outline=0.0025,
                     rot=(0, math.radians(90 - side * 14), 0))

    # Articulated Connected Arms (Shoulder sphere -> Upper capsule -> Elbow -> Forearm capsule -> Cuff -> Hand!)
    arms = {}
    for label, s in [("L", -1), ("R", 1)]:
        sh = empty_node(f"Shoulder_{label}", (s * 0.228, 0.0, 0.39), spine)
        make_sphere(f"ShoulderCap_{label}", (0, 0, 0), (0.078, 0.074, 0.078), MAT_HOODIE, sh, outline=0.005)
        make_capsule(f"UpperArm_{label}", (0, 0, -0.125), 0.068, 0.060, 0.21, MAT_HOODIE, sh, outline=0.005)

        el = empty_node(f"Elbow_{label}", (0, 0, -0.255), sh)
        make_sphere(f"ElbowCap_{label}", (0, 0, 0), (0.059, 0.059, 0.059), MAT_HOODIE, el, outline=0.0045)
        make_capsule(f"Forearm_{label}", (0, 0, -0.115), 0.057, 0.048, 0.19, MAT_HOODIE, el, outline=0.0045)
        make_torus(f"Cuff_{label}", (0, 0, -0.215), 0.044, 0.016, MAT_HOODIE_DARK, el, outline=0.003)

        hand = empty_node(f"Hand_{label}", (0, 0, -0.265), el)
        make_sphere(f"Palm_{label}", (0, 0, -0.008), (0.044, 0.032, 0.050), MAT_SKIN, hand, outline=0.004)
        # Sculpted thumb angled naturally inward
        make_capsule(f"Thumb_{label}", (-s * 0.036, -0.014, 0.008), 0.014, 0.012, 0.034,
                     MAT_SKIN, hand, segs=12, cap_rings=4, outline=0.003,
                     rot=(math.radians(10), s * math.radians(38), 0))
        arms[label] = (sh, el, hand)

    # Articulated Connected Legs (Hip -> Thigh capsule -> Knee -> Shin capsule -> Cuff -> Sneaker!)
    legs = {}
    for label, s in [("L", -1), ("R", 1)]:
        hip = empty_node(f"Hip_{label}", (s * 0.105, 0.0, -0.035), pelvis)
        make_sphere(f"HipCap_{label}", (0, 0, 0), (0.088, 0.088, 0.088), MAT_JOGGER, hip, outline=0.005)
        make_capsule(f"Thigh_{label}", (0, 0, -0.175), 0.085, 0.068, 0.28, MAT_JOGGER, hip, outline=0.005)

        kn = empty_node(f"Knee_{label}", (0, 0, -0.355), hip)
        make_sphere(f"KneeCap_{label}", (0, 0, 0), (0.066, 0.068, 0.066), MAT_JOGGER, kn, outline=0.0045)
        make_capsule(f"Shin_{label}", (0, 0, -0.165), 0.065, 0.050, 0.27, MAT_JOGGER, kn, outline=0.0045)
        make_torus(f"AnkleCuff_{label}", (0, 0, -0.305), 0.048, 0.015, MAT_JOGGER, kn, outline=0.0035)

        # Chunky stylish white sneaker planted flat at Z = -0.41 relative to knee -> world Z = 0.0!
        foot = empty_node(f"Foot_{label}", (0, 0, -0.345), kn)
        make_bevel_box(f"ShoeSole_{label}", (0, -0.042, -0.048), (0.072, 0.125, 0.020),
                       MAT_SNEAKER_SOLE, foot, bevel_width=0.010, segs=3, outline=0.004)
        make_bevel_box(f"ShoeBody_{label}", (0, -0.035, -0.012), (0.068, 0.112, 0.034),
                       MAT_SNEAKER, foot, bevel_width=0.020, segs=3, outline=0.0045)
        make_bevel_box(f"ShoeStripe_{label}", (s * 0.066, -0.025, -0.015), (0.008, 0.055, 0.011),
                       MAT_HOODIE, foot, bevel_width=0.004, segs=2, outline=0.0)
        make_sphere(f"ShoeTongue_{label}", (0, -0.045, 0.024), (0.042, 0.045, 0.018),
                    MAT_SNEAKER, foot, segs=14, rings=10, outline=0.003)
        legs[label] = (hip, kn, foot)

    return {
        "root": hero_root, "external": False,
        "pelvis": pelvis, "spine": spine, "head": head,
        "head_mesh": head_mesh, "neck_mesh": neck_mesh, "ears": ears, "lids": lids,
        "arms": arms, "legs": legs,
        "pupils": pupils, "irises": irises, "brows": brows,
        "mouth_grp": mouth_grp, "mouth_teeth": mouth_teeth, "mouth_tongue": mouth_tongue,
        "hair": hair_parts, "old_group": old_group,
    }


def set_vis_recursive(obj, visible):
    obj.hide_render = not visible
    for ch in obj.children:
        set_vis_recursive(ch, visible)


def pose_hero(rig, pose, t, age=14, lip="M_CLOSED", blink_seed=0.0):
    if rig.get("external"):
        return

    # 14yo vs 80yo visual switch (clean, instant, unmistakable!)
    is_old = (age == 80)
    hmat = MAT_HAIR_80 if is_old else MAT_HAIR_14
    smat = MAT_SKIN_80 if is_old else MAT_SKIN
    for hobj in rig["hair"]:
        hobj.data.materials[0] = hmat
    for bobj in rig["brows"]:
        bobj.data.materials[0] = hmat
        bobj.scale = (1.18, 1.15, 1.25) if is_old else (1.0, 1.0, 1.0)
    rig["head_mesh"].data.materials[0] = smat
    rig["neck_mesh"].data.materials[0] = smat
    for ear in rig["ears"]:
        ear.data.materials[0] = smat
    for lid in rig["lids"]:
        lid.data.materials[0] = smat
    set_vis_recursive(rig["old_group"], is_old)

    # Lip-sync mouth shape
    m_map = {
        "M_CLOSED": ((0.85, 1.0, 0.28), False, False),
        "M_SMALL": ((0.60, 1.0, 0.72), False, True),
        "M_OPEN_MID": ((0.95, 1.0, 0.92), True, True),
        "M_WIDE": ((1.15, 1.0, 1.25), True, True),
    }
    mscale, show_teeth, show_tongue = m_map.get(lip, m_map["M_CLOSED"])
    rig["mouth_grp"].scale = mscale
    rig["mouth_teeth"].hide_render = not show_teeth
    rig["mouth_tongue"].hide_render = not show_tongue

    # Natural eye blinks
    b_phase = (t + blink_seed) % 3.4
    blink = 1.0 if b_phase < 0.14 else 0.0
    if pose == "mirror_shock":
        blink = 0.0
    for lid in rig["lids"]:
        lid.scale = (1.0, 1.0, 1.0 + blink * 7.2)
        lid.location.z = 0.045 - blink * 0.036

    # Reset transforms cleanly
    breath = math.sin(t * 2.8)
    rig["pelvis"].location = (0, 0, 0.80 + breath * 0.008)
    rig["pelvis"].rotation_euler = (0, 0, 0)
    rig["spine"].rotation_euler = (math.radians(breath * 1.5), 0, 0)
    rig["head"].rotation_euler = (0, math.sin(t * 1.6) * 0.03, math.sin(t * 1.1) * 0.05)

    shL, elL, haL = rig["arms"]["L"]
    shR, elR, haR = rig["arms"]["R"]
    hipL, knL, ftL = rig["legs"]["L"]
    hipR, knR, ftR = rig["legs"]["R"]

    # Right-hand rule for character facing -Y (hanging limbs point along -Z):
    #   X-rot: NEGATIVE swings forward (-Y), POSITIVE swings backward (+Y).
    #   Y-rot: POSITIVE swings LEFT (-X, outward for Left arm L), NEGATIVE swings RIGHT (+X, outward for Right arm R).
    shL.rotation_euler = (math.radians(-6), math.radians(14), 0)
    shR.rotation_euler = (math.radians(-6), math.radians(-14), 0)
    elL.rotation_euler = (math.radians(-18), 0, 0)
    elR.rotation_euler = (math.radians(-18), 0, 0)
    haL.rotation_euler = (0, 0, 0)
    haR.rotation_euler = (0, 0, 0)
    hipL.rotation_euler = (0, 0, 0); knL.rotation_euler = (0, 0, 0); ftL.rotation_euler = (0, 0, 0)
    hipR.rotation_euler = (0, 0, 0); knR.rotation_euler = (0, 0, 0); ftR.rotation_euler = (0, 0, 0)

    for p in rig["pupils"]:
        p.scale = (1.0, 1.0, 1.0)
    for ir in rig["irises"]:
        ir.scale = (1.0, 1.0, 1.0)
    for i, b in enumerate(rig["brows"]):
        b.rotation_euler = (0, math.radians(90), 0)
        b.location.z = 0.088

    if pose == "sit_wake":
        # Sitting on bed edge with legs bent forward (-X hip, +X knee) and arms stretching happily outward & UP!
        rig["pelvis"].location = (0, 0, 0.56 + breath * 0.01)
        rig["spine"].rotation_euler = (math.radians(6), 0, 0)
        hipL.rotation_euler = (math.radians(-84), math.radians(6), 0)
        knL.rotation_euler = (math.radians(82), 0, 0)
        hipR.rotation_euler = (math.radians(-84), math.radians(-6), 0)
        knR.rotation_euler = (math.radians(82), 0, 0)
        wave = math.sin(t * 2.6) * 8.0
        shL.rotation_euler = (math.radians(-18), math.radians(122 + wave), 0)
        elL.rotation_euler = (math.radians(-22), 0, 0)
        shR.rotation_euler = (math.radians(-18), math.radians(-122 - wave), 0)
        elR.rotation_euler = (math.radians(-22), 0, 0)
        rig["head"].rotation_euler = (math.radians(-4), math.radians(4), math.sin(t * 1.4) * 0.08)

    elif pose == "idle_talk":
        g = math.sin(t * 3.4)
        shL.rotation_euler = (math.radians(-20 - g * 8), math.radians(24), 0)
        elL.rotation_euler = (math.radians(-52 - g * 12), 0, 0)
        shR.rotation_euler = (math.radians(-26 + g * 10), math.radians(-28), 0)
        elR.rotation_euler = (math.radians(-58 + g * 10), 0, 0)
        rig["head"].rotation_euler = (math.radians(math.sin(t * 2.2) * 3), math.radians(math.sin(t * 1.4) * 5), math.sin(t * 1.2) * 0.08)
        rig["brows"][0].location.z = 0.094 + g * 0.005
        rig["brows"][1].location.z = 0.090

    elif pose == "walk":
        cyc = math.sin(t * 7.2)
        bob = abs(cyc) * 0.042
        rig["pelvis"].location = (0, 0, 0.80 + bob)
        rig["pelvis"].rotation_euler = (0, 0, cyc * 0.07)
        rig["spine"].rotation_euler = (math.radians(-5), 0, -cyc * 0.08)
        hipL.rotation_euler = (-cyc * 0.48, 0, 0)
        knL.rotation_euler = (max(0.0, cyc * 0.65), 0, 0)
        hipR.rotation_euler = (cyc * 0.48, 0, 0)
        knR.rotation_euler = (max(0.0, -cyc * 0.65), 0, 0)
        shL.rotation_euler = (cyc * 0.42, math.radians(14), 0)
        elL.rotation_euler = (math.radians(-28 - max(0.0, cyc) * 18), 0, 0)
        shR.rotation_euler = (-cyc * 0.42, math.radians(-14), 0)
        elR.rotation_euler = (math.radians(-28 - max(0.0, -cyc) * 18), 0, 0)

    elif pose == "mirror_shock":
        # Classic Home-Alone hands raised cleanly to the sides of the cheeks!
        trem = math.sin(t * 26.0) * 0.015
        rig["spine"].rotation_euler = (math.radians(5), 0, trem)
        rig["head"].rotation_euler = (math.radians(-4), trem * 1.2, 0)
        shL.rotation_euler = (math.radians(-48), math.radians(52), 0)
        elL.rotation_euler = (math.radians(-92), math.radians(-24), 0)
        shR.rotation_euler = (math.radians(-48), math.radians(-52), 0)
        elR.rotation_euler = (math.radians(-92), math.radians(24), 0)
        for p in rig["pupils"]:
            p.scale = (0.58, 1.0, 0.58)
        for ir in rig["irises"]:
            ir.scale = (0.78, 1.0, 0.78)
        for side, b in zip((-1, 1), rig["brows"]):
            b.location.z = 0.104
            b.rotation_euler = (0, math.radians(90 - side * 14), 0)
        rig["mouth_grp"].scale = (1.18, 1.0, 1.38)
        rig["mouth_teeth"].hide_render = False
        rig["mouth_tongue"].hide_render = False

    elif pose == "tremble_knees":
        # 80yo shaky bent knees planted squarely on floor!
        shk = math.sin(t * 24.0) * 0.055
        rig["pelvis"].location = (shk * 0.25, 0, 0.72 + math.sin(t * 14.0) * 0.012)
        rig["spine"].rotation_euler = (math.radians(-14), 0, 0)
        hipL.rotation_euler = (math.radians(-28), math.radians(4) + shk, 0)
        knL.rotation_euler = (math.radians(54), 0, 0)
        ftL.rotation_euler = (math.radians(-26), 0, 0)
        hipR.rotation_euler = (math.radians(-28), math.radians(-4) - shk, 0)
        knR.rotation_euler = (math.radians(54), 0, 0)
        ftR.rotation_euler = (math.radians(-26), 0, 0)
        shL.rotation_euler = (math.radians(-26), math.radians(28), 0)
        elL.rotation_euler = (math.radians(-58), 0, 0)
        shR.rotation_euler = (math.radians(-26), math.radians(-28), 0)
        elR.rotation_euler = (math.radians(-58), 0, 0)

    elif pose == "sofa_jump":
        # Joyful acrobatic bounce with wide V-shaped celebratory arms!
        b = abs(math.sin(t * 6.8))
        knee_bend = (1.0 - b) * 0.55 + 0.18
        rig["pelvis"].location = (0, 0, 0.80 + b * 0.36)
        rig["spine"].rotation_euler = (math.radians(8 * b), 0, 0)
        hipL.rotation_euler = (-knee_bend, math.radians(8), 0)
        knL.rotation_euler = (knee_bend * 1.65, 0, 0)
        hipR.rotation_euler = (-knee_bend, math.radians(-8), 0)
        knR.rotation_euler = (knee_bend * 1.65, 0, 0)
        shL.rotation_euler = (math.radians(-12), math.radians(136 + b * 14), 0)
        elL.rotation_euler = (math.radians(-16), 0, 0)
        shR.rotation_euler = (math.radians(-12), math.radians(-136 - b * 14), 0)
        elR.rotation_euler = (math.radians(-16), 0, 0)
        rig["head"].rotation_euler = (math.radians(-6), 0, math.sin(t * 4.0) * 0.08)

    elif pose == "backflip":
        # Clean tucked aerial backflip (p in [0..1])
        ang = t * math.pi * 2.0
        rig["pelvis"].location = (0, 0, 0.80)
        rig["pelvis"].rotation_euler = (ang, 0, 0)
        hipL.rotation_euler = (math.radians(-92), math.radians(6), 0)
        knL.rotation_euler = (math.radians(112), 0, 0)
        hipR.rotation_euler = (math.radians(-92), math.radians(-6), 0)
        knR.rotation_euler = (math.radians(112), 0, 0)
        shL.rotation_euler = (math.radians(-52), math.radians(30), 0)
        elL.rotation_euler = (math.radians(-78), 0, 0)
        shR.rotation_euler = (math.radians(-52), math.radians(-30), 0)
        elR.rotation_euler = (math.radians(-78), 0, 0)

    elif pose == "shrug":
        # Classic cheeky palms-out shrug — both arms & hands clearly visible!
        rig["pelvis"].location = (0, 0, 0.80 + breath * 0.008)
        rig["spine"].rotation_euler = (math.radians(3), math.radians(3), 0)
        rig["head"].rotation_euler = (math.radians(4), math.radians(9), math.radians(-5))
        shL.rotation_euler = (math.radians(-16), math.radians(42), 0)
        elL.rotation_euler = (math.radians(-82), math.radians(-38), math.radians(-15))
        shR.rotation_euler = (math.radians(-16), math.radians(-42), 0)
        elR.rotation_euler = (math.radians(-82), math.radians(38), math.radians(15))
        # Raised playful eyebrow
        rig["brows"][0].location.z = 0.098
        rig["brows"][0].rotation_euler = (0, math.radians(82), 0)
        rig["brows"][1].location.z = 0.088
        rig["brows"][1].rotation_euler = (0, math.radians(94), 0)


# =========================================================================
# 6. HANDCRAFTED 3D PROPS & LIVED-IN SETS
# =========================================================================
def build_potted_plant(name, loc, scale, parent):
    p = empty_node(name, loc, parent)
    p.scale = (scale, scale, scale)
    make_cone_frustum(f"{name}_Pot", (0, 0, 0.16), 0.11, 0.16, 0.32, MAT_POT, p, segs=18, outline=0.005)
    make_torus(f"{name}_Rim", (0, 0, 0.31), 0.155, 0.022, MAT_POT, p, outline=0.004)
    make_sphere(f"{name}_Soil", (0, 0, 0.29), (0.14, 0.14, 0.03), MAT_DARK_WOOD, p, outline=0.0)
    # Lush stylized foliage clusters
    offsets = [(0, 0, 0.56, 0.18), (-0.11, 0.05, 0.48, 0.14), (0.12, -0.04, 0.50, 0.14),
               (0.03, 0.10, 0.64, 0.13), (-0.06, -0.09, 0.58, 0.12)]
    for i, (ox, oy, oz, r) in enumerate(offsets):
        make_sphere(f"{name}_Leaf_{i}", (ox, oy, oz), (r, r * 0.92, r * 1.15), MAT_PLANT, p, segs=16, rings=12, outline=0.005)
    return p


def build_window(name, loc, rot, width, height, parent):
    w = empty_node(name, loc, parent)
    w.rotation_euler = rot
    # Glowing sky backdrop
    make_flat_plane(f"{name}_Sky", (0, 0.03, 0), (width * 0.5, height * 0.5, 1.0),
                    MAT_SKY_GLOW, w, rot=(math.radians(90), 0, 0), outline=0.0)
    # Outer wood frame
    ft = 0.06
    make_bevel_box(f"{name}_Top", (0, -0.02, height * 0.5), (width * 0.5 + ft, 0.05, ft * 0.6), MAT_WHITE, w, 0.015, 2, 0.004)
    make_bevel_box(f"{name}_Bot", (0, -0.04, -height * 0.5), (width * 0.5 + ft * 1.2, 0.08, ft * 0.7), MAT_WHITE, w, 0.015, 2, 0.004)
    make_bevel_box(f"{name}_L", (-width * 0.5, -0.02, 0), (ft * 0.6, 0.05, height * 0.5), MAT_WHITE, w, 0.015, 2, 0.004)
    make_bevel_box(f"{name}_R", (width * 0.5, -0.02, 0), (ft * 0.6, 0.05, height * 0.5), MAT_WHITE, w, 0.015, 2, 0.004)
    # Cross mullions
    make_bevel_box(f"{name}_MV", (0, -0.01, 0), (0.025, 0.03, height * 0.5), MAT_WHITE, w, 0.006, 2, 0.003)
    make_bevel_box(f"{name}_MH", (0, -0.01, 0.05), (width * 0.5, 0.03, 0.025), MAT_WHITE, w, 0.006, 2, 0.003)
    # Soft side curtains
    for side in (-1, 1):
        make_bevel_box(f"{name}_Curt_{side}", (side * (width * 0.5 + 0.16), -0.07, -0.05),
                       (0.16, 0.045, height * 0.58), MAT_CURTAIN, w, 0.035, 3, 0.004)
    return w


def build_framed_art(name, loc, rot, w_half, h_half, parent):
    a = empty_node(name, loc, parent)
    a.rotation_euler = rot
    make_bevel_box(f"{name}_Frame", (0, 0, 0), (w_half + 0.04, 0.028, h_half + 0.04), MAT_DARK_WOOD, a, 0.012, 2, 0.004)
    make_flat_plane(f"{name}_Canvas", (0, -0.031, 0), (w_half, h_half, 1.0), MAT_ART_BLUE, a, rot=(math.radians(90), 0, 0))
    make_sphere(f"{name}_Sun", (w_half * 0.32, -0.034, h_half * 0.25), (h_half * 0.30, 0.006, h_half * 0.30), MAT_ART_SUN, a, outline=0.0)
    make_bevel_box(f"{name}_Hill", (-w_half * 0.22, -0.033, -h_half * 0.38), (w_half * 0.65, 0.005, h_half * 0.30), MAT_MUSTARD, a, 0.02, 2, 0.0)
    return a


def build_sets():
    # ------------------- SET 1: COZY SUNLIT BEDROOM -------------------
    bed = empty_node("Set_Bedroom")
    make_bevel_box("BedFloor", (0, 0, -0.05), (5.5, 5.5, 0.05), MAT_FLOOR_WOOD, bed, 0.0, 1, 0.0)
    make_bevel_box("BedBackWall", (0, 2.8, 2.2), (5.5, 0.12, 2.4), MAT_CREAM_WALL, bed, 0.0, 1, 0.0)
    make_bevel_box("BedLeftWall", (-3.1, 0.4, 2.2), (0.12, 3.8, 2.4), MAT_WARM_WALL, bed, 0.0, 1, 0.0)
    make_bevel_box("BedBaseboard", (0, 2.66, 0.09), (5.5, 0.03, 0.09), MAT_BASEBOARD, bed, 0.01, 2, 0.003)

    # Cozy wooden bed with headboard, thick mattress, duvet, folded sheet, plump pillows
    make_bevel_box("BedFrame", (-1.05, 1.35, 0.18), (1.08, 1.18, 0.18), MAT_DARK_WOOD, bed, 0.03, 2, 0.005)
    make_bevel_box("BedHeadboard", (-1.05, 2.48, 0.78), (1.10, 0.08, 0.56), MAT_DARK_WOOD, bed, 0.04, 3, 0.0055)
    make_bevel_box("BedMattress", (-1.05, 1.35, 0.42), (1.00, 1.10, 0.12), MAT_WHITE, bed, 0.05, 3, 0.005)
    make_bevel_box("BedDuvet", (-1.05, 1.05, 0.50), (1.03, 0.80, 0.10), MAT_TEAL, bed, 0.06, 3, 0.0055)
    make_bevel_box("BedSheetFold", (-1.05, 1.72, 0.52), (1.04, 0.16, 0.08), MAT_WHITE, bed, 0.04, 3, 0.004)
    make_bevel_box("Pillow1", (-1.45, 2.12, 0.62), (0.34, 0.22, 0.095), MAT_MUSTARD, bed, 0.06, 3, 0.005, rot=(math.radians(14), 0, math.radians(6)))
    make_bevel_box("Pillow2", (-0.65, 2.12, 0.62), (0.34, 0.22, 0.095), MAT_CORAL, bed, 0.06, 3, 0.005, rot=(math.radians(14), 0, math.radians(-5)))

    # Woven rug
    make_bevel_box("BedRug", (0.55, 0.05, 0.015), (1.75, 1.25, 0.015), MAT_CORAL, bed, 0.01, 2, 0.003)
    make_bevel_box("BedRugTrim", (0.55, 0.05, 0.018), (1.45, 0.96, 0.014), MAT_CREAM_WALL, bed, 0.01, 2, 0.0)

    # Nightstand + Alarm Clock
    make_bevel_box("Nightstand", (0.48, 2.15, 0.28), (0.32, 0.28, 0.28), MAT_DARK_WOOD, bed, 0.025, 2, 0.005)
    make_sphere("NSKnob", (0.48, 1.85, 0.34), (0.025, 0.025, 0.025), MAT_GOLD, bed, outline=0.002)
    make_capsule("AlarmClock", (0.48, 2.12, 0.65), 0.075, 0.075, 0.045, MAT_CLOCK_RED, bed,
                 rot=(math.radians(90), 0, math.radians(-18)), outline=0.004)
    make_sphere("ClockFace", (0.465, 2.075, 0.65), (0.058, 0.012, 0.058), MAT_WHITE, bed, outline=0.0)

    # Window, Framed Art & Plant
    build_window("BedWindow", (1.35, 2.65, 1.72), (0, 0, 0), 1.65, 1.40, bed)
    build_framed_art("BedArt", (-1.05, 2.65, 1.88), (0, 0, 0), 0.48, 0.34, bed)
    build_potted_plant("BedPlant", (-2.35, 1.95, 0.0), 1.25, bed)

    # ------------------- SET 2: MODERN STYLISH BATHROOM -------------------
    bath = empty_node("Set_Bathroom")
    make_bevel_box("BathFloor", (0, 0, -0.05), (5.0, 5.0, 0.05), MAT_BATH_FLOOR, bath, 0.0, 1, 0.0)
    make_bevel_box("BathBackWall", (0, 2.35, 2.2), (5.0, 0.12, 2.4), MAT_CREAM_WALL, bath, 0.0, 1, 0.0)
    make_bevel_box("BathTileBack", (0, 2.21, 0.85), (5.0, 0.04, 0.85), MAT_SAGE_TILE, bath, 0.0, 1, 0.0)
    make_bevel_box("BathTileTrim", (0, 2.16, 1.71), (5.0, 0.03, 0.035), MAT_WHITE, bath, 0.01, 2, 0.003)

    # Vanity cabinet + sink + curved faucet + props
    make_bevel_box("VanityCab", (0, 1.80, 0.42), (1.12, 0.38, 0.42), MAT_DARK_WOOD, bath, 0.025, 2, 0.0055)
    for sx in (-0.52, 0.52):
        make_bevel_box(f"VanDoor_{sx}", (sx, 1.40, 0.42), (0.44, 0.02, 0.32), MAT_FLOOR_WOOD, bath, 0.015, 2, 0.0035)
        make_sphere(f"VanKnob_{sx}", (sx * 0.25, 1.37, 0.46), (0.024, 0.024, 0.024), MAT_GOLD, bath, outline=0.002)
    make_bevel_box("VanityTop", (0, 1.78, 0.87), (1.18, 0.44, 0.045), MAT_WHITE, bath, 0.02, 2, 0.005)
    # Recessed basin rim + faucet
    make_torus("SinkRim", (0, 1.76, 0.92), 0.28, 0.032, MAT_WHITE, bath, scale=(1.25, 0.9, 0.6), outline=0.004)
    make_capsule("FaucetStem", (0, 2.02, 1.00), 0.022, 0.026, 0.16, MAT_CHROME, bath, outline=0.0035)
    make_capsule("FaucetSpout", (0, 1.94, 1.08), 0.018, 0.018, 0.16, MAT_CHROME, bath, rot=(math.radians(78), 0, 0), outline=0.003)
    # Soap bottle & toothbrush cup
    make_capsule("SoapBottle", (-0.68, 1.75, 1.01), 0.052, 0.058, 0.12, MAT_SOAP, bath, outline=0.004)
    make_capsule("SoapPump", (-0.68, 1.75, 1.11), 0.015, 0.015, 0.06, MAT_WHITE, bath, outline=0.003)
    make_cone_frustum("ToothCup", (0.66, 1.76, 0.98), 0.045, 0.056, 0.13, MAT_CORAL, bath, segs=16, outline=0.004)
    make_capsule("Brush1", (0.64, 1.75, 1.08), 0.008, 0.008, 0.15, MAT_WHITE, bath, rot=(0, math.radians(-14), 0), outline=0.002)
    make_capsule("Brush2", (0.68, 1.77, 1.08), 0.008, 0.008, 0.15, MAT_TEAL, bath, rot=(0, math.radians(15), 0), outline=0.002)

    # Framed Bathroom Mirror with crisp anime sheen streaks + globe sconce lights!
    make_bevel_box("MirrorFrame", (0, 2.13, 1.78), (1.02, 0.045, 0.68), MAT_DARK_WOOD, bath, 0.025, 2, 0.006)
    make_flat_plane("MirrorGlass", (0, 2.08, 1.78), (0.93, 0.60, 1.0), MAT_MIRROR_GLASS, bath, rot=(math.radians(90), 0, 0))
    # Subtle diagonal specular streaks across glass
    make_flat_plane("MirrorStreak1", (-0.36, 2.075, 1.82), (0.09, 0.48, 1.0), MAT_MIRROR_SHEEN, bath,
                    rot=(math.radians(90), math.radians(24), 0))
    make_flat_plane("MirrorStreak2", (-0.18, 2.075, 1.78), (0.032, 0.44, 1.0), MAT_MIRROR_SHEEN, bath,
                    rot=(math.radians(90), math.radians(24), 0))
    for sx in (-1.22, 1.22):
        make_capsule(f"SconceBase_{sx}", (sx, 2.12, 1.78), 0.04, 0.04, 0.08, MAT_GOLD, bath, rot=(math.radians(90), 0, 0), outline=0.003)
        make_sphere(f"SconceGlobe_{sx}", (sx, 2.01, 1.78), (0.095, 0.095, 0.095), MAT_SUN_GLOW, bath, outline=0.003)

    build_potted_plant("BathPlant", (-1.72, 1.85, 0.0), 1.0, bath)

    # ------------------- SET 3: COZY SUNLIT LIVING ROOM -------------------
    liv = empty_node("Set_Living")
    make_bevel_box("LivFloor", (0, 0, -0.05), (6.5, 6.5, 0.05), MAT_FLOOR_WOOD, liv, 0.0, 1, 0.0)
    make_bevel_box("LivBackWall", (0, 3.05, 2.3), (6.5, 0.12, 2.5), MAT_CREAM_WALL, liv, 0.0, 1, 0.0)
    make_bevel_box("LivBaseboard", (0, 2.91, 0.09), (6.5, 0.03, 0.09), MAT_BASEBOARD, liv, 0.01, 2, 0.003)

    # Woven coral area rug
    make_bevel_box("LivRug", (0.15, 0.65, 0.014), (2.35, 1.45, 0.014), MAT_CORAL, liv, 0.01, 2, 0.003)
    make_bevel_box("LivRugInner", (0.15, 0.65, 0.017), (1.98, 1.12, 0.012), MAT_CREAM_WALL, liv, 0.01, 2, 0.0)

    # Plush 3-cushion teal sofa with legs, armrests, throw pillows
    sofa = empty_node("Sofa", (-0.52, 1.78, 0.0), liv)
    for lx in (-1.38, 1.38):
        for ly in (-0.42, 0.42):
            make_cone_frustum(f"SofaLeg_{lx}_{ly}", (lx, ly, 0.09), 0.04, 0.055, 0.18, MAT_DARK_WOOD, sofa, segs=12, outline=0.003)
    make_bevel_box("SofaBase", (0, 0, 0.25), (1.50, 0.56, 0.11), MAT_TEAL, sofa, 0.04, 2, 0.0055)
    for i, cx in enumerate((-0.94, 0.0, 0.94)):
        make_bevel_box(f"SofaSeat_{i}", (cx, -0.04, 0.42), (0.45, 0.50, 0.10), MAT_TEAL_LIGHT, sofa, 0.055, 3, 0.005)
        make_bevel_box(f"SofaBack_{i}", (cx, 0.40, 0.78), (0.45, 0.16, 0.34), MAT_TEAL, sofa, 0.06, 3, 0.0055, rot=(math.radians(-8), 0, 0))
    for sx in (-1.52, 1.52):
        make_bevel_box(f"SofaArm_{sx}", (sx, 0.02, 0.52), (0.16, 0.54, 0.26), MAT_TEAL, sofa, 0.06, 3, 0.0055)
    # Throw pillows
    make_bevel_box("ThrowCoral", (-1.12, 0.14, 0.66), (0.20, 0.08, 0.20), MAT_CORAL, sofa, 0.05, 3, 0.0045, rot=(math.radians(-16), math.radians(14), math.radians(18)))
    make_bevel_box("ThrowMustard", (1.12, 0.14, 0.66), (0.20, 0.08, 0.20), MAT_MUSTARD, sofa, 0.05, 3, 0.0045, rot=(math.radians(-16), math.radians(-14), math.radians(-16)))

    # Wooden side table + books
    make_bevel_box("SideTableTop", (1.72, 1.65, 0.64), (0.42, 0.40, 0.045), MAT_DARK_WOOD, liv, 0.02, 2, 0.005)
    make_bevel_box("SideTableBody", (1.72, 1.65, 0.34), (0.34, 0.32, 0.28), MAT_FLOOR_WOOD, liv, 0.02, 2, 0.005)
    make_bevel_box("Book1", (1.52, 1.58, 0.71), (0.13, 0.16, 0.026), MAT_BOOK_NAVY, liv, 0.008, 2, 0.003, rot=(0, 0, math.radians(12)))
    make_bevel_box("Book2", (1.53, 1.59, 0.755), (0.11, 0.14, 0.022), MAT_CORAL, liv, 0.008, 2, 0.003, rot=(0, 0, math.radians(-8)))

    # Multi-part Table Lamp (pivots cleanly from base when knocked over in Shot 8!)
    lamp = empty_node("MomLamp", (1.80, 1.66, 0.685), liv)
    make_cone_frustum("LampBase", (0, 0, 0.04), 0.14, 0.11, 0.08, MAT_DARK_WOOD, lamp, segs=22, outline=0.005)
    make_capsule("LampStem", (0, 0, 0.24), 0.022, 0.028, 0.32, MAT_GOLD, lamp, segs=16, outline=0.004)
    make_sphere("LampBulb", (0, 0, 0.40), (0.052, 0.052, 0.058), MAT_SUN_GLOW, lamp, outline=0.0)
    make_cone_frustum("LampShade", (0, 0, 0.49), 0.22, 0.13, 0.24, MAT_LAMP_SHADE, lamp, segs=26, outline=0.0055)

    # Back wall decor: framed art, big window, potted ficus plant
    build_framed_art("LivArt", (-0.52, 2.91, 1.98), (0, 0, 0), 0.72, 0.44, liv)
    build_window("LivWindow", (2.15, 2.91, 1.78), (0, 0, 0), 1.55, 1.45, liv)
    build_potted_plant("LivPlant", (-2.62, 1.92, 0.0), 1.45, liv)

    return {"bed": bed, "bath": bath, "liv": liv, "lamp": lamp}


# =========================================================================
# 7. CAMERA WITH OPTICAL DOF
# =========================================================================
cam_data = bpy.data.cameras.new("CinemaCam")
cam_data.lens = 42.0
cam_data.dof.use_dof = True
cam_obj = bpy.data.objects.new("CinemaCam", cam_data)
scene.collection.objects.link(cam_obj)
scene.camera = cam_obj

focus_empty = empty_node("FocusTarget")
cam_data.dof.focus_object = focus_empty

track = cam_obj.constraints.new("TRACK_TO")
track.target = focus_empty
track.track_axis = "TRACK_NEGATIVE_Z"
track.up_axis = "UP_Y"


def set_room_lighting(room_key):
    if room_key == "bed":
        sun_data.energy = 3.0
        sun_data.color = (1.0, 0.90, 0.74)
        sun_obj.rotation_euler = Euler((math.radians(52), math.radians(16), math.radians(-42)), "XYZ")
        fill_data.energy = 90.0
        fill_data.color = (0.76, 0.88, 1.0)
        rim_data.energy = 70.0
    elif room_key == "bath":
        sun_data.energy = 2.4
        sun_data.color = (0.98, 0.96, 0.92)
        sun_obj.rotation_euler = Euler((math.radians(58), math.radians(-10), math.radians(24)), "XYZ")
        fill_data.energy = 120.0
        fill_data.color = (0.86, 0.94, 1.0)
        rim_data.energy = 55.0
    else:
        sun_data.energy = 3.1
        sun_data.color = (1.0, 0.93, 0.80)
        sun_obj.rotation_euler = Euler((math.radians(48), math.radians(18), math.radians(-35)), "XYZ")
        fill_data.energy = 95.0
        fill_data.color = (0.80, 0.90, 1.0)
        rim_data.energy = 75.0


# =========================================================================
# 8. BUILD & RENDER ASSIGNED FRAME CHUNK (9 PROFESSIONAL CINEMA SHOTS)
# =========================================================================
hero = build_hero_rig()
sets = build_sets()

if args.frames.strip():
    frame_list = [int(x.strip()) for x in args.frames.split(",") if x.strip()]
else:
    frame_list = list(range(args.start, args.end + 1))

for f in frame_list:
    t = f / float(FPS)
    lip = LIPSYNC[f]["v"] if f < len(LIPSYNC) else "M_CLOSED"

    active = "bed" if t < 6.0 else ("bath" if t < 17.4 else "liv")
    for k in ("bed", "bath", "liv"):
        set_vis_recursive(sets[k], k == active)
    set_room_lighting(active)

    # Reset lamp resting upright on side table
    sets["lamp"].location = (1.80, 1.66, 0.685)
    sets["lamp"].rotation_euler = (0, 0, 0)

    if t < 3.0:
        # Shot 1: Warm sunlit bedroom wake-up sitting on edge of bed (clean full-body 3/4)
        p = smoothstep(t / 3.0)
        hero["root"].location = (-0.82, 0.28, 0.0)
        hero["root"].rotation_euler = (0, 0, math.radians(18))
        pose_hero(hero, "sit_wake", t, 14, lip)
        cam_data.lens = 36.0
        cam_data.dof.aperture_fstop = 4.0
        cam_obj.location = lerp_vec((1.25, -2.55, 1.48), (0.65, -2.15, 1.42), p)
        focus_empty.location = (-0.65, 0.45, 1.12)

    elif t < 6.0:
        # Shot 2: Clean medium close-up orbit around 14yo Hero (warm sunlit bedroom behind)
        p = smoothstep((t - 3.0) / 3.0)
        hero["root"].location = (0.15, 0.10, 0.0)
        hero["root"].rotation_euler = (0, 0, math.radians(-10))
        pose_hero(hero, "idle_talk", t, 14, lip)
        cam_data.lens = 48.0
        cam_data.dof.aperture_fstop = 3.2
        ang = lerp(-0.34, 0.30, p)
        dist = 2.05
        cam_obj.location = (0.15 + math.sin(ang) * dist, 0.10 - math.cos(ang) * dist, 1.56)
        focus_empty.location = (0.15, 0.10, 1.46)

    elif t < 8.2:
        # Shot 3: Dynamic 3/4 walk into bathroom toward framed mirror & glowing sconces
        p = smoothstep((t - 6.0) / 2.2)
        hero["root"].location = (0.0, lerp(-0.65, 0.85, p), 0.0)
        hero["root"].rotation_euler = (0, 0, math.pi)
        pose_hero(hero, "walk", t, 14, lip)
        cam_data.lens = 35.0
        cam_data.dof.aperture_fstop = 4.0
        cam_obj.location = (lerp(1.25, 0.95, p), lerp(-2.25, -1.25, p), 1.48)
        focus_empty.location = (0.0, lerp(0.10, 1.45, p), 1.25)

    elif t < 14.0:
        # Shot 4: Mirror Reveal — 80yo Grandpa-Hero in olive hoodie + glasses + silver hair!
        p = (t - 8.2) / 5.8
        sp = smoothstep(p)
        hero["root"].location = (0.0, 0.88, 0.0)
        hero["root"].rotation_euler = (0, 0, math.radians(6))
        pose_hero(hero, "mirror_shock" if p > 0.14 else "idle_talk", t, 80, lip)
        cam_data.lens = 46.0
        cam_data.dof.aperture_fstop = 3.2
        cam_obj.location = lerp_vec((0.28, -1.42, 1.62), (0.12, -1.05, 1.58), sp)
        focus_empty.location = (0.0, 0.88, 1.52)

    elif t < 17.4:
        # Shot 5: Clean low-medium 3/4 shot showing FULL lower body + trembling knees & sneakers!
        p = smoothstep((t - 14.0) / 3.4)
        hero["root"].location = (0.0, 0.25, 0.0)
        hero["root"].rotation_euler = (0, 0, math.radians(-24))
        pose_hero(hero, "tremble_knees", t, 80, lip)
        cam_data.lens = 38.0
        cam_data.dof.aperture_fstop = 4.0
        cam_obj.location = lerp_vec((-1.35, -2.05, 0.88), (-0.95, -1.85, 0.82), p)
        focus_empty.location = (0.0, 0.25, 0.62)

    elif t < 20.0:
        # Shot 6: Living Room Wide — 14yo-body Grandpa bouncing joyfully on the plush teal sofa!
        p = smoothstep((t - 17.4) / 2.6)
        hero["root"].location = (-0.52, 1.68, 0.50)
        hero["root"].rotation_euler = (0, 0, math.radians(14))
        pose_hero(hero, "sofa_jump", t, 14, lip)
        cam_data.lens = 32.0
        cam_data.dof.aperture_fstop = 4.5
        cam_obj.location = lerp_vec((1.25, -2.35, 1.55), (0.72, -2.05, 1.52), p)
        focus_empty.location = (-0.32, 1.68, 1.45)

    elif t < 23.4:
        # Shot 7: Dynamic wide-tracking 3D Backflip (entire hero stays comfortably inside frame!)
        p = (t - 20.0) / 3.4
        hx = lerp(-0.52, 0.92, p)
        hz = 0.50 * (1.0 - smoothstep(min(1.0, p * 1.4))) + math.sin(p * math.pi) * 1.15
        hero["root"].location = (hx, 1.25, hz)
        hero["root"].rotation_euler = (0, 0, math.radians(lerp(28, -22, p)))
        pose_hero(hero, "backflip", p, 14, lip)
        cam_data.lens = 30.0
        cam_data.dof.aperture_fstop = 4.5
        cam_obj.location = (hx + 0.15, -2.55, 1.45)
        focus_empty.location = (hx, 1.25, max(1.15, hz + 0.65))

    elif t < 26.5:
        # Shot 8: Landing cleanly in front of sofa + multi-part lamp tumbling onto coral rug!
        p = (t - 23.4) / 3.1
        hero["root"].location = (0.58, 0.95, 0.0)
        hero["root"].rotation_euler = (0, 0, math.radians(-18))
        pose_hero(hero, "shrug", t, 14, lip)
        fall = smoothstep(min(1.0, p * 2.1))
        sets["lamp"].location = lerp_vec((1.80, 1.66, 0.685), (2.22, 1.05, 0.14), fall)
        sets["lamp"].rotation_euler = (fall * 1.52, fall * 0.68, fall * 0.25)
        cam_data.lens = 34.0
        cam_data.dof.aperture_fstop = 4.0
        cam_obj.location = lerp_vec((0.25, -2.45, 1.38), (0.65, -2.18, 1.32), smoothstep(p))
        focus_empty.location = (1.15, 1.15, 0.95)

    else:
        # Shot 9: Cheeky Shrug Close-Up — BOTH arms & open hands clearly framed + creamy bokeh!
        p = smoothstep((t - 26.5) / 3.5)
        hero["root"].location = (0.18, 0.55, 0.0)
        hero["root"].rotation_euler = (0, 0, math.radians(10))
        pose_hero(hero, "shrug", t, 14, lip)
        sets["lamp"].location = (2.22, 1.05, 0.14)
        sets["lamp"].rotation_euler = (1.52, 0.68, 0.25)
        cam_data.lens = 42.0
        cam_data.dof.aperture_fstop = 2.8
        cam_obj.location = lerp_vec((0.12, -1.75, 1.48), (0.28, -1.98, 1.50), p)
        focus_empty.location = (0.18, 0.55, 1.36)

    out_path = os.path.abspath(os.path.join(args.out, f"f_{f:04d}.png"))
    scene.render.filepath = out_path
    bpy.ops.render.render(write_still=True)

print(f"Rendered {len(frame_list)} frames cleanly.")
