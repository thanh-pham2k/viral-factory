"""Silent native portrait cut using the B6 fixed-length planar solver and captions."""
import argparse
import math
from functools import lru_cache
from pathlib import Path
import subprocess
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
from b6_puppet import planar_ik
from caption_renderer import CaptionRenderer, default_profile

BASE = Path(__file__).resolve().parent
WIDTH, HEIGHT, FPS = 720, 1280, 30
LENGTH = 35
ART = BASE / "art"
INK = "#282024"
SKIN = "#ead0aa"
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

world = Image.open(ART / "world.png").convert("RGB")
# Remove the thin sheet division before bringing the two painted locations together.
left = world.crop((2, 2, world.width // 2 - 2, world.height - 2))
right = world.crop((world.width // 2 + 2, 2, world.width - 2, world.height - 2))
world = Image.new("RGB", (1770, 885))
world.paste(left.resize((885, 885)), (0, 0))
world.paste(right.resize((885, 885)), (885, 0))
approach = Image.open(ART / "approach.png").convert("RGB").resize(world.size)

sprites = {name: Image.open(ART / (name + ".png")).convert("RGBA")
           for name in ("bike", "driver", "scared", "jacket", "masked", "passenger", "hoodie")}
for extra in ("bike-three-quarter", "tap-hand", "pinch-hand", "grip-hand", "point-hand", "fence",
              "near-leaves", "shoe", "driver-front", "driver-front-startled",
              "driver-front-talk", "jacket-front", "passenger-front-masked",
              "passenger-front-rest", "passenger-front-talk", "hoodie-front"):
    sprites[extra] = Image.open(ART / (extra + ".png")).convert("RGBA")
mask_source = sprites["passenger-front-masked"]
mask_alpha = Image.new("L", mask_source.size)
ImageDraw.Draw(mask_alpha).polygon([(72, 227), (102, 246), (145, 237), (209, 237),
                                   (279, 244), (308, 225), (309, 243), (297, 262),
                                   (294, 308), (281, 329), (244, 347), (195, 359),
                                   (147, 350), (107, 326), (97, 304), (96, 267),
                                   (73, 247)], fill=255)
mask = mask_source.copy()
mask.putalpha(ImageChops.multiply(mask_source.getchannel("A"), mask_alpha))
mask_box = mask_alpha.getbbox()
sprites["mask"] = mask.crop(mask_box)
MASK_WIDTH = 103 * sprites["mask"].width / mask_source.width
MASK_CENTER = tuple(103 * (value - dimension / 2) / mask_source.width
                    for value, dimension in zip(((mask_box[0] + mask_box[2]) / 2,
                                                 (mask_box[1] + mask_box[3]) / 2),
                                                mask_source.size))
MASK_GRIP = (28, -11)
# Fit the independent rolling spokes under the original painted fork.
bike_art = sprites["bike"]
fork_alpha = Image.new("L", bike_art.size)
ImageDraw.Draw(fork_alpha).polygon([(292, 184), (315, 180), (330, 209),
                                   (341, 242), (354, 253), (355, 267),
                                   (346, 278), (332, 276), (323, 261),
                                   (320, 243), (306, 213)], fill=255)
fork = bike_art.copy()
fork.putalpha(ImageChops.multiply(bike_art.getchannel("A"), fork_alpha))
fork_box = fork_alpha.getbbox()
sprites["fork"] = fork.crop(fork_box)
FORK_SIZE = 284 / bike_art.width

def bike_anchor(x, y):
    return (10 + (x - bike_art.width / 2) * FORK_SIZE,
            -109 + (y - bike_art.height / 2) * FORK_SIZE)

FORK_POSITION = bike_anchor((fork_box[0] + fork_box[2]) / 2,
                            (fork_box[1] + fork_box[3]) / 2)
NEAR_GRIP = bike_anchor(212, 83)
FAR_GRIP = bike_anchor(242, 89)
# Preserve the painted wheel texture. Fill the fork-covered sector from
# the matching opposite sector before rotating the wheel underneath the fork.
rim_box = (295, 209, 394, 308)
spokes = bike_art.crop(rim_box)
wheel_mask = Image.new("L", spokes.size)
ImageDraw.Draw(wheel_mask).ellipse((2, 2, 96, 96), fill=255)
fork_sector = fork_alpha.crop(rim_box)
opposite_sector = spokes.rotate(180)
spokes = Image.composite(opposite_sector, spokes, fork_sector)
spokes.putalpha(ImageChops.multiply(spokes.getchannel("A"), wheel_mask))
sprites["spokes"] = spokes
WHEEL_POSITION = bike_anchor((rim_box[0] + rim_box[2]) / 2,
                             (rim_box[1] + rim_box[3]) / 2)
captions = CaptionRenderer(BASE, "9:16", WIDTH, HEIGHT,
                           default_profile("9:16", WIDTH, HEIGHT, "archivo-black"))
# The bundled English display font lacks several Vietnamese glyphs.
font = Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")
captions.font = ImageFont.truetype(str(font), captions.profile["font_size"] * captions.scale)
app_font = ImageFont.truetype(str(font), 30)
bold = ImageFont.truetype(str(font), 56)


def ease(start, end, t):
    u = max(0, min(1, (t - start) / (end - start)))
    return u * u * (3 - 2 * u)


def mix(a, b, factor):
    return tuple(x + (y - x) * factor for x, y in zip(a, b))


def solve(root, end, lengths, pole):
    spec = SimpleNamespace(socket=np.array(root), lengths=np.array(lengths), pole=pole,
                           upper_range=(-180, 180), bend_range=(.1, 179.9))
    return planar_ik(spec, end)


def soft_clamp(val, lo, hi):
    mid = (lo + hi) * 0.5
    half = (hi - lo) * 0.5
    return mid + half * math.tanh((val - mid) / half)


def smooth_step(edge0, edge1, x):
    u = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return u * u * (3.0 - 2.0 * u)


def render(frame):
    t = frame / FPS
    shot, end, kind = next(shot for shot in SHOTS if shot[0] <= t < shot[1])
    # Integrate a short acceleration, constant speed and smooth braking into road distance.
    travel_time = max(0, min(17.6, t - 2))
    if travel_time < 2.0:
        distance = travel_time * travel_time / 4
    elif travel_time < 15.0:
        distance = travel_time - 1
    else:
        braking_time = travel_time - 15
        distance = 14 + braking_time - braking_time * braking_time / 5.2
    approaching = t < 16
    # Cut between adjacent parts of the lane. Wheel angle stays in continuous
    # scene distance even though each plate has its own local coordinates.
    traveled = 73 * distance
    bike_x = 280 + traveled if approaching else 380 + (traveled - 13 * 73)
    road = 741
    riding = ease(2.5, 4.0, t) * (1 - ease(17.1, 19.6, t))
    bike_bob = math.sin(t * 13) * riding * 1.6
    rider_bob = math.sin((t - 0.08) * 13) * riding * 1.9
    bob = rider_bob
    brake = ease(18.3, 19.28, t) - ease(19.45, 20.04, t)
    suspension_dip = 3.5 * brake
    bike_y = road + bike_bob + suspension_dip
    tap_anticipation = ease(20.08, 20.39, t) * (1 - ease(20.39, 20.77, t))
    recoil = (ease(20.86, 21.05, t) - .60 * ease(21.05, 21.38, t)
              + .16 * ease(21.55, 21.88, t) - .26 * ease(24, 25.9, t)
              - .21 * ease(26.4, 29.0, t))
    plant = ease(21.11, 21.77, t)
    load = ease(21.69, 21.85, t) - .65 * ease(21.86, 22.22, t)
    reveal = ease(24.55, 25.23, t)
    point = ease(28.13, 29.0, t) * (1 - ease(31.65, 32, t))
    speaking = (25.2 <= t < 26.9 or 28.1 <= t < 31.85)
    talk = (math.sin(t * 20) > .10) if speaking else False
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
        tap_zoom = ease(20.15, 20.65, t) * (1 - ease(21.25, 21.85, t))
        camera = mix((bike_x - 58, 532, 2.10), (bike_x - 54, 535, 3.35), tap_zoom)
    elif kind == "mask":
        camera = (bike_x - 120 + 15 * ease(24.2, 26, t), 564, 3.12)
    elif kind == "alley":
        camera = (bike_x + 55 + 930 * ease(32, 33.85, t), 440, 1.44)
    else:
        camera = (bike_x - 58, 532, 2.10)
    cx, cy, scale = camera
    # The world is painted at larger width than every camera window.
    center_x = max(WIDTH / (2 * scale), min(world.width - WIDTH / (2 * scale), cx))
    center_y = max(HEIGHT / (2 * scale), min(world.height - HEIGHT / (2 * scale), cy))
    plate = approach if approaching else world
    im = plate.transform((WIDTH, HEIGHT), Image.Transform.AFFINE,
                         (1 / scale, 0, center_x - WIDTH / (2 * scale),
                          0, 1 / scale, center_y - HEIGHT / (2 * scale)),
                         Image.Resampling.BICUBIC).convert("RGBA")

    def screen(pos):
        return ((pos[0] - center_x) * scale + WIDTH / 2,
                (pos[1] - center_y) * scale + HEIGHT / 2)

    def local(x, y):
        return bike_x + x, bike_y + y

    def sprite(name, position, width, angle=0, sx=1.0, sy=1.0):
        x, y = screen(position)
        art = sprites[name]
        disp_w = max(1.0, width * scale * sx)
        disp_h = max(1.0, width * scale * (art.height / art.width) * sy)
        rad = math.radians(angle)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        half_w, half_h = disp_w * 0.5, disp_h * 0.5
        ext_x = abs(half_w * cos_a) + abs(half_h * sin_a) + 2.0
        ext_y = abs(half_w * sin_a) + abs(half_h * cos_a) + 2.0
        x0 = max(0, int(math.floor(x - ext_x)))
        y0 = max(0, int(math.floor(y - ext_y)))
        x1 = min(WIDTH, int(math.ceil(x + ext_x)))
        y1 = min(HEIGHT, int(math.ceil(y + ext_y)))
        if x1 <= x0 or y1 <= y0:
            return
        inv_sx = art.width / disp_w
        inv_sy = art.height / disp_h
        a = inv_sx * cos_a
        b = -inv_sx * sin_a
        d = inv_sy * sin_a
        e = inv_sy * cos_a
        dx0 = x0 - x
        dy0 = y0 - y
        c = art.width * 0.5 + a * dx0 + b * dy0
        f = art.height * 0.5 + d * dx0 + e * dy0
        patch = art.transform((x1 - x0, y1 - y0), Image.Transform.AFFINE,
                              (a, b, c, d, e, f), Image.Resampling.BICUBIC)
        im.alpha_composite(patch, (x0, y0))

    def stroke(nodes, width, shoe=False):
        draw = ImageDraw.Draw(im)
        pts = [screen(p) for p in nodes]
        thick = max(2, round(width * scale))
        a, b, c = pts
        if shoe:
            start = mix(b, a, .25)
            finish = mix(b, c, .25)
            bend = [mix(mix(start, b, step / 8), mix(b, finish, step / 8), step / 8)
                    for step in range(9)]
            draw.line([a, *bend, c], fill=INK, width=thick, joint="curve")
        else:
            # All points share a continuous ink curve. Its end is the actual grip.
            control = mix(mix(a, c, .5), b, .87)
            path = [mix(mix(a, control, step / 22), mix(control, c, step / 22), step / 22)
                    for step in range(23)]
            for k, (p0, p1) in enumerate(zip(path, path[1:])):
                segment_width = max(2, round(thick * (1 - .23 * k / 22)))
                draw.line([p0, p1], fill=INK, width=segment_width)
                r = segment_width * .5
                draw.ellipse((p0[0]-r, p0[1]-r, p0[0]+r, p0[1]+r), fill=INK)
        for j, (x, y) in enumerate((pts[0], pts[-1])):
            rx = thick * (.80 if shoe and j == 1 else .50)
            ry = thick * (.32 if shoe and j == 1 else .50)
            draw.ellipse((x-rx, y-ry, x+rx, y+ry), fill=INK)

    def limb(root, tip, lengths, pole, thickness, leg=False, gesture="grip-hand", foot_angle=0):
        chain = solve(root, tip, lengths, pole)
        stroke(chain, thickness, leg)
        if leg:
            sprite("shoe", (tip[0] + 4, tip[1]), 17, foot_angle)
        else:
            # Align the wrist end of the painted hand to the last chain joint.
            angle = math.atan2(*(chain[-1] - chain[-2])[::-1])
            if gesture == "point-hand":
                angle = -.12
            elif gesture in ("tap-hand", "pinch-hand"):
                angle = soft_clamp(angle, -.55, .48)
            offset = 4 if gesture == "grip-hand" else 6
            sprite(gesture, (tip[0] + offset * math.cos(angle),
                             tip[1] + offset * math.sin(angle)), 15, -math.degrees(angle))
        return chain

    if kind == "driver":
        # Dedicated three-quarter assembly. Both grips are fitted to painted
        # handle pixels in this view, rather than inherited from the profile.
        bike_width = 229
        front = sprites["bike-three-quarter"]
        unit = bike_width / front.width
        vehicle = local(1, -116)

        def front_anchor(x, y):
            return (vehicle[0] + (x - front.width / 2) * unit,
                    vehicle[1] + (y - front.height / 2) * unit)

        glance = ease(5.18, 5.66, t) * (1 - ease(7.61, 8.43, t))
        body_x = 9 - 8 * glance
        body_y = -178 + bob
        shadow = Image.new("RGBA", (WIDTH, HEIGHT))
        x1, y1 = screen(local(-104, -4))
        x2, y2 = screen(local(104, 11))
        ImageDraw.Draw(shadow).ellipse((x1, y1, x2, y2), fill=(26, 18, 18, 155))
        im.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(13)))
        contact_shadow = Image.new("RGBA", (WIDTH, HEIGHT))
        tire_draw = ImageDraw.Draw(contact_shadow)
        for wheel_contact in ((166, 941), (868, 1006)):
            x, y = screen(front_anchor(*wheel_contact))
            tire_draw.ellipse((x-26, y-4, x+26, y+6), fill=(27, 21, 19, 160))
        im.alpha_composite(contact_shadow.filter(ImageFilter.GaussianBlur(5)))
        sprite("bike-three-quarter", vehicle, bike_width)
        sprite("hoodie-front", local(-65, -172 + bob), 58, 3 * glance)
        sprite("passenger-front-masked", local(-66, -229 + bob), 91, 2 * glance)
        driver_face = ("driver-front-talk" if 5.6 < t < 8.2 and math.sin(t * 17) > 0
                       else "driver-front")
        limb(local(-65, -150 + bob), local(-40, -85), (40, 36), -1, 6, leg=True)
        limb(local(body_x - 18, body_y + 22), local(-4, -77), (45, 41), -1, 7, leg=True)
        sprite("jacket-front", local(body_x, body_y), 69, -9 + 6 * glance)
        sprite(driver_face, local(body_x + 12, -243 + bob), 100, 8 * glance)
        limb(local(body_x - 25, body_y - 5), front_anchor(389, 241),
             (24, 20), 1, 5)
        limb(local(body_x + 27, body_y - 5), front_anchor(966, 209),
             (43, 40), 1, 5)
    elif kind not in ("alley", "mirror"):
        shadow = ImageDraw.Draw(im)
        x1, y1 = screen(local(-147, -2))
        x2, y2 = screen(local(141, 8))
        shadow.ellipse((x1, y1, x2, y2), fill="#2e2929")

        balance = 7 * load + 4 * brake + bob
        lean = 13 * recoil + 6 * plant + 6 * brake
        shoulder_driver = local(-19 + lean, -164 - 12 * recoil + balance)
        hip_driver = local(-29 + 13 * plant, -138 + 23 * plant + balance)
        driver_head = local(-24 + 1.3 * lean, -224 - 15 * recoil + 8 * plant + balance)
        lean_guest = (7 * ease(20.39, 20.84, t) * (1 - ease(21.10, 21.80, t))
                      + 6 * brake + 2 * math.sin(t * 7) * riding)
        shoulder_passenger = local(-94 + lean_guest, -165 - 3 * lean_guest / 7 + bob)
        hip_passenger = local(-105, -136 + bob)
        passenger_head = local(-108 + lean_guest + 2 * reveal, -229 - .4 * lean_guest + bob)
        grip = local(*NEAR_GRIP)
        near_foot = mix(local(-12, -65), (bike_x + 30, road - 4), plant)
        far_foot = local(-26, -67)
        far_shoulder = local(-23 + lean, -165 - 10 * recoil + balance)
        free_hand = mix(local(*FAR_GRIP), local(41, -120), plant)
        if plant < .13:
            limb(far_shoulder, free_hand, (39, 36), 1, 5)
        limb(hip_passenger, local(-75, -76), (38, 33), -1, 6, leg=True)
        limb(hip_driver, far_foot, (43, 39), -1, 6, leg=True)
        sprite("bike", local(10, -109), 284)
        sprite("spokes", local(*WHEEL_POSITION), spokes.width * FORK_SIZE, -traveled / 44 * 180 / math.pi)
        sprite("fork", local(*FORK_POSITION), sprites["fork"].width * FORK_SIZE)

        limb(hip_passenger, local(-63, -75), (42, 35), -1, 7, leg=True)
        limb(hip_driver, near_foot, (62, 64), -1, 7, leg=True,
             foot_angle=18 * math.sin(math.pi * plant))
        if plant >= .13:
            limb(far_shoulder, free_hand, (39, 36), 1, 5)
        close_guest = kind in ("passenger", "mask", "point", "reaction")
        front_driver = kind == "reaction"
        sprite("hoodie-front" if close_guest else "hoodie",
               local(-111 + lean_guest * .5, -157 + bob), 59, -5 * lean_guest / 7)
        sprite("jacket-front" if front_driver else "jacket",
               local(-32 + lean, -156 - 8 * recoil + 13 * plant + balance), 64,
               -16 * plant + 13 * recoil)
        if close_guest:
            guest_face = "passenger-front-masked" if not reveal else (
                "passenger-front-talk" if talk else "passenger-front-rest")
        else:
            guest_face = "passenger" if reveal else "masked"
        guest_nod = (4 * ease(28.18, 28.52, t) - 5 * ease(28.55, 28.93, t)
                     + 2 * ease(29.3, 29.8, t))
        sprite(guest_face, passenger_head, 103, guest_nod - 5 * point - 6 * lean_guest / 7)
        if front_driver:
            driver_face = ("driver-front" if kind == "reaction" else
                           "driver-front-talk" if 5.6 < t < 8.2 and math.sin(t * 17) > 0
                           else "driver-front")
            face_sx, face_sy = 1.0, 1.0
        else:
            driver_face = "scared" if recoil > .27 else "driver"
            scared_pop = ease(20.88, 20.97, t) * (1 - ease(20.97, 21.18, t))
            face_sx = 1.0 + 0.07 * scared_pop
            face_sy = 1.0 - 0.06 * scared_pop
        sprite(driver_face, driver_head, 104,
               -15 * recoil + 8 * ease(5.1, 5.6, t) * (1-ease(7.7, 8.5, t))
               - 8 * ease(34.22, 34.70, t), sx=face_sx, sy=face_sy)
        limb(shoulder_driver, grip, (37, 35), 1, 5)
        rest = local(-65 - 13 * tap_anticipation, -127 - 13 * tap_anticipation + bob)
        shoulder_contact = local(-42 + lean, -167 - 11 * recoil + balance)
        touch = (shoulder_contact[0] - 8, shoulder_contact[1] + 2)
        reach = ease(20.36, 20.84, t) * (1 - ease(21.11, 21.89, t))
        hand = mix(rest, touch, reach)
        if 24.0 <= t < 28.0:
            pull_target = (passenger_head[0] + MASK_CENTER[0] + MASK_GRIP[0] + 9 * reveal,
                           passenger_head[1] + MASK_CENTER[1] + MASK_GRIP[1] + 40 * reveal)
            weight = ease(24.02, 24.53, t) * (1 - ease(26.8, 27.6, t))
            hand = mix(rest, pull_target, weight)
        # Point through the clear space below Hùng's eyeline; the wrist ends
        # beside the jacket rather than over the visor.
        hand = mix(hand, local(-42, -151 + bob), point)
        # The left hand meets the resting right hand before taking the mask.
        transfer = ease(27.0, 27.55, t)
        withdrawal = ease(27.75, 28.35, t)
        far_hand = mix(mix(local(-109, -120 + bob), local(-68, -128 + bob), transfer),
                       local(-88, -136 + bob), withdrawal)
        limb(local(-126, -163 + bob), far_hand, (37, 35), -1, 4,
             gesture="pinch-hand" if t > 27.4 else "grip-hand")
        if reveal > 0:
            grip = mix(hand, far_hand, ease(27.55, 27.68, t))
            angle = 17 * reveal - 15 * withdrawal
            radians = math.radians(angle)
            offset_x, offset_y = MASK_GRIP
            center = (grip[0] - offset_x * math.cos(radians) - offset_y * math.sin(radians),
                      grip[1] + offset_x * math.sin(radians) - offset_y * math.cos(radians))
            sprite("mask", center, MASK_WIDTH, angle)
        gesture = ("point-hand" if point > .48 else "pinch-hand" if 24.3 < t < 27.65
                   else "tap-hand" if reach > .16 else "grip-hand")
        limb(shoulder_passenger, hand, (49, 45), 1, 5, gesture=gesture)
    if kind == "mirror":
        # Insert framed as a physical mirror, with the arm and rim in front of the glass.
        im = im.filter(ImageFilter.GaussianBlur(13))
        mirror = Image.new("RGBA", (WIDTH, HEIGHT))
        md = ImageDraw.Draw(mirror)
        shift = 11 * math.sin(t * 4.1)
        box = (104 + shift, 326, 615 + shift, 708)
        md.line((499 + shift, 650, 621 + shift, 931, 752 + shift, 1320),
                fill="#211c21", width=30, joint="curve")
        md.line((501 + shift, 658, 624 + shift, 932, 752 + shift, 1320),
                fill="#534b48", width=9, joint="curve")
        md.rounded_rectangle(box, radius=156, fill="#24222a", outline="#8d8a86", width=12)
        reflected = Image.new("RGBA", (WIDTH, HEIGHT))
        crop = im.crop((106, 327, 615, 708)).transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        reflected.alpha_composite(crop, (round(104 + shift), 326))
        ref_art = sprites["passenger-front-masked"]
        reflection = ref_art.resize((314, round(314 * ref_art.height / ref_art.width)),
                                    Image.Resampling.LANCZOS).rotate(
            2 * math.sin(t * 5), Image.Resampling.BICUBIC, expand=True)
        reflected.alpha_composite(reflection, (round(198 + shift), 365))
        aperture = Image.new("L", (WIDTH, HEIGHT))
        ImageDraw.Draw(aperture).rounded_rectangle(
            (123 + shift, 345, 596 + shift, 689), radius=138, fill=255)
        reflected.putalpha(ImageChops.multiply(reflected.getchannel("A"), aperture))
        mirror.alpha_composite(reflected)
        im.alpha_composite(mirror)
    # Near layers receive a larger horizontal camera displacement than the painted lane.
    if kind in ("wide", "alley", "tap"):
        depth_shift = (center_x - 470) * .43
        branch_x = 430 if approaching else 245
        sprite("near-leaves", (branch_x - depth_shift, 293), 170, 3 * math.sin(t * 1.2))
        if kind == "alley":
            sprite("fence", (706 - depth_shift, 494), 73)
            sprite("near-leaves", (1370 - depth_shift, 225), 265, -3 * math.sin(t))
        elif kind == "wide" and t < 6:
            sprite("near-leaves", (385 - depth_shift, 685), 138, -2 * math.sin(t * .8))
    if kind == "passenger":
        light = Image.new("RGBA", (WIDTH, HEIGHT))
        lx = screen((1394, 440))[0] - 120
        ImageDraw.Draw(light).polygon([(lx, 0), (lx + 145, 0),
                                      (lx + 310, HEIGHT), (lx + 165, HEIGHT)],
                                     fill=(255, 208, 143, 45))
        im.alpha_composite(light.filter(ImageFilter.GaussianBlur(60)))
    if kind == "app":
        draw = ImageDraw.Draw(im)
        draw.rounded_rectangle((112, 124, 608, 353), 25, fill="#191e2d", outline="#707783", width=2)
        draw.text((360, 190), "00:00", font=bold, fill="#fff2d1", anchor="mm")
        draw.ellipse((155, 268, 177, 290), fill="#dc775b")
        draw.text((199, 280), "Cổng nghĩa địa", font=app_font, fill="#fff6e5", anchor="lm")

    cue = next((text for start, finish, text in CUES if start <= t < finish), None)
    if cue:
        captions.draw(im, cue)
    return im.convert("RGB")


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
