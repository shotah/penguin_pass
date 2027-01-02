//! Sample Y on the same triangles [`super::mesh::build_chunk_mesh`] emits.

use pp_ground::snapped_edge_height;
use pp_world::landmark_layout::child_world_xz;
use pp_world::{Field, GroundPlan, PlacedLandmark, PlannedChunk};

use crate::road::trail_ground_sink_m;

use super::find_planned_chunk;

const CHUNK_M: f32 = 128.0;

/// Height of the uploaded terrain chunk mesh at world `(x, z)`.
///
/// Uses planned chunk corner [`PlannedChunk::heights`] (including seam snaps from
/// `pp_ground::plan_chunk`), the same `[i00, i10, i01, i10, i11, i01]` split as
/// [`super::mesh::build_chunk_mesh`], and the same near-road / portal / cliff fine
/// subdivisions (including trail tread sink). Outside corridor chunks, falls back
/// to [`Field::height`].
#[must_use]
pub fn drawn_terrain_y(field: &Field, plan: &GroundPlan, x: f32, z: f32, trail: bool) -> f32 {
    if let Some(ground) = field.trough() {
        return crate::trough::drawn_y(field, ground, x, z);
    }
    let cx = (x / CHUNK_M).floor() as i32;
    let cz = (z / CHUNK_M).floor() as i32;
    let Some(chunk) = find_planned_chunk(plan, cx, cz) else {
        return field.height(x, z);
    };
    sample_chunk_mesh_y(field, chunk, x, z, trail)
}

/// Seat a straight span, such as a fence tile, on [`drawn_terrain_y`].
///
/// The span is centred at site-local `local_xz` and runs `span_m` along its
/// local X after turning by site-local `yaw`. Returns the world height at the
/// centre of the line joining both ends and the rise per metre along local +X.
/// Both ends of that line touch the mesh, so neighbouring spans share a joint
/// height. `span_m = 0.0` returns the height under the centre with no rise.
#[must_use]
pub fn drawn_terrain_ramp(
    field: &Field,
    plan: &GroundPlan,
    trail: bool,
    site: &PlacedLandmark,
    local_xz: (f32, f32),
    yaw: f32,
    span_m: f32,
) -> (f32, f32) {
    let (sin_y, cos_y) = yaw.sin_cos();
    let ground_at = |offset: f32| {
        let (wx, wz) = child_world_xz(
            site,
            local_xz.0 + cos_y * offset,
            local_xz.1 - sin_y * offset,
        );
        drawn_terrain_y(field, plan, wx, wz, trail)
    };
    if span_m <= 0.0 {
        return (ground_at(0.0), 0.0);
    }
    let back_y = ground_at(-span_m * 0.5);
    let front_y = ground_at(span_m * 0.5);
    (0.5 * (back_y + front_y), (front_y - back_y) / span_m)
}

