//! Open water, stream ribbons, and waterfall spray for a trough.

use pp_ground::TroughGround;
use pp_world::Field;
use rayon::prelude::*;

use super::TroughMap;
use crate::geom::{smoothstep, vec3_cross, vec3_normalize, vec3_sub};
use crate::types::MeshData;

/// Flat water over every part of the map that dips below the waterline.
pub(super) fn surface(map: &TroughMap, water_y: f32) -> MeshData {
    let mut mesh = MeshData::default();
    let block = 8;
    let blocks = map.n / block;
    let size = map.cell * block as f32;
    for bj in 0..blocks {
        for bi in 0..blocks {
            let mut wet = false;
            for j in (bj * block).saturating_sub(2)..((bj + 1) * block + 2).min(map.n) {
                for i in (bi * block).saturating_sub(2)..((bi + 1) * block + 2).min(map.n) {
                    wet |= map.data[j * map.n + i][0] < water_y + 6.0;
                }
            }
            if !wet {
                continue;
            }
            let (x, z) = (
                map.origin[0] + bi as f32 * size,
                map.origin[1] + bj as f32 * size,
            );
            let b = mesh.positions.len() as i32;
            for (u, v) in [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)] {
                mesh.positions.push([x + u * size, water_y, z + v * size]);
                mesh.normals.push([0.0, 1.0, 0.0]);
            }
            mesh.indices.extend([b, b + 1, b + 2, b + 1, b + 3, b + 2]);
        }
    }
    mesh
}

const COLS: i32 = 8;

/// Stream ribbons and the spray cards at the foot of each fall.
///
/// Ribbon `UV` is across `0..1` and metres travelled; `COLOR.r` is steepness,
/// `COLOR.g` the fade at both ends, `COLOR.b` half width over 48 m, `COLOR.a` plunge.
pub(super) fn streams(
    field: &Field,
    ground: &TroughGround,
    map: &TroughMap,
) -> (MeshData, MeshData) {
    let parts: Vec<(MeshData, MeshData)> = ground
        .streams()
        .par_iter()
        .map(|river| {
            let pts: Vec<[f32; 3]> = river.points.iter().map(|p| [p.x, p.water_y, p.z]).collect();
            one_stream(field, ground, map, &pts, river.width_m * 0.5)
        })
        .collect();
    let (mut ribbons, mut spray) = (MeshData::default(), MeshData::default());
    for (r, s) in parts {
        append(&mut ribbons, r);
        append(&mut spray, s);
    }
    (ribbons, spray)
}

fn append(into: &mut MeshData, from: MeshData) {
    let base = into.positions.len() as i32;
    into.positions.extend(from.positions);
    into.normals.extend(from.normals);
    into.colors.extend(from.colors);
    into.uvs.extend(from.uvs);
    into.indices
        .extend(from.indices.into_iter().map(|i| i + base));
}

