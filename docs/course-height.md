# Course road height and ride grade

The ride contract is a stored `[x, y, z]` `centerline` on `route.json`.
The game follows a centripetal Catmull-Rom curve through those points.
Elevation is the curve `y`. Grade is derived from that curve over a
sliding 20 m horizontal window. Parse stores that windowed grade on
each tessellated vertex; a ride query interpolates the neighbouring
cached samples. Do not store `grade` on a route that has a centreline.

Built-in generators and the seeded `pp-routegen` loops write that
`centerline` and omit `grade`.
`./x route-centerline --write` can rebake the current 3D road into the
array, sampling every `10 m`, thinning points that stay within `1.0 m`
of the 3D chord, and dropping stored `grade`. Seeded generated loops
sample denser than that so the ridden curve keeps the radius floors.

Legacy files without `centerline` still parse `grade`.

Related specs:

- [course.md](course.md) — JSON schema, `Course` API, bike physics
- [course-design.md](course-design.md) — grade–curvature coupling
- [world.md](world.md) — centreline sampling and the road ribbon

Visual look of the road surface stays with `gemini-4-neon-high`.
