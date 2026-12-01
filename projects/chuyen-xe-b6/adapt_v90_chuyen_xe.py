"""Direct adaptation of the HK V90 rendering pipeline for 'Chuyến xe lúc nửa đêm'.

Imports engine/source/work/hk-v90-unified-arms/animate.py and hk-1990s-taxi-v68/animate.py
read-only (never modifying anything in engine/), reusing 100% of HK V90's assets,
4x procedural facial animation, premultiplied float32 compositing, ink-stroke limbs,
3D IK + garment/table alpha mattes, and multi-keyframe acting.
"""
import argparse
import importlib.util
import math
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

BASE = Path(__file__).resolve().parent
WORK = BASE / "engine" / "source" / "work"
WIDTH, HEIGHT, FPS = 1280, 720, 30
DURATION = 24.0


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# Load HK V90 & V68 read-only
v90 = _load_module("hk_v90_adapted", WORK / "hk-v90-unified-arms" / "animate.py")
v68 = _load_module("hk_v68_adapted", WORK / "hk-1990s-taxi-v68" / "animate.py")

b = v90.b
m = v90.m
rig = v90.rig
T, R, S, pt, ease, keys = v90.T, v90.R, v90.S, v90.pt, v90.ease, v90.keys
cv2 = b.cv2

# Vietnamese caption font (HK V90's bundled English font lacks Vietnamese diacritics)
FONT_PATH = Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")
CAP_FONT = ImageFont.truetype(str(FONT_PATH), 38)

CUES = [
    (0.35, 4.25, "12 giờ đêm, Hùng nhận cuốc xe cuối đến cổng nghĩa địa."),
    (5.00, 7.60, "Khuya thế này anh đi đâu?"),
    (7.70, 10.20, "Nhà anh gần đây à?"),
    (10.70, 12.70, "Phía sau không một tiếng đáp…"),
    (12.80, 15.25, "Một bàn tay lạnh ngắt đột ngột vươn tới!"),
    (15.70, 17.70, "Anh ơi, hết bao nhiêu…"),
    (17.80, 19.60, "Em mới nhổ hai cái răng khôn không nói được,"),
    (19.65, 21.30, "dãy trọ em ngay sau bức tường kia kìa!"),
]


def draw_vn_caption(im_pil, t):
    cue = next((txt for s, e, txt in CUES if s <= t < e), None)
    if not cue:
        return im_pil
    draw = ImageDraw.Draw(im_pil)
    bbox = draw.textbbox((0, 0), cue, font=CAP_FONT)
    tw = bbox[2] - bbox[0]
    x = (WIDTH - tw) // 2
    y = HEIGHT - 76
    # Thick dark outline + warm cream fill matching HK V90 aesthetic
    for ox in (-3, -2, 0, 2, 3):
        for oy in (-3, -2, 0, 2, 3):
            if ox == 0 and oy == 0:
                continue
            draw.text((x + ox, y + oy), cue, font=CAP_FONT, fill="#1c1518")
    draw.text((x, y), cue, font=CAP_FONT, fill="#fff6e6")
    return im_pil


def render_street_beat(t):
    """Beat 1 (0.0 - 4.5s): HK V68 night street + 3D rolling taxi."""
    # Map 0..4.5s onto V68's exterior approach, framing the rolling 3D taxi cleanly
    t_ext = 0.6 + t * 0.95
    cx = 560.0 + 185.0 * ease(0.0, 4.5, t)
    cam_v = np.array([cx, 485.0, 1.05 + 0.06 * ease(0.0, 4.5, t)])
    C = b.camera_matrix(cam_v)
    c = np.full((HEIGHT, WIDTH, 3), [0.16, 0.14, 0.20], np.float32)
    v68.street(c, C, t_ext, cx)
    return c


