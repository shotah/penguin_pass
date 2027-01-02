//! Scatter planning without Godot handles.

use std::collections::HashMap;

use pp_course::{Course, RoadFurniture, ZoneEnclosure};
use pp_scatter::{
    Ground, ScatterEnclosure, VISTA_DEFAULT_RADIUS_M, VISTA_MIN_ELEVATION_M, VISTA_MIN_TURN_RAD,
    VistaWindow, ZoneScatterRule, instance_hash, keeps_vista_open, keeps_zone_scatter,
    plan_chunk as scatter_plan_chunk,
};
use pp_theme::{ScatterLayer, Theme};
use pp_world::{Field, PlacedLandmark, ScatterSite, keeps_scatter};

const ZONE_CELL_M: f32 = 128.0;
const ZONE_MAX_RANGE_M: f32 = 135.0;
/// No automatic scatter within this lateral distance of the centreline in `paved-street` zones.
const PAVED_STREET_SCATTER_CLEAR_M: f32 = 30.0;
pub(crate) const PAVED_STREET_SAMPLE_STEP_M: f64 = 4.0;

/// Precomputed outside-of-bend vista windows and authored zone scatter rules for a course.
#[derive(Clone, Copy, Debug)]
struct GalleryScatterDot {
    x: f32,
    z: f32,
}

#[derive(Clone, Copy, Debug)]
struct PavedStreetSegment {
    ax: f32,
    az: f32,
    bx: f32,
    bz: f32,
}

#[derive(Clone, Debug, Default)]
pub struct CourseScatterRules {
    vistas: Vec<VistaWindow>,
    zone_samples: Vec<ZoneScatterRule>,
    zone_cells: HashMap<(i32, i32), Vec<usize>>,
    gallery_dots: Vec<GalleryScatterDot>,
    paved_street_cells: HashMap<(i32, i32), Vec<PavedStreetSegment>>,
}

impl CourseScatterRules {
    /// Extract deterministic vista windows and zone scatter samples from `course`.
    #[must_use]
    pub fn from_course(course: &Course) -> Self {
        let vistas = vista_windows_for_course(course);
        let mut zone_samples = Vec::new();
        let mut zone_cells: HashMap<(i32, i32), Vec<usize>> = HashMap::new();
        let length = course.length_m();
        if length > 0.0 && !course.zones().is_empty() {
            let step = 16.0_f64;
            let mut d = 0.0;
            while d < length {
                if let Some(zone) = course.zone_at(d) {
                    let pos = course.position_at(d);
                    let tangent = course.tangent_at(d);
                    let mut right_x = -tangent[2];
                    let mut right_z = tangent[0];
                    let span = right_x.hypot(right_z);
                    if span > 1.0e-4 {
                        right_x /= span;
                        right_z /= span;
                    } else {
                        right_x = 1.0;
                        right_z = 0.0;
                    }
                    let idx = zone_samples.len();
                    let sample = ZoneScatterRule {
                        x: pos[0],
                        z: pos[2],
                        right_x,
                        right_z,
                        enclosure: to_scatter_enclosure(zone.enclosure),
                        scatter_density: zone.scatter_density,
                    };
                    let key = (zone_cell_of(sample.x), zone_cell_of(sample.z));
                    zone_cells.entry(key).or_default().push(idx);
                    zone_samples.push(sample);
                }
                d += step;
            }
        }
        let mut paved_street_cells: HashMap<(i32, i32), Vec<PavedStreetSegment>> = HashMap::new();
        if length > 0.0 {
            let mut polyline: Vec<[f32; 2]> = Vec::new();
            let mut d = 0.0;
            while d < length {
                let in_paved = course
                    .zone_at(d)
                    .is_some_and(|zone| zone.furniture == RoadFurniture::PavedStreet);
                if in_paved {
                    let pos = course.position_at(d);
                    polyline.push([pos[0], pos[2]]);
                } else {
                    flush_paved_street_polyline(&mut polyline, &mut paved_street_cells);
                }
                d += PAVED_STREET_SAMPLE_STEP_M;
            }
            flush_paved_street_polyline(&mut polyline, &mut paved_street_cells);
        }
        let mut gallery_dots = Vec::new();
        for gallery in course.galleries() {
            let mut d = gallery.start_m - 6.0;
            let end = gallery.start_m + gallery.length_m + 6.0;
            while d <= end {
                let pos = course.position_at(d);
                gallery_dots.push(GalleryScatterDot {
                    x: pos[0],
                    z: pos[2],
                });
                d += 4.0;
            }
        }
        Self {
            vistas,
            zone_samples,
            zone_cells,
            gallery_dots,
            paved_street_cells,
        }
    }

