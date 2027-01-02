//! Slice finished road ribbons into ~128 m pieces and build distant far meshes.

use pp_course::Course;

use crate::road::TRAIL_CROSS;
use crate::road::gutter_cover::RoadGutterCoverage;
use crate::road::ribbon::ROAD_CROSS_SECTION;
use crate::road::runs::plan_road_runs_with_rings;
use crate::types::{CenterPoint, MeshData, PreparedRoadRun, RoadRunKind};

const SLICE_M: f64 = 128.0;
const TAIL_JOIN_M: f64 = 32.0;
const FAR_RING_M: f64 = 8.0;
const FAR_HEADING_RAD: f32 = 10.0_f32.to_radians();
const FAR_OUTER_DROP_M: f32 = 1.5;
const ROAD_STRIPS: usize = ROAD_CROSS_SECTION.len() - 1;
const TRAIL_STRIPS: usize = TRAIL_CROSS.len() - 1;
const ROAD_VERTS_PER_SEG: usize = ROAD_STRIPS * 6;
const TRAIL_VERTS_PER_SEG: usize = TRAIL_STRIPS * 6;

/// Plan main-road runs, slice them, and attach `far_mesh`. Branch roads stay whole.
#[must_use]
pub fn slice_road_runs(
    course: &Course,
    samples: &[CenterPoint],
    crossing_spans: &[(f64, f64)],
    gutters: &RoadGutterCoverage,
) -> Vec<PreparedRoadRun> {
    let planned = plan_road_runs_with_rings(course, samples, crossing_spans, gutters);
    let mut sliced = Vec::new();
    let mut index = 1usize;
    for (run, ring_samples) in planned {
        sliced.extend(slice_prepared_run(run, &ring_samples, &mut index));
    }
    sliced
}

fn is_trail_kind(kind: RoadRunKind) -> bool {
    matches!(
        kind,
        RoadRunKind::TrailGravel | RoadRunKind::TrailDirt | RoadRunKind::TrailPlank
    )
}

fn verts_per_seg(kind: RoadRunKind) -> usize {
    if is_trail_kind(kind) {
        TRAIL_VERTS_PER_SEG
    } else {
        ROAD_VERTS_PER_SEG
    }
}

fn cross_count(kind: RoadRunKind) -> usize {
    if is_trail_kind(kind) {
        TRAIL_CROSS.len()
    } else {
        ROAD_CROSS_SECTION.len()
    }
}

fn slice_prepared_run(
    run: PreparedRoadRun,
    ring_samples: &[CenterPoint],
    index: &mut usize,
) -> Vec<PreparedRoadRun> {
    let verts = verts_per_seg(run.kind);
    if ring_samples.len() < 2 || run.mesh.positions.len() < verts {
        let mut whole = run;
        whole.index = *index;
        *index += 1;
        whole.far_mesh = build_far_mesh(
            &whole.mesh,
            ring_samples,
            whole.kind,
            0,
            ring_samples.len().saturating_sub(1),
        );
        return vec![whole];
    }
    debug_assert_eq!(
        run.mesh.positions.len(),
        (ring_samples.len() - 1) * verts,
        "ring samples must match the finished ribbon"
    );
    let cuts = slice_cut_rings(ring_samples);
    let mut pieces = Vec::with_capacity(cuts.len().saturating_sub(1));
    for pair in cuts.windows(2) {
        let start_ring = pair[0];
        let end_ring = pair[1];
        let mesh = slice_mesh(&run.mesh, start_ring, end_ring, verts);
        let far_mesh = build_far_mesh(&run.mesh, ring_samples, run.kind, start_ring, end_ring);
        pieces.push(PreparedRoadRun {
            kind: run.kind,
            mesh,
            far_mesh,
            index: *index,
            is_branch: false,
            travel_start_m: ring_samples[start_ring].distance_m,
            travel_end_m: ring_samples[end_ring].distance_m,
        });
        *index += 1;
    }
    pieces
}