def render_booth_beat(t):
    """Beats 2-5 (4.5 - 24.0s): HK V90 booth + 4x procedural facial animation + 3D IK + mattes."""
    # Motivated V90 camera choreography across Beats 2..5 (clean framing, no awkward edge-slicing)
    if t < 8.2:
        # Beat 2a: Establishing two-shot -> subtle push toward Hùng (flower)
        cam_v = keys(t, [
            (4.50, 815.0, 485.0, 1.05),
            (6.00, 835.0, 482.0, 1.10),
            (8.20, 855.0, 480.0, 1.12),
        ])
    elif t < 10.5:
        # Beat 2b: Clean medium close-up on deadpan silent passenger (friend)
        cam_v = keys(t, [
            (8.20, 855.0, 480.0, 1.12),
            (8.75, 585.0, 462.0, 1.44),
            (10.50, 580.0, 460.0, 1.48),
        ])
    elif t < 15.5:
        # Beat 3: Wide tension -> sudden reach -> panic recoil punch-in cleanly framing flower
        cam_v = keys(t, [
            (10.50, 800.0, 490.0, 1.10),
            (12.60, 810.0, 492.0, 1.14),
            (13.15, 1055.0, 455.0, 1.50),
            (13.80, 1065.0, 455.0, 1.54),
            (15.50, 1055.0, 458.0, 1.50),
        ])
    elif t < 21.0:
        # Beat 4: Clean close-up on passenger (friend) explaining the wisdom tooth twist -> two-shot
        cam_v = keys(t, [
            (15.50, 575.0, 455.0, 1.50),
            (17.50, 580.0, 455.0, 1.52),
            (19.20, 785.0, 482.0, 1.16),
            (21.00, 795.0, 482.0, 1.14),
        ])
    else:
        # Beat 5: Clean deadpan aftermath close-up on Hùng (flower)
        cam_v = keys(t, [
            (21.00, 1068.0, 452.0, 1.56),
            (22.40, 1074.0, 452.0, 1.60),
            (24.00, 1078.0, 454.0, 1.62),
        ])

    C = b.camera_matrix(cam_v)
    c = np.full((HEIGHT, WIDTH, 3), [0.96, 0.82, 0.68], np.float32)

    # Background room & animated patrons from V90 (mapped into 6.6..19.5s range)
    t_room = 6.6 + ((t - 4.5) % 12.5)
    m.room(c, C, t_room)

    # --- Acting Keyframes: Passenger ('friend') ---
    f_head = float(keys(t, [
        (4.50, 0.0), (8.20, 0.0), (8.90, -0.5), (10.50, -0.5),
        (12.20, 1.2), (12.90, 2.2), (14.20, 1.5), (15.50, 0.0),
        (16.10, -2.2), (17.20, 1.5), (18.40, -1.8), (19.60, 2.4), (21.00, 0.5), (24.00, 0.2),
    ])[0])
    f_lean = float(keys(t, [
        (4.50, 0.0), (12.10, 0.0), (12.85, 2.6), (13.60, 2.8),
        (14.80, 0.5), (15.50, 0.0), (16.30, -1.2), (18.00, -0.6), (20.20, -1.4), (24.00, 0.0),
    ])[0])

    # Friend's reaching wrist: rests on table (635, 628) -> reaches across toward flower (728, 608) -> retracts -> gestures
    reach = float(ease(12.20, 12.95, t) * (1.0 - ease(14.30, 15.10, t)))
    gesture = float(ease(19.50, 19.95, t) * (1.0 - ease(20.80, 21.30, t)))
    wr_friend = np.array([
        635.0 + 92.0 * reach + 55.0 * gesture,
        628.0 - 20.0 * reach - 38.0 * gesture,
    ])
    f_pose = "tight" if (4.5 <= t < 15.3) else "neutral"
    f_speak = (15.7 <= t < 21.2) and (math.sin(t * 14.0) > -0.25)

    B_friend, A_friend = v90.actor(
        c, C, "friend", (555, 815), 1.15, [(482, 671), wr_friend], t_room,
        headangle=f_head, lean=f_lean, pose=f_pose, speak=f_speak,
    )

    # --- Acting Keyframes: Driver ('flower' with 4x procedural facial animation) ---
    d_head = float(keys(t, [
        (4.50, 0.0), (5.20, 2.1), (6.10, 2.4), (7.40, -1.2), (8.60, 0.4),
        (10.50, 0.8), (12.40, 1.5), (12.95, -4.8), (13.35, -5.6), (14.20, -3.2),
        (15.50, -1.5), (19.50, -1.2), (21.20, 1.8), (22.30, 3.2), (23.40, 2.6), (24.00, 2.4),
    ])[0])
    d_lean = float(keys(t, [
        (4.50, 0.0), (5.30, -0.8), (6.50, -1.4), (7.80, 0.2),
        (12.50, 0.2), (13.05, 3.4), (13.50, 3.8), (14.60, 1.4),
        (16.00, 0.3), (21.30, 0.0), (22.50, -1.6), (24.00, -1.4),
    ])[0])
    # Continuous 4x procedural emotion (0.0 calm -> 0.98 sudden shock at 13.05s -> 0.08 relieved)
    d_emotion = float(keys(t, [
        (4.50, 0.0), (12.60, 0.0), (12.85, 0.25),
        (13.08, 0.98), (15.20, 0.88), (17.50, 0.28), (21.20, 0.08), (24.00, 0.04),
    ])[0])

    # Map flower's defensive forearm timing onto V90's internal elbow path (14.18..15.81)
    if 12.75 <= t <= 15.35:
        t_flower = 14.18 + (t - 12.75) / (15.35 - 12.75) * (15.81 - 14.18)
    else:
        t_flower = 6.6 + ((t - 4.5) % 7.2)

    defend = float(ease(12.80, 13.15, t) * (1.0 - ease(14.80, 15.35, t)))
    wr_flower = np.array([
        943.0 - 4.0 * defend,
        650.0 - 54.0 * defend,
    ])

    Q_flower, QA_flower = v90.actor(
        c, C, "flower", (1073, 806), 1.15, [(1149, 645), wr_flower], t_flower,
        emotion=d_emotion, headangle=d_head, mirror=True, lean=d_lean,
    )

    # Foreground table & props from V90 + garment/table matte overlays
    b.blit(c, m.old("table-front"), C)
    v90.overlay(c, B_friend, A_friend)
    v90.overlay(c, Q_flower, QA_flower)
    b.hand(c, A_friend[0][2], B_friend)
    b.hand(c, QA_flower[0][2], Q_flower)
    F = C @ T(-(cam_v[0] - 820.0) * 0.20, 0.0)
    b.blit(c, m.old("near-counter"), F)
    return c


