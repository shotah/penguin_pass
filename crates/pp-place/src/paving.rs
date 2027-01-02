//! Walkable tops of modular landmark paving slabs for crowd sole height.

use std::collections::HashMap;

/// One spawned paving mesh instance in world space.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct PavingSlab {
    id: &'static str,
    origin: [f32; 3],
    yaw: f32,
    scale: f32,
}

impl PavingSlab {
    /// Builds a slab from a manifest id and the world transform used at spawn time.
    #[must_use]
    pub fn from_manifest(id: &str, origin: [f32; 3], yaw: f32, scale: f32) -> Option<Self> {
        let id = match id {
            "pp_sidewalk_slab" => "pp_sidewalk_slab",
            "pp_plaza_slab" => "pp_plaza_slab",
            "pp_coast_quay_deck" => "pp_coast_quay_deck",
            "pp_jungle_ruin_plaza" => "pp_jungle_ruin_plaza",
            _ => return None,
        };
        Some(Self {
            id,
            origin,
            yaw,
            scale,
        })
    }

    /// Highest walkable top at world horizontal `(wx, wz)`, if the point lies on this slab.
    #[must_use]
    pub fn top_y_at(&self, wx: f32, wz: f32) -> Option<f32> {
        let (lx, lz) = world_to_slab_local_xz(self.origin, self.yaw, self.scale, wx, wz);
        let local_top = walkable_top_local_y(self.id, lx, lz)?;
        Some(self.origin[1] + local_top * self.scale)
    }
}

/// World XZ bounds for cheap rejection in paving lookups.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct StreetPavingBounds {
    /// Minimum east.
    pub min_x: f32,
    /// Maximum east.
    pub max_x: f32,
    /// Minimum north.
    pub min_z: f32,
    /// Maximum north.
    pub max_z: f32,
}

impl Default for StreetPavingBounds {
    fn default() -> Self {
        Self {
            min_x: f32::INFINITY,
            max_x: f32::NEG_INFINITY,
            min_z: f32::INFINITY,
            max_z: f32::NEG_INFINITY,
        }
    }
}

impl StreetPavingBounds {
    /// Expand this bound to include `(x, z)`.
    pub(crate) fn absorb(&mut self, x: f32, z: f32) {
        self.min_x = self.min_x.min(x);
        self.max_x = self.max_x.max(x);
        self.min_z = self.min_z.min(z);
        self.max_z = self.max_z.max(z);
    }

    /// Whether horizontal `(wx, wz)` lies inside this axis-aligned bound.
    #[must_use]
    pub fn contains_xz(&self, wx: f32, wz: f32) -> bool {
        self.min_x.is_finite()
            && wx >= self.min_x
            && wx <= self.max_x
            && wz >= self.min_z
            && wz <= self.max_z
    }
}

/// One vertex in a resolved street paving band.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct StreetPavingVertex {
    /// World position `[x, top_y, z]`.
    pub position: [f32; 3],
    /// Authored `along`, metres.
    pub along: f32,
    /// Authored `out`, metres.
    pub out: f32,
    /// Distance to the nearer of the inner and outer band edges, metres.
    pub edge_dist_m: f32,
    /// Row lift over [`StreetPavingResolvedBand::lift`] (1.0 when not ramped).
    pub lift_fraction: f32,
}

/// One continuous paved band ready for meshing.
#[derive(Clone, Debug, PartialEq)]
pub struct StreetPavingResolvedBand {
    /// Manifest texture id.
    pub surface: String,
    /// RGB multiplier.
    pub tint: [f32; 3],
    /// Deck lift above the road.
    pub lift: f32,
    /// Road-side `out` used for this band.
    pub inner: f32,
    /// Vertices per cross-section row (fixed for the whole band).
    pub column_count: usize,
    /// World XZ bounds of every vertex in this band.
    pub bounds: StreetPavingBounds,
    /// Cross-section rows along the band (oldest to newest `along`).
    pub rows: Vec<Vec<StreetPavingVertex>>,
}

impl StreetPavingResolvedBand {
    fn top_y_at(&self, wx: f32, wz: f32) -> Option<f32> {
        if !self.bounds.contains_xz(wx, wz) {
            return None;
        }
        let mut best: Option<f32> = None;
        for window in self.rows.windows(2) {
            let prev = &window[0];
            let row = &window[1];
            let cols = self.column_count.min(prev.len()).min(row.len());
            if cols < 2 {
                continue;
            }
            for index in 0..cols - 1 {
                let a = prev[index].position;
                let b = prev[index + 1].position;
                let c = row[index + 1].position;
                let d = row[index].position;
                if let Some(top) = quad_top_y_at_xz([a, b, c, d], wx, wz) {
                    best = Some(best.map_or(top, |prev_y| prev_y.max(top)));
                }
            }
        }
        best
    }
}

/// Resolved road-following paving from a `street` kit op.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct StreetPavingGrid {
    bands: Vec<StreetPavingResolvedBand>,
}

impl StreetPavingGrid {
    /// Resolved bands for mesh baking.
    #[must_use]
    pub fn bands(&self) -> &[StreetPavingResolvedBand] {
        &self.bands
    }

    /// Append one resolved band.
    pub fn push_band(&mut self, band: StreetPavingResolvedBand) {
        self.bands.push(band);
    }