    fn vistas_for_chunk(&self, cx: i32, cz: i32) -> Vec<VistaWindow> {
        if self.vistas.is_empty() {
            return Vec::new();
        }
        let center_x = (cx as f32 + 0.5) * CHUNK_M;
        let center_z = (cz as f32 + 0.5) * CHUNK_M;
        // Half-diagonal of a 128 m chunk is ~90.5 m.
        let chunk_pad = CHUNK_M * 0.75;
        self.vistas
            .iter()
            .copied()
            .filter(|vista| {
                let limit = vista.radius_m + chunk_pad;
                let dx = vista.x - center_x;
                let dz = vista.z - center_z;
                dx * dx + dz * dz <= limit * limit
            })
            .collect()
    }

    fn zone_at_world(&self, x: f32, z: f32) -> Option<(f32, ScatterEnclosure, f32)> {
        if self.zone_samples.is_empty() {
            return None;
        }
        let gx = zone_cell_of(x);
        let gz = zone_cell_of(z);
        let mut best_dist2 = ZONE_MAX_RANGE_M * ZONE_MAX_RANGE_M;
        let mut best: Option<&ZoneScatterRule> = None;
        for ox in -1..=1 {
            for oz in -1..=1 {
                let Some(indices) = self.zone_cells.get(&(gx + ox, gz + oz)) else {
                    continue;
                };
                for &idx in indices {
                    let sample = &self.zone_samples[idx];
                    let dx = x - sample.x;
                    let dz = z - sample.z;
                    let d2 = dx * dx + dz * dz;
                    if d2 < best_dist2 {
                        best_dist2 = d2;
                        best = Some(sample);
                    }
                }
            }
        }
        let sample = best?;
        let side_signed_m = (x - sample.x) * sample.right_x + (z - sample.z) * sample.right_z;
        Some((side_signed_m, sample.enclosure, sample.scatter_density))
    }

    fn has_zones(&self) -> bool {
        !self.zone_samples.is_empty() || !self.paved_street_cells.is_empty()
    }

    fn keeps(&self, kind: &str, x: f32, z: f32, chunk_vistas: &[VistaWindow]) -> bool {
        if !self.paved_street_cells.is_empty() {
            let clear_sq = PAVED_STREET_SCATTER_CLEAR_M * PAVED_STREET_SCATTER_CLEAR_M;
            if min_paved_street_distance_sq(x, z, &self.paved_street_cells) < clear_sq {
                return false;
            }
        }
        if !self.gallery_dots.is_empty()
            && (kind == "tree"
                || kind == "rock"
                || kind == "bush"
                || kind == "post"
                || kind == "clutter")
        {
            let limit_sq = 11.0_f32 * 11.0_f32;
            for dot in &self.gallery_dots {
                let dx = x - dot.x;
                let dz = z - dot.z;
                if dx * dx + dz * dz <= limit_sq {
                    return false;
                }
            }
        }
        if !self.zone_samples.is_empty()
            && let Some((side_signed_m, enclosure, scatter_density)) = self.zone_at_world(x, z)
        {
            if !keeps_zone_scatter(kind, x, z, side_signed_m, enclosure, scatter_density) {
                return false;
            }
            if enclosure == ScatterEnclosure::ForestTunnel {
                return true;
            }
        }
        if chunk_vistas.is_empty() {
            return true;
        }
        keeps_vista_open(kind, x, z, chunk_vistas)
    }

    #[cfg(test)]
    pub(crate) fn test_keeps(&self, kind: &str, x: f32, z: f32) -> bool {
        self.keeps(kind, x, z, &[])
    }

    #[cfg(test)]
    pub(crate) fn has_paved_street_clearance(&self) -> bool {
        !self.paved_street_cells.is_empty()
    }
}

fn zone_cell_of(coord: f32) -> i32 {
    (coord / ZONE_CELL_M).floor() as i32
}

