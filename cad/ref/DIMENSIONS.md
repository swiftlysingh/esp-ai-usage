# ESP32-S3-Touch-LCD-1.46 with cover glass (SKU 29565)

Measured from Waveshare's official STEP `ESP32-S3-Touch-LCD-1_46.stp` inside `ESP32-S3-Touch-LCD-1.46_Structural Diagram-With Cover.rar` (Creo, 2024-10-14, `FILE_NAME` `ESP32-S3-TOUCH-LCD-1_46_ASM`). Every length unit in the file is millimetre (`SI_UNIT(.MILLI.,.METRE.)`). The Ø44.77 lens matches the drawing, so the file was not left in metres.

The drawing PDF in the same archive was OCR'd as a cross-check. It has no text objects; the callouts below are from Apple Vision OCR on a render of that one page. Button names are not in the STEP. They are matched from the wiki photo to the two switch solids.

## Frame

The STEP is already in the case frame. Nothing was rotated.

| Axis | Meaning |
| --- | --- |
| +Z | Out of the display, toward the viewer |
| Z = 0 | Highest point on the cover glass |
| X = 0, Y = 0 | Axis of the Ø44.77 glass |
| −Y | USB-C opening. Cable exits downward |
| +Y | Up, opposite the USB port |

Clock positions are from the front (+Z). 12 o'clock is +Y, 3 o'clock is +X, 6 o'clock is the USB. The stack hangs in −Z.

The front view of the drawing puts the USB tab at the bottom of the lens. The wiki photo of the component side does the same. That matches the firmware (UI drawn with the USB port at the bottom). The STEP has no pixel-scan arrow, so "up" is this mechanical convention, not a mark on the glass.

`board-glass.stl` is this frame, millimetres, binary. The mesh chord tolerance is 0.1 mm, so use the numbers here rather than measuring the STL. `board-glass-parts.json` is every solid's axis-aligned box in the same frame.

## Cover glass

The cover is the front of the display module `H0146Y003T001-V1`, not the separate part named `ESP32-S3-1_46-PMMA`. That PMMA part is a frame between the module and the PCB (see below).

| Quantity | mm | How |
| --- | --- | --- |
| Outer diameter | 44.77 | Cylinder radius 22.385, axis at (0, 0), from Z = −1.60 to Z = −1.20. Section radius is 22.385 all the way from Z = −1.55 to Z = −1.20. Drawing: 44.77 ± 0.05 LENS OD, both axes. |
| Thickness | 1.60 | Underside plane at Z = −1.60. Drawing: LENS 1.60. |
| Z top | 0.00 | Highest face. A ring of outer Ø38.77 (area matches the annulus from Ø37.56 to Ø38.77). |
| Z of the main flat | −0.03 | Disc Ø37.556, area 1107.8 mm² = π·(18.778)². Drawing VA 37.56 ± 0.15. |
| Z bottom (bearing face) | −1.60 | Planar underside, X extent 44.77. This is the face that sits on a case rim. |

Edge profile, from horizontal sections of the module:

| Z | Outer radius |
| --- | --- |
| 0.00 | 19.39 (the Ø38.77 ring; drawing VA 38.77 ± 0.15) |
| −0.10 | 20.10 |
| −0.40 | 21.26 |
| −0.80 | 22.06 |
| −1.00 | 22.27 |
| −1.20 to −1.60 | 22.385 exactly |

Not a plain sharp disc, and not a conical chamfer (the module has no cone faces). The bottom 0.40 mm of the edge is a true cylinder. Above Z = −1.20 the edge is a surface of revolution that rolls inward toward the top. There is also a 0.03 mm circular step: the Ø37.56 centre sits 0.03 mm below the Ø38.77 ring. For a printed case, bear on the Ø44.77 underside at Z = −1.60 and treat Z = 0 as the exposed top. The 0.03 mm step is below any sensible print tolerance.

## Module under the glass

`H0146Y003T001-V1` overall box is X −22.39..22.39, Y −23.12..22.39, Z −4.70..0.00. The extra 0.74 mm in −Y is a lip, not the glass.

Just under the glass (section at Z = −2.0, which is 0.40 mm below the bearing face), glass overhang = 22.385 − panel radius:

| Direction | Glass overhang |
| --- | --- |
| Left, right, top (+X, −X, +Y) | 2.74 to 2.81 |
| USB centerline (−Y) | 2.04 |
| About 30° either side of the USB (5 o'clock and 7 o'clock) | −0.14 (panel crosses the glass circle) |