fn slice_cut_rings(ring_samples: &[CenterPoint]) -> Vec<usize> {
    let last = ring_samples.len() - 1;
    let start_m = ring_samples[0].distance_m;
    let end_m = ring_samples[last].distance_m;
    let mut cuts = vec![0usize];
    let mut target = start_m + SLICE_M;
    while target < end_m - 1.0e-9 {
        let nearest = nearest_ring(ring_samples, target, *cuts.last().expect("cuts start at 0"));
        if nearest > *cuts.last().expect("cuts") && nearest < last {
            cuts.push(nearest);
        }
        target += SLICE_M;
    }
    cuts.push(last);
    if cuts.len() >= 3 {
        let prev = cuts[cuts.len() - 2];
        if end_m - ring_samples[prev].distance_m < TAIL_JOIN_M {
            cuts.remove(cuts.len() - 2);
        }
    }
    cuts
}

fn nearest_ring(ring_samples: &[CenterPoint], target_m: f64, after: usize) -> usize {
    let mut best = after;
    let mut best_err = (ring_samples[after].distance_m - target_m).abs();
    for (index, sample) in ring_samples.iter().enumerate().skip(after + 1) {
        let err = (sample.distance_m - target_m).abs();
        if err < best_err {
            best = index;
            best_err = err;
        }
        if sample.distance_m > target_m && err > best_err {
            break;
        }
    }
    best
}

fn slice_mesh(
    mesh: &MeshData,
    start_ring: usize,
    end_ring: usize,
    verts_per_seg: usize,
) -> MeshData {
    let start = start_ring * verts_per_seg;
    let end = end_ring * verts_per_seg;
    MeshData {
        positions: mesh.positions[start..end].to_vec(),
        normals: copy_range(&mesh.normals, start, end),
        colors: copy_range(&mesh.colors, start, end),
        uvs: copy_range(&mesh.uvs, start, end),
        tangents: copy_range(&mesh.tangents, start * 4, end * 4),
        indices: Vec::new(),
    }
}

fn copy_range<T: Clone>(values: &[T], start: usize, end: usize) -> Vec<T> {
    if values.is_empty() {
        Vec::new()
    } else {
        values[start..end].to_vec()
    }
}

fn ring_vertex_index(
    ring: usize,
    point: usize,
    ring_count: usize,
    strips: usize,
    verts_per_seg: usize,
) -> usize {
    if ring + 1 < ring_count {
        let base = ring * verts_per_seg;
        if point < strips {
            base + point * 6
        } else {
            base + (strips - 1) * 6 + 2
        }
    } else {
        let base = (ring_count - 2) * verts_per_seg;
        if point < strips {
            base + point * 6 + 1
        } else {
            base + (strips - 1) * 6 + 4
        }
    }
}

struct RingVertex {
    position: [f32; 3],
    normal: [f32; 3],
    color: Option<[f32; 4]>,
    uv: [f32; 2],
    tangent: [f32; 4],
}

fn read_ring_vertex(mesh: &MeshData, index: usize) -> RingVertex {
    let tangent = if mesh.tangents.len() == mesh.positions.len() * 4 {
        [
            mesh.tangents[index * 4],
            mesh.tangents[index * 4 + 1],
            mesh.tangents[index * 4 + 2],
            mesh.tangents[index * 4 + 3],
        ]
    } else {
        [1.0, 0.0, 0.0, 1.0]
    };
    RingVertex {
        position: mesh.positions[index],
        normal: mesh.normals.get(index).copied().unwrap_or([0.0, 1.0, 0.0]),
        color: mesh.colors.get(index).copied(),
        uv: mesh.uvs.get(index).copied().unwrap_or([0.0, 0.0]),
        tangent,
    }
}

fn heading_delta_rad(a: [f32; 3], b: [f32; 3]) -> f32 {
    let ax = a[0];
    let az = a[2];
    let bx = b[0];
    let bz = b[2];
    let al = (ax * ax + az * az).sqrt().max(1.0e-8);
    let bl = (bx * bx + bz * bz).sqrt().max(1.0e-8);
    let dot = ((ax / al) * (bx / bl) + (az / al) * (bz / bl)).clamp(-1.0, 1.0);
    dot.acos()
}

