# Desk stands for the round screen

For the **Waveshare ESP32-S3-Touch-LCD-1.46 with cover glass** (SKU 29565, 44.8 mm glass).
Both designs hold the board in a holder built from Waveshare's 3D model, with the
glass fully exposed.

## One-piece stand (`stand.py`)

![one-piece stand](preview/stand-iso-left.png)

One print, no supports. A slim stem and two tapered legs, leaning the screen back 20°.
The legs rise 18 mm up the stem to brace it, then taper to 4 mm at the rear tips.
They stay supported by the print bed, with an open channel between them for the cable.

![head-on](preview/stand-headon-front.png)

- Around the screen face, the holder stays hidden behind the glass. Its ring is
  0.3 mm inside the glass edge,
  and the glass rests on its front face. At the bottom, the board itself (USB port and
  the display's flex tab) sticks out up to 1.8 mm past the glass, so a small chin
  covers it and runs into the stem. That chin reaches 2.8 mm past the glass edge
  where it meets the stem.
- The board drops into the holder from the front.
- The USB-C plug goes into a slot under the screen **from behind** and pushes up into
  the port. The slot's front wall stops the plug, and the plug stops the board, so the
  board can't come out while it's plugged in.
- The slot is open at the back, so the cable drops out behind the stem and runs back
  along the desk between the legs. A 4 mm cable stays clear of the feet.

| File | Orientation | Notes |
|---|---|---|
| `out/stand.stl` | as exported: standing on its legs | no supports; a 5 mm brim helps, since it's tall on small feet |

PLA or PETG, 0.2 mm layers, 3 walls, 20% infill, about 16.6 cm³. Size 84.2 × 57.5 mm
on the desk, stand 77 mm tall, screen top 81.5 mm up. Estimated printed mass is
12.4 g plus the 25 g board, using an effective plastic density of 0.75 g/cm³.

Printing upright puts the round pocket on its side. Instead of a roof, the ring is
open across the top (90°, hidden behind the glass), and everything under the ring
slopes into the stem at 45°. The only overhangs left are the tops of the two button
pinholes.

The plug's rigid part can be up to 27 mm long and 13 × 7.5 mm across. The slot is
34.6 mm long, so the plug can line up under the port before you push it in.

Assembly:
1. Drop the board into the holder, glass facing out.
2. From behind, set the plug into the slot under the screen and push it up into the port.
3. Let the cable fall out the back, between the legs.

To take the board out, pull the plug down and out of the slot first. Pinholes in the
back reach the PWR and BOOT buttons.

The ring is 1.3 mm thick at its thinnest, so the glass gets a 1.3 mm ledge. The board
is centered by its body in the pocket: if it's too tight or loose, change `CLEAR`
(0.30 mm) in `case.py`; both stands use it. To move the ring further inside the glass
edge, lower `R_OUT` in `stand.py` (the run fails if the ledge drops under 1 mm).

The wider/longer stance and lower centre of mass improve the conservative tipping
estimates from 24°/27°/22° to 30°/34°/26° forward/backward/sideways. A higher leg
attachment mainly braces the stem. The larger desk contact area supplies most of
the tipping improvement. See [the research and seven-layout sweep](STABILITY.md).

This is still a light stand. Estimated sustained forces to tip it are 0.251 N
pressing normally into the glass centre, 0.149 N pulling the opposite way, and
0.157 N swiping sideways at the glass edge. Ordinary taps can reach 0.5 N, so
these changes do not make it safe against every touch. Brief taps, cable drag,
friction and print settings change real behavior; no physical test has been run.

Optional thin rubber or silicone strips under both front toes and both rear tips
help with sliding and vibration. Keep their thickness equal so the stand does not
rock. Rubber grip alone does not prevent tipping. Removable mounting putty can
restrain the stand for frequent touch use. Added low metal weight is another
option for a future base, but this model has no ballast cavity or print pause.

Change `TILT_DEG`, `LEG_SPLAY`, `LEG_LEN`, `LEG_H0` or `LEG_FRONT` in `stand.py`
and run it again. It checks that the board and plug fit, and reports overhangs,
tipping angles and press/pull/swipe forces. Friction values in the output are
illustrative assumptions, not measured PLA-on-desk or silicone-on-desk values.
Run `cad/.venv/bin/python cad/stability_sweep.py` for the reproducible comparison
and the extra cable, plug-travel, connected-solid and printable-leg checks.

![from behind, with the plug](preview/stand-iso-back.png)
![cutaway](preview/stand-section-x.png)

## Two-piece stand (`case.py`)

![desk](preview/desk-iso.png)

A holder that prints face-up, and a hollow base that leans it back 15°. A straight
USB-C cable plugs in from below through the neck.

### Print

| File | Orientation | Notes |
|---|---|---|
| `out/holder.stl` | as exported (back on the bed, glass pocket up) | no supports |
| `out/base.stl` | as exported (upside down, top plate on the bed) | no supports |

PLA or PETG, 0.2 mm layers, 3 walls, 20% infill. Print the holder first and check the
fit before printing the base. Total about 38 cm³ of plastic.

If the glass is too tight or loose, change `GLASS_CLEAR` (default 0.20 mm) in
`case.py`. For the rest of the board, `CLEAR` (0.30 mm).

### Hardware

- Optional: 3 × M2×8 screws from the back into the board's standoffs. Without them the
  board stays put by its snug fit and the backward lean.
- A USB-C cable with a **straight** plug whose rigid part is at most 27 mm long and
  13 × 7.5 mm across (most cables). Change `PLUG_W`, `PLUG_H` and `NECK_END_Y` for
  a bigger plug.

### Assembly

1. Drop the board into the holder, glass up. Add the screws from the back if using them.
2. From underneath the base, push the USB-C plug up through the socket.
3. Feed the plug into the tip of the neck and push it all the way into the board's port.
4. Slide the neck into the base socket until the tip rests on the stop inside.
5. Lay the cable into the notch at the back of the base.

Pinholes in the back of the holder reach the PWR and BOOT buttons.

## Regenerate

```sh
cad/.venv/bin/python cad/stand.py    # one-piece stand: out/stand.stl, plus checks
cad/.venv/bin/python cad/case.py     # two-piece stand: out/holder.stl, out/base.stl
cad/.venv/bin/python cad/render.py preview/desk --rotate-x -90 \
    --mesh out/holder-desk.stl:#f0a640 --mesh out/base-desk.stl:#c98a3a \
    --mesh out/board-desk.stl:#5b9bff --views iso,side,section-x
```

Run the one-piece render commands from the repo root:

```sh
cad/.venv/bin/python cad/render.py cad/preview/stand --rotate-x -90 \
    --mesh 'cad/out/stand.stl:#f0a640' --mesh 'cad/out/stand-board.stl:#5b9bff' \
    --mesh 'cad/out/stand-plug.stl:#444444' --views iso-left,front,iso-back,side,section-x
cad/.venv/bin/python cad/render.py cad/preview/stand-headon --rotate-x -70 \
    --mesh 'cad/out/stand.stl:#f0a640' --mesh 'cad/out/stand-board.stl:#5b9bff' \
    --mesh 'cad/out/stand-plug.stl:#444444' --views front
cad/.venv/bin/python cad/render.py cad/preview/stand-empty --rotate-x -90 \
    --mesh 'cad/out/stand.stl:#f0a640' --views iso-left,iso-back
```

The head-on rotation is 90° minus the screen tilt. On macOS the PyVista backend
needs graphics access; its Matplotlib fallback can show incorrect overlap between
parts, so use PyVista for final assembled previews.

The pocket comes from Waveshare's STEP model (`ref/`): the board is sliced every
0.1 mm and each layer of the pocket is the board outline at or below that height plus
clearance, so the board drops straight in. `case.py` fails if the case and the board
model overlap, or if slicing loses a major part.
