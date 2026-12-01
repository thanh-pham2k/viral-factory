# Asset Generation Prompts — "Chuyến xe lúc nửa đêm" (10s HK V90 Demo)

## Workflow Handoff

1. **Producer Agent (ImageGen):** Read each independent prompt inside the ```` ``` ```` code blocks below, generate the image, and save it into `../../../inbox/` with the **exact filename** specified for each prompt (`sheet-3x3.png`, `bg-clean.png`, `fg-parallax.png`).
2. **Adapter Agent (HK V90 Pipeline):** Split `inbox/sheet-3x3.png` into the 9 sprites, extract alpha for `fg-parallax.png`, bind everything into the HK V90 rig (`ink-stroke.png` limbs, 4x procedural facial animation, premultiplied float32 compositing, garment alpha-matte sleeve masking), render the 10-second demo, and move processed prompts + raw inbox assets into `../archive/`.

---

## 3x3 Grid Cell Mapping (`sheet-3x3.png`)

| Cell `(Row, Col)` | Asset Name | Role in HK V90 Rig |
| :--- | :--- | :--- |
| `(1, 1)` Top-Left | `driver-head` | Base head for 4x procedural blink/emotion repainting |
| `(1, 2)` Top-Center | `driver-body` | Torso + jacket alpha matte (no arms/head) |
| `(1, 3)` Top-Right | `driver-hand` | Grip hand attached to `ink-stroke` wrist |
| `(2, 1)` Middle-Left | `guest-head` | Unmasked head (revealed when `mask` slides down) |
| `(2, 2)` Middle-Center | `guest-body` | Torso + hoodie alpha matte (no arms/head) |
| `(2, 3)` Middle-Right | `guest-hand` | Tap/reach hand attached to `ink-stroke` wrist |
| `(3, 1)` Bottom-Left | `bike` | Side-profile motorbike root prop |
| `(3, 2)` Bottom-Center | `mask` | Detachable medical mask prop |
| `(3, 3)` Bottom-Right | `shoe` | Footwear prop for both characters |

---

## Prompt 1 — 3x3 Character & Prop Sprite Sheet (`inbox/sheet-3x3.png`)

* **Aspect Ratio:** `1:1` (e.g. `2048x2048` or `1536x1536`)
* **Output Path:** `../../../inbox/sheet-3x3.png`

```text
2D hand-painted animation sprite sheet in 1990s Hong Kong storybook gouache and warm dark-brown ink outline style (#282024), soft watercolor paper texture, clean cel-shaded flat-pastel colors, arranged in a strict invisible 3x3 grid of 9 equal square cells on a 100% pure flat solid white background (#FFFFFF). ZERO drawn grid lines, ZERO borders, ZERO text, ZERO numbers, ZERO drop shadows on the white background, generous white margin inside every cell so no item touches a cell boundary or another item.

Row 1 (Top):
- Top-Left [1,1]: Isolated head ONLY of a nervous young Vietnamese male motorbike taxi driver in 3/4 side-right profile, wearing a rounded olive-green half-shell helmet with a thin cream rim and dark chinstrap. Neutral calm expression, smooth uniform warm pastel skin across the cheeks and around the eyes and closed mouth (clean simple linework so eyes and mouth can be animated procedurally). NO neck, NO shoulders, NO body.
- Top-Center [1,2]: Isolated torso ONLY of an ochre-yellow zipped rider jacket with a subtle horizontal pale-cream reflective chest stripe, 3/4 side-right view. Strictly NO head, NO neck, NO arms, NO hands, NO legs. Clean rounded shoulder silhouettes so animated stick limbs can attach underneath the sleeves.
- Top-Right [1,3]: Isolated single cartoon right hand in a relaxed gripping fist pose facing right, warm pastel skin with clean dark-brown ink outline, no forearm.

Row 2 (Middle):
- Middle-Left [2,1]: Isolated head ONLY of a mysterious young passenger in 3/4 side-right profile, wearing a dusty-purple hoodie hood pulled up over messy dark hair. Strictly NO face mask—unmasked pale calm face with relaxed half-lidded eyes and a small closed neutral mouth. NO neck, NO body.
- Middle-Center [2,2]: Isolated torso ONLY of a matching dusty-purple pullover hoodie with two short cream drawstrings and a front kangaroo pocket, 3/4 side-right view. Strictly NO head, NO neck, NO arms, NO hands, NO legs. Clean rounded shoulder silhouettes.
- Middle-Right [2,3]: Isolated single cartoon right hand in a gentle open reaching/tapping pose with fingers slightly extended facing right, warm pastel skin with clean dark-brown ink outline, no forearm.

Row 3 (Bottom):
- Bottom-Left [3,1]: Isolated vintage Southeast Asian underbone motorbike (Honda Super Cub / Wave style) in muted forest-green and cream leg-shield, clean side profile facing right, spoked wheels, headlight, seat, exhaust pipe. Strictly NO rider, NO background, solid clean silhouette.
- Bottom-Center [3,2]: Isolated single white/cream pleated medical face mask with thin ear loops, angled in 3/4 side-right perspective to fit a cartoon face, clean dark-brown ink outline.
- Bottom-Right [3,3]: Isolated single dark-charcoal casual sneaker shoe in clean side profile facing right, flat sole, warm dark-brown ink outline.
```

---

## Prompt 2 — Clean Wide Midnight Background (`inbox/bg-clean.png`)

* **Aspect Ratio:** `16:9` (or `3:2`, wide horizontal plate for smooth camera pan/zoom)
* **Output Path:** `../../../inbox/bg-clean.png`

```text
Wide horizontal 2D hand-painted background plate in 1990s Hong Kong animated film gouache and watercolor style with soft warm dark-brown ink linework. A quiet midnight alleyway running beside an old weathered mossy red-brick cemetery wall. On the left, an aged stone cemetery gate pillar with subtle moss; behind the brick wall, silhouettes of old stone tombstones and dark overhanging night trees against a deep indigo-blue night sky. A vintage iron streetlamp casts a warm amber-gold glow onto the damp asphalt road and sidewalk below. Rich atmospheric lighting, clean uncluttered road surface in the lower third for character staging. Strictly NO people, NO pedestrians, NO motorcycles, NO cars, NO text, NO watermarks.
```

---

## Prompt 3 — Foreground Parallax Occluder (`inbox/fg-parallax.png`)

* **Aspect Ratio:** `16:9` (matching background plate)
* **Output Path:** `../../../inbox/fg-parallax.png`

```text
2D hand-painted foreground parallax overlay elements isolated on a 100% pure flat solid white background (#FFFFFF), matching 1990s Hong Kong gouache and warm dark-brown ink style. Along the top-right and top-left edges, dark night-tinted overhanging tree branches and foliage leaves; along the far-left edge, a partial weathered mossy stone pillar silhouette. Center and lower 70% of the frame must remain completely empty pure white (#FFFFFF) so characters and motorbike pass cleanly behind the foreground leaves. Zero text, zero characters, zero shadows on the white background.
```