fn flush_paved_street_polyline(
    polyline: &mut Vec<[f32; 2]>,
    cells: &mut HashMap<(i32, i32), Vec<PavedStreetSegment>>,
) {
    if polyline.len() < 2 {
        polyline.clear();
        return;
    }
    for window in polyline.windows(2) {
        let [ax, az] = window[0];
        let [bx, bz] = window[1];
        insert_paved_street_segment(cells, ax, az, bx, bz);
    }
    polyline.clear();
}

fn insert_paved_street_segment(
    cells: &mut HashMap<(i32, i32), Vec<PavedStreetSegment>>,
    ax: f32,
    az: f32,
    bx: f32,
    bz: f32,
) {
    let seg = PavedStreetSegment { ax, az, bx, bz };
    let reach = PAVED_STREET_SCATTER_CLEAR_M;
    let min_x = ax.min(bx) - reach;
    let max_x = ax.max(bx) + reach;
    let min_z = az.min(bz) - reach;
    let max_z = az.max(bz) + reach;
    let gx0 = zone_cell_of(min_x);
    let gx1 = zone_cell_of(max_x);
    let gz0 = zone_cell_of(min_z);
    let gz1 = zone_cell_of(max_z);
    for gx in gx0..=gx1 {
        for gz in gz0..=gz1 {
            cells.entry((gx, gz)).or_default().push(seg);
        }
    }
}

fn min_paved_street_distance_sq(
    x: f32,
    z: f32,
    cells: &HashMap<(i32, i32), Vec<PavedStreetSegment>>,
) -> f32 {
    let reach = PAVED_STREET_SCATTER_CLEAR_M;
    let gx0 = zone_cell_of(x - reach);
    let gx1 = zone_cell_of(x + reach);
    let gz0 = zone_cell_of(z - reach);
    let gz1 = zone_cell_of(z + reach);
    let mut best = f32::INFINITY;
    for gx in gx0..=gx1 {
        for gz in gz0..=gz1 {
            let Some(segments) = cells.get(&(gx, gz)) else {
                continue;
            };
            for seg in segments {
                let d2 = point_segment_distance_sq(x, z, seg.ax, seg.az, seg.bx, seg.bz);
                if d2 < best {
                    best = d2;
                }
            }
        }
    }
    best
}

#[cfg(test)]
pub(crate) fn point_segment_distance(px: f32, pz: f32, ax: f32, az: f32, bx: f32, bz: f32) -> f32 {
    point_segment_distance_sq(px, pz, ax, az, bx, bz).sqrt()
}

fn point_segment_distance_sq(px: f32, pz: f32, ax: f32, az: f32, bx: f32, bz: f32) -> f32 {
    let abx = bx - ax;
    let abz = bz - az;
    let len_sq = abx * abx + abz * abz;
    if len_sq < 1.0e-8 {
        let dx = px - ax;
        let dz = pz - az;
        return dx * dx + dz * dz;
    }
    let t = ((px - ax) * abx + (pz - az) * abz) / len_sq;
    let t = t.clamp(0.0, 1.0);
    let cx = ax + abx * t;
    let cz = az + abz * t;
    let dx = px - cx;
    let dz = pz - cz;
    dx * dx + dz * dz
}

fn to_scatter_enclosure(enclosure: ZoneEnclosure) -> ScatterEnclosure {
    match enclosure {
        ZoneEnclosure::Open => ScatterEnclosure::Open,
        ZoneEnclosure::ForestTunnel => ScatterEnclosure::ForestTunnel,
        ZoneEnclosure::CanyonCut => ScatterEnclosure::CanyonCut,
        ZoneEnclosure::OpenLeft => ScatterEnclosure::OpenLeft,
        ZoneEnclosure::OpenRight => ScatterEnclosure::OpenRight,
        ZoneEnclosure::VillageLane => ScatterEnclosure::VillageLane,
    }
}

