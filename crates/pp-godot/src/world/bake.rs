//! Pure-Rust world mesh buffers; implementation lives in [`pp_world_mesh`].

pub use pp_world_mesh::*;

pub use pp_world_mesh::road::{build_road_ribbon_data, build_trail_ribbon_data};
pub use pp_world_mesh::terrain::{build_chunk_mesh, build_field_chunk_mesh};

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU8};

use pp_course::Course;
use pp_theme::Theme;

fn attach_road_gutters(prefix: &mut pp_world_mesh::ClosedPreparePrefix) {
    let course = prefix.course.as_ref();
    prefix.road_gutters = crate::world::landmarks::road_gutter_coverage(course, &prefix.placed);
}

/// Main-thread field, landmarks, and ground plan before the mesh worker runs.
pub fn prepare_closed_world_prefix(
    course: &Course,
    theme: &Theme,
    catalog: &crate::assets::Catalog,
) -> pp_world_mesh::ClosedPreparePrefix {
    let (_, textured) = crate::world::terrain::terrain_material_for(catalog, theme);
    let mut prefix = pp_world_mesh::prepare_closed_world_prefix(
        Arc::new(course.clone()),
        theme.clone(),
        textured,
        crate::world::landmarks::prepare,
    )
    .expect("closed prepare prefix");
    attach_road_gutters(&mut prefix);
    prefix
}

/// Finish a closed prepare started with [`prepare_closed_world_prefix`].
pub fn finish_closed_world_prepare(
    prefix: pp_world_mesh::ClosedPreparePrefix,
    cancel: &AtomicBool,
    progress: &AtomicU8,
) -> Result<PreparedClosedWorld, LoadError> {
    pp_world_mesh::prepare_closed_world_continue(prefix, cancel, progress)
}

/// Worker half of title-ready prepare (after [`prepare_closed_world_prefix`] on the main thread).
pub fn spawn_closed_world_prepare_continue(
    prefix: pp_world_mesh::ClosedPreparePrefix,
) -> std::thread::JoinHandle<Result<PreparedClosedWorld, LoadError>> {
    std::thread::spawn(move || {
        let cancel = AtomicBool::new(false);
        let progress = AtomicU8::new(0);
        finish_closed_world_prepare(prefix, &cancel, &progress)
    })
}

/// Closed-course world bake with Godot landmark pads applied before meshes.
pub fn prepare_closed_world(
    course: Arc<Course>,
    theme: Theme,
    textured: bool,
    cancel: &AtomicBool,
    progress: &AtomicU8,
) -> Result<PreparedClosedWorld, LoadError> {
    let mut prefix = pp_world_mesh::prepare_closed_world_prefix(
        course,
        theme,
        textured,
        crate::world::landmarks::prepare,
    )?;
    attach_road_gutters(&mut prefix);
    pp_world_mesh::prepare_closed_world_continue(prefix, cancel, progress)
}
