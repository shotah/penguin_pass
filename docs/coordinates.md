# Coordinates, left, and right

How positions, turns, and rotations work in the world, and which maps show
that world mirrored.

## The short version

- Units are metres. The world is right-handed with **+Y up**, the same as Godot.
- **A positive arc angle turns the rider right.**
- The rider's right is `(-tz, tx)` for a direction of travel `(tx, tz)`.
- Older docs and code call +X east and +Z north. Those names do not fit a
  right-handed world. Prefer +X and +Z, or the rider's left and right.

## Seen from above

This is the ground as a camera looking straight down from +Y sees it.

```text
                 -Z
                  ^
                  |
                  |
        -X <------+------> +X     heading 0
                  |     \
                  |      )        positive turn = right
                  v     /
                 +Z               heading +PI/2
```

| Travelling toward | Heading | Rider's right | Rider's left |
| --- | --- | --- | --- |
| +X | 0 | +Z | −Z |
| +Z | +π/2 | −X | +X |
| −X | π | −Z | +Z |
| −Z | −π/2 | +X | −X |

```text
forward = (cos(heading), sin(heading))
right   = (-forward.z, forward.x)
point   = centre + right * offset        // positive offset is right
heading = atan2(dz, dx)
```

In code, `flat_right` in `crates/pp-godot/src/road.rs` and
`crates/pp-world-mesh/src/road/ribbon.rs` returns this vector, and
`Course::signed_curvature_at` is positive for a right turn.

## Why "east" and "north" mislead

On a real map, north is to the left when you face east. In this world +Z is
to the **right** when you face +X. A map drawn with +X to the right and +Z up
is therefore a mirror image of the 3D world. Several older tools and plans
were written from that mirrored map.

| Where | Layout | Compared with the 3D world |
| --- | --- | --- |
| Ride minimap, heading-up (`D`, the default) | Travel up, rider's right on the right | Matches |
| Course picker map | +X right, +Z down | Matches |
| Ride minimap, north-up (`N`) | +X right, +Z up | Mirrored |
| `./x course-check` map SVG | +X right, +Z up | Mirrored |
| Fake GPS track in FIT files | +X east, +Z north | Mirrored |

To draw a true top-down map, put +X to the right and +Z **down**, or put −Z up.

### Names that disagree with the 3D world

| Name | What it actually is |
| --- | --- |
| `L` and `R` turn totals in `./x course-check` (`left_turn_deg`, `right_turn_deg`) | `L` counts positive angles, which are right turns for the rider. `R` counts left turns. The minority share is unaffected |
| `RiverSample::signed_offset_m`, documented as positive left | Positive on the right when facing downstream |
| "Positive is left" comments in `pp-routegen` and older generators | Positive turns the rider right |
| Turn directions in older plans under `docs/courses/` | Written from the mirrored map. Each of those plans carries a note |

Roadside fields in `route.json` (`side`, `cut_side`, `open_side`, `open-left`,
`open-right`) use the rider's real left and right, and `Course::reversed` swaps
them. Trough channel walls use the same rule along the channel's own stations
and stay put when the course is reversed.

## Angles

There are two families of angle, and they turn in opposite directions.

| Family | Used by | Zero | Positive turns |
| --- | --- | --- | --- |
| Heading | `start.heading_rad`, arc `angle_rad`, `horizon_bearing_rad`, theme `horizon.bearing_rad`, trough terrace `heading_deg` | Toward +X | Clockwise seen from above, toward +Z |
| Yaw about +Y | Kit prop `yaw` (radians), trough prop `yaw_deg`, scatter `wind_yaw_deg`, Godot `rotation.y` | Model unrotated | Counter-clockwise seen from above |

With yaw `θ`, a model's −Z axis points along `(-sin θ, -cos θ)` and its +X
axis along `(cos θ, -sin θ)`.

```text
yaw that points model -Z along (dx, dz) = atan2(-dx, -dz)
yaw that points model +X along (dx, dz) = atan2(-dz, dx)
```

## Model and kit frames

- Blender exports `(x, y, z)` as glTF `(x, z, -y)`. Blender +Y becomes glTF −Z.
- The bike and rider face −Z, so their right is +X.
- On a roadside landmark pinned `left` or `right`, kit −Z points toward the
  road and kit +Z points away from it. With `parallel_to_road`, and for `span`
  and `vista`, kit −Z points along the direction of travel.
- A kit `street` op uses its own road-following frame. See [world.md](world.md).
- Lane offsets are metres to the rider's right of the centreline.
