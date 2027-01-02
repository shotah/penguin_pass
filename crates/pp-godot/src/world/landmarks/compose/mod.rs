mod kit_ops;
mod props;
mod street;

use godot::obj::Gd;
use godot::prelude::*;
use pp_course::Course;
use pp_world::{GroundPlan, PavingSlab, PlacedLandmark, StreetPavingGrid};

use crate::assets::Catalog;
use crate::theme::Theme;
use crate::world::terrain::Field;

use super::kits::kit_library;
use super::placer::{LandmarkPlacer, manifest_prop};
use super::{is_spanning_landmark_id, landmark_clearance_m};

#[cfg(test)]
pub(crate) use props::site_seed;

pub(crate) struct LandmarkComposeResult {
    pub slabs: Vec<PavingSlab>,
    pub street_paving: Option<StreetPavingGrid>,
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn spawn_one(
    parent: &mut Gd<Node3D>,
    course: &Course,
    site: &PlacedLandmark,
    index: usize,
    field: &Field,
    ground_plan: &GroundPlan,
    theme: &Theme,
    catalog: &Catalog,
) -> LandmarkComposeResult {
    let mut root = Node3D::new_alloc();
    root.set_name(&format!("Landmark_{}_{index}", site.id));
    root.set_position(Vector3::new(site.x, site.ground_y, site.z));
    root.set_rotation(Vector3::new(0.0, site.yaw, 0.0));
    root.set_meta("reveal_m", &site.reveal_m.to_variant());
    let spans_road = is_spanning_landmark_id(&site.id);
    let clearance_m = landmark_clearance_m(&site.id, spans_road);
    let mut paving_slabs = Vec::new();
    let mut pending_props = Vec::new();
    let mut placer = LandmarkPlacer {
        catalog,
        course,
        field,
        ground_plan,
        site,
        theme,
        spans_road,
        clearance_m,
        street_paving: None,
        root: &mut root,
        paving_slabs: &mut paving_slabs,
        pending_props: &mut pending_props,
    };
    if let Some(kit) = kit_library().get(&site.id) {
        for prop in kit.prepared_props() {
            manifest_prop(
                &mut placer,
                &prop.name,
                &prop.id,
                Vector3::new(prop.x, prop.y, prop.z),
                prop.yaw,
                prop.scale,
            );
        }
        kit_ops::execute_kit_ops(&mut placer, kit);
    }
    let street_paving = placer.street_paving.take();
    placer.flush_pending_props();
    drop(placer);
    parent.add_child(&root);
    LandmarkComposeResult {
        slabs: paving_slabs,
        street_paving,
    }
}
