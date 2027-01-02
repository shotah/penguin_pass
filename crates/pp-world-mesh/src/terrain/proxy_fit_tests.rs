use std::path::PathBuf;
use std::sync::Arc;
use std::sync::atomic::AtomicBool;

use pp_course::Course;
use pp_theme::Theme;
use pp_world::{Field, PlannedChunk, plan};
use rayon::prelude::*;

use super::{
    FIT_N, FIT_STEPS, ProxyFit, bake_proxy_fits, build_fitted_corridor_proxy_mesh, proxy_surface_y,
};
use crate::bake::prepare_closed_world_prefix;
use crate::course_theme::theme_for_course;
use crate::terrain::{closed_course_field, crossing_travel_spans, sample_centerline};

fn noop_landmarks(_: &Course, _: &mut Field, _: &Theme) -> Vec<pp_world::PlacedLandmark> {
    Vec::new()
}

fn prefix_ground(course: Course) -> crate::bake::ClosedPreparePrefix {
    let theme = theme_for_course(&course);
    prepare_closed_world_prefix(Arc::new(course), theme, false, noop_landmarks).expect("prefix")
}

fn bake_fits(prefix: &crate::bake::ClosedPreparePrefix) -> Vec<ProxyFit> {
    bake_proxy_fits(
        prefix.course.as_ref(),
        &prefix.field,
        &prefix.ground,
        prefix.trail,
        &AtomicBool::new(false),
    )
    .expect("proxy fits")
}

#[test]
fn shared_fitted_edges_match() {
    let prefix = prefix_ground(Course::lonely_road());
    let fits = bake_fits(&prefix);
    assert!(
        !fits.is_empty(),
        "lonely_road should fit some corridor chunks"
    );
    let by_coord: std::collections::HashMap<(i32, i32), &ProxyFit> =
        fits.iter().map(|fit| ((fit.cx, fit.cz), fit)).collect();
    let n = FIT_N;
    for fit in &fits {
        if let Some(east) = by_coord.get(&(fit.cx + 1, fit.cz)) {
            for iz in 0..n {
                let a = fit.heights[(iz * n + FIT_STEPS) as usize];
                let b = east.heights[(iz * n) as usize];
                assert!(
                    (a - b).abs() < 1.0e-4,
                    "east edge mismatch at ({}, {}) iz={iz}: {a} vs {b}",
                    fit.cx,
                    fit.cz
                );
            }
        }
        if let Some(north) = by_coord.get(&(fit.cx, fit.cz + 1)) {
            for ix in 0..n {
                let a = fit.heights[(FIT_STEPS * n + ix) as usize];
                let b = north.heights[ix as usize];
                assert!(
                    (a - b).abs() < 1.0e-4,
                    "north edge mismatch at ({}, {}) ix={ix}: {a} vs {b}",
                    fit.cx,
                    fit.cz
                );
            }
        }
    }
}

#[test]
fn synthetic_hill_over_road_is_lowered() {
    let json = r#"{
        "name": "HillRoad",
        "closed": false,
        "start": {"x": 64.0, "z": 64.0, "heading_rad": 0.0},
        "segments": [{"type": "line", "length_m": 80.0}],
        "grade": [{"type": "hold", "length_m": 80.0, "grade_pct": 0.0}]
    }"#;
    let course: Course = json.parse().expect("hill road");
    let theme = Theme::builtin();
    let samples = sample_centerline(&course);
    let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
    let mut field = closed_course_field(&course, &raw, &theme);
    field.set_branch_roads(&course);
    let mut ground = plan(&field);
    // Probe between 8 m vertices so the coarse triangle can bridge the cut.
    let mid = course.position_at(36.0);
    let drawn = mid[1] + 0.08;
    for chunk in &mut ground.chunks {
        raise_hill_beside_road(chunk, mid[0], mid[2], drawn + 3.0);
    }
    let before = proxy_surface_y(&field, &ground, &[], mid[0], mid[2]).expect("32 m surface");
    let fitted_before = {
        let fits_unlowered: Vec<ProxyFit> = ground
            .chunks
            .iter()
            .map(|chunk| ProxyFit {
                cx: chunk.cx,
                cz: chunk.cz,
                heights: sample_unfitted_8m(chunk),
                road_uvs: Vec::new(),
            })
            .collect();
        proxy_surface_y(&field, &ground, &fits_unlowered, mid[0], mid[2]).expect("8 m surface")
    };
    assert!(
        before > drawn || fitted_before > drawn,
        "synthetic hill should sit above the road before fitting (32 m {before}, 8 m {fitted_before} vs {drawn})"
    );
    let fits =
        bake_proxy_fits(&course, &field, &ground, false, &AtomicBool::new(false)).expect("fits");
    let after = proxy_surface_y(&field, &ground, &fits, mid[0], mid[2]).expect("fitted surface");
    assert!(
        after < drawn - 0.25,
        "fitted proxy should sit below the road ({after} vs drawn {drawn})"
    );
    let chunk = ground
        .chunks
        .iter()
        .find(|chunk| {
            let x0 = chunk.cx as f32 * 128.0;
            let z0 = chunk.cz as f32 * 128.0;
            mid[0] >= x0 && mid[0] <= x0 + 128.0 && mid[2] >= z0 && mid[2] <= z0 + 128.0
        })
        .expect("chunk under hill");
    let mesh = build_fitted_corridor_proxy_mesh(&field, chunk, &fits, &theme, false);
    assert_eq!(mesh.indices.len() / 3, 16 * 16 * 2 + 16 * 4 * 4);
}

