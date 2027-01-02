//! Authored glacial trough: a fjord landform laid out in world space, independent of the road.

use serde::{Deserialize, Serialize};

use crate::CourseError;

/// A glacial trough landform. Heights are metres above the course `water_table_y`.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Trough {
    /// Seed for the shoreline, gully, and highland noise.
    #[serde(default)]
    pub seed: u32,
    /// Carved channels. The first is the main fjord; later ones join it as side arms or hanging valleys.
    pub channels: Vec<TroughChannel>,
    /// Summits and skerries added on top of the carved land.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub peaks: Vec<TroughPeak>,
    /// Levelled shelves for villages, farms, and quays.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub terraces: Vec<TroughTerrace>,
    /// Ice fields painted over the highland.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub glaciers: Vec<TroughArea>,
    /// Open meadows kept clear of forest.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub meadows: Vec<TroughArea>,
    /// World-placed props that stay visible across the whole fjord.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub props: Vec<TroughProp>,
}

/// One U-shaped channel following a smoothed centreline.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TroughChannel {
    /// Centreline stations, at least two. Left and right are as seen travelling along them.
    pub stations: Vec<TroughStation>,
}

/// Cross-section of a channel at one centreline station.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TroughStation {
    /// World X of the centreline.
    pub x: f32,
    /// World Z of the centreline.
    pub z: f32,
    /// Distance from the centreline to each shoreline.
    pub half_width_m: f32,
    /// Floor height at the centreline. Negative is under water; positive is a dry or hanging valley.
    pub floor_m: f32,
    /// Wall on the left of the direction of travel.
    pub left: TroughWall,
    /// Wall on the right of the direction of travel.
    pub right: TroughWall,
}

/// Profile of one channel wall: a lower apron, then the steep face up to the rim.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TroughWall {
    /// Horizontal width of the lower apron.
    pub apron_m: f32,
    /// Height gained over the apron.
    pub apron_rise_m: f32,
    /// Horizontal run of the steep face.
    pub run_m: f32,
    /// Height of the rim above the channel edge.
    pub rim_m: f32,
    /// Width of a shelf that breaks the face partway up. Zero for an unbroken face.
    #[serde(default, skip_serializing_if = "is_zero")]
    pub shelf_m: f32,
    /// Height of that shelf above the channel edge.
    #[serde(default, skip_serializing_if = "is_zero")]
    pub shelf_rise_m: f32,
}

impl TroughWall {
    /// Total horizontal reach from the shoreline to the rim.
    #[must_use]
    pub fn span_m(&self) -> f32 {
        self.apron_m + self.run_m + self.shelf_m
    }
}

/// A rounded summit, or a skerry when it rises from the channel floor.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TroughPeak {
    /// World X of the summit.
    pub x: f32,
    /// World Z of the summit.
    pub z: f32,
    /// Radius of the base.
    pub radius_m: f32,
    /// Height of the summit above the water table.
    pub top_m: f32,
}

/// An elliptical shelf levelled to one height.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TroughTerrace {
    /// World X of the centre.
    pub x: f32,
    /// World Z of the centre.
    pub z: f32,
    /// Half length along the terrace axis.
    pub half_length_m: f32,
    /// Half width across the terrace axis.
    pub half_width_m: f32,
    /// Heading of the long axis in degrees, from +X toward +Z.
    #[serde(default)]
    pub heading_deg: f32,
    /// Height of the shelf above the water table.
    pub top_m: f32,
    /// Width of the blend back into the surrounding land.
    pub blend_m: f32,
    /// Rise per metre across the axis, toward the right of the heading.
    #[serde(default, skip_serializing_if = "is_zero")]
    pub tilt: f32,
    /// Only raise ground below the shelf, as a river delta does.
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub fill_only: bool,
}

/// A soft-edged disc on the map.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TroughArea {
    /// World X of the centre.
    pub x: f32,
    /// World Z of the centre.
    pub z: f32,
    /// Radius of the disc.
    pub radius_m: f32,
}

/// One catalogue mesh placed in world space.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct TroughProp {
    /// Asset id from the manifests.
    pub id: String,
    /// World X.
    pub x: f32,
    /// World Z.
    pub z: f32,
    /// Rotation about +Y in degrees.
    #[serde(default)]
    pub yaw_deg: f32,
    /// Uniform scale.
    #[serde(default = "unit_scale", skip_serializing_if = "is_unit_scale")]
    pub scale: f32,
    /// Fixed height above the water table. Absent seats the prop on the ground.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub y: Option<f32>,
    /// Radius kept clear of scattered trees and rocks.
    #[serde(default, skip_serializing_if = "is_zero")]
    pub clear_m: f32,
    /// Radius of ground levelled under the prop, for buildings on a slope.
    #[serde(default, skip_serializing_if = "is_zero")]
    pub pad_m: f32,
}

fn unit_scale() -> f32 {
    1.0
}

#[allow(clippy::trivially_copy_pass_by_ref)]
fn is_unit_scale(v: &f32) -> bool {
    *v == 1.0
}

#[allow(clippy::trivially_copy_pass_by_ref)]
fn is_zero(v: &f32) -> bool {
    *v == 0.0
}

fn check(ok: bool, what: &str) -> Result<(), CourseError> {
    if ok {
        Ok(())
    } else {
        Err(CourseError::new(format!("trough: {what}")))
    }
}

fn finite(values: &[f32]) -> bool {
    values.iter().all(|v| v.is_finite())
}

fn positive(v: f32) -> bool {
    v.is_finite() && v > 0.0
}

impl TroughWall {
    fn valid(&self) -> bool {
        positive(self.apron_m)
            && positive(self.run_m)
            && finite(&[self.apron_rise_m, self.rim_m])
            && self.apron_rise_m >= 0.0
            && self.rim_m >= self.apron_rise_m
            && finite(&[self.shelf_m, self.shelf_rise_m])
            && self.shelf_m >= 0.0
    }
}

impl Trough {
    /// Rejects empty channels and non-finite or non-positive sizes.
    pub fn validate(&self) -> Result<(), CourseError> {
        check(!self.channels.is_empty(), "needs at least one channel")?;
        for channel in &self.channels {
            check(
                channel.stations.len() >= 2,
                "a channel needs at least two stations",
            )?;
            for s in &channel.stations {
                check(
                    finite(&[s.x, s.z, s.floor_m])
                        && positive(s.half_width_m)
                        && s.left.valid()
                        && s.right.valid(),
                    "bad channel station",
                )?;
            }
        }
        for p in &self.peaks {
            check(
                finite(&[p.x, p.z, p.top_m]) && positive(p.radius_m),
                "bad peak",
            )?;
        }
        for t in &self.terraces {
            check(
                finite(&[t.x, t.z, t.heading_deg, t.top_m, t.tilt])
                    && positive(t.half_length_m)
                    && positive(t.half_width_m)
                    && positive(t.blend_m),
                "bad terrace",
            )?;
        }
        for a in self.glaciers.iter().chain(&self.meadows) {
            check(finite(&[a.x, a.z]) && positive(a.radius_m), "bad area")?;
        }
        for p in &self.props {
            check(
                !p.id.is_empty()
                    && finite(&[p.x, p.z, p.yaw_deg, p.clear_m, p.pad_m])
                    && positive(p.scale)
                    && p.clear_m >= 0.0
                    && p.pad_m >= 0.0
                    && p.y.is_none_or(f32::is_finite),
                "bad prop",
            )?;
        }
        Ok(())
    }
}

#[cfg(test)]
#[path = "trough_tests.rs"]
mod tests;
