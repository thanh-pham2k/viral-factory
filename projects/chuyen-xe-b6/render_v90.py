"""HK-V90-architecture native portrait renderer for chuyen-xe-b6.

Ports HK V90's hierarchical 3x3 matrix rig, float32 cv2.warpPerspective
compositing, multi-keyframe acting curves, continuous expression blending,
and garment alpha-matte sleeve masking while reusing all 27 art/ assets.
"""
import argparse
import math
from pathlib import Path
import subprocess
from types import SimpleNamespace

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
from b6_puppet import planar_ik
from caption_renderer import CaptionRenderer, default_profile

BASE = Path(__file__).resolve().parent
WIDTH, HEIGHT, FPS = 720, 1280, 30
LENGTH = 35
ART = BASE / "art"
INK_BGR = (36 / 255.0, 32 / 255.0, 40 / 255.0)
INK_RGB = (40 / 255.0, 32 / 255.0, 36 / 255.0)
INK_HEX = "#282024"

SHOTS = [
    (0, 2, "app"), (2, 5, "wide"), (5, 9, "driver"),
    (9, 12, "mirror"), (12, 16, "passenger"), (16, 20, "wide"),
    (20, 24, "tap"), (24, 28, "mask"), (28, 32, "point"),
    (32, 34, "alley"), (34, 35, "reaction"),
]
CUES = [
    (5.30, 8.35, "Nhà anh gần đây à?"),
    (25.05, 27.25, "Anh ơi… hết bao nhiêu?"),
    (28.0, 29.0, "Em mới nhổ"),
    (29.0, 30.30, "hai cái răng khôn."),
    (30.30, 32, "Dãy trọ em bên kia kìa."),
]


# --- 3x3 Homogeneous Matrix & Keyframe Helpers (HK V90 style) ---
def T(x, y):
    return np.array([[1.0, 0.0, float(x)],
                     [0.0, 1.0, float(y)],
                     [0.0, 0.0, 1.0]], dtype=np.float64)


def S(sx, sy=None):
    if sy is None:
        sy = sx
    return np.array([[float(sx), 0.0, 0.0],
                     [0.0, float(sy), 0.0],
                     [0.0, 0.0, 1.0]], dtype=np.float64)


def R(deg):
    """Counter-clockwise rotation in screen coordinates (y-down)."""
    rad = math.radians(deg)
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, s, 0.0],
                     [-s, c, 0.0],
                     [0.0, 0.0, 1.0]], dtype=np.float64)


def pt(M, p):
    q = M @ np.array([float(p[0]), float(p[1]), 1.0], dtype=np.float64)
    return np.array([q[0] / q[2], q[1] / q[2]], dtype=np.float64)


def ease(start, end, t):
    u = max(0.0, min(1.0, (t - start) / (end - start)))
    return u * u * (3.0 - 2.0 * u)


def mix(a, b, factor):
    return tuple(x + (y - x) * factor for x, y in zip(a, b))


def soft_clamp(val, lo, hi):
    mid = (lo + hi) * 0.5
    half = (hi - lo) * 0.5
    return mid + half * math.tanh((val - mid) / half)


def keys(t, table):
    """Piecewise smoothstep interpolation across (time, value) keyframes."""
    if t <= table[0][0]:
        v = table[0][1]
        return v if isinstance(v, tuple) else (v,)
    for (t0, v0), (t1, v1) in zip(table, table[1:]):
        if t <= t1:
            u = ease(t0, t1, t)
            if isinstance(v0, tuple):
                return tuple(a + (b - a) * u for a, b in zip(v0, v1))
            return (v0 + (v1 - v0) * u,)
    v = table[-1][1]
    return v if isinstance(v, tuple) else (v,)


def to_f32_rgba(pil_img):
    arr = np.asarray(pil_img.convert("RGBA"), dtype=np.float32) / 255.0
    return np.ascontiguousarray(arr)


def sprite_matrix(M_center, pil_or_arr, disp_w, sx=1.0, sy=1.0):
    h, w = pil_or_arr.shape[:2] if isinstance(pil_or_arr, np.ndarray) else (pil_or_arr.height, pil_or_arr.width)
    scale_x = (disp_w / w) * sx
    scale_y = (disp_w / w) * sy
    return M_center @ S(scale_x, scale_y) @ T(-w * 0.5, -h * 0.5)


def blit(canvas_f32, rgba_f32, M):
    warped = cv2.warpPerspective(
        rgba_f32, M, (WIDTH, HEIGHT),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0.0, 0.0, 0.0, 0.0),
    )
    a = warped[:, :, 3:4]
    canvas_f32[:, :, :3] = warped[:, :, :3] * a + canvas_f32[:, :, :3] * (1.0 - a)
    return canvas_f32


