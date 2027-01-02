//! Near-rider shadow membership and per-kind cast rules (Godot-free).
//!
//! Distances are horizontal meters on the X/Z plane. See the Shadows subsection
//! in `docs/performance-decisions.md`.

/// Horizontal radius within which every solid object is expected to cast.
pub const SHADOW_RADIUS_M: f32 = 72.0;

/// Selection radius used on each membership refresh so nothing inside
/// [`SHADOW_RADIUS_M`] is missed before the next refresh.
pub const SHADOW_SELECT_M: f32 = 84.0;

/// Rider travel after which near shadow membership should refresh.
pub const SHADOW_REFRESH_M: f32 = 12.0;

/// Prop height at or above this value uses the theme long shadow range.
pub const SHADOW_LARGE_HEIGHT_M: f32 = 4.0;

const RIDER_SHADOW_OFF_M: f32 = 96.0;

/// How far from the rider a shadow is evaluated and refreshed.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ShadowClass {
    /// Within [`SHADOW_RADIUS_M`] of the rider; near shadow state owns these.
    Near,
    /// Out to the theme `shadow_distance` (structures, tall props, terrain).
    Large,
    /// Does not cast (ground, water surface, backdrop, atmosphere).
    Never,
}

/// What kind of world content is being shadowed.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ShadowKind {
    /// Scatter foliage, rocks, grass, and similar multi-mesh layers.
    Scatter,
    /// Crowds, herds, other riders, and animals.
    Figures,
    /// Single props, posts, furniture, and signs under [`SHADOW_LARGE_HEIGHT_M`].
    Prop,
    /// Guard rails and similar thin roadside geometry.
    Rail,
    /// Buildings, bridges, tunnels, galleries, cliff rocks, and arches.
    Structure,
    /// Detailed terrain chunks and the far terrain mesh.
    Terrain,
    /// Road, trails, driveways, and street paving.
    Road,
    /// Water surfaces, including ponds.
    Water,
    /// Corridor proxies, distant road, horizon peaks, massifs, and volcano.
    Backdrop,
    /// Sky, smoke, spray, plumes, and other non-solid atmosphere.
    Atmosphere,
}

/// Returns the shadow range class for spawned content of `kind` at `height_m`.
#[must_use]
pub fn shadow_class(kind: ShadowKind, height_m: f32) -> ShadowClass {
    match kind {
        ShadowKind::Scatter | ShadowKind::Figures | ShadowKind::Rail => ShadowClass::Near,
        ShadowKind::Prop => {
            if height_m >= SHADOW_LARGE_HEIGHT_M {
                ShadowClass::Large
            } else {
                ShadowClass::Near
            }
        }
        ShadowKind::Structure | ShadowKind::Terrain => ShadowClass::Large,
        ShadowKind::Road | ShadowKind::Water | ShadowKind::Backdrop | ShadowKind::Atmosphere => {
            ShadowClass::Never
        }
    }
}

/// Scatter/prop asset id to shadow kind (`pp_waterfall` stays a tall prop cliff).
#[must_use]
pub fn prop_shadow_kind(asset_id: &str) -> ShadowKind {
    if asset_id == "pp_pond" {
        ShadowKind::Water
    } else {
        ShadowKind::Prop
    }
}

/// Axis-aligned bounds on the ground plane for shadow distance tests.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ShadowBounds {
    /// Minimum world x, in meters.
    pub min_x: f32,
    /// Minimum world z, in meters.
    pub min_z: f32,
    /// Maximum world x, in meters.
    pub max_x: f32,
    /// Maximum world z, in meters.
    pub max_z: f32,
}

impl ShadowBounds {
    /// Square bounds centered on `(x, z)` with the given half-extent.
    #[must_use]
    pub fn around(x: f32, z: f32, radius: f32) -> Self {
        Self {
            min_x: x - radius,
            min_z: z - radius,
            max_x: x + radius,
            max_z: z + radius,
        }
    }

    /// Smallest bounds containing `self` and `other`.
    #[must_use]
    pub fn union(self, other: Self) -> Self {
        Self {
            min_x: self.min_x.min(other.min_x),
            min_z: self.min_z.min(other.min_z),
            max_x: self.max_x.max(other.max_x),
            max_z: self.max_z.max(other.max_z),
        }
    }

    /// Squared horizontal distance from `(x, z)` to the nearest edge; zero inside.
    #[must_use]
    pub fn distance_sq(self, x: f32, z: f32) -> f32 {
        let dx = if x < self.min_x {
            self.min_x - x
        } else if x > self.max_x {
            x - self.max_x
        } else {
            0.0
        };
        let dz = if z < self.min_z {
            self.min_z - z
        } else if z > self.max_z {
            z - self.max_z
        } else {
            0.0
        };
        dx * dx + dz * dz
    }

    /// True when `(x, z)` is within `radius` of this box, inclusive.
    #[must_use]
    pub fn within(self, x: f32, z: f32, radius: f32) -> bool {
        self.distance_sq(x, z) <= radius * radius
    }
}

/// Tracks the last near-shadow refresh position along the route.
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct ShadowRefresh {
    last: Option<[f32; 2]>,
}

impl ShadowRefresh {
    /// No refresh has been recorded yet.
    #[must_use]
    pub fn new() -> Self {
        Self::default()
    }

    /// True when membership has never been refreshed or the rider moved at least
    /// [`SHADOW_REFRESH_M`] since the last refresh.
    #[must_use]
    pub fn due(&self, x: f32, z: f32) -> bool {
        let Some([lx, lz]) = self.last else {
            return true;
        };
        let dx = x - lx;
        let dz = z - lz;
        dx * dx + dz * dz >= SHADOW_REFRESH_M * SHADOW_REFRESH_M
    }

    /// Records `(x, z)` as the position used for the latest refresh.
    pub fn mark(&mut self, x: f32, z: f32) {
        self.last = Some([x, z]);
    }

    /// Last refresh position, if any.
    #[must_use]
    pub fn last(&self) -> Option<[f32; 2]> {
        self.last
    }
}

/// Hysteresis for bot/player rider shadow casting by horizontal gap in meters.
#[must_use]
pub fn rider_casts_shadow(gap_m: f32, was_casting: bool) -> bool {
    if gap_m < SHADOW_SELECT_M {
        true
    } else if gap_m > RIDER_SHADOW_OFF_M {
        false
    } else {
        was_casting
    }
}

#[cfg(test)]
#[path = "shadows_tests.rs"]
mod tests;
