# One-piece stand stability

## Does starting the legs higher help?

Yes for bracing, but attachment height alone does not improve rigid-body tipping.
Tipping depends on the convex hull of the desk contacts and the combined centre of
mass. For a candidate pivot edge, the critical desk tilt perpendicular to that edge
is `atan(d / h)`, where `d` is the horizontal distance from the centre of mass to
the edge and `h` is its height. See [OpenStax's stability explanation](https://openstax.org/books/college-physics-2e/pages/9-3-stability)
and [its torque/equilibrium treatment](https://openstax.org/books/university-physics-volume-1/pages/12-1-conditions-for-static-equilibrium).
A taller attachment with the same contacts and mass distribution leaves this angle
unchanged. Adding plastic changes the mass distribution, so the real tall-root
candidate below has a small tipping improvement as well.

Higher, tapered roots shorten the flexible length of the stem and give the joint
more section depth. That should reduce bending and tapping wobble. This is a
structural inference, not a measured stiffness result or an FEA result. Elastic
flex, whole-stand rocking, sliding and tipping are different failure modes. Rubber
can damp vibration and resist sliding; it does not add restoring weight or enlarge
the stance. A suspended diagonal leg may act as a brace, but its underside would
need to rise at least 45° from horizontal for this print. Filling down to the bed
makes a tapered fin that avoids that unsupported underside.

## Chosen geometry

Two 5.5 mm wide fins, 60 mm long at the original 30° splay, 18 mm high at their
roots and 4 mm high at their rear tips. The upper roots follow the stem's 20° lean;
the front toes extend 4 mm forward. The desk footprint is 84.2 × 57.5 mm, compared
with 74.2 × 48.8 mm before. The actual improvement comes mainly from the larger
contact hull, with some help from about 4.1 g of additional low plastic. Combined
centre of mass falls from about 51 mm to 46.6 mm. Total estimated mass is 37.4 g.

This keeps the 17 mm stem, holder, pocket, plug slot and screen tilt. The legs stay
on their own sides of the 13 mm cable/plug channel. No rear crossbar or centre rear
foot obstructs the cable. The larger base is visible below the stem, as the old
legs were; the screen face and holder outline remain unchanged.

## Touch loads and calculation

A 13-person touchscreen study reports mean resultant forces of 0.50 N for taps and
0.79–1.18 N for sliding gestures. These are resultant forces, not a universal normal
or sideways component. [Asakawa et al., 2017](https://doi.org/10.1016/j.jelekin.2017.02.007).
An instrumented touchscreen study also observed natural short/medium presses below
3 N. [Haptic feedback device study, section discussing Figure 16](https://pmc.ncbi.nlm.nih.gov/articles/PMC10456750/).
Thus 0.5–3 N is a useful design envelope, not a claim that every swipe exerts 3 N
sideways. Even a light sustained touch can move this very light stand.

`stability()` now checks every contact-hull edge for three unit-force directions:

- Backward press, normal into the glass at its centre, with components
  `[0, cos(20°), -sin(20°)]`. The downward component increases desk normal force.
- Forward pull, the opposite direction at the glass centre, including its upward
  component. This represents a tug or a push from behind, rather than a normal
  finger tap from the front.
- Sideways swipe, horizontally outward at the rightmost glass edge. This is a
  pure sideways component with no simultaneous normal press. The glass centre is
  60.83 mm above the desk; its edge has the same height for this sideways load.

For edge outward normal `n`, edge point `a`, force location `q`, unit force vector
`u` and combined weight `W`, the threshold is:

```text
F_tip = W*d / (q_z * dot(u_xy, n) - dot(q_xy - a, n) * u_z)
```

Only positive denominators can overturn that edge; take the minimum across all
edges. The formula includes the vertical component and its changing moment arm.
For a horizontal load it reduces to `W*d / (q_z * dot(u_xy,n))`. At fixed height,
moving a purely sideways force to the glass's right edge does not change its
roll-over torque; yaw/sliding friction may still make it rotate on the desk.

The model assumes a rigid stand, uniform effective plastic density of 0.75 g/cm³,
and a 25 g board distributed like the solid board model. It ignores cable/plug
mass, cable drag, elastic deflection, desk unevenness and tap impulse. These are
quasistatic onset thresholds, not predictions that every brief tap completes a
fall. Print settings change the actual mass and stiffness.

## Parameter sweep

Run `cad/.venv/bin/python cad/stability_sweep.py` from the repo root. It preserves
the original leg generator for comparison and does not overwrite exported STLs.
Length and root/toe dimensions are mm; splay is degrees. The tilt columns retain
the original script's conservative edge-normal grouping. They are minima over
edges labelled forward/backward/sideways, rather than exact cardinal-direction
desk rotations. The force columns use the exact specified force directions.

| Layout | Length/splay/root/toe | Tilt F/B/S, deg | Press/pull/swipe, N | Stand, g | Footprint, mm | Overhang, mm² |
|---|---|---|---|---|---|---|
| Original | 50/30/7/0 | 23.7/27.0/21.9 | 0.182/0.116/0.128 | 8.3 | 74.2 × 48.8 | 29.2 |
| Tall roots only | 50/30/18/0 | 25.0/28.7/23.1 | 0.199/0.125/0.138 | 11.1 | 74.2 × 48.8 | 29.2 |
| Longer low fins | 60/30/7/4 | 28.0/31.6/24.3 | 0.228/0.137/0.144 | 9.2 | 84.2 × 57.5 | 29.2 |
| Compact fins | 55/30/18/4 | 29.0/29.7/25.4 | 0.209/0.146/0.154 | 11.9 | 79.2 × 53.1 | 29.2 |
| Chosen fins | 60/30/18/4 | 29.5/33.6/25.8 | 0.251/0.149/0.157 | 12.4 | 84.2 × 57.5 | 29.2 |
| Wider fins | 60/35/18/4 | 29.4/31.4/27.0 | 0.226/0.149/0.175 | 12.5 | 93.0 × 54.6 | 29.2 |
| Long fins | 65/30/18/4 | 30.1/37.3/26.2 | 0.298/0.153/0.160 | 12.9 | 89.2 × 61.8 | 29.2 |

The chosen fins raise press/pull/swipe thresholds by about 38%/29%/23%.
The 35° splay costs nearly 9 mm of width and reduces backward resistance.
65 mm legs mostly improve backward resistance. Neither is as balanced a tradeoff
for a small desk object. Tall roots are intended to improve stiffness; their
incremental tipping benefit is modest, as the tall-roots-only row demonstrates.

Every row passed board intersection, plug intersection at 0–7.6 mm withdrawal,
a 4 mm cable corridor along the desk, single connected solid, watertight cleaned
mesh, unchanged overhang area, and a separate >=45° check on new leg undersides.
The renderer and CAD checks are not a physical print or a real tapping test.

## Will it slide first?

There is no reliable universal coefficient for printed PLA on "wood/laminate".
Finish, contamination, print texture and rubber formulation matter. I did not find
a directly applicable measured PLA-on-this-desk coefficient. PLA/wood-*filled*
filament studies and PLA-on-steel wear tests do not establish that value.
Use illustrative static friction coefficients `mu=0.3` for bare feet and `mu=0.8`
for grippy feet, then measure the actual desk before treating them as predictions.
These are assumptions, not measured values for PLA or silicone.

For context, [3M's Bumpon technical data](https://multimedia.3m.com/mws/media/120317O/3m-bumpon-protective-products-resilient-rollstock-opaque.pdf)
describes skid resistance and vibration damping and lists kinetic coefficients
of 0.8–1.4 for some polyurethane variants on wood and Formica laminate. Those data are
neither static silicone-on-wood data nor a guarantee for a particular desk.

On a level desk, `N = W - F*u_z` and Coulomb sliding starts when
`F*|u_xy| = mu*N`, so `F_slide = mu*W / (|u_xy| + mu*u_z)`.

| Load | Original tip, N | Original slide mu=.3/.8, N | Chosen tip, N | Chosen slide mu=.3/.8, N |
|---|---:|---:|---:|---:|
| Backward normal press | 0.182 | 0.117 / 0.392 | 0.251 | 0.132 / 0.441 |
| Forward normal pull | 0.116 | 0.094 / 0.215 | 0.149 | 0.106 / 0.242 |
| Sideways swipe | 0.128 | 0.098 / 0.261 | 0.157 | 0.110 / 0.294 |

At mu=.3, both versions slide before tipping in all three load cases. At mu=.8,
both tip before translating. For the chosen stand the crossover coefficients are
about .52/.44/.43 for press/pull/swipe. Real eccentric loads may swivel first.
Rubber feet help against sliding and rattling, but cannot make this 37 g object
resist a sustained 0.5 N sideways force without restraint or much more low mass.

Optional thin rubber/silicone strips should cover both front toes and rear tips,
with equal thickness, to preserve the intended contact hull and avoid rocking.
Feet only under the rear tips can remove the front support. To measure friction,
test a flat sample of the same printed surface/foot material on the actual desk
and incline until it slides; `mu_static = tan(angle)`. A tall assembled stand may
tip first, so it is unsuitable for this friction measurement.

## Existing projects and useful lessons

These are layout precedents, not validated stability measurements. No external
mesh or design was copied.

| Project | What it does | Relevance here |
|---|---|---|
| [GC9A01 + ESP32-C3 desk stand, MakerWorld](https://makerworld.com/de/models/3082754-tischstander-fur-gc9a01-1-28-display-esp32-c3), [author's GitHub documentation](https://github.com/medpex/display-case-gc9a01) | A 15° wedge, 58 × 52 × 66 mm, plus a 64 mm puck alternative. Snap fits and optional four rubber feet. | A low, broad contact base is a common solution for tiny round displays. Its multi-part enclosed wedge would change this stand's appearance too much. |
| [ESP32/GC9A01 housing, Printables](https://www.printables.com/model/1380600-housing-for-esp32-and-gc9a01-display) | Author documents a support-free print orientation. | Round-screen enclosures are precedents for printability, but the listing supplies no force or tipping validation. |
| [Weighted Apple Watch stand, Printables](https://www.printables.com/model/355201-weighted-apple-watch-stand), [mirrored author description](https://polyzon.org/en/model/printables/pr-355201?r=AtkBJVpvodwCUEf5) | Cavity for fishing weights; author suggests a print pause around 47 mm. | Ballast can keep the outside small. For this project, place it lower, and avoid a flat unsupported cavity roof. |
| [SpecStand, Thingiverse](https://www.thingiverse.com/thing:3145530), [mirrored author description](https://3dsearch.net/model/specstand-vertical-desktop-eyeglass-holder-tv3145530) | Four penny cavities in the base, print pause before 2.6 mm. | Coins added low during a pause are effective ballast, but require a substantially wider base than these 5.5 mm legs. |
| [Screwless tripod phone stand, Thingiverse](https://www.thingiverse.com/thing:4694593), [listing mirror](https://polyzon.org/zh/model/thingiverse/tv-4694593) | Screwless tripod/ball-joint layout. | Three separated contacts define a plane and resist rocking. The stem and two rear legs already provide a triangular hull here; a low central rear leg would occupy the cable route. |
| [Weighted NFC/review stand, MakerWorld](https://makerworld.com/en/models/3259356-weighted-google-review-stand-nfc-qr-grip-feet), [creator's explanation](https://www.reddit.com/r/makerworld/comments/1w6wqce/weighted_google_review_stand_with_nfc_qr_antislip/) | Hidden ballast added during a programmed pause, TPU feet or rubber cut from an inner tube. | Ballast and grip solve different problems and can be optional. A ballast cavity is not included in this CAD change. |
| [Heavy-duty desktop stand, Printables](https://www.printables.com/model/932611-heavy-duty-desktop-stand) | Author uses a base filled with steel balls and fitted rods. | Steel is compact ballast, but this hardware-heavy layout is unsuitable for the one-piece constraint. |
| [Twelve South HiRise 2 Deluxe](https://www.twelvesouth.com/products/hirise-2-deluxe) | Commercial slim upright with a weighted compact base. | Small-looking commercial stands often buy stability with base mass. An equally light printed stand cannot reproduce that behavior just by changing attachment height. |

Some Printables and Thingiverse pages rejected direct fetching. For those rows,
the linked mirrors reproduce the creator's description; their claims and print
instructions have not been independently tested. The MakerWorld round-display
layout was checked against its creator's accessible GitHub documentation, and the
review-stand ballast/feet description against its creator's own post. Manufacturer
friction values apply only to the stated test conditions.

Press-fit metal slugs would avoid a print pause, but need a fitted pocket, a
retention strategy and tolerance testing. Coin or ball cavities require a pause or
fill opening and a printable closing shape. None is necessary for this incremental
geometry improvement. For frequent touch interaction, optional desk adhesion or a
future low-ballast base is the honest next step; ordinary rubber alone is not enough.

## Rendering and verification notes

The VTK probe aborted inside the restricted shell. Existing Matplotlib fallback
renders showed incorrect inter-part overlap, so final previews were regenerated
with the normal PyVista renderer with macOS graphics access. Use the README
commands. Two degenerate triangles caused by float32 conversion at the existing
holder rim are removed at stand mesh export; the final STL is watertight.
No physical print, stiffness test, friction test or cable-pull test was available.
