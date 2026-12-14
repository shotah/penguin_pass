//! The built model: every part's mesh plus the rig that poses them.

use crate::bike::BikeKind;
use crate::build::{RiderBuild, RiderPreset};
use crate::mesh::{Part, PartId};
use crate::pose::{Pose, PoseInput, solve};
use crate::rig::Rig;
use crate::style::RiderStyle;
use crate::{bike, body};

/// A road bike and its rider as rigid parts.
///
/// Build it once, turn each [`Part`] into a mesh, then call
/// [`RiderModel::pose`] every frame and copy the transforms across.
#[derive(Debug, Clone)]
pub struct RiderModel {
    parts: Vec<Part>,
    rig: Rig,
}

impl RiderModel {
    /// Generate every mesh in the colours of `style`, with the reference build.
    ///
    /// The result depends only on `style`: two calls with equal styles give
    /// equal models, vertex for vertex. Only material colours differ between
    /// styles; the geometry and the surface layout stay the same.
    #[must_use]
    pub fn build(style: &RiderStyle) -> Self {
        Self::build_with(style, &RiderBuild::default())
    }

    /// Generate every mesh for one [`RiderPreset`].
    ///
    /// The reference preset matches [`Self::build`] with [`RiderStyle::default`],
    /// vertex for vertex.
    #[must_use]
    pub fn build_preset(preset: &RiderPreset) -> Self {
        Self::build_preset_with_bike(preset, BikeKind::AllRounder)
    }

    /// Generate every mesh for one [`RiderPreset`] on a given [`BikeKind`].
    #[must_use]
    pub fn build_preset_with_bike(preset: &RiderPreset, bike: BikeKind) -> Self {
        Self::build_with_bike(&preset.style, &preset.build, bike)
    }

    /// Generate every mesh in the colours of `style` and the proportions of `build`.
    ///
    /// Two calls with equal styles and equal builds give equal models, vertex
    /// for vertex. The reference build is what [`Self::build`] uses.
    #[must_use]
    pub fn build_with(style: &RiderStyle, build: &RiderBuild) -> Self {
        Self::build_with_bike(style, build, BikeKind::AllRounder)
    }

    /// Generate every mesh for `style`, `build`, and `bike`.
    ///
    /// Two calls with equal inputs give equal models, vertex for vertex.
    #[must_use]
    pub fn build_with_bike(style: &RiderStyle, build: &RiderBuild, bike: BikeKind) -> Self {
        let rig = (if *build == RiderBuild::default() {
            Rig::new()
        } else {
            Rig::from_build(build)
        })
        .with_bike(bike);
        let parts = PartId::ALL
            .iter()
            .map(|&id| match id {
                PartId::Frame => bike::frame_for(style, &rig, bike),
                PartId::ForkBars => bike::fork_bars_for(style, &rig, bike),
                PartId::FrontWheel | PartId::RearWheel => bike::wheel_for(style, id, bike),
                PartId::Crankset => bike::crankset_for(bike),
                PartId::PedalL | PartId::PedalR => bike::pedal(id),
                _ => body::part(style, build, id),
            })
            .collect();
        Self { parts, rig }
    }

    /// The parts in model order: `parts()[id.index()]` is the part `id`.
    #[must_use]
    pub fn parts(&self) -> &[Part] {
        &self.parts
    }

    /// One part by identifier.
    #[must_use]
    pub fn part(&self, id: PartId) -> &Part {
        &self.parts[id.index()]
    }

    /// Total number of triangles in the model.
    #[must_use]
    pub fn triangle_count(&self) -> usize {
        self.parts.iter().map(Part::triangle_count).sum()
    }

    /// Pose the model: one rigid transform per part, plus the anchors.
    ///
    /// A pure function of `input`. It does not allocate and is cheap enough
    /// to call every frame.
    #[must_use]
    pub fn pose(&self, input: &PoseInput) -> Pose {
        solve(&self.rig, input).into_pose()
    }

    /// Pose rig only, for authored meshes that share the reference bike frame.
    #[must_use]
    pub fn pose_only_for_reference_bike(build: &RiderBuild, bike: BikeKind) -> Self {
        Self {
            parts: Vec::new(),
            rig: Rig::reference_frame_fit(build, bike),
        }
    }

    /// Saddle top offset from the reference bike, for a child mesh under `frame`.
    #[must_use]
    pub fn saddle_offset(&self) -> [f32; 3] {
        (self.rig.saddle_top - Rig::new().saddle_top).to_array()
    }

    /// Bar-clamp offset from the reference bike, for a child mesh under `fork_bars`.
    #[must_use]
    pub fn cockpit_offset(&self) -> [f32; 3] {
        (self.rig.bar_clamp - Rig::new().bar_clamp).to_array()
    }

    #[cfg(test)]
    pub(crate) fn rig(&self) -> &Rig {
        &self.rig
    }
}

impl Default for RiderModel {
    /// The model in the default penguin kit.
    fn default() -> Self {
        Self::build(&RiderStyle::default())
    }
}