fn vista_windows_for_course(course: &Course) -> Vec<VistaWindow> {
    let length = course.length_m();
    if length < 120.0 {
        return Vec::new();
    }
    let closed = course.is_closed();
    let step = 20.0_f64;
    let half_window = 50.0_f64;
    let min_gap_m = 35.0_f64;
    let mut vistas = Vec::new();
    let mut last_d = -min_gap_m;
    let mut d = 0.0;
    while d < length {
        if course.elevation_at(d) >= VISTA_MIN_ELEVATION_M && d - last_d >= min_gap_m {
            let d_before = if closed {
                (d - half_window).rem_euclid(length)
            } else {
                (d - half_window).max(0.0)
            };
            let d_after = if closed {
                (d + half_window).rem_euclid(length)
            } else {
                (d + half_window).min(length)
            };
            let before = course.tangent_at(d_before);
            let after = course.tangent_at(d_after);
            let cross = before[0] * after[2] - before[2] * after[0];
            let dot = before[0] * after[0] + before[2] * after[2];
            let turn = cross.atan2(dot);
            if turn.abs() >= VISTA_MIN_TURN_RAD {
                let pos = course.position_at(d);
                let tan = course.tangent_at(d);
                let right_x = -tan[2];
                let right_z = tan[0];
                let span = right_x.hypot(right_z);
                if span > 1.0e-4 {
                    let outside = if turn >= 0.0 { -1.0 } else { 1.0 };
                    vistas.push(VistaWindow {
                        x: pos[0],
                        z: pos[2],
                        out_x: (right_x / span) * outside,
                        out_z: (right_z / span) * outside,
                        radius_m: VISTA_DEFAULT_RADIUS_M,
                    });
                    last_d = d;
                }
            }
        }
        d += step;
    }
    vistas
}

/// One placed prop. Coordinates are meters.
#[derive(Clone, Copy)]
pub struct Instance {
    /// World position `[x, y, z]` metres.
    pub position: [f32; 3],
    /// Radians around Y, then a small pitch if the layer asks for it.
    pub yaw: f32,
    /// Uniform scale.
    pub scale: f32,
    /// Ground slope at `position` (0 is flat, 1 is vertical).
    pub slope: f32,
}

/// Counts and a checksum of every accepted instance.
#[derive(Clone, Debug)]
pub struct ScatterReport {
    /// Instances actually placed.
    pub count: i32,
    /// Order-independent mix of positions.
    pub checksum: i64,
    /// Instances that landed inside the road keep-out. Must stay zero.
    pub violations: i32,
}

/// Plan every chunk again and checksum it. Used to prove the seed is stable.
pub fn recompute_checksum(
    course: &Course,
    field: &Field,
    theme: &Theme,
    placed: &[PlacedLandmark],
    trail: bool,
) -> (i32, i64, i32) {
    use rayon::prelude::*;
    use std::sync::atomic::{AtomicI32, AtomicI64, Ordering};

    let sites = scatter_sites(placed);
    let rules = CourseScatterRules::from_course(course);
    let count = AtomicI32::new(0);
    let checksum = AtomicI64::new(0);
    let violations = AtomicI32::new(0);
    for layer in scatter_layers(theme, trail) {
        let mut coords = Vec::new();
        visit_chunks(field, layer.max_road_m, |cx, cz| {
            coords.push((cx, cz));
        });
        coords.par_iter().for_each(|&(cx, cz)| {
            let mut local_count = 0_i32;
            let mut local_checksum = 0_i64;
            let mut local_violations = 0_i32;
            for instance in plan_chunk(field, theme, &layer, cx, cz, &sites, Some(&rules)) {
                local_count += 1;
                local_checksum =
                    local_checksum.wrapping_add(instance_hash_layer(&layer, &instance));
                if field.road(instance.position[0], instance.position[2]).0 < layer.min_road_m {
                    local_violations += 1;
                }
            }
            if local_count > 0 {
                count.fetch_add(local_count, Ordering::Relaxed);
                checksum.fetch_add(local_checksum, Ordering::Relaxed);
            }
            if local_violations > 0 {
                violations.fetch_add(local_violations, Ordering::Relaxed);
            }
        });
    }
    (
        count.load(Ordering::Relaxed),
        checksum.load(Ordering::Relaxed),
        violations.load(Ordering::Relaxed),
    )
}

/// Theme layers, plus grass tufts on the shoulders of a trail.
///
/// Roads keep the 5 m keep-out. A trail adds a second grass layer from just
/// outside the tyre line out past the banks, so the verge is real tufts.
pub fn scatter_layers(theme: &Theme, trail: bool) -> Vec<ScatterLayer> {
    let mut layers = theme.scatter.clone();
    if trail {
        let shoulders: Vec<ScatterLayer> =
            theme.scatter.iter().filter_map(shoulder_grass).collect();
        layers.extend(shoulders);
    }
    layers
}