fn sample_chunk_mesh_y(field: &Field, chunk: &PlannedChunk, x: f32, z: f32, trail: bool) -> f32 {
    let n = chunk.steps + 1;
    let origin_x = chunk.cx as f32 * CHUNK_M;
    let origin_z = chunk.cz as f32 * CHUNK_M;
    let cell = chunk.cell;

    let lx = (x - origin_x) / cell;
    let lz = (z - origin_z) / cell;
    if lx < 0.0 || lz < 0.0 || lx > chunk.steps as f32 || lz > chunk.steps as f32 {
        return field.height(x, z);
    }

    let ix = lx.floor() as i32;
    let iz = lz.floor() as i32;
    let ix = ix.clamp(0, chunk.steps - 1);
    let iz = iz.clamp(0, chunk.steps - 1);
    let fx = (lx - ix as f32).clamp(0.0, 1.0);
    let fz = (lz - iz as f32).clamp(0.0, 1.0);

    let x0 = origin_x + ix as f32 * cell;
    let z0 = origin_z + iz as f32 * cell;

    let chunk_span = chunk.steps as f32 * cell;
    let check_tunnel_holes = field.box_intersects_terrain_hole(
        origin_x,
        origin_x + chunk_span,
        origin_z,
        origin_z + chunk_span,
    );
    if check_tunnel_holes && cell <= 1.25 {
        let qx = x0 + cell * 0.5;
        let qz = z0 + cell * 0.5;
        if field.in_terrain_hole(qx, qz) {
            return field.height(x, z);
        }
    }

    let road_near_m = (5.5_f32 + cell).max(cell * 0.8);
    let portal_subdivided_active = check_tunnel_holes && cell > 1.25;

    let trail_fine =
        trail && quad_trail_subdivided(field, origin_x, origin_z, cell, road_near_m, ix, iz);
    let portal_fine =
        portal_subdivided_active && quad_in_portal_subdivide_zone(field, x0, z0, cell);
    let cliff_fine = cell > 1.25 && quad_in_slope_subdivide_zone(field, x0, z0, cell);

    if trail_fine || portal_fine || cliff_fine {
        let neighbor_trail_fine = |nix: i32, niz: i32| {
            trail && quad_trail_subdivided(field, origin_x, origin_z, cell, road_near_m, nix, niz)
        };
        let neighbor_portal_fine = |nix: i32, niz: i32| {
            portal_subdivided_active
                && quad_in_portal_subdivide_zone(
                    field,
                    origin_x + nix as f32 * cell,
                    origin_z + niz as f32 * cell,
                    cell,
                )
        };
        let neighbor_cliff_fine = |nix: i32, niz: i32| {
            cell > 1.25
                && quad_in_slope_subdivide_zone(
                    field,
                    origin_x + nix as f32 * cell,
                    origin_z + niz as f32 * cell,
                    cell,
                )
        };
        let neighbor_fine = |nix: i32, niz: i32| -> bool {
            neighbor_trail_fine(nix, niz)
                || neighbor_portal_fine(nix, niz)
                || neighbor_cliff_fine(nix, niz)
        };

        let on_chunk_border = ix == 0 || ix + 1 == chunk.steps || iz == 0 || iz + 1 == chunk.steps;
        let cliff_subdivided_active = if cell <= 1.25 {
            false
        } else if cliff_fine
            || (ix > 0 && neighbor_cliff_fine(ix - 1, iz))
            || (ix + 1 < chunk.steps && neighbor_cliff_fine(ix + 1, iz))
            || (iz > 0 && neighbor_cliff_fine(ix, iz - 1))
            || (iz + 1 < chunk.steps && neighbor_cliff_fine(ix, iz + 1))
        {
            true
        } else if on_chunk_border {
            chunk_any_slope_subdivide_quad(field, origin_x, origin_z, cell, chunk.steps)
        } else {
            false
        };
        let i00 = (iz * n + ix) as usize;
        let i10 = i00 + 1;
        let i01 = i00 + n as usize;
        let i11 = i01 + 1;
        let h00 = chunk.heights[i00];
        let h10 = chunk.heights[i10];
        let h01 = chunk.heights[i01];
        let h11 = chunk.heights[i11];

        let west_far = field.road_segment_distance(x0, z0) >= 5.2
            && field.road_segment_distance(x0, z0 + cell) >= 5.2;
        let east_far = field.road_segment_distance(x0 + cell, z0) >= 5.2
            && field.road_segment_distance(x0 + cell, z0 + cell) >= 5.2;
        let south_far = field.road_segment_distance(x0, z0) >= 5.2
            && field.road_segment_distance(x0 + cell, z0) >= 5.2;
        let north_far = field.road_segment_distance(x0, z0 + cell) >= 5.2
            && field.road_segment_distance(x0 + cell, z0 + cell) >= 5.2;
        let west_border_fine = (trail && !west_far)
            || (portal_subdivided_active
                && quad_in_portal_subdivide_zone(field, x0 - cell, z0, cell))
            || (cliff_subdivided_active
                && quad_in_slope_subdivide_zone(field, x0 - cell, z0, cell));
        let east_border_fine = (trail && !east_far)
            || (portal_subdivided_active
                && quad_in_portal_subdivide_zone(field, x0 + cell, z0, cell))
            || (cliff_subdivided_active
                && quad_in_slope_subdivide_zone(field, x0 + cell, z0, cell));
        let south_border_fine = (trail && !south_far)
            || (portal_subdivided_active
                && quad_in_portal_subdivide_zone(field, x0, z0 - cell, cell))
            || (cliff_subdivided_active
                && quad_in_slope_subdivide_zone(field, x0, z0 - cell, cell));
        let north_border_fine = (trail && !north_far)
            || (portal_subdivided_active
                && quad_in_portal_subdivide_zone(field, x0, z0 + cell, cell))
            || (cliff_subdivided_active
                && quad_in_slope_subdivide_zone(field, x0, z0 + cell, cell));

        if portal_fine && field.in_terrain_hole(x, z) {
            return field.height(x, z);
        }

        return sample_fine_quad_y(
            field,
            x,
            z,
            x0,
            z0,
            cell,
            FineSnap {
                h00,
                h10,
                h01,
                h11,
                snap_west: if ix > 0 {
                    !neighbor_fine(ix - 1, iz)
                } else {
                    !west_border_fine
                },
                snap_east: if ix + 1 < chunk.steps {
                    !neighbor_fine(ix + 1, iz)
                } else {
                    !east_border_fine
                },
                snap_south: if iz > 0 {
                    !neighbor_fine(ix, iz - 1)
                } else {
                    !south_border_fine
                },
                snap_north: if iz + 1 < chunk.steps {
                    !neighbor_fine(ix, iz + 1)
                } else {
                    !north_border_fine
                },
                apply_trail_sink: trail_fine,
            },
        );
    }

    let i00 = (iz * n + ix) as usize;
    let i10 = i00 + 1;
    let i01 = i00 + n as usize;
    let i11 = i01 + 1;
    split_triangle_y(
        chunk.heights[i00],
        chunk.heights[i10],
        chunk.heights[i01],
        chunk.heights[i11],
        fx,
        fz,
    )
}