From about Z = −2.3 down to Z = −3.4 the USB-side lip grows past the glass. It reaches Y = −23.12 (0.74 mm past the glass edge) and a corner at about (−7.0, −23.1) has radius 24.16, which is 1.78 mm outside the glass. The lip is roughly 13 mm wide in X (a face there runs about X = −7.0 to 6.2). A rim that follows the glass circle has to be notched here, or it will hit the module.

The rest of the module steps inward again below that. The back of the module is Z = −4.70. A small tab at the top (about X −3.2..2.8, Y 13.6..15.6) is only the last 0.05 mm.

## PMMA frame (not the cover)

`ESP32-S3-1_46-PMMA` sits between the module and the PCB.

| Quantity | mm |
| --- | --- |
| Z | −6.20 to −3.40 (2.80 thick) |
| Box | X −17.99..19.68, Y −21.85..19.68 |

Its top overlaps the back of the display module. Its bottom lands on the PCB top (Z = −6.20). One corner, about (7.3, −21.7, −3.4), reaches radius 22.93, which is 0.54 mm outside the glass. Everywhere else it is inside the glass.

## PCB

Solid `PCB/BOARD`. One solid. Top and bottom faces are the same area (1181.7 mm²).

| Quantity | mm | How |
| --- | --- | --- |
| Thickness | 1.20 | Z −7.400 to −6.201. |
| Z top (display side) | −6.20 | 6.20 below the glass top. Gap from the module back (Z = −4.70) to the PCB top is 1.50. |
| Z back | −7.40 | Drawing dimension 7.40, from the lens front to this face. |
| Width across the side flats | 39.19 | X −19.595 to 19.595. Drawing says 39.18. |
| Top edge, from center | 19.64 | Y max 19.643. Drawing 19.64. |
| Bottom edge, from center | 21.71 | Y min −21.709, on the USB centerline. |
| Shoulder radius | 22.82 | Sections at about 20° either side of the USB. That is 0.44 mm outside the glass. |

Outline: round-ish, with flats. Left and right are flats at |X| = 19.59 (the 39.19 width). The top is a flat at Y = 19.64. The USB side is not a flat at the same radius: the centerline sits at 21.71, and the shoulders beside the port bulge to 22.82. It is not a plain disc, and it is not a rounded rectangle.

## Stack height

| From glass top (Z = 0) down to | mm |
| --- | --- |
| Glass underside | 1.60 |
| Module back | 4.70 |
| PCB top | 6.20 |
| PCB back | 7.40 |
| USB shell bottom | 10.70 |
| Battery connector bottom | 10.80 |
| Standoff feet | 10.91 |
| 2×10 header (lowest point on the board) | 12.95 |

The lowest point is the `1_27MM-2X10PIN` header on the PCB back, one solid, box 5.50 × 12.43 × 5.55, from Z = −12.95 to the PCB back at Z = −7.40. It stands 5.55 mm off the back. Center (−14.27, 0.12), about 9 o'clock. Pins point away from the display (−Z). A back shell has to clear 12.95 mm from the glass top, or 5.55 mm from the PCB back, at that header.

## USB-C

Part `TYPE-C_16PIN-9X3X7_3`. One solid. Opening faces −Y: a point just inside the −Y end is empty, and the +Y end (inboard) is material. Centered on X = 0, so it is 6 o'clock with the display upright.

| Quantity | mm | How |
| --- | --- | --- |
| Whole part box | 8.94 × 7.60 × 4.13 | X −4.471..4.471, Y −23.001..−15.399, Z −10.703..−6.578. |
| Z below glass top | 6.58 to 10.70 | Whole part. |
| Shell where it crosses the glass | 8.94 wide, 3.16 tall | Section at Y = −22.6 and Y = −22.9: X −4.47..4.47, Z −10.64..−7.48. |
| Past the PCB edge | 1.30 | PCB edge on the centerline is Y = −21.71. Shell outer face is Y = −23.00. Drawing 23.00 is this outer face. |
| Past the glass edge | 0.62 | Glass edge is Y = −22.385. Shell is Y = −23.001. |

The name's 9 × 3 × 7.3 is the nominal receptacle. The solid is 8.94 wide (real USB-C shell width), 7.60 deep including the tails, and 4.13 tall because the body sinks into the PCB. The part that a case wall actually sees, outside the glass, is 8.94 × 3.16.

