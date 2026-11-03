# Desk stands for the round screen

For the **Waveshare ESP32-S3-Touch-LCD-1.46 with cover glass** (SKU 29565, 44.8 mm glass).
Both designs hold the board in a holder built from Waveshare's 3D model, with the
glass fully exposed.

## One-piece stand (`stand.py`)

![one-piece stand](preview/stand-iso-left.png)

One print, no supports. Two straight diamond-section struts leave the stem 24 mm
above the desk and run down, back and outward to 9 mm pads. There is open space
under each strut. Short front toes keep the stand stable when pulled forward.
The screen still leans back 20°.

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
  along the desk between the legs. A 6 mm desk cable corridor stays clear of the feet.

| File | Orientation | Notes |
|---|---|---|
| `out/stand.stl` | as exported: standing on its legs | no supports; a 5 mm brim helps, since it's tall on small feet |

PLA or PETG, 0.2 mm layers, 3 walls, 20% infill, about 11.4 cm³. Size 89.0 × 67.5 mm
on the desk, stand 77 mm tall, screen top 81.5 mm up. Estimated printed mass is
8.6 g plus the 25 g board, using an effective plastic density of 0.75 g/cm³.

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

The rear pad centres sit 54 mm behind the stem's front origin and 40 mm either
side. The struts are 7 mm wide and 8.34 mm tall in vertical section, with lower
faces at 50° across the leg. These pointed undersides print without support even
though the legs descend at a shallow angle. The pads are 2.5 mm tall with a
0.8 mm top chamfer. Front toes reach 9 mm from their roots; removing them reduced
forward and sideways stability in the initial trial.

Compared with the solid fins, conservative tipping angles improve from
29.5°/33.6°/25.8° to 32.0°/34.2°/27.1° forward/backward/sideways. Estimated forces
to tip are 0.266 N pressing into the glass, 0.159 N pulling forward, and 0.160 N
swiping sideways. This remains a very light stand; ordinary taps can exceed those
sustained-force thresholds. See [the reproducible sweep and assumptions](STABILITY.md).

Thin rubber or silicone under every contact can reduce sliding. Keep thickness
equal under the front toes, stem and rear pads so the stand does not rock.
Grip alone does not prevent tipping. No physical print, stiffness or adhesion test
has been run. A brim is advisable around the separated rear pads.

Change `LEG_ATTACH`, `LEG_BACK`, `LEG_OUT`, `LEG_W`, `LEG_V_DEG`, `FOOT_D`,
`FOOT_H` or `FRONT_TOE` in `stand.py` and regenerate. The script checks board,
plug and 6 mm desk cable clearance and reports overhangs and stability.
Run `cad/.venv/bin/python cad/stability_sweep.py` for the before/after comparison,
full plug travel, connected-solid, watertight-mesh and printable-leg checks.
Friction values are illustrative assumptions, not measured material properties.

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