fn one_stream(
    field: &Field,
    ground: &TroughGround,
    map: &TroughMap,
    src: &[[f32; 3]],
    half: f32,
) -> (MeshData, MeshData) {
    let mut mesh = MeshData::default();
    let mut spray = MeshData::default();
    let water = ground.land().water_y();
    // Stop a little past the shoreline.
    let end = src
        .iter()
        .position(|p| p[1] <= water + 0.05)
        .map_or(src.len(), |i| (i + 4).min(src.len()));
    let src = &src[..end];
    if src.len() < 4 {
        return (mesh, spray);
    }
    // Round off the polyline corners.
    let n = src.len();
    let mut pts = src.to_vec();
    for _ in 0..3 {
        let prev = pts.clone();
        for i in 1..n - 1 {
            for c in [0, 2] {
                pts[i][c] = (prev[i - 1][c] + prev[i][c] * 2.0 + prev[i + 1][c]) * 0.25;
            }
        }
    }
    let steep: Vec<f32> = (0..n)
        .map(|i| {
            let (a, b) = (pts[i.saturating_sub(2)], pts[(i + 2).min(n - 1)]);
            let run = (b[0] - a[0]).hypot(b[2] - a[2]).max(0.1);
            (a[1] - b[1]) / run
        })
        .collect();
    let mut white: Vec<f32> = steep.iter().map(|&s| smoothstep(0.1, 0.8, s)).collect();
    // Smoothed plunge and metres fallen since the lip.
    let mut drop: Vec<f32> = steep.iter().map(|&s| smoothstep(0.5, 1.3, s)).collect();
    for _ in 0..4 {
        let prev = drop.clone();
        for i in 1..n - 1 {
            drop[i] = (prev[i - 1] + prev[i] * 2.0 + prev[i + 1]) * 0.25;
        }
    }
    let mut fallen = vec![0.0_f32; n];
    for i in 1..n {
        let dy = (pts[i - 1][1] - pts[i][1]).max(0.0);
        fallen[i] = if steep[i] > 0.5 {
            fallen[i - 1] + dy
        } else {
            fallen[i - 1] * 0.8
        };
    }
    // Foam carries on downstream of a drop.
    for i in 1..n {
        white[i] = white[i].max(white[i - 1] * 0.86);
    }

    let mut along = 0.0;
    let total = (n - 1) as f32 * 4.0;
    let mut fall_top: Option<f32> = None;
    for i in 0..n {
        let (a, b) = (pts[i.saturating_sub(1)], pts[(i + 1).min(n - 1)]);
        let t = vec3_normalize(vec3_sub(b, a), [1.0, 0.0, 0.0]);
        let side = vec3_normalize([-t[2], 0.0, t[0]], [0.0, 0.0, 1.0]);
        let up = vec3_normalize(vec3_cross(side, t), [0.0, 1.0, 0.0]);
        if i > 0 {
            along += crate::geom::vec3_len(vec3_sub(pts[i], pts[i - 1]));
        }
        let p = pts[i];
        let far = smoothstep(250.0, 700.0, map.road_far(p[0], p[2]));
        let w = white[i];
        let plunge = drop[i];
        // Falling water fans out below the lip.
        let fan = smoothstep(0.0, 300.0, fallen[i]);
        let width = ((half + 0.8) * (1.0 + plunge * (0.2 + (0.5 + far) * fan))
            + far * (1.5 + plunge * 6.0))
            .min(48.0);
        let lift = 0.12 + far * 2.5 + plunge * (0.8 + far * 5.0);
        let run = i as f32 * 4.0;
        let fade = smoothstep(0.0, 60.0, run) * smoothstep(0.0, 14.0, total - run);
        for c in 0..=COLS {
            let u = c as f32 / COLS as f32;
            let o = (u * 2.0 - 1.0) * width;
            let (x, z) = (p[0] + side[0] * o, p[2] + side[2] * o);
            let mut y = p[1].max(water + 0.05);
            let drape = (plunge + far).min(1.0);
            if drape > 0.0 {
                let g = field.height(x, z).max(water);
                let target = g
                    .max(y - 6.0 - width * 0.5)
                    .min(y + 10.0 + far * 30.0 + width * 0.5);
                y += (target.max(y - 2.0 * far - width * plunge * 0.5) - y) * drape;
            }
            let bulge = (1.0 - (u * 2.0 - 1.0).powi(2)) * plunge * (0.8 + width * 0.15);
            let l = lift + bulge;
            mesh.positions
                .push([x + up[0] * l, y + up[1] * l, z + up[2] * l]);
            mesh.normals.push(up);
            mesh.colors.push([w, fade, (width / 48.0).min(1.0), plunge]);
            mesh.uvs.push([u, along]);
        }
        if i > 0 {
            let row = COLS + 1;
            let r0 = (i as i32 - 1) * row;
            for c in 0..COLS {
                let k = r0 + c;
                mesh.indices
                    .extend([k, k + 1, k + row, k + 1, k + row + 1, k + row]);
            }
        }
        if steep[i] > 0.8 {
            fall_top.get_or_insert(p[1]);
        } else if steep[i] < 0.45
            && let Some(top) = fall_top.take()
            && top - p[1] > 12.0
        {
            let size = ((top - p[1]) * 0.25)
                .clamp(5.0, 70.0)
                .min(half * 6.0)
                .max(half * 1.5);
            let size = size * (0.45 + 0.55 * smoothstep(150.0, 600.0, map.road_far(p[0], p[2])));
            spray_puff(&mut spray, [p[0], p[1].max(water), p[2]], size);
        }
    }
    if let Some(top) = fall_top {
        let p = pts[n - 1];
        if top - p[1] > 12.0 {
            let size = ((top - p[1]) * 0.25)
                .clamp(5.0, 70.0)
                .min(half * 6.0)
                .max(half * 1.5);
            let size = size * (0.45 + 0.55 * smoothstep(150.0, 600.0, map.road_far(p[0], p[2])));
            spray_puff(&mut spray, [p[0], p[1].max(water), p[2]], size);
        }
    }
    (mesh, spray)
}

/// A few camera-facing cards anchored at `at`. `COLOR` holds phase and size over 128 m.
fn spray_puff(mesh: &mut MeshData, at: [f32; 3], size: f32) {
    for k in 0..5 {
        let phase = k as f32 / 5.0;
        let b = mesh.positions.len() as i32;
        for (u, v) in [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)] {
            mesh.positions.push(at);
            mesh.normals.push([0.0, 1.0, 0.0]);
            mesh.colors.push([phase, (size / 128.0).min(1.0), 0.0, 1.0]);
            mesh.uvs.push([u, v]);
        }
        mesh.indices.extend([b, b + 1, b + 2, b + 1, b + 3, b + 2]);
    }
}
