# Desk stands for the round screen

For the **Waveshare ESP32-S3-Touch-LCD-1.46 with cover glass** (SKU 29565, 44.8 mm glass).
Both designs hold the board in a holder built from Waveshare's 3D model, with the
glass fully exposed.

## One-piece stand (`stand.py`)

![one-piece stand](preview/stand-iso-left.png)

One print, no supports. A slim stem that runs flush with the ring's front down to the
desk, and two low legs rounded on top, leaning the screen back 20°.

![head-on](preview/stand-headon-front.png)

- Head-on you see only the glass. The holder is a ring 0.3 mm inside the glass edge,
  and the glass rests on its front face. At the bottom, the board itself (USB port and
  the display's flex tab) sticks out up to 1.8 mm past the glass, so a small chin
  covers it and runs into the stem. That chin reaches 2.8 mm past the glass edge
  where it meets the stem.
- The board drops into the holder from the front.
- The USB-C plug goes into a slot under the screen **from behind** and pushes up into
  the port. The slot's front wall stops the plug, and the plug stops the board, so the
  board can't come out while it's plugged in.
- The slot is open at the back, so the cable drops out behind the stem and runs back
  along the desk between the legs. Any cable thickness works.

| File | Orientation | Notes |
|---|---|---|
| `out/stand.stl` | as exported: standing on its legs | no supports; a 5 mm brim helps, since it's tall on small feet |

PLA or PETG, 0.2 mm layers, 3 walls, 20% infill, about 11 cm³. Size 78 × 51 mm on the
desk, screen top 81 mm up.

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

It weighs about 33 g with the board, so a hard sideways swipe on the screen can tip
it over (it tips at about 22° sideways). The pages change on their own, so you rarely need
to swipe; a dab of Blu Tack under each leg tip stops it moving.

Change `TILT_DEG`, `LEG_SPLAY` or `LEG_LEN` in `stand.py` and run it again. It
checks that the board and plug fit, and reports overhangs and tipping angles.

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

Renders of the one-piece stand: `cad/.venv/bin/python cad/render.py preview/stand
--rotate-x -90 --mesh out/stand.stl:#f0a640 --mesh out/stand-board.stl:#5b9bff
--mesh out/stand-plug.stl:#444444 --views iso-left,front,iso-back,side,section-x`.
For the head-on view, use `--rotate-x -70 --views front` (90° minus the tilt).

The pocket comes from Waveshare's STEP model (`ref/`): the board is sliced every
0.1 mm and each layer of the pocket is the board outline at or below that height plus
clearance, so the board drops straight in. `case.py` fails if the case and the board
model overlap, or if slicing loses a major part.
