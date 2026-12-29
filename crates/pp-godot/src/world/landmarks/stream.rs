//! Near-rider landmark window: owns the `Landmarks` group and spawns/frees kit sites.

use std::collections::HashSet;

use godot::obj::Gd;
use godot::prelude::*;

use crate::assets::Catalog;
use crate::theme::Theme;
use crate::world::bake::PreparedClosedWorld;
use crate::world::upload;
use pp_world::PlannerConfig;

use super::spawn_site;

/// Path-distance reveal samples for incremental landmark load/unload.
#[derive(Clone, Debug, Default)]
pub(crate) struct LandmarkStreamMeta {
    pub reveal_m: Vec<f64>,
}

#[derive(Clone, Debug, Default)]
pub(crate) struct LandmarkStreamLoaded {
    pub indices: HashSet<usize>,
}

/// Scene group and loaded-state for streaming landmark kit sites.
pub(crate) struct LandmarkStream {
    group: Gd<Node3D>,
    loaded: LandmarkStreamLoaded,
}

impl LandmarkStream {
    #[must_use]
    pub(crate) fn new(parent: &mut Gd<Node3D>) -> Self {
        let mut group = Node3D::new_alloc();
        group.set_name("Landmarks");
        parent.add_child(&group);
        Self {
            group,
            loaded: LandmarkStreamLoaded::default(),
        }
    }

    #[must_use]
    pub(crate) fn build_meta(prepared: &PreparedClosedWorld) -> LandmarkStreamMeta {
        LandmarkStreamMeta {
            reveal_m: prepared
                .placed
                .iter()
                .map(|site| site.reveal_m.max(site.distance_m))
                .collect(),
        }
    }

    #[must_use]
    pub(crate) fn indices_for_window(
        prepared: &PreparedClosedWorld,
        meta: &LandmarkStreamMeta,
        rider_m: f64,
        cfg: &PlannerConfig,
    ) -> Vec<usize> {
        meta.reveal_m
            .iter()
            .enumerate()
            .filter(|(index, dist)| {
                prepared.placed.get(*index).is_some()
                    && upload::closed_point_in_keep_window(&prepared.course, rider_m, **dist, cfg)
            })
            .map(|(index, _)| index)
            .collect()
    }

    pub(crate) fn spawn_index(
        &mut self,
        prepared: &PreparedClosedWorld,
        index: usize,
        theme: &Theme,
        catalog: &Catalog,
    ) {
        if self.loaded.indices.contains(&index) {
            return;
        }
        let Some(site) = prepared.placed.get(index) else {
            return;
        };
        let mut slot = Node3D::new_alloc();
        slot.set_name(&format!("Landmark{index}"));
        spawn_site(
            &mut slot,
            &prepared.course,
            site,
            index,
            &prepared.field,
            &prepared.ground_plan,
            theme,
            catalog,
        );
        self.group.add_child(&slot);
        self.loaded.indices.insert(index);
    }

    pub(crate) fn prime_window(
        &mut self,
        prepared: &PreparedClosedWorld,
        meta: &LandmarkStreamMeta,
        rider_m: f64,
        cfg: &PlannerConfig,
        theme: &Theme,
        catalog: &Catalog,
    ) {
        for index in Self::indices_for_window(prepared, meta, rider_m, cfg) {
            self.spawn_index(prepared, index, theme, catalog);
        }
    }

    #[allow(clippy::too_many_arguments)]
    pub(crate) fn sync_window(
        &mut self,
        prepared: &PreparedClosedWorld,
        meta: &LandmarkStreamMeta,
        rider_m: f64,
        theme: &Theme,
        catalog: &Catalog,
        load_budget: usize,
        unload_budget: usize,
        cfg: &PlannerConfig,
    ) {
        let course = prepared.course.as_ref();
        let mut loads = 0usize;
        for (index, &dist) in meta.reveal_m.iter().enumerate() {
            let want = upload::closed_point_in_keep_window(course, rider_m, dist, cfg);
            if want && !self.loaded.indices.contains(&index) && loads < load_budget {
                self.spawn_index(prepared, index, theme, catalog);
                loads += 1;
            }
        }

        if unload_budget == 0 {
            return;
        }
        let mut unloads = 0usize;
        for index in self.loaded.indices.iter().copied().collect::<Vec<_>>() {
            let Some(&dist) = meta.reveal_m.get(index) else {
                continue;
            };
            if upload::closed_point_in_keep_window(course, rider_m, dist, cfg) {
                continue;
            }
            free_child(&mut self.group, &format!("Landmark{index}"));
            self.loaded.indices.remove(&index);
            unloads += 1;
            if unloads >= unload_budget {
                break;
            }
        }
    }
}

fn free_child(parent: &mut Gd<Node3D>, name: &str) {
    if let Some(mut node) = parent.get_node_or_null(&NodePath::from(name)) {
        node.queue_free();
    }
}
