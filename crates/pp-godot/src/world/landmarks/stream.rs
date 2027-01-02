//! Near-rider landmark window: owns the `Landmarks` group and spawns/frees kit sites.

use std::collections::HashSet;

use godot::obj::Gd;
use godot::prelude::*;

use crate::assets::Catalog;
use crate::theme::Theme;
use crate::world::bake::PreparedClosedWorld;
use crate::world::stream_items::build_landmark_stream_items;
use pp_world::{PavingSurfaces, PlannerConfig, StreamRule, StreamSelector, startup_wanted};

use super::spawn_site;

/// Landmark stream items for the selector.
#[derive(Clone, Debug, Default)]
pub(crate) struct LandmarkStreamMeta {
    pub items: Vec<pp_world::StreamItem>,
}

#[derive(Clone, Debug, Default)]
pub(crate) struct LandmarkStreamLoaded {
    pub indices: HashSet<usize>,
}

/// Scene group and loaded-state for streaming landmark kit sites.
pub(crate) struct LandmarkStream {
    group: Gd<Node3D>,
    loaded: LandmarkStreamLoaded,
    selector: StreamSelector,
    paving: PavingSurfaces,
    paving_dirty: bool,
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
            selector: StreamSelector::new(Vec::new(), 0.0, true),
            paving: PavingSurfaces::default(),
            paving_dirty: false,
        }
    }

    pub(crate) fn install_selector(
        &mut self,
        items: Vec<pp_world::StreamItem>,
        lap_m: f64,
        closed: bool,
    ) {
        self.selector = StreamSelector::new(items, lap_m, closed);
        for &index in &self.loaded.indices {
            self.selector.mark_loaded(index);
        }
    }

    pub(crate) fn set_flush(&mut self, flush: bool) {
        self.selector.set_flush(flush);
    }

    #[must_use]
    pub(crate) fn pending_count(&self) -> usize {
        self.selector.pending_count()
    }

    #[must_use]
    pub(crate) fn sightline_loaded_count(&self) -> usize {
        self.loaded
            .indices
            .iter()
            .filter(|&&index| self.selector.matched_rule(index) == Some(StreamRule::Sightline))
            .count()
    }

    #[must_use]
    pub(crate) fn paving(&self) -> &PavingSurfaces {
        &self.paving
    }

    pub(crate) fn take_paving_dirty(&mut self) -> bool {
        let dirty = self.paving_dirty;
        self.paving_dirty = false;
        dirty
    }

    #[must_use]
    pub(crate) fn loaded_count(&self) -> usize {
        self.loaded.indices.len()
    }

    #[must_use]
    pub(crate) fn loaded_landmark_ids(&self, prepared: &PreparedClosedWorld) -> Vec<String> {
        let mut ids: Vec<String> = self
            .loaded
            .indices
            .iter()
            .filter_map(|index| prepared.placed.get(*index).map(|site| site.id.clone()))
            .collect();
        ids.sort();
        ids
    }

    #[must_use]
    pub(crate) fn build_meta(prepared: &PreparedClosedWorld) -> LandmarkStreamMeta {
        LandmarkStreamMeta {
            items: build_landmark_stream_items(prepared),
        }
    }

    #[must_use]
    pub(crate) fn indices_for_window(
        prepared: &PreparedClosedWorld,
        meta: &LandmarkStreamMeta,
        rider_m: f64,
        cfg: &PlannerConfig,
    ) -> Vec<usize> {
        startup_wanted(
            &meta.items,
            rider_m,
            prepared.course.length_m(),
            prepared.course.is_closed(),
            cfg,
        )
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
        let composed = spawn_site(
            &mut slot,
            &prepared.course,
            site,
            index,
            &prepared.field,
            &prepared.ground_plan,
            theme,
            catalog,
        );
        self.paving.record_site(index, composed.slabs);
        if let Some(street) = composed.street_paving {
            self.paving.record_street(index, street);
        }
        self.paving_dirty = true;
        self.group.add_child(&slot);
        self.loaded.indices.insert(index);
        self.selector.mark_loaded(index);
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
        _meta: &LandmarkStreamMeta,
        rider_m: f64,
        rider_pos: [f32; 2],
        now_s: f64,
        theme: &Theme,
        catalog: &Catalog,
        load_budget: usize,
        unload_budget: usize,
        cfg: &PlannerConfig,
        flush: bool,
    ) {
        self.selector
            .update(rider_m, rider_pos, cfg, &prepared.sightlines, now_s);
        let mut loads = 0usize;
        let mut load_i = 0usize;
        while loads < load_budget {
            let Some(index) = self.selector.load_queue().get(load_i).copied() else {
                break;
            };
            self.spawn_index(prepared, index, theme, catalog);
            if self.loaded.indices.contains(&index) {
                loads += 1;
            } else if flush {
                self.selector.abandon(index);
            } else {
                load_i += 1;
            }
        }

        if unload_budget == 0 {
            return;
        }
        let mut unloads = 0usize;
        while unloads < unload_budget {
            let Some(index) = self.selector.unload_queue().first().copied() else {
                break;
            };
            free_child(&mut self.group, &format!("Landmark{index}"));
            self.loaded.indices.remove(&index);
            self.selector.mark_unloaded(index);
            unloads += 1;
        }
    }
}

fn free_child(parent: &mut Gd<Node3D>, name: &str) {
    if let Some(mut node) = parent.get_node_or_null(&NodePath::from(name)) {
        parent.remove_child(&node);
        node.queue_free();
    }
}
