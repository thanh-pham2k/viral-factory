"""Render a silent B6 timing animatic from an original six-panel art sheet."""
from pathlib import Path
import math
import subprocess
import sys

from PIL import Image, ImageOps

PROJECT = Path(__file__).resolve().parent
ROOT = PROJECT.parents[1]
SKILL = ROOT / ".agents/skills/directing-stickman-videos"
sys.path.insert(0, str(SKILL / "scripts"))
from b6_caption import CaptionRenderer, default_profile

WIDTH, HEIGHT, FPS = 720, 1280, 30
SHOTS = [
    (0, 45, 0, .57, .51, .05, ""),
    (45, 90, 1, .50, .50, .08, ""),
    (90, 132, 2, .49, .52, .04, ""),
    (132, 188, 3, .50, .47, .07, "Anh ơi… hết bao nhiêu?"),
    (188, 209, 4, .00, .49, .03, ""),
    (209, 243, 4, .50, .50, .03, "Em mới nhổ"),
    (243, 283, 4, .53, .50, .04, "hai cái răng khôn."),
    (283, 327, 4, .60, .50, .06, "Dãy trọ em bên kia kìa."),
    (327, 414, 5, .17, .50, .07, ""),
    (414, 450, 4, .00, .48, .08, ""),
]
assert SHOTS[-1][1] == 15 * FPS
assert all(left[1] == right[0] for left, right in zip(SHOTS, SHOTS[1:]))

sheet = Image.open(PROJECT / "keyframes.png").convert("RGB")
tiles = [
    sheet.crop((round(sheet.width * col / 3), round(sheet.height * row / 2),
                round(sheet.width * (col + 1) / 3), round(sheet.height * (row + 1) / 2)))
    for row in range(2) for col in range(3)
]
captions = CaptionRenderer(SKILL / "assets", "9:16", WIDTH, HEIGHT,
                           default_profile("9:16", WIDTH, HEIGHT, "archivo-black"))
for *_, text in SHOTS:
    if text:
        captions.raster(text)

def move_art(tile, influences):
    """Deform local painted regions while pinning the edges of each shot."""
    width, height = tile.size
    step = 24

    def source(x, y):
        u, v = x / width, y / height
        edge = min(1, u * 12, (1 - u) * 12, v * 12, (1 - v) * 12)
        dx = dy = 0
        for cx, cy, rx, ry, offset_x, offset_y in influences:
            weight = math.exp(-((u - cx) / rx) ** 2 - ((v - cy) / ry) ** 2)
            dx += offset_x * weight
            dy += offset_y * weight
        return x - dx * edge, y - dy * edge

    mesh = []
    for y in range(0, height, step):
        for x in range(0, width, step):
            right, bottom = min(x + step, width), min(y + step, height)
            quad = (*source(x, y), *source(x, bottom),
                    *source(right, bottom), *source(right, y))
            mesh.append(((x, y, right, bottom), quad))
    return tile.transform(tile.size, Image.Transform.MESH, mesh, Image.Resampling.BICUBIC)


def action(index, frame, t):
    if index == 0:
        # Passenger reaches forward before the contact cut.
        return [(0.30, 0.48, .18, .13, -16 * (1 - t), 22 * (1 - t))]
    if index == 1:
        # Brief recoil, then settle with the hand on the shoulder.
        recoil = math.sin(min(1, t * 3.1) * math.pi)
        return [(0.71, 0.31, .28, .36, 36 * recoil, -25 * recoil),
                (0.46, 0.52, .14, .15, 15 * recoil, -7 * recoil)]
    if index == 2:
        return [(0.65, 0.40, .29, .33, 31 * t, -13 * t),
                (0.64, 0.70, .17, .18, 8 * t, 14 * t)]
    if index == 3:
        pull = max(0, 1 - t * 4) ** 2
        speech = math.sin(frame * .8) * 3 if t > .25 else 0
        return [(0.47, 0.55, .26, .18, 9 * pull, -29 * pull + speech),
                (0.59, 0.65, .15, .19, 7 * pull, -20 * pull)]
    if index == 4:
        return [(0.47, 0.42, .13, .10, 0, 3 * math.sin(frame * .63)),
                (0.83, 0.43, .21, .12, 7 * math.sin(t * math.pi), -10 * math.sin(t * math.pi))]
    return []


output = Path(sys.argv[1]) if len(sys.argv) == 2 else ROOT / "outputs/chuyen-xe-luc-nua-dem-b6-test.mp4"
command = [
    "ffmpeg", "-n", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
    "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS), "-i", "-", "-an",
    "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt",
    "yuv420p", "-movflags", "+faststart", str(output),
]
with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
    for start, end, index, x, y, push, text in SHOTS:
        tile = tiles[index]
        for frame in range(start, end):
            t = (frame - start) / (end - start - 1)
            ease = t * t * (3 - 2 * t)
            zoom = 1 + push * ease
            pan = .65 * ease if index == 5 else 0
            influences = action(index, frame, t)
            art = move_art(tile, influences) if influences else tile
            picture = ImageOps.fit(art, (WIDTH, HEIGHT), Image.Resampling.LANCZOS,
                                   bleed=(1 - 1 / zoom) / 2,
                                   centering=(min(1, x + pan), y))
            if text:
                captions.draw(picture, text)
            encoder.stdin.write(picture.tobytes())
    encoder.stdin.close()
    if encoder.wait():
        raise SystemExit("FFmpeg encoding failed")