## Mounting

Three through holes in the PCB, each Ø2.25 (circle fit, residual 0). The hole axis is outside the PCB solid. A standoff `SMTSO-M2-3_5X2-3_5ET` is coaxial with each hole.

| # | X | Y | Clock | PCB hole | Standoff |
| --- | --- | --- | --- | --- | --- |
| 1 | 12.00 | −14.95 | 5 o'clock | Ø2.25 through | OD 3.50, bore Ø2.00 |
| 2 | −11.54 | −15.45 | 7 o'clock | Ø2.25 through | OD 3.50, bore Ø2.00 |
| 3 | 0.00 | 17.75 | 12 o'clock | Ø2.25 through | OD 3.50, bore Ø2.00 |

Standoff Z is −10.909 to −6.20. They start at the PCB top face and stick 3.51 mm past the PCB back. Drawing callout is `3*M2.00-H3.5`, and the 10.90 dimension on the side view is the standoff foot (model 10.91). An M2 screw passes the Ø2.25 PCB hole and the Ø2.00 bore.

Other voids in the PCB, not mounting holes:

- Speaker opening, through, about 10.4 mm across, not a clean circle (fit radius 5.73, residual 0.21), center near (12.5, 0.1).
- Four Ø0.70 holes beside the two switches (locating holes).
- A pair of small holes near the USB, about (±4.3, −16.2) and (±4.3, −20.4). Not round enough to quote a diameter.

## Buttons

Two identical `SWITCH-TS24CA` solids. Both are on the PCB back (+X side, the right side when you look at the display). Neither reaches the display side of the board. Body 4.73 × 4.98 × 2.21. They extend 1.80 mm past the PCB back (Z = −9.204 vs PCB back −7.400).

The STEP does not name BOOT or PWR. The wiki photo of this board, component side up with the USB at the bottom of the picture, shows the PWR silkscreen on the upper of these two and the BOOT silkscreen on the lower. That photo is a back view, so its left is our +X.

| Switch | Likely name | Center X, Y | Clock | Past PCB back |
| --- | --- | --- | --- | --- |
| `SWITCH-TS24CA` | PWR (battery power) | 14.33, 9.91 | 2 o'clock | 1.80 |
| `SWITCH-TS24CA#2` | BOOT | 14.74, −10.20 | 4 o'clock | 1.80 |

The wiki also lists a speaker volume button. This STEP has no third switch solid.

Both bodies stay inside the glass. The BOOT body reaches about radius 20.2, still inside the PCB shoulder on that side.

## Connectors and the rim

Positions are centers of the part box. "Past the back" is how far the part sticks out beyond the PCB back (Z = −7.40), toward a back shell.

| Part | Where | Box (X × Y × Z) | Z | Past the back | Notes |
| --- | --- | --- | --- | --- | --- |
| TF / microSD `MICRO_SD_SOCKET_PU` | 9 o'clock, display side | outer shell 15.01 × 16.10 × 2.45, from X −18.00 to −3.00, Y −9.00 to 7.10 | −6.80 to −4.35 | none (it is on the glass side) | Opens toward the −X edge. Inferred: that end is the one nearest the PCB flat (the flat is at X = −19.59, so 1.6 mm of clearance). The shell is thin and a cavity probe was inconclusive. Top of the socket is 2.75 mm below the glass underside. |
| Battery `HP1_25MM-2P-SMT-HORIZONTAL` | 1 o'clock, back. Center (7.50, 14.60) | 7.65 × 5.20 × 3.40 | −10.80 to −7.40 | 3.40 | MX1.25 2-pin. Housing walls are on ±X. The slot runs along Y, and the free end faces the top edge (+Y). 2.4 mm inside the top PCB flat. |
| Speaker connector `PITCH1MM-2PIN-SMT-HORIZONTAL` | 7 o'clock, back. Center (−9.04, −11.48) | 4.36 × 5.21 × 3.10 | −10.45 to −7.35 | 3.05 | Mate axis along Y. |
| Speaker `SPK-12-10-2_8MM` | 3 o'clock, back. Center (11.18, 0.00) | 14.65 × 10.00 × 3.20 | −10.10 to −6.90 | 2.70 | Name says 12 × 10 × 2.8. The solid is bigger and includes the terminals. Sits over the speaker hole. Radius max 19.09, inside the glass. |
| 2×10 header `1_27MM-2X10PIN` | 9 o'clock, back | 5.50 × 12.43 × 5.55 | −12.95 to −7.40 | 5.55 | Lowest point on the board. See stack. |
| MIC | 8 o'clock, back. Center (−14.20, −12.05) | 4.72 × 4.99 × 1.20 | −8.60 to −7.40 | 1.20 | |
| U.FL `J6` | 10 o'clock, back. Center (−14.07, 9.77) | 3.49 × 3.31 × 1.25 | −8.65 to −7.40 | 1.25 | IPEX, inside the outline. |

