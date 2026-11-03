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
the stance. A suspended diagonal leg can print without support with a pointed underside.
The chosen diamond has 50° lower faces across the leg. For lengthwise slope `t`
and crosswise lower-face angle `b`, its downward face-normal component is
`-cos(t)*cos(b)/sqrt(sin(t)^2*cos(b)^2 + cos(t)^2)`. At `b=50°` this stays
above the reporting threshold of -0.73. The actual exported mesh is checked too.

## Chosen geometry

Two straight struts attach 24 mm above the desk, approximately halfway up the
stem. Each diamond is 7 mm across and 8.34 mm tall in a vertical section. Rear
pad centres are at X=±40 mm, Y=54 mm in the desk frame, beyond the old fin tips.
Each pad is 9 mm across and 2.5 mm tall with a 0.8 mm inward top chamfer.
Short 9 mm front toes remain at desk level. The stem/toes form the front contact
region and the two pads form the rear contacts, with no web under the struts.

The first trial without front toes gave only about 24° forward and 21° sideways
resistance despite wider rear feet. Keeping short toes recovers those margins.
The compact chosen layout meets all previous tipping targets, with a footprint
89.0 × 67.5 mm versus 84.2 × 57.5 mm. Estimated stand mass falls from 12.4 to 8.6 g,
so sliding resistance falls even though tipping resistance improves. Combined
centre of mass rises to about 52 mm. The holder, pocket, 17 mm stem, plug slot and
20° tilt are unchanged. The 6 mm desk cable corridor and rear plug access remain
clear. No crossbar crosses behind the stem.

The straight struts are about 55 mm long. Their stiffness, layer adhesion at the
root and pad adhesion need a physical print. The 24 mm attachment balances a
visible opening with stem bracing; raising it to 28 mm gave no tipping benefit.
Use a brim and inspect the first layers around the separated rear pads.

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

Run `cad/.venv/bin/python cad/stability_sweep.py` from the repo root. It retains
the previous fin generator only as a baseline and does not overwrite STLs.
The tilt columns are conservative edge-normal groups, not exact cardinal desk
rotations. Forces use the exact directions described above. All strut candidates
use 7 mm diamonds, 9 mm pads and 9 mm front toes.

| Layout | Attach/back/out, mm | Tilt F/B/S, deg | Press/pull/swipe, N | Stand, g | Footprint, mm | Overhang, mm² |
|---|---|---|---|---|---|---|
| Previous fins | 18/0/0 | 29.5/33.6/25.8 | 0.251/0.149/0.157 | 12.4 | 84.2 × 57.5 | 29.2 |
| Chosen struts | 24/54/40 | 32.0/34.2/27.1 | 0.266/0.159/0.160 | 8.6 | 89.0 × 67.5 | 29.2 |
| Balanced struts | 24/56/42 | 32.1/35.7/27.5 | 0.286/0.161/0.164 | 8.7 | 93.0 × 69.5 | 29.2 |
| Low struts | 20/58/46 | 32.4/37.3/28.3 | 0.307/0.162/0.173 | 8.9 | 101.0 × 71.5 | 29.2 |
| Mid struts | 24/58/46 | 32.4/37.2/28.3 | 0.306/0.162/0.173 | 8.9 | 101.0 × 71.5 | 29.2 |
| High struts | 28/58/46 | 32.3/37.0/28.2 | 0.306/0.162/0.173 | 8.8 | 101.0 × 71.5 | 29.2 |
| Rear reach | 24/62/46 | 32.6/39.8/28.0 | 0.349/0.164/0.169 | 9.0 | 101.0 × 75.5 | 29.2 |
| Long/wide struts | 24/62/50 | 32.7/39.9/28.8 | 0.349/0.165/0.180 | 9.1 | 109.0 × 75.5 | 29.2 |
| Wide struts | 24/62/54 | 32.8/39.9/29.6 | 0.350/0.165/0.191 | 9.2 | 117.0 × 75.5 | 29.2 |

The chosen compact layout is the smallest sampled stance that meets the previous
angles and forces. Wider layouts buy more margin at the cost of desk area.
Each row passes board clearance, plug clearance at nine positions over 0–7.6 mm
withdrawal, rear approach at eleven positions over 30 mm, a 6 mm cable corridor along the desk, single-solid connectivity,
watertight cleaned mesh, and a separate >=45° check on all new leg undersides.
Overhang area is unchanged at 29.2 mm², from the two existing button pinholes.
The renderer and geometry checks are not physical print or tapping tests.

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

| Load | Previous fins tip, N | Fins slide mu=.3/.8, N | Struts tip, N | Struts slide mu=.3/.8, N |
|---|---:|---:|---:|---:|
| Backward normal press | 0.251 | 0.132 / 0.441 | 0.266 | 0.118 / 0.395 |
| Forward normal pull | 0.149 | 0.106 / 0.242 | 0.159 | 0.095 / 0.217 |
| Sideways swipe | 0.157 | 0.110 / 0.294 | 0.160 | 0.099 / 0.263 |

At mu=.3, both versions slide before tipping in all three cases. At mu=.8, both
tip before translating. Less plastic means less friction force. Equal-thickness
rubber under every desk contact can help sliding, but does not prevent tipping.
To measure friction, incline a flat sample of the printed foot material on the
actual desk until it slides; `mu_static = tan(angle)`. The assembled stand may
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