fn shoulder_grass(layer: &ScatterLayer) -> Option<ScatterLayer> {
    if layer.kind != "grass" {
        return None;
    }
    let mut tuft = layer.clone();
    tuft.min_road_m = 1.2;
    tuft.max_road_m = 2.4;
    tuft.density_per_ha = 900.0;
    tuft.scale = [0.22, 0.42];
    tuft.cluster = 0.22;
    tuft.seed = layer.seed.wrapping_add(91);
    tuft.visibility_m = 40.0;
    Some(tuft)
}

pub fn scatter_sites(placed: &[PlacedLandmark]) -> Vec<ScatterSite> {
    placed
        .iter()
        .map(|site| ScatterSite {
            x: site.x,
            z: site.z,
            footprint_m: site.footprint_m,
            reveal_x: site.reveal_x,
            reveal_z: site.reveal_z,
        })
        .collect()
}

/// Field, theme, and landmark keep-outs for one chunk scatter pass.
pub struct ChunkScatterPlan<'a> {
    pub field: &'a Field,
    pub theme: &'a Theme,
    pub sites: &'a [ScatterSite],
}

pub fn visit_chunks_public<F: FnMut(i32, i32)>(field: &Field, max_road_m: f32, mut visit: F) {
    visit_chunks(field, max_road_m, &mut visit);
}

const CORRIDOR_SCATTER_MAX_M: f32 = 260.0;
const FAR_SCATTER_MAX_M: f32 = 640.0;

fn visit_chunks(field: &Field, max_road_m: f32, mut visit: impl FnMut(i32, i32)) {
    let reach = max_road_m.min(FAR_SCATTER_MAX_M);
    let limit = reach + CHUNK_M;
    if reach <= CORRIDOR_SCATTER_MAX_M {
        field.each_corridor_chunk(|cx, cz| {
            let x = (cx as f32 + 0.5) * CHUNK_M;
            let z = (cz as f32 + 0.5) * CHUNK_M;
            if field.road(x, z).0 > limit {
                return;
            }
            visit(cx, cz);
        });
        return;
    }
    let (min_x, max_x, min_z, max_z) = field.spans();
    let cx0 = ((min_x - limit) / CHUNK_M).floor() as i32;
    let cx1 = ((max_x + limit) / CHUNK_M).floor() as i32;
    let cz0 = ((min_z - limit) / CHUNK_M).floor() as i32;
    let cz1 = ((max_z + limit) / CHUNK_M).floor() as i32;
    for cz in cz0..=cz1 {
        for cx in cx0..=cx1 {
            let x = (cx as f32 + 0.5) * CHUNK_M;
            let z = (cz as f32 + 0.5) * CHUNK_M;
            if field.road(x, z).0 <= limit {
                visit(cx, cz);
            }
        }
    }
}

const CHUNK_M: f32 = 128.0;

/// Minimum dry-bank clearance above a course's flat valley water table before
/// terrestrial scatter (trees, bushes, grass, flowers, rocks, crops, posts,
/// clutter) may spawn.
const WATER_TABLE_DRY_MARGIN_M: f32 = 0.45;

fn is_terrestrial_scatter(kind: &str) -> bool {
    matches!(
        kind,
        "tree" | "bush" | "grass" | "flower" | "rock" | "wheat" | "cactus" | "post" | "clutter"
    )
}