struct FineSnap {
    h00: f32,
    h10: f32,
    h01: f32,
    h11: f32,
    snap_west: bool,
    snap_east: bool,
    snap_south: bool,
    snap_north: bool,
    apply_trail_sink: bool,
}

fn sample_fine_quad_y(
    field: &Field,
    x: f32,
    z: f32,
    x0: f32,
    z0: f32,
    cell: f32,
    snap: FineSnap,
) -> f32 {
    let div = (cell / 1.0).round().max(1.0) as i32;
    let fine_cell = cell / div as f32;
    let fx_fine = (x - x0) / fine_cell;
    let fz_fine = (z - z0) / fine_cell;
    let ifx = fx_fine.floor() as i32;
    let ifz = fz_fine.floor() as i32;
    let ifx = ifx.clamp(0, div - 1);
    let ifz = ifz.clamp(0, div - 1);
    let fx = (fx_fine - ifx as f32).clamp(0.0, 1.0);
    let fz = (fz_fine - ifz as f32).clamp(0.0, 1.0);

    let fine_h = |fx_idx: i32, fz_idx: i32| -> f32 {
        let wx = x0 + fx_idx as f32 * fine_cell;
        let wz = z0 + fz_idx as f32 * fine_cell;
        let dist = field.road_segment_distance(wx, wz);
        let sink = if snap.apply_trail_sink {
            trail_ground_sink_m(dist)
        } else {
            0.0
        };
        let mut h = field.height(wx, wz) - sink;
        if fx_idx == 0 && snap.snap_west {
            h = snapped_edge_height(snap.h00, snap.h01, fz_idx as f32 * fine_cell, 0.0, cell);
        }
        if fx_idx == div && snap.snap_east {
            h = snapped_edge_height(snap.h10, snap.h11, fz_idx as f32 * fine_cell, 0.0, cell);
        }
        if fz_idx == 0 && snap.snap_south {
            h = snapped_edge_height(snap.h00, snap.h10, fx_idx as f32 * fine_cell, 0.0, cell);
        }
        if fz_idx == div && snap.snap_north {
            h = snapped_edge_height(snap.h01, snap.h11, fx_idx as f32 * fine_cell, 0.0, cell);
        }
        h
    };

    let h00 = fine_h(ifx, ifz);
    let h10 = fine_h(ifx + 1, ifz);
    let h01 = fine_h(ifx, ifz + 1);
    let h11 = fine_h(ifx + 1, ifz + 1);
    split_triangle_y(h00, h10, h01, h11, fx, fz)
}

#[inline]
fn split_triangle_y(h00: f32, h10: f32, h01: f32, h11: f32, fx: f32, fz: f32) -> f32 {
    if fx + fz <= 1.0 {
        h00 + (h10 - h00) * fx + (h01 - h00) * fz
    } else {
        h11 + (h01 - h11) * (1.0 - fx) + (h10 - h11) * (1.0 - fz)
    }
}

#[inline]
fn quad_trail_subdivided(
    field: &Field,
    origin_x: f32,
    origin_z: f32,
    cell: f32,
    road_near_m: f32,
    qix: i32,
    qiz: i32,
) -> bool {
    let corners = [
        (qix, qiz),
        (qix + 1, qiz),
        (qix, qiz + 1),
        (qix + 1, qiz + 1),
    ];
    corners.iter().any(|&(cx, cz)| {
        let wx = origin_x + cx as f32 * cell;
        let wz = origin_z + cz as f32 * cell;
        field.road_segment_distance(wx, wz) < road_near_m
    })
}