def blit_blend(canvas_f32, rgba_a, rgba_b, weight, M_center, disp_w, sx=1.0, sy=1.0):
    w = max(0.0, min(1.0, float(weight)))
    if w <= 1e-4:
        return blit(canvas_f32, rgba_a, sprite_matrix(M_center, rgba_a, disp_w, sx, sy))
    if w >= 1.0 - 1e-4:
        return blit(canvas_f32, rgba_b, sprite_matrix(M_center, rgba_b, disp_w, sx, sy))
    wa = cv2.warpPerspective(
        rgba_a, sprite_matrix(M_center, rgba_a, disp_w, sx, sy), (WIDTH, HEIGHT),
        flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0.0, 0.0, 0.0, 0.0),
    )
    wb = cv2.warpPerspective(
        rgba_b, sprite_matrix(M_center, rgba_b, disp_w, sx, sy), (WIDTH, HEIGHT),
        flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0.0, 0.0, 0.0, 0.0),
    )
    warped = wa * (1.0 - w) + wb * w
    a = warped[:, :, 3:4]
    canvas_f32[:, :, :3] = warped[:, :, :3] * a + canvas_f32[:, :, :3] * (1.0 - a)
    return canvas_f32


# --- Asset Loading (exact 27 assets from art/) ---
world = Image.open(ART / "world.png").convert("RGB")
left = world.crop((2, 2, world.width // 2 - 2, world.height - 2))
right = world.crop((world.width // 2 + 2, 2, world.width - 2, world.height - 2))
world = Image.new("RGB", (1770, 885))
world.paste(left.resize((885, 885)), (0, 0))
world.paste(right.resize((885, 885)), (885, 0))
approach = Image.open(ART / "approach.png").convert("RGB").resize(world.size)

world_f32 = np.ascontiguousarray(np.asarray(world, dtype=np.float32) / 255.0)
approach_f32 = np.ascontiguousarray(np.asarray(approach, dtype=np.float32) / 255.0)

pil_sprites = {
    name: Image.open(ART / (name + ".png")).convert("RGBA")
    for name in ("bike", "driver", "scared", "jacket", "masked", "passenger", "hoodie")
}
for extra in (
    "bike-three-quarter", "tap-hand", "pinch-hand", "grip-hand", "point-hand",
    "fence", "near-leaves", "shoe", "driver-front", "driver-front-startled",
    "driver-front-talk", "jacket-front", "passenger-front-masked",
    "passenger-front-rest", "passenger-front-talk", "hoodie-front",
):
    pil_sprites[extra] = Image.open(ART / (extra + ".png")).convert("RGBA")

# Extract mask, fork, and spokes identically to render_silent.py
mask_source = pil_sprites["passenger-front-masked"]
mask_alpha = Image.new("L", mask_source.size)
ImageDraw.Draw(mask_alpha).polygon([
    (72, 227), (102, 246), (145, 237), (209, 237), (279, 244), (308, 225),
    (309, 243), (297, 262), (294, 308), (281, 329), (244, 347), (195, 359),
    (147, 350), (107, 326), (97, 304), (96, 267), (73, 247),
], fill=255)
mask_img = mask_source.copy()
mask_img.putalpha(ImageChops.multiply(mask_source.getchannel("A"), mask_alpha))
mask_box = mask_alpha.getbbox()
pil_sprites["mask"] = mask_img.crop(mask_box)
MASK_WIDTH = 103 * pil_sprites["mask"].width / mask_source.width
MASK_CENTER = tuple(
    103 * (value - dimension / 2) / mask_source.width
    for value, dimension in zip(((mask_box[0] + mask_box[2]) / 2, (mask_box[1] + mask_box[3]) / 2), mask_source.size)
)
MASK_GRIP = (28, -11)

bike_art = pil_sprites["bike"]
fork_alpha = Image.new("L", bike_art.size)
ImageDraw.Draw(fork_alpha).polygon([
    (292, 184), (315, 180), (330, 209), (341, 242), (354, 253), (355, 267),
    (346, 278), (332, 276), (323, 261), (320, 243), (306, 213),
], fill=255)
fork_img = bike_art.copy()
fork_img.putalpha(ImageChops.multiply(bike_art.getchannel("A"), fork_alpha))
fork_box = fork_alpha.getbbox()
pil_sprites["fork"] = fork_img.crop(fork_box)
FORK_SIZE = 284 / bike_art.width


def bike_anchor(x, y):
    return (10 + (x - bike_art.width / 2) * FORK_SIZE,
            -109 + (y - bike_art.height / 2) * FORK_SIZE)


FORK_POSITION = bike_anchor((fork_box[0] + fork_box[2]) / 2, (fork_box[1] + fork_box[3]) / 2)
NEAR_GRIP = bike_anchor(212, 83)
FAR_GRIP = bike_anchor(242, 89)

rim_box = (295, 209, 394, 308)
spokes_img = bike_art.crop(rim_box)
wheel_mask = Image.new("L", spokes_img.size)
ImageDraw.Draw(wheel_mask).ellipse((2, 2, 96, 96), fill=255)
fork_sector = fork_alpha.crop(rim_box)
opposite_sector = spokes_img.rotate(180)
spokes_img = Image.composite(opposite_sector, spokes_img, fork_sector)
spokes_img.putalpha(ImageChops.multiply(spokes_img.getchannel("A"), wheel_mask))
pil_sprites["spokes"] = spokes_img
WHEEL_POSITION = bike_anchor((rim_box[0] + rim_box[2]) / 2, (rim_box[1] + rim_box[3]) / 2)

sprites = {k: to_f32_rgba(v) for k, v in pil_sprites.items()}

captions = CaptionRenderer(BASE, "9:16", WIDTH, HEIGHT,
                           default_profile("9:16", WIDTH, HEIGHT, "archivo-black"))
font_path = Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")
captions.font = ImageFont.truetype(str(font_path), captions.profile["font_size"] * captions.scale)
app_font = ImageFont.truetype(str(font_path), 30)
bold = ImageFont.truetype(str(font_path), 56)


def solve(root, end, lengths, pole):
    spec = SimpleNamespace(socket=np.array(root), lengths=np.array(lengths), pole=pole,
                           upper_range=(-180, 180), bend_range=(0.1, 179.9))
    return planar_ik(spec, end)


def draw_ink_chain(canvas_f32, pts_screen, width_px, shoe=False):
    """Anti-aliased tapered ink stroke on float32 RGBA canvas."""
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    pts = [tuple(map(float, p)) for p in pts_screen]
    thick = max(2, round(width_px))
    a, b, c = pts
    if shoe:
        start = mix(b, a, 0.25)
        finish = mix(b, c, 0.25)
        bend = [mix(mix(start, b, step / 8), mix(b, finish, step / 8), step / 8) for step in range(9)]
        draw.line([a, *bend, c], fill=INK_HEX, width=thick, joint="curve")
    else:
        control = mix(mix(a, c, 0.5), b, 0.87)
        path = [mix(mix(a, control, step / 22), mix(control, c, step / 22), step / 22) for step in range(23)]
        for k, (p0, p1) in enumerate(zip(path, path[1:])):
            seg_w = max(2, round(thick * (1.0 - 0.23 * k / 22)))
            draw.line([p0, p1], fill=INK_HEX, width=seg_w)
            r = seg_w * 0.5
            draw.ellipse((p0[0] - r, p0[1] - r, p0[0] + r, p0[1] + r), fill=INK_HEX)
    for j, (x, y) in enumerate((pts[0], pts[-1])):
        rx = thick * (0.80 if shoe and j == 1 else 0.50)
        ry = thick * (0.32 if shoe and j == 1 else 0.50)
        draw.ellipse((x - rx, y - ry, x + rx, y + ry), fill=INK_HEX)
    ov_f32 = to_f32_rgba(overlay)
    alpha = ov_f32[:, :, 3:4]
    canvas_f32[:, :, :3] = ov_f32[:, :, :3] * alpha + canvas_f32[:, :, :3] * (1.0 - alpha)


def render_subframe(t):
    shot, end, kind = next(s for s in SHOTS if s[0] <= t < s[1])
    travel_time = max(0.0, min(17.6, t - 2.0))
    if travel_time < 2.0:
        distance = travel_time * travel_time / 4.0
    elif travel_time < 15.0:
        distance = travel_time - 1.0
    else:
        braking_time = travel_time - 15.0
        distance = 14.0 + braking_time - braking_time * braking_time / 5.2

    approaching = t < 16.0
    traveled = 73.0 * distance
    bike_x = 280.0 + traveled if approaching else 380.0 + (traveled - 13.0 * 73.0)
    road = 741.0

    riding = ease(2.5, 4.0, t) * (1.0 - ease(17.1, 19.6, t))
    bike_bob = math.sin(t * 13.0) * riding * 1.6
    rider_bob = math.sin((t - 0.08) * 13.0) * riding * 1.9
    brake = ease(18.3, 19.28, t) - ease(19.45, 20.04, t)
    suspension_dip = 3.5 * brake
    bike_pitch = float(keys(t, [
        (17.8, 0.0), (18.4, 0.6), (19.1, 2.2), (19.55, -0.8), (20.1, 0.0),
        (20.9, -0.5), (21.5, 0.3), (22.2, 0.0),
    ])[0])
    bike_y = road + bike_bob + suspension_dip

    tap_anticipation = ease(20.08, 20.39, t) * (1.0 - ease(20.39, 20.77, t))
    recoil = (ease(20.86, 21.05, t) - 0.60 * ease(21.05, 21.38, t)
              + 0.16 * ease(21.55, 21.88, t) - 0.26 * ease(24.0, 25.9, t)
              - 0.21 * ease(26.4, 29.0, t))
    plant = ease(21.11, 21.77, t)
    load = ease(21.69, 21.85, t) - 0.65 * ease(21.86, 22.22, t)
    reveal = ease(24.55, 25.23, t)
    point = ease(28.13, 29.0, t) * (1.0 - ease(31.65, 32.0, t))
    speaking = (25.2 <= t < 26.9 or 28.1 <= t < 31.85)
    talk_weight = (0.5 + 0.5 * math.sin(t * 20.0)) if speaking else 0.0

    # Camera selection with smooth zoom in tap
    if kind == "app":
        camera = (bike_x - 34, 557, 1.50)
    elif kind == "wide":
        camera = (bike_x - 34, 551, 1.56)
    elif kind == "driver":
        camera = (bike_x + 22 - 13 * ease(5.5, 7.8, t), 551, 2.95)
    elif kind == "reaction":
        camera = (bike_x + 8, 552, 3.28)
    elif kind == "mirror":
        camera = (bike_x - 56, 490, 2.35)
    elif kind == "passenger":
        camera = (bike_x - 117, 505, 3.08)
    elif kind == "tap":
        tap_zoom = ease(20.15, 20.65, t) * (1.0 - ease(21.25, 21.85, t))
        camera = mix((bike_x - 58, 532, 2.10), (bike_x - 54, 535, 3.35), tap_zoom)
    elif kind == "mask":
        camera = (bike_x - 120 + 15 * ease(24.2, 26.0, t), 564, 3.12)
    elif kind == "alley":
        camera = (bike_x + 55 + 930 * ease(32.0, 33.85, t), 440, 1.44)
    else:
        camera = (bike_x - 58, 532, 2.10)

    cx, cy, scale = camera
    center_x = max(WIDTH / (2 * scale), min(world.width - WIDTH / (2 * scale), cx))
    center_y = max(HEIGHT / (2 * scale), min(world.height - HEIGHT / (2 * scale), cy))

    # Camera matrix: world -> screen
    C = T(WIDTH * 0.5, HEIGHT * 0.5) @ S(scale) @ T(-center_x, -center_y)

    # Background warp via cv2.warpPerspective
    plate_f32 = approach_f32 if approaching else world_f32
    bg_rgb = cv2.warpPerspective(plate_f32, C, (WIDTH, HEIGHT),
                                 flags=cv2.INTER_LINEAR,
                                 borderMode=cv2.BORDER_REPLICATE)
    canvas = np.dstack((bg_rgb, np.ones((HEIGHT, WIDTH, 1), dtype=np.float32)))

    def screen_pt(pos):
        return pt(C, pos)

    def local_world(x, y):
        return (bike_x + x, bike_y + y)

    def limb_screen(root_scr, tip_scr, lengths_world, pole, thickness_world,
                    leg=False, gesture="grip-hand", foot_angle=0.0, draw_hand=True):
        # Solve IK in world-scaled coordinates (screen / scale) so lengths remain invariant
        root_w = (root_scr - np.array([WIDTH * 0.5, HEIGHT * 0.5])) / scale + np.array([center_x, center_y])
        tip_w = (tip_scr - np.array([WIDTH * 0.5, HEIGHT * 0.5])) / scale + np.array([center_x, center_y])
        chain_w = solve(root_w, tip_w, lengths_world, pole)
        chain_scr = [pt(C, node) for node in chain_w]
        draw_ink_chain(canvas, chain_scr, thickness_world * scale, shoe=leg)
        hand_info = None
        if leg:
            shoe_M = C @ T(tip_w[0] + 4.0, tip_w[1]) @ R(foot_angle)
            blit(canvas, sprites["shoe"], sprite_matrix(shoe_M, sprites["shoe"], 17.0))
        else:
            ang = math.atan2(*(chain_w[-1] - chain_w[-2])[::-1])
            if gesture == "point-hand":
                ang = -0.12
            elif gesture in ("tap-hand", "pinch-hand"):
                ang = soft_clamp(ang, -0.55, 0.48)
            offset = 4.0 if gesture == "grip-hand" else 6.0
            hx = tip_w[0] + offset * math.cos(ang)
            hy = tip_w[1] + offset * math.sin(ang)
            hand_info = (gesture, C @ T(hx, hy) @ R(-math.degrees(ang)), 15.0)
            if draw_hand:
                blit(canvas, sprites[gesture], sprite_matrix(hand_info[1], sprites[gesture], hand_info[2]))
        return chain_w, hand_info

    # Periodic subtle blink/micro-nod pulses for life
    blink_pulse = sum(
        ease(bx, bx + 0.05, t) * (1.0 - ease(bx + 0.08, bx + 0.15, t))
        for bx in (3.6, 7.1, 13.8, 17.6, 20.1, 23.1, 26.2, 29.9)
    )
    idle_breath = 0.7 * math.sin(t * 2.4)

    if kind == "driver":
        bike_width = 229.0
        front = sprites["bike-three-quarter"]
        unit = bike_width / front.shape[1]
        vehicle = local_world(1.0, -116.0)

        def front_anchor(x, y):
            return (vehicle[0] + (x - front.shape[1] / 2) * unit,
                    vehicle[1] + (y - front.shape[0] / 2) * unit)

        glance = ease(5.18, 5.66, t) * (1.0 - ease(7.61, 8.43, t))
        body_x = 9.0 - 8.0 * glance
        body_y = -178.0 + (rider_bob - bike_bob)

        # Shadows
        sh_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        x1, y1 = screen_pt(local_world(-104, -4))
        x2, y2 = screen_pt(local_world(104, 11))
        ImageDraw.Draw(sh_layer).ellipse((x1, y1, x2, y2), fill=(26, 18, 18, 155))
        blit(canvas, to_f32_rgba(sh_layer.filter(ImageFilter.GaussianBlur(13))), np.eye(3))

        M_bike = C @ T(bike_x, bike_y) @ R(bike_pitch)
        blit(canvas, front, sprite_matrix(C @ T(*vehicle) @ R(bike_pitch), front, bike_width))

        # Passenger hierarchy
        M_g_body = M_bike @ T(-65.0, -150.0) @ R(2.5 * glance + idle_breath)
        M_g_head = M_g_body @ T(-1.0, -57.0) @ R(1.5 * glance - 0.45 * idle_breath)
        blit(canvas, sprites["hoodie-front"], sprite_matrix(M_g_body @ T(0.0, -22.0), sprites["hoodie-front"], 58.0))
        blit(canvas, sprites["passenger-front-masked"], sprite_matrix(M_g_head @ T(0.0, -22.0), sprites["passenger-front-masked"], 91.0))

        # Legs
        limb_screen(pt(M_g_body, (0.0, 0.0)), screen_pt(local_world(-40, -85)), (40, 36), -1, 6, leg=True)

        # Driver hierarchy
        d_lean = -9.0 + 6.0 * glance + idle_breath * 0.8
        M_d_body = M_bike @ T(body_x, body_y) @ R(d_lean)
        M_d_head = M_d_body @ T(6.0, -45.0) @ R(4.0 * glance - 0.45 * d_lean) @ S(1.0, 1.0 - 0.025 * blink_pulse)
        limb_screen(pt(M_d_body, (-18.0, 22.0)), screen_pt(local_world(-4, -77)), (45, 41), -1, 7, leg=True)

        # Far arm, torso, near arm with garment matte
        d_talk = (0.5 + 0.5 * math.sin(t * 17.0)) if (5.6 < t < 8.2) else 0.0
        blit(canvas, sprites["jacket-front"], sprite_matrix(M_d_body, sprites["jacket-front"], 69.0))
        blit_blend(canvas, sprites["driver-front"], sprites["driver-front-talk"], d_talk,
                   M_d_head @ T(6.0, -20.0), 100.0)

        _, h0 = limb_screen(pt(M_d_body, (-25.0, -5.0)), screen_pt(front_anchor(389, 241)), (24, 20), 1, 5, draw_hand=False)
        _, h1 = limb_screen(pt(M_d_body, (27.0, -5.0)), screen_pt(front_anchor(966, 209)), (43, 40), 1, 5, draw_hand=False)
        for h in (h0, h1):
            if h:
                blit(canvas, sprites[h[0]], sprite_matrix(h[1], sprites[h[0]], h[2]))

    elif kind not in ("alley", "mirror"):
        # Ground shadow
        sh_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
        x1, y1 = screen_pt((bike_x - 147, road - 2))
        x2, y2 = screen_pt((bike_x + 141, road + 8))
        ImageDraw.Draw(sh_layer).ellipse((x1, y1, x2, y2), fill=(46, 41, 41, 210))
        blit(canvas, to_f32_rgba(sh_layer), np.eye(3))

        # --- HK V90 Hierarchical Matrix Rig ---
        M_bike = C @ T(bike_x, bike_y) @ R(bike_pitch)

        # Multi-keyframe acting curves (richer around 18-25s)
        d_acting_lean = float(keys(t, [
            (17.5, 0.0), (18.5, 3.5), (19.2, 5.2), (19.7, -1.8), (20.1, 0.0),
            (20.85, 0.4), (21.05, 11.5), (21.35, 4.2), (21.75, 5.8), (22.3, 3.2),
            (24.0, 2.5), (25.5, 0.5), (28.0, 0.0),
        ])[0])
        g_acting_lean = float(keys(t, [
            (17.5, 0.0), (18.6, 2.8), (19.25, 4.5), (19.75, -1.2), (20.1, 0.0),
            (20.4, -3.5), (20.82, 5.5), (21.25, 1.2), (22.0, 0.0),
            (24.3, 3.5), (25.2, 1.5), (28.0, 0.0),
        ])[0])

        balance = 7.0 * load + 4.0 * brake + (rider_bob - bike_bob)
        lean_deg = -16.0 * plant + 13.0 * recoil + d_acting_lean + idle_breath * 0.6
        guest_lean_deg = (-5.0 * (ease(20.39, 20.84, t) * (1.0 - ease(21.10, 21.80, t)))
                          - 4.0 * brake + g_acting_lean - idle_breath * 0.5)

        # Driver hierarchy: hip -> body -> neck -> head
        hip_d_local = (-29.0 + 13.0 * plant, -138.0 + 23.0 * plant + balance)
        M_d_body = M_bike @ T(*hip_d_local) @ R(lean_deg)
        d_head_act = float(keys(t, [
            (17.5, 0.0), (18.6, 2.0), (19.2, 3.5), (19.8, -1.0), (20.2, 0.0),
            (20.86, 1.0), (21.05, -11.0), (21.38, -4.5), (22.1, -2.0), (25.0, 0.0),
        ])[0])
        scared_pop = ease(20.88, 20.97, t) * (1.0 - ease(20.97, 21.18, t))
        d_head_sx = 1.0 + 0.065 * scared_pop
        d_head_sy = (1.0 - 0.055 * scared_pop) * (1.0 - 0.025 * blink_pulse)
        d_head_rot = (-15.0 * recoil + 8.0 * ease(5.1, 5.6, t) * (1.0 - ease(7.7, 8.5, t))
                      - 8.0 * ease(34.22, 34.70, t) + d_head_act - 0.45 * lean_deg)
        M_d_head = M_d_body @ T(2.0, -40.0) @ R(d_head_rot) @ S(d_head_sx, d_head_sy)

        # Passenger hierarchy: hip -> body -> neck -> head
        hip_g_local = (-105.0, -136.0 + (rider_bob - bike_bob) * 0.9)
        M_g_body = M_bike @ T(*hip_g_local) @ R(guest_lean_deg)
        guest_nod = (4.0 * ease(28.18, 28.52, t) - 5.0 * ease(28.55, 28.93, t)
                     + 2.0 * ease(29.3, 29.8, t))
        g_head_act = float(keys(t, [
            (17.5, 0.0), (18.7, 2.0), (19.3, 3.0), (20.3, -2.5), (20.82, 3.0),
            (21.4, 0.5), (24.4, -3.0), (25.2, 0.0),
        ])[0])
        M_g_head = M_g_body @ T(-3.0, -46.0) @ R(guest_nod - 5.0 * point + g_head_act - 0.45 * guest_lean_deg) @ S(1.0, 1.0 - 0.02 * blink_pulse)

        # Shoulder pins locked to torso matrices
        far_shoulder_d_scr = pt(M_d_body, (6.0, -27.0))
        shoulder_d_scr = pt(M_d_body, (10.0, -26.0))
        far_shoulder_g_scr = pt(M_g_body, (-21.0, -27.0))
        shoulder_g_scr = pt(M_g_body, (11.0, -29.0))

        # Targets
        grip_scr = pt(M_bike, NEAR_GRIP)
        far_grip_scr = pt(M_bike, FAR_GRIP)
        free_hand_scr = mix(tuple(far_grip_scr), tuple(screen_pt((bike_x + 41.0, road - 120.0))), plant)
        near_foot_scr = mix(tuple(pt(M_bike, (-12.0, -65.0))), tuple(screen_pt((bike_x + 30.0, road - 4.0))), plant)
        far_foot_scr = pt(M_bike, (-26.0, -67.0))

        # Far driver arm (when behind bike)
        far_arm_hand = None
        if plant < 0.13:
            _, far_arm_hand = limb_screen(far_shoulder_d_scr, free_hand_scr, (39, 36), 1, 5, draw_hand=False)

        # Far passenger arm (before mask transfer)
        transfer = ease(27.0, 27.55, t)
        withdrawal = ease(27.75, 28.35, t)
        far_hand_local = mix(mix((-4.0, 16.0), (37.0, 8.0), transfer), (17.0, 0.0), withdrawal)
        far_hand_scr = pt(M_g_body, far_hand_local)
        _, g_far_hand = limb_screen(far_shoulder_g_scr, far_hand_scr, (37, 35), -1, 4,
                                    gesture="pinch-hand" if t > 27.4 else "grip-hand", draw_hand=False)

        # Far legs
        limb_screen(pt(M_g_body, (0.0, 0.0)), pt(M_bike, (-75.0, -76.0)), (38, 33), -1, 6, leg=True)
        limb_screen(pt(M_d_body, (0.0, 0.0)), far_foot_scr, (43, 39), -1, 6, leg=True)

        # Motorcycle + rotating wheel + fork
        blit(canvas, sprites["bike"], sprite_matrix(M_bike @ T(10.0, -109.0), sprites["bike"], 284.0))
        wheel_angle = -traveled / 44.0 * 180.0 / math.pi
        blit(canvas, sprites["spokes"], sprite_matrix(M_bike @ T(*WHEEL_POSITION) @ R(wheel_angle), sprites["spokes"], pil_sprites["spokes"].width * FORK_SIZE))
        blit(canvas, sprites["fork"], sprite_matrix(M_bike @ T(*FORK_POSITION), sprites["fork"], pil_sprites["fork"].width * FORK_SIZE))

        # Near legs
        limb_screen(pt(M_g_body, (0.0, 0.0)), pt(M_bike, (-63.0, -75.0)), (42, 35), -1, 7, leg=True)
        limb_screen(pt(M_d_body, (0.0, 0.0)), near_foot_scr, (62, 64), -1, 7, leg=True,
                    foot_angle=18.0 * math.sin(math.pi * plant))

        if plant >= 0.13:
            _, far_arm_hand = limb_screen(far_shoulder_d_scr, free_hand_scr, (39, 36), 1, 5, draw_hand=False)

        close_guest = kind in ("passenger", "mask", "point", "reaction")
        front_driver = kind == "reaction"

        # Garment matrices
        g_garment_name = "hoodie-front" if close_guest else "hoodie"
        g_garment_M = sprite_matrix(M_g_body @ T(-6.0, -21.0), sprites[g_garment_name], 59.0)
        d_garment_name = "jacket-front" if front_driver else "jacket"
        d_garment_M = sprite_matrix(M_d_body @ T(-3.0, -18.0), sprites[d_garment_name], 64.0)

        # Draw torsos & heads
        blit(canvas, sprites[g_garment_name], g_garment_M)
        blit(canvas, sprites[d_garment_name], d_garment_M)

        # Guest head: switch to unmasked face as soon as the physical mask prop lifts off
        g_head_center = M_g_head @ T(0.0, -47.0)
        if close_guest:
            if reveal <= 0.0:
                blit(canvas, sprites["passenger-front-masked"],
                     sprite_matrix(g_head_center, sprites["passenger-front-masked"], 103.0))
            else:
                blit_blend(canvas, sprites["passenger-front-rest"], sprites["passenger-front-talk"],
                           talk_weight, g_head_center, 103.0)
        else:
            guest_face_name = "passenger" if reveal > 0.0 else "masked"
            blit(canvas, sprites[guest_face_name], sprite_matrix(g_head_center, sprites[guest_face_name], 103.0))

        # Driver head with continuous expression blend around scared threshold
        d_head_center = M_d_head @ T(3.0, -46.0)
        if front_driver:
            blit(canvas, sprites["driver-front"], sprite_matrix(d_head_center, sprites["driver-front"], 104.0))
        else:
            scared_w = smooth_step_range(0.18, 0.36, recoil)
            blit_blend(canvas, sprites["driver"], sprites["scared"], scared_w, d_head_center, 104.0)

        # --- P2: Near Arms with Garment Alpha Matte Masking (HK V90 foreground_chain) ---
        # 1) Driver near arm masked ONLY by jacket matte
        before_d_arm = canvas.copy()
        _, d_near_hand = limb_screen(shoulder_d_scr, grip_scr, (37, 35), 1, 5, draw_hand=False)
        d_alpha = cv2.warpPerspective(
            sprites[d_garment_name][:, :, 3], d_garment_M, (WIDTH, HEIGHT),
            flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0.0,
        )[:, :, None]
        canvas[:, :, :3] = canvas[:, :, :3] * (1.0 - d_alpha) + before_d_arm[:, :, :3] * d_alpha

        # 2) Passenger near arm (tapping/mask/pointing) masked ONLY by hoodie matte so it stays in front of jacket!
        rest_scr = pt(M_g_body, (40.0 - 13.0 * tap_anticipation, 9.0 - 13.0 * tap_anticipation))
        touch_scr = pt(M_d_body, (-21.0, -27.0))
        reach = ease(20.36, 20.84, t) * (1.0 - ease(21.11, 21.89, t))
        hand_scr = mix(tuple(rest_scr), tuple(touch_scr), reach)

        g_head_w = pt(M_g_head, (0.0, -47.0))
        g_head_world = (g_head_w - np.array([WIDTH * 0.5, HEIGHT * 0.5])) / scale + np.array([center_x, center_y])
        if 24.0 <= t < 28.0:
            pull_w = (g_head_world[0] + MASK_CENTER[0] + MASK_GRIP[0] + 9.0 * reveal,
                      g_head_world[1] + MASK_CENTER[1] + MASK_GRIP[1] + 40.0 * reveal)
            pull_scr = screen_pt(pull_w)
            weight = ease(24.02, 24.53, t) * (1.0 - ease(26.8, 27.6, t))
            hand_scr = mix(tuple(rest_scr), tuple(pull_scr), weight)

        hand_scr = mix(hand_scr, tuple(pt(M_bike, (-42.0, -151.0))), point)
        gesture = ("point-hand" if point > 0.48 else "pinch-hand" if 24.3 < t < 27.65
                   else "tap-hand" if reach > 0.16 else "grip-hand")

        before_g_arm = canvas.copy()
        _, g_near_hand = limb_screen(shoulder_g_scr, hand_scr, (49, 45), 1, 5, gesture=gesture, draw_hand=False)
        g_alpha = cv2.warpPerspective(
            sprites[g_garment_name][:, :, 3], g_garment_M, (WIDTH, HEIGHT),
            flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0.0,
        )[:, :, None]
        canvas[:, :, :3] = canvas[:, :, :3] * (1.0 - g_alpha) + before_g_arm[:, :, :3] * g_alpha

        # Draw mask prop and hands AFTER garment mattes so grips are never clipped
        if reveal > 0.0:
            hand_w = (np.array(hand_scr) - np.array([WIDTH * 0.5, HEIGHT * 0.5])) / scale + np.array([center_x, center_y])
            far_w = (np.array(far_hand_scr) - np.array([WIDTH * 0.5, HEIGHT * 0.5])) / scale + np.array([center_x, center_y])
            grip_m = mix(tuple(hand_w), tuple(far_w), ease(27.55, 27.68, t))
            ang_m = 17.0 * reveal - 15.0 * withdrawal
            r_m = math.radians(ang_m)
            ox, oy = MASK_GRIP
            mc = (grip_m[0] - ox * math.cos(r_m) - oy * math.sin(r_m),
                  grip_m[1] + ox * math.sin(r_m) - oy * math.cos(r_m))
            blit(canvas, sprites["mask"], sprite_matrix(C @ T(*mc) @ R(ang_m), sprites["mask"], MASK_WIDTH))

        for h in (far_arm_hand, g_far_hand, d_near_hand, g_near_hand):
            if h:
                blit(canvas, sprites[h[0]], sprite_matrix(h[1], sprites[h[0]], h[2]))

    # Foreground parallax & special inserts
    if kind == "mirror":
        im_pil = Image.fromarray(np.clip(canvas[:, :, :3] * 255.0, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
        im_pil = im_pil.filter(ImageFilter.GaussianBlur(13))
        mirror = Image.new("RGBA", (WIDTH, HEIGHT))
        md = ImageDraw.Draw(mirror)
        shift = 11.0 * math.sin(t * 4.1)
        box = (104 + shift, 326, 615 + shift, 708)
        md.line((499 + shift, 650, 621 + shift, 931, 752 + shift, 1320), fill="#211c21", width=30, joint="curve")
        md.line((501 + shift, 658, 624 + shift, 932, 752 + shift, 1320), fill="#534b48", width=9, joint="curve")
        md.rounded_rectangle(box, radius=156, fill="#24222a", outline="#8d8a86", width=12)
        reflected = Image.new("RGBA", (WIDTH, HEIGHT))
        crop = im_pil.crop((106, 327, 615, 708)).transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        reflected.alpha_composite(crop, (round(104 + shift), 326))
        ref_art = pil_sprites["passenger-front-masked"]
        reflection = ref_art.resize((314, round(314 * ref_art.height / ref_art.width)),
                                    Image.Resampling.LANCZOS).rotate(2 * math.sin(t * 5), Image.Resampling.BICUBIC, expand=True)
        reflected.alpha_composite(reflection, (round(198 + shift), 365))
        aperture = Image.new("L", (WIDTH, HEIGHT))
        ImageDraw.Draw(aperture).rounded_rectangle((123 + shift, 345, 596 + shift, 689), radius=138, fill=255)
        reflected.putalpha(ImageChops.multiply(reflected.getchannel("A"), aperture))
        mirror.alpha_composite(reflected)
        im_pil.alpha_composite(mirror)
        canvas[:, :, :3] = np.asarray(im_pil.convert("RGB"), dtype=np.float32) / 255.0

    if kind in ("wide", "alley", "tap"):
        depth_shift = (center_x - 470.0) * 0.43
        branch_x = 430.0 if approaching else 245.0
        blit(canvas, sprites["near-leaves"],
             sprite_matrix(C @ T(branch_x - depth_shift, 293.0) @ R(3.0 * math.sin(t * 1.2)), sprites["near-leaves"], 170.0))
        if kind == "alley":
            blit(canvas, sprites["fence"], sprite_matrix(C @ T(706.0 - depth_shift, 494.0), sprites["fence"], 73.0))
            blit(canvas, sprites["near-leaves"],
                 sprite_matrix(C @ T(1370.0 - depth_shift, 225.0) @ R(-3.0 * math.sin(t)), sprites["near-leaves"], 265.0))
        elif kind == "wide" and t < 6.0:
            blit(canvas, sprites["near-leaves"],
                 sprite_matrix(C @ T(385.0 - depth_shift, 685.0) @ R(-2.0 * math.sin(t * 0.8)), sprites["near-leaves"], 138.0))

    if kind == "passenger":
        light = Image.new("RGBA", (WIDTH, HEIGHT))
        lx = screen_pt((1394, 440))[0] - 120
        ImageDraw.Draw(light).polygon([(lx, 0), (lx + 145, 0), (lx + 310, HEIGHT), (lx + 165, HEIGHT)], fill=(255, 208, 143, 45))
        blit(canvas, to_f32_rgba(light.filter(ImageFilter.GaussianBlur(60))), np.eye(3))

    if kind == "app":
        im_pil = Image.fromarray(np.clip(canvas[:, :, :3] * 255.0, 0, 255).astype(np.uint8), "RGB")
        draw = ImageDraw.Draw(im_pil)
        draw.rounded_rectangle((112, 124, 608, 353), 25, fill="#191e2d", outline="#707783", width=2)
        draw.text((360, 190), "00:00", font=bold, fill="#fff2d1", anchor="mm")
        draw.ellipse((155, 268, 177, 290), fill="#dc775b")
        draw.text((199, 280), "Cổng nghĩa địa", font=app_font, fill="#fff6e5", anchor="lm")
        canvas[:, :, :3] = np.asarray(im_pil, dtype=np.float32) / 255.0

    return canvas[:, :, :3]


def smooth_step_range(lo, hi, val):
    u = max(0.0, min(1.0, (val - lo) / (hi - lo)))
    return u * u * (3.0 - 2.0 * u)


def render(frame):
    t = frame / FPS
    shot, end, kind = next(s for s in SHOTS if s[0] <= t < s[1])
    if kind == "alley":
        # Lightweight 3-subframe temporal motion blur during fast horizontal pan
        acc = (render_subframe(t - 0.011) + render_subframe(t) + render_subframe(t + 0.011)) / 3.0
    else:
        acc = render_subframe(t)

    im = Image.fromarray(np.clip(acc * 255.0, 0, 255).astype(np.uint8), "RGB")
    cue = next((text for s_t, f_t, text in CUES if s_t <= t < f_t), None)
    if cue:
        im_rgba = im.convert("RGBA")
        captions.draw(im_rgba, cue)
        im = im_rgba.convert("RGB")
    return im


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--still", type=float)
    parser.add_argument("--range", type=float, nargs=2, metavar=("START", "END"))
    args = parser.parse_args()
    if args.still is not None:
        render(round(args.still * FPS)).save(args.output)
        return
    command = [
        "ffmpeg", "-n", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS), "-i", "-", "-an",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(args.output),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        start, finish = args.range or (0, LENGTH)
        if not 0 <= start < finish <= LENGTH:
            raise SystemExit("Expected 0 <= START < END <= 35")
        for frame in range(round(start * FPS), round(finish * FPS)):
            try:
                picture = render(frame)
            except ValueError as exc:
                raise ValueError(f"frame {frame} ({frame / FPS:.3f}s): {exc}") from exc
            encoder.stdin.write(picture.tobytes())
        encoder.stdin.close()
        if encoder.wait():
            raise SystemExit("FFmpeg encoding failed")


if __name__ == "__main__":
    main()