/// Instances for one layer in one chunk. Depends only on that chunk's coordinates.
pub fn plan_chunk(
    field: &Field,
    theme: &Theme,
    layer: &ScatterLayer,
    cx: i32,
    cz: i32,
    sites: &[ScatterSite],
    rules: Option<&CourseScatterRules>,
) -> Vec<Instance> {
    let chunk_vistas = if layer.kind == "tree" {
        rules.map_or_else(Vec::new, |r| r.vistas_for_chunk(cx, cz))
    } else {
        Vec::new()
    };
    let active_rules = rules.filter(|r| r.has_zones() || !chunk_vistas.is_empty());
    let span = layer.max_road_m - layer.min_road_m;
    let outer_limit = if layer.kind == "tree" && span > 30.0 {
        layer.max_road_m + span * 0.18 + 1.0
    } else {
        layer.max_road_m + 1.0
    };
    let water_dry_floor_y = is_terrestrial_scatter(&layer.kind)
        .then(|| {
            field
                .water_table_y()
                .map(|wy| wy + WATER_TABLE_DRY_MARGIN_M)
        })
        .flatten();
    scatter_plan_chunk(theme.seed, layer, cx, cz, |x, z| {
        let road_m = field.road(x, z).0;
        if road_m < layer.min_road_m || road_m > outer_limit {
            return Ground {
                road_m,
                height: 0.0,
                slope: 0.0,
            };
        }
        let height = field.height(x, z);
        if height < layer.altitude[0] || height > layer.altitude[1] {
            return Ground {
                road_m,
                height,
                slope: 0.0,
            };
        }
        if water_dry_floor_y.is_some_and(|floor_y| height <= floor_y) {
            return Ground {
                road_m,
                height: layer.altitude[0] - 1.0,
                slope: f32::INFINITY,
            };
        }
        Ground {
            road_m,
            height,
            slope: slope_at(field, x, z),
        }
    })
    .into_iter()
    .filter(|placed| {
        keeps_scatter(&layer.kind, placed.x, placed.z, sites)
            && keep_out_of_river(field, &layer.kind, placed.x, placed.y, placed.z)
            && keep_outer_tree(layer, field, placed.x, placed.z)
            && active_rules.is_none_or(|r| r.keeps(&layer.kind, placed.x, placed.z, &chunk_vistas))
    })
    .filter(|placed| {
        field.trough().is_none_or(|ground| {
            crate::trough::keeps_scatter(ground, layer, placed.x, placed.y, placed.z, placed.slope)
        })
    })
    .map(|placed| Instance {
        position: [
            placed.x,
            field.trough().map_or(placed.y, |ground| {
                crate::trough::drawn_y(field, ground, placed.x, placed.z)
            }),
            placed.z,
        ],
        yaw: placed.yaw,
        scale: placed.scale,
        slope: placed.slope,
    })
    .collect()
}

/// Reject terrestrial scatter inside carved rivers or at/below the valley water table.
fn keep_out_of_river(field: &Field, kind: &str, x: f32, y: f32, z: f32) -> bool {
    if !is_terrestrial_scatter(kind) {
        return true;
    }
    if field.is_in_river(x, z, 0.8) {
        return false;
    }
    if field
        .water_table_y()
        .is_some_and(|wy| y <= wy + WATER_TABLE_DRY_MARGIN_M)
    {
        return false;
    }
    true
}

/// Full density near the road. Past 120 m, keep about three fifths of near-road
/// individual tree layers so the outer hillside stays a forest without a solid
/// wall of trunks. Distant clump layers (`min_road_m >= 80 m`) are already
/// density-calibrated for far hillsides and skip this extra 120 m cutoff.
fn keep_outer_tree(layer: &ScatterLayer, field: &Field, x: f32, z: f32) -> bool {
    if layer.kind != "tree" || layer.min_road_m >= 80.0 {
        return true;
    }
    if field.road(x, z).0 < 120.0 {
        return true;
    }
    let bits = x.to_bits().wrapping_mul(0x9E37_79B1).rotate_left(11) ^ z.to_bits();
    bits % 5 < 3
}

pub fn variant_index(instance: &Instance, count: usize) -> usize {
    pp_scatter::variant_index(instance.position[0], instance.position[2], count)
}

fn slope_at(field: &Field, x: f32, z: f32) -> f32 {
    let step = 2.0;
    let dx = field.height(x + step, z) - field.height(x - step, z);
    let dz = field.height(x, z + step) - field.height(x, z - step);
    ((dx * dx + dz * dz).sqrt() / (2.0 * step)).min(2.0)
}

pub(crate) fn instance_hash_layer(layer: &ScatterLayer, instance: &Instance) -> i64 {
    instance_hash(
        &layer.kind,
        instance.position[0],
        instance.position[1],
        instance.position[2],
    )
}

mod crowds;
pub use crowds::*;
mod guard_rails;
pub use guard_rails::*;

#[cfg(test)]
#[path = "tests.rs"]
mod scenery_tests;