fn chunk_any_slope_subdivide_quad(
    field: &Field,
    origin_x: f32,
    origin_z: f32,
    cell: f32,
    steps: i32,
) -> bool {
    for qiz in 0..steps {
        for qix in 0..steps {
            let qx0 = origin_x + qix as f32 * cell;
            let qz0 = origin_z + qiz as f32 * cell;
            if quad_in_slope_subdivide_zone(field, qx0, qz0, cell) {
                return true;
            }
        }
    }
    false
}

fn quad_in_slope_subdivide_zone(field: &Field, x0: f32, z0: f32, cell: f32) -> bool {
    let qx = x0 + cell * 0.5;
    let qz = z0 + cell * 0.5;
    face_subdivide_at(field, qx, qz)
        || face_subdivide_at(field, x0, z0)
        || face_subdivide_at(field, x0 + cell, z0)
        || face_subdivide_at(field, x0, z0 + cell)
        || face_subdivide_at(field, x0 + cell, z0 + cell)
}

fn face_subdivide_at(field: &Field, x: f32, z: f32) -> bool {
    field.in_cliff_subdivide_zone(x, z)
        || field.in_slope_subdivide_zone(x, z)
        || field.in_avalanche_gallery_subdivide_zone(x, z)
}

fn quad_in_portal_subdivide_zone(field: &Field, x0: f32, z0: f32, cell: f32) -> bool {
    let qx = x0 + cell * 0.5;
    let qz = z0 + cell * 0.5;
    field.in_terrain_hole_subdivide_zone(qx, qz)
        || field.in_terrain_hole_subdivide_zone(x0, z0)
        || field.in_terrain_hole_subdivide_zone(x0 + cell, z0)
        || field.in_terrain_hole_subdivide_zone(x0, z0 + cell)
        || field.in_terrain_hole_subdivide_zone(x0 + cell, z0 + cell)
}

#[cfg(test)]
mod tests {
    use pp_world::{Field, GroundPlan, PlannedChunk, PlannedFar};

    use super::{child_world_xz, drawn_terrain_ramp, drawn_terrain_y, split_triangle_y};
    use pp_world::PlacedLandmark;

    const CHUNK_M: f32 = 128.0;

    #[test]
    fn sample_matches_planned_height_triangle_split() {
        let cell = 8.0_f32;
        let steps = 16_i32;
        let n = steps + 1;
        let mut heights = vec![0.0_f32; (n * n) as usize];
        for iz in 0..n {
            for ix in 0..n {
                heights[(iz * n + ix) as usize] = 20.0 + ix as f32 * 0.5 + iz as f32 * 0.25;
            }
        }
        let chunk = PlannedChunk {
            cx: 2,
            cz: -1,
            cell,
            steps,
            heights: heights.clone(),
            sampled: vec![true; (n * n) as usize],
            skirts: Vec::new(),
        };
        let raw: Vec<[f32; 3]> = (0..32).map(|i| [i as f32 * 4.0, 10.0, 0.0]).collect();
        let field = Field::new(&raw, 1);
        let plan = GroundPlan {
            chunks: vec![chunk],
            far: PlannedFar {
                vertices: Vec::new(),
                triangles: Vec::new(),
                skirts: Vec::new(),
            },
            borders: Vec::new(),
        };

        let origin_x = 2.0 * CHUNK_M;
        let origin_z = -CHUNK_M;
        let ix = 3_i32;
        let iz = 4_i32;
        let fx = 0.37_f32;
        let fz = 0.62_f32;
        let x = origin_x + (ix as f32 + fx) * cell;
        let z = origin_z + (iz as f32 + fz) * cell;

        let i00 = (iz * n + ix) as usize;
        let expected = split_triangle_y(
            heights[i00],
            heights[i00 + 1],
            heights[i00 + n as usize],
            heights[i00 + n as usize + 1],
            fx,
            fz,
        );
        let sampled = drawn_terrain_y(&field, &plan, x, z, false);
        assert!(
            (sampled - expected).abs() < 1.0e-4,
            "expected {expected}, got {sampled}"
        );
    }

