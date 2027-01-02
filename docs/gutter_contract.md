# Gutter and kerb transition contract

## New paving band features (engine)
- `lift_end` (optional): lift at `to`. The top eases (smoothstep) from `lift` at `from` to `lift_end` at `to`. Ramped bands are sampled at <= 0.5 m along.
- One end of a band may have zero width: `outer == inner` or `outer_end == inner`, as long as the other end is wider. This gives a one-sided taper to a point.
- Shader uniform `band_lift` = max(`lift`, `lift_end`).
- Mesh `COLOR.a` (top and skirts) = local lift / band_lift. It is 1.0 everywhere on ordinary bands and falls to 0.0 at the low end of a ramp.

## Shared layout (out = metres from road centreline)
- Gutter: flush band, inner 2.4, lift 0, surface `paving_granite`, tint [1,1,1]. Normally outer 3.15 (tucked under the kerb at 3.0).
- Kerb ramp: inner 3.0, outer 3.34, lift 0.12 -> 0.0 over about 3 m. Beside the ramp the gutter is inner 2.4, outer 3.0 (no overlap).
- Beyond the ramp: one flush gutter band, inner 2.4, starting at outer 3.34 and tapering to 2.4.
- Bands butt edge to edge; never overlap two bands at the same height.

## Shared shading
- Stone rows are keyed on absolute `out_m`: row A 2.4-2.7, row B 2.7-3.0, row C 3.0-3.34 (and anything beyond 3.34 in a gutter band). Row C uses exactly the kerb's block layout and per-block hashes.
- At COLOR.a = 0 a ramped kerb must look identical to row C of the gutter.

## Road edge
- The road ribbon's painted kerb is hidden per side only where a flush gutter band covers it. Coverage = clamp(gutter width / 0.6, 0, 1), interpolated along the road.