    /// Highest walkable top over `(wx, wz)`.
    #[must_use]
    pub fn top_y_at(&self, wx: f32, wz: f32) -> Option<f32> {
        let mut best: Option<f32> = None;
        for band in &self.bands {
            if let Some(top) = band.top_y_at(wx, wz) {
                best = Some(best.map_or(top, |prev| prev.max(top)));
            }
        }
        best
    }
}

/// Bilinear height over a convex quad in XZ (`a`–`d` in winding order).
#[must_use]
pub fn quad_top_y_at_xz(corners: [[f32; 3]; 4], wx: f32, wz: f32) -> Option<f32> {
    let [a, b, c, d] = corners;
    triangle_top_y_at_xz(a, b, c, wx, wz).or_else(|| triangle_top_y_at_xz(a, c, d, wx, wz))
}

fn triangle_top_y_at_xz(v0: [f32; 3], v1: [f32; 3], v2: [f32; 3], wx: f32, wz: f32) -> Option<f32> {
    let det = (v1[2] - v2[2]) * (v0[0] - v2[0]) + (v2[0] - v1[0]) * (v0[2] - v2[2]);
    if det.abs() <= 1.0e-8 {
        return None;
    }
    let w0 = ((v1[2] - v2[2]) * (wx - v2[0]) + (v2[0] - v1[0]) * (wz - v2[2])) / det;
    let w1 = ((v2[2] - v0[2]) * (wx - v2[0]) + (v0[0] - v2[0]) * (wz - v2[2])) / det;
    let w2 = 1.0 - w0 - w1;
    if w0 >= -1.0e-4 && w1 >= -1.0e-4 && w2 >= -1.0e-4 {
        Some(w0 * v0[1] + w1 * v1[1] + w2 * v2[1])
    } else {
        None
    }
}

/// Recorded paving slabs for one closed course world.
#[derive(Clone, Debug, Default)]
pub struct PavingSurfaces {
    slabs: Vec<PavingSlab>,
    street: Vec<StreetPavingGrid>,
    recorded_sites: HashMap<usize, ()>,
    recorded_street_sites: HashMap<usize, ()>,
}

impl PavingSurfaces {
    /// Append slabs for a landmark site the first time `site_index` is seen.
    pub fn record_site(&mut self, site_index: usize, slabs: Vec<PavingSlab>) {
        if self.recorded_sites.contains_key(&site_index) {
            return;
        }
        self.recorded_sites.insert(site_index, ());
        self.slabs.extend(slabs);
    }

    /// Record road-following street paving once per `site_index`.
    pub fn record_street(&mut self, site_index: usize, grid: StreetPavingGrid) {
        if self.recorded_street_sites.contains_key(&site_index) {
            return;
        }
        self.recorded_street_sites.insert(site_index, ());
        self.street.push(grid);
    }

    /// Highest slab walk surface over `(at[0], at[2])` that is above `at[1]` by at most 3 m.
    #[must_use]
    pub fn top_y(&self, at: [f32; 3]) -> Option<f32> {
        let floor = at[1];
        let cap = floor + 3.0;
        let mut best: Option<f32> = None;
        for slab in &self.slabs {
            let Some(top) = slab.top_y_at(at[0], at[2]) else {
                continue;
            };
            if top <= floor || top > cap {
                continue;
            }
            best = Some(best.map_or(top, |prev| prev.max(top)));
        }
        for grid in &self.street {
            let Some(top) = grid.top_y_at(at[0], at[2]) else {
                continue;
            };
            if top <= floor || top > cap {
                continue;
            }
            best = Some(best.map_or(top, |prev| prev.max(top)));
        }
        best
    }
}

fn world_to_slab_local_xz(origin: [f32; 3], yaw: f32, scale: f32, wx: f32, wz: f32) -> (f32, f32) {
    let dx = wx - origin[0];
    let dz = wz - origin[2];
    let (sin_y, cos_y) = yaw.sin_cos();
    let inv = 1.0 / scale.max(1.0e-6);
    (
        (dx * cos_y - dz * sin_y) * inv,
        (dx * sin_y + dz * cos_y) * inv,
    )
}

fn walkable_top_local_y(id: &str, lx: f32, lz: f32) -> Option<f32> {
    match id {
        "pp_sidewalk_slab" => sidewalk_top_local_y(lx, lz),
        "pp_plaza_slab" => {
            if lx.abs() <= 6.0 && lz.abs() <= 6.0 {
                Some(0.14)
            } else {
                None
            }
        }
        "pp_coast_quay_deck" => {
            if lx.abs() <= 5.0 && lz.abs() <= 5.0 {
                Some(0.14)
            } else {
                None
            }
        }
        "pp_jungle_ruin_plaza" => {
            if lx.abs() <= 4.1 && lz.abs() <= 2.7 {
                Some(0.15)
            } else if lx.abs() <= 4.6 && lz.abs() <= 3.2 {
                Some(0.10)
            } else {
                None
            }
        }
        _ => None,
    }
}

fn sidewalk_top_local_y(lx: f32, lz: f32) -> Option<f32> {
    if lx < -5.0 || lx > 5.0 {
        return None;
    }
    if (-1.2..=2.5).contains(&lz) {
        Some(0.16)
    } else if (-2.8..-1.2).contains(&lz) {
        Some(0.14)
    } else if (2.5..=2.8).contains(&lz) && lz > 2.5 {
        Some(0.02)
    } else {
        None
    }
}

#[cfg(test)]
#[path = "paving_tests.rs"]
mod tests;