fn raise_hill_beside_road(chunk: &mut PlannedChunk, road_x: f32, road_z: f32, hill_y: f32) {
    let n = chunk.steps + 1;
    let origin_x = chunk.cx as f32 * 128.0;
    let origin_z = chunk.cz as f32 * 128.0;
    for iz in 0..n {
        for ix in 0..n {
            let x = origin_x + ix as f32 * chunk.cell;
            let z = origin_z + iz as f32 * chunk.cell;
            let dx = x - road_x;
            let dz = z - road_z;
            let dist = (dx * dx + dz * dz).sqrt();
            if dist > 3.0 && dist < 20.0 {
                let idx = (iz * n + ix) as usize;
                chunk.heights[idx] = chunk.heights[idx].max(hill_y);
            }
        }
    }
}

fn sample_unfitted_8m(chunk: &PlannedChunk) -> Vec<f32> {
    let n = FIT_N;
    let origin_x = chunk.cx as f32 * 128.0;
    let origin_z = chunk.cz as f32 * 128.0;
    let mut heights = vec![0.0_f32; (n * n) as usize];
    for iz in 0..n {
        for ix in 0..n {
            let x = origin_x + ix as f32 * 8.0;
            let z = origin_z + iz as f32 * 8.0;
            heights[(iz * n + ix) as usize] = interpolate_for_test(chunk, x, z);
        }
    }
    heights
}

fn interpolate_for_test(chunk: &PlannedChunk, x: f32, z: f32) -> f32 {
    let origin_x = chunk.cx as f32 * 128.0;
    let origin_z = chunk.cz as f32 * 128.0;
    let lx = ((x - origin_x) / chunk.cell).clamp(0.0, chunk.steps as f32);
    let lz = ((z - origin_z) / chunk.cell).clamp(0.0, chunk.steps as f32);
    let ix = lx.floor() as i32;
    let iz = lz.floor() as i32;
    let n = chunk.steps + 1;
    let ix1 = (ix + 1).min(chunk.steps);
    let iz1 = (iz + 1).min(chunk.steps);
    let tx = lx - ix as f32;
    let tz = lz - iz as f32;
    let h = |x: i32, z: i32| chunk.heights[(z * n + x) as usize];
    let h00 = h(ix, iz);
    let h10 = h(ix1, iz);
    let h01 = h(ix, iz1);
    let h11 = h(ix1, iz1);
    h00 + (h10 - h00) * tx + (h01 - h00) * tz + (h00 - h10 - h01 + h11) * tx * tz
}

fn routes_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../godot/routes")
}

fn load_builtin_non_trough() -> Vec<(String, Course)> {
    let mut courses = Vec::new();
    let mut entries: Vec<_> = std::fs::read_dir(routes_dir())
        .expect("godot/routes")
        .filter_map(|entry| entry.ok())
        .collect();
    entries.sort_by_key(|entry| entry.file_name());
    for entry in entries {
        let route = entry.path().join("route.json");
        if !route.is_file() {
            continue;
        }
        let json = std::fs::read_to_string(&route).expect("route json");
        let course: Course = json.parse().expect("parse route");
        if course.trough().is_some() {
            continue;
        }
        let id = entry.file_name().to_string_lossy().into_owned();
        courses.push((id, course));
    }
    courses
}

fn centre_below_road_pct(course: &Course) -> (f64, usize) {
    let theme = theme_for_course(course);
    let prefix =
        prepare_closed_world_prefix(Arc::new(course.clone()), theme, false, noop_landmarks)
            .expect("prefix");
    let fits = bake_fits(&prefix);
    let spans = crossing_travel_spans(prefix.course.as_ref());
    let length = prefix.course.length_m();
    let mut distance = 0.0;
    let mut total = 0usize;
    let mut below = 0usize;
    while distance < length {
        let skip = prefix.course.gallery_at(distance).is_some()
            || spans
                .iter()
                .any(|&(start, end)| distance >= start && distance <= end);
        if !skip {
            let pos = prefix.course.position_at(distance);
            let mut drawn = pos[1] + 0.08;
            if prefix.trail {
                drawn -= pp_ground::ROAD_BED_CLEARANCE_M;
            }
            if let Some(surface) =
                proxy_surface_y(&prefix.field, &prefix.ground, &fits, pos[0], pos[2])
            {
                total += 1;
                if surface < drawn {
                    below += 1;
                }
            }
        }
        distance += 2.0;
    }
    let pct = if total == 0 {
        100.0
    } else {
        100.0 * below as f64 / total as f64
    };
    (pct, fits.len())
}

fn assert_courses_below_road() {
    let courses = load_builtin_non_trough();
    assert!(!courses.is_empty(), "expected built-in non-trough courses");
    let results: Vec<(String, f64, usize)> = courses
        .par_iter()
        .map(|(id, course)| {
            let (pct, fitted) = centre_below_road_pct(course);
            (id.clone(), pct, fitted)
        })
        .collect();
    let mut failed = Vec::new();
    for (id, pct, fitted) in &results {
        if *pct < 99.0 {
            failed.push(format!("{id} {pct:.2}% fitted={fitted}"));
        }
    }
    assert!(
        failed.is_empty(),
        "proxy surface must sit below the road at >= 99% of centre samples: {failed:?}"
    );
}

#[test]
fn builtin_proxy_surface_below_road() {
    assert_courses_below_road();
}