fn far_ring_indices(
    ring_samples: &[CenterPoint],
    start_ring: usize,
    end_ring: usize,
) -> Vec<usize> {
    let mut kept = vec![start_ring];
    let mut last = start_ring;
    for ring in (start_ring + 1)..end_ring {
        let dist = ring_samples[ring].distance_m - ring_samples[last].distance_m;
        let turn = heading_delta_rad(ring_samples[last].tangent, ring_samples[ring].tangent);
        if dist >= FAR_RING_M || turn > FAR_HEADING_RAD {
            kept.push(ring);
            last = ring;
        }
    }
    if *kept.last().expect("start ring") != end_ring {
        kept.push(end_ring);
    }
    kept
}

fn far_cross_points(kind: RoadRunKind) -> (usize, usize, usize, usize) {
    if is_trail_kind(kind) {
        (0, 2, 6, 8)
    } else {
        (0, 2, 3, 5)
    }
}

fn build_far_mesh(
    mesh: &MeshData,
    ring_samples: &[CenterPoint],
    kind: RoadRunKind,
    start_ring: usize,
    end_ring: usize,
) -> MeshData {
    if ring_samples.len() < 2 || end_ring <= start_ring || mesh.positions.is_empty() {
        return MeshData::default();
    }
    let strips = if is_trail_kind(kind) {
        TRAIL_STRIPS
    } else {
        ROAD_STRIPS
    };
    let verts = verts_per_seg(kind);
    let points = cross_count(kind);
    let ring_count = ring_samples.len();
    let (outer_l, edge_l, edge_r, outer_r) = far_cross_points(kind);
    let rings = far_ring_indices(ring_samples, start_ring, end_ring);
    let mut far = MeshData::default();
    let has_colors = mesh.colors.len() == mesh.positions.len();
    for &ring in &rings {
        let mut verts_at = Vec::with_capacity(points);
        for point in 0..points {
            let idx = ring_vertex_index(ring, point, ring_count, strips, verts);
            verts_at.push(read_ring_vertex(mesh, idx));
        }
        let left_edge_y = verts_at[edge_l].position[1];
        let right_edge_y = verts_at[edge_r].position[1];
        let far_points = [
            dropped_outer(&verts_at[outer_l], left_edge_y),
            copy_vertex(&verts_at[edge_l]),
            copy_vertex(&verts_at[edge_r]),
            dropped_outer(&verts_at[outer_r], right_edge_y),
        ];
        for vertex in far_points {
            far.positions.push(vertex.position);
            far.normals.push(vertex.normal);
            far.uvs.push(vertex.uv);
            far.tangents.extend_from_slice(&vertex.tangent);
            if has_colors {
                far.colors
                    .push(vertex.color.unwrap_or([1.0, 1.0, 1.0, 1.0]));
            }
        }
    }
    let far_strips = 3usize;
    for ring in 0..rings.len() - 1 {
        let base = (ring * 4) as i32;
        let next = ((ring + 1) * 4) as i32;
        for col in 0..far_strips as i32 {
            far.indices
                .extend_from_slice(&[base + col, next + col, base + col + 1]);
            far.indices
                .extend_from_slice(&[next + col, next + col + 1, base + col + 1]);
        }
    }
    far
}

fn copy_vertex(vertex: &RingVertex) -> RingVertex {
    RingVertex {
        position: vertex.position,
        normal: vertex.normal,
        color: vertex.color,
        uv: vertex.uv,
        tangent: vertex.tangent,
    }
}

fn dropped_outer(vertex: &RingVertex, edge_y: f32) -> RingVertex {
    let mut dropped = copy_vertex(vertex);
    dropped.position[1] = edge_y - FAR_OUTER_DROP_M;
    dropped
}

#[cfg(test)]
#[path = "slices_tests.rs"]
mod slices_tests;