What a wall tight to the glass circle would hit:

- USB shell, 0.62 mm outside the glass at 6 o'clock, Z −7.48 to −10.64.
- Display-module lip, up to 1.78 mm outside the glass beside the USB, roughly Z −2.3 to −3.4.
- PCB shoulders, 0.44 mm outside the glass, about 20° either side of the USB, at the PCB (Z −7.40 to −6.20).
- PMMA frame corner, 0.54 mm outside the glass near (7.3, −21.7), at Z = −3.4.

The switches, speaker, header, battery plug, mic, U.FL, and TF shell are all inside the glass radius. The TF shell is the one on the glass side: keep a case rib off radius 19.8 on the left, or keep it thinner than the 2.75 mm gap under the glass.

## Drawing cross-check

| Drawing callout | STEP |
| --- | --- |
| 44.77 ± 0.05 LENS OD | 44.77 |
| 37.56 ± 0.15 VA | Ø37.556 face at Z = −0.03 |
| 38.77 ± 0.15 VA | Ø38.77 face at Z = 0 |
| LENS 1.60 | 1.60 |
| 7.40 | PCB back at 7.40 |
| 10.90 | Standoff feet at 10.91 |
| 39.18 | PCB width 39.19 |
| 19.64 | PCB top edge 19.64 |
| 23.00 | USB outer face at 23.00 |
| 12.00 and 11.54 | Standoff X = 12.00 and −11.54 |
| 14.95 and 15.45 | Standoff Y = −14.95 and −15.45 |
| 17.75 | Top standoff Y = 17.75 |
| 3×M2.00-H3.5 | 3 holes, standoff stands 3.51 past the PCB back |

The 0.01 mm gaps (39.18 vs 39.19, 10.90 vs 10.91, H3.5 vs 3.51) are the drawing rounded to 0.01 and the model a few hundredths longer. Use the STEP for the CAD, and treat the drawing as nominal.

## Stand cross-check

`stand.scad` from [redaphid/waveshare-round-stand](https://github.com/redaphid/waveshare-round-stand), variant `1.46-glass`. The row is `board_d, thick, gap, lean, depth, base_d, base_h, front_h, back_h, ridge_half, width, slot_y, notch_w, notch_floor`:

| scad | value | STEP |
| --- | --- | --- |
| `board_d` | 44.77 | Matches the glass OD. Their reference cylinder is the glass, not the PCB (PCB width is 39.19). |
| `thick` | 12.30 | Does not match. Glass top to the header (lowest point) is 12.95. Glass top to the standoff feet is 10.91. A 12.30 pocket is 0.65 short of the header and 1.39 deeper than the standoffs. |
| `gap` | 13.10 | Their groove, `thick` plus 0.80 clearance. Same 0.65 shortfall against the header. |
| `notch_w` | 14 | Cable slot, not the shell. The shell is 8.94 wide. 14 is enough for the plug, and it is not a measurement of the receptacle. |
| `notch_floor` | 2.0 | Stand geometry, not a board dimension. |

Their model is a plain cylinder of the glass diameter. It does not include the USB shell (0.62 mm outside the glass), the module lip (up to 1.78 mm outside), or the PCB shoulders (0.44 mm outside).

## Uncertainties

- BOOT vs PWR is from the wiki photo's silkscreen, matched to position. The STEP calls both switches `SWITCH-TS24CA`.
- The wiki's speaker volume button has no solid in this STEP.
- TF opening direction is inferred from which end is nearer the board edge. The shell is a thin solid and the inside/outside test did not pick a single open face.
- Battery and speaker-connector "open along Y" is from that same test: the ±X walls are material, both Y ends read empty. The battery's free end is the one toward the top edge.
- The 0.03 mm step on the glass top is real in the B-rep. It may be the viewing-area mask rather than a step you can feel.
- No assembly parts were missing for the glass, PCB, USB, standoffs, TF, speaker, header, battery plug, or the two switches. Silkscreen text is not in the STEP.