def draw(t):
    rig.reset(round(t * FPS))
    m.ARMS.clear()
    m.LOG.clear()
    if t < 4.5:
        c = render_street_beat(t)
    else:
        c = render_booth_beat(t)
    # V90 signature soft bloom
    glow = cv2.GaussianBlur(np.maximum(c - 0.84, 0.0), (0, 0), 4) * 0.045
    im = Image.fromarray(np.uint8(np.clip(c + glow, 0.0, 1.0) * 255.0))
    return draw_vn_caption(im, t)


def make_contact_sheet(out_path):
    ts = [2.0, 6.5, 9.5, 12.6, 13.4, 17.0, 19.8, 22.8]
    board = Image.new("RGB", (1280, 2 * 210), "#f4e9df")
    d = ImageDraw.Draw(board)
    f = ImageFont.truetype(str(FONT_PATH), 17)
    for i, t in enumerate(ts):
        im = draw(t)
        x = (i % 4) * 320
        y = (i // 4) * 210
        board.paste(im.resize((320, 180), Image.Resampling.LANCZOS), (x, y + 27))
        d.text((x + 8, y + 4), f"V90-Adapted {t:.1f}s", font=f, fill="#302824")
    board.save(out_path, quality=96)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--still", type=float)
    parser.add_argument("--range", type=float, nargs=2, metavar=("START", "END"))
    parser.add_argument("--contact-sheet", action="store_true")
    args = parser.parse_args()

    if args.contact_sheet:
        make_contact_sheet(args.output)
        return
    if args.still is not None:
        draw(args.still).save(args.output)
        return

    command = [
        "ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS), "-i", "-", "-an",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(args.output),
    ]
    start, finish = args.range or (0.0, DURATION)
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        for frame in range(round(start * FPS), round(finish * FPS)):
            im = draw(frame / FPS)
            encoder.stdin.write(im.tobytes())
        encoder.stdin.close()
        if encoder.wait():
            raise SystemExit("FFmpeg encoding failed")


if __name__ == "__main__":
    main()
