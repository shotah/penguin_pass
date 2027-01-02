//! Road-following `street` kit op: paving meshes, props, and spectators.

use godot::classes::{MeshInstance3D, Node3D};
use godot::obj::Gd;
use godot::prelude::*;
use pp_world::street::{StreetFrame, StreetLayout, StreetPropDropReason, plan_street};
use pp_world_mesh::build_street_paving_mesh;
use pp_world_mesh::drawn_terrain_y;

use crate::assets::variant_seed_xz;
use crate::mesh_util::upload_mesh;
use crate::world::crowds;
use crate::world::landmarks::world_to_site_local_xz;

use super::super::placer::LandmarkPlacer;
use super::props::site_seed;

use pp_world::CrowdClimate;

fn cancel_site_transform(placer: &LandmarkPlacer<'_>) -> Gd<Node3D> {
    let site = placer.site;
    let origin = Vector3::new(site.x, site.ground_y, site.z);
    let basis = Basis::from_euler(EulerOrder::YXZ, Vector3::new(0.0, site.yaw, 0.0));
    let inverse = Transform3D::new(basis, origin).affine_inverse();
    let mut node = Node3D::new_alloc();
    node.set_name("StreetWorld");
    node.set_transform(inverse);
    node
}

pub(crate) fn execute_street(placer: &mut LandmarkPlacer<'_>, layout: &StreetLayout) {
    let trail = placer.course.is_trail();
    let ground_y = |x: f32, z: f32| {
        drawn_terrain_y(placer.field, placer.ground_plan, x, z, trail)
            .max(placer.field.height(x, z))
    };
    let plan = plan_street(
        placer.course,
        placer.site,
        layout,
        placer.field,
        placer.catalog,
        ground_y,
    );
    for prop in &plan.props {
        if prop.push_out_m > 0.0 {
            godot_warn!(
                "Penguin Pass: street prop {:?} ({}) pushed outward {:.2} m for road clearance",
                prop.name,
                prop.id,
                prop.push_out_m
            );
        }
    }
    for dropped in &plan.dropped_props {
        let reason = match dropped.reason {
            StreetPropDropReason::RoadClearance => "road clearance",
            StreetPropDropReason::Water => "water",
        };
        godot_warn!(
            "Penguin Pass: dropped street prop {:?} ({}) at ({:.1}, {:.1}, {:.1}): {}",
            dropped.name,
            dropped.id,
            dropped.position[0],
            dropped.position[1],
            dropped.position[2],
            reason
        );
    }

    if !plan.paving.bands().is_empty() {
        let frame = StreetFrame::new(placer.course, placer.site);
        let mut world_root = cancel_site_transform(placer);
        placer.root.add_child(&world_root);
        for (band_index, band) in plan.paving.bands().iter().enumerate() {
            let data = build_street_paving_mesh(band, frame);
            if data.positions.is_empty() {
                continue;
            }
            let mesh = upload_mesh(&data);
            let material = placer.catalog.street_paving_material(
                &band.surface,
                band.tint,
                band.lift,
                band.inner,
            );
            let mut node = MeshInstance3D::new_alloc();
            node.set_name(&format!("StreetPaving{band_index}"));
            node.set_mesh(&mesh);
            node.set_surface_override_material(0, &material);
            world_root.add_child(&node);
            crate::world::shadows::apply(&mut node, pp_world::ShadowKind::Road);
        }
    }

    for prop in &plan.props {
        spawn_street_prop(placer, prop);
    }

    if !plan.fans.is_empty() {
        let seed = site_seed(placer.site);
        let climate = CrowdClimate::for_theme(placer.theme, placer.site.ground_y);
        crowds::spawn_street_crowd(
            placer.root,
            placer.site,
            placer.catalog,
            climate,
            seed,
            &plan.fans,
        );
    }

    placer.street_paving = Some(plan.paving);
}

fn spawn_street_prop(
    placer: &mut LandmarkPlacer<'_>,
    resolved: &pp_world::street::ResolvedStreetProp,
) {
    let [wx, wy, wz] = resolved.position;
    let seed = variant_seed_xz(wx, wz);
    let Some((prop, flip_180)) = placer.catalog.prop_variant(&resolved.id, seed) else {
        godot_error!("Penguin Pass: manifest prop missing {}", resolved.id);
        return;
    };
    let final_yaw = if flip_180 {
        resolved.yaw + std::f32::consts::PI
    } else {
        resolved.yaw
    };
    let (lx, lz) = world_to_site_local_xz(placer.site, wx, wz);
    let xform = LandmarkPlacer::street_trs(
        Vector3::new(lx, wy - placer.site.ground_y + prop.lift, lz),
        Vector3::new(0.0, final_yaw - placer.site.yaw, 0.0),
        Vector3::new(resolved.scale, resolved.scale, resolved.scale),
    );
    placer.record_street_prop(&resolved.name, &resolved.id, prop.mesh.clone(), xform);
}