    #[test]
    fn seam_snapped_vertex_uses_planned_not_field() {
        let cell = 4.0_f32;
        let steps = 32_i32;
        let n = steps + 1;
        let mut heights = vec![0.0_f32; (n * n) as usize];
        let raw: Vec<[f32; 3]> = (0..80).map(|i| [i as f32 * 2.0, 15.0, 40.0]).collect();
        let field = Field::new(&raw, 9);
        for iz in 0..n {
            for ix in 0..n {
                let x = ix as f32 * cell;
                let z = iz as f32 * cell;
                heights[(iz * n + ix) as usize] = field.height(x, z);
            }
        }
        let snapped_y = 42.75_f32;
        heights[0] = snapped_y;
        let chunk = PlannedChunk {
            cx: 0,
            cz: 0,
            cell,
            steps,
            heights,
            sampled: vec![true; (n * n) as usize],
            skirts: Vec::new(),
        };
        let plan = GroundPlan {
            chunks: vec![chunk],
            far: PlannedFar {
                vertices: Vec::new(),
                triangles: Vec::new(),
                skirts: Vec::new(),
            },
            borders: Vec::new(),
        };
        let field_at_corner = field.height(0.0, 0.0);
        assert!(
            (field_at_corner - snapped_y).abs() > 0.5,
            "test needs planned corner to differ from field formula"
        );
        let sampled = drawn_terrain_y(&field, &plan, 0.0, 0.0, false);
        assert!(
            (sampled - snapped_y).abs() < 1.0e-4,
            "expected planned {snapped_y}, field {field_at_corner}, sampled {sampled}"
        );
    }

    #[test]
    fn ramp_ends_sit_on_drawn_terrain_and_meet_at_joints() {
        use std::f32::consts::{FRAC_PI_2, PI};

        use pp_world::SiteKind;

        let raw: Vec<[f32; 3]> = (0..64).map(|i| [i as f32 * 2.0, 10.0, 4.0]).collect();
        let field = Field::new(&raw, 3);
        // A rolling hill in the planned mesh only, so `field.height` cannot pass for it.
        let (cell, steps) = (4.0_f32, 32_i32);
        let n = steps + 1;
        let heights = (0..n * n)
            .map(|i| {
                let (x, z) = ((i % n) as f32 * cell, (i / n) as f32 * cell);
                40.0 + 0.2 * x + 3.0 * (z * 0.1).sin()
            })
            .collect();
        let plan = GroundPlan {
            chunks: vec![PlannedChunk {
                cx: 0,
                cz: 0,
                cell,
                steps,
                heights,
                sampled: vec![true; (n * n) as usize],
                skirts: Vec::new(),
            }],
            far: PlannedFar {
                vertices: Vec::new(),
                triangles: Vec::new(),
                skirts: Vec::new(),
            },
            borders: Vec::new(),
        };
        let site = PlacedLandmark {
            id: "animals".to_owned(),
            x: 64.0,
            z: 64.0,
            ground_y: 50.0,
            yaw: 0.7,
            distance_m: 64.0,
            site: SiteKind::Roadside,
            pad: None,
            footprint_m: 15.0,
            reveal_x: 40.0,
            reveal_z: 4.0,
            reveal_m: 40.0,
        };
        let mesh_y = |(lx, lz): (f32, f32)| {
            let (wx, wz) = child_world_xz(&site, lx, lz);
            drawn_terrain_y(&field, &plan, wx, wz, false)
        };
        let close = |a: f32, b: f32| assert!((a - b).abs() < 1.0e-3, "{a} != {b}");

        let span = 4.0_f32;
        for (dx, dz) in [(1.0_f32, 0.0_f32), (0.0, 1.0), (0.6, -0.8)] {
            let yaw = (-dz).atan2(dx);
            let at = |d: f32| (dx * d, dz * d);
            let ramp = |d: f32, yaw: f32, span: f32| {
                drawn_terrain_ramp(&field, &plan, false, &site, at(d), yaw, span)
            };
            let (y0, rise0) = ramp(span * 0.5, yaw, span);
            // Flipped 180 degrees, as `allow_flip_180` fence variants can be.
            let (y1, rise1) = ramp(span * 1.5, yaw + PI, span);
            let (post_y, post_rise) = ramp(span, yaw + FRAC_PI_2, 0.0);

            let half = span * 0.5;
            close(y0 - rise0 * half, mesh_y(at(0.0)));
            close(y0 + rise0 * half, mesh_y(at(span)));
            close(y1 + rise1 * half, mesh_y(at(span)));
            close(y1 - rise1 * half, mesh_y(at(span * 2.0)));
            close(post_y, mesh_y(at(span)));
            assert_eq!(post_rise, 0.0);
            assert!(rise0.abs() > 0.02, "test needs a slope along ({dx}, {dz})");
        }
    }
}
