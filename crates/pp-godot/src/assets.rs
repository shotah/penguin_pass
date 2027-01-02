//! Runtime asset library. Reads `res://assets/manifests/*.json`. When a real
//! scene or texture `.import` sidecar is ready, `Catalog` prefers the imported
//! `PackedScene` or texture. Texture sidecars may be `importer="texture"`
//! (UI/2D) or `importer="streamed_texture_2d"` (3D/world maps). A missing
//! sidecar, `importer="keep"`, or a failed import falls back to
//! `GLTFDocument` and `Image.load`. A missing manifests directory, a broken
//! file, duplicate ids, or an unknown id falls back to the procedural
//! placeholders. The game still starts when `godot/assets/` is absent.
//! Imported scatter and landmark meshes keep Godot mesh LODs after extract.
//! The `GLTFDocument` fallback generates those LODs on the main thread.
//!
//! Decode of a ready import may use `ResourceLoader.load_threaded_request`.
//! Instantiating a `PackedScene` stays on the main thread. `PENGUIN_PASS_G4_SPIKE=1`
//! still prints the load source (`imported` or `raw`) for a proof run.

use std::cell::{Cell, RefCell};
use std::collections::{HashMap, HashSet};

use godot::classes::base_material_3d::{DiffuseMode, Flags, SpecularMode, Transparency};
use godot::classes::file_access::ModeFlags;
use godot::classes::mesh::ArrayType;
use godot::classes::{
    Animation, AnimationPlayer, DirAccess, FileAccess, GltfDocument, GltfState, Image,
    ImageTexture, ImporterMesh, Material, Mesh, MeshInstance3D, Node, Node3D, Os, PackedScene,
    ResourceLoader, ShaderMaterial, StandardMaterial3D, Texture2D, animation::LoopMode,
};
use godot::global::Error;
use godot::obj::Gd;
use godot::prelude::*;
use serde::Deserialize;

use crate::theme::ScatterLayer;
use crate::world::atmosphere::register_weather_material;
use crate::world::terrain::load_world_shader;

#[derive(Clone, Eq, PartialEq, Hash)]
struct StreetPavingMaterialKey {
    surface: String,
    tint_bits: [u32; 3],
    lift_bits: u32,
    inner_bits: u32,
}

impl StreetPavingMaterialKey {
    fn from_band(surface: &str, tint: [f32; 3], lift: f32, inner: f32) -> Self {
        Self {
            surface: surface.to_owned(),
            tint_bits: tint.map(f32::to_bits),
            lift_bits: lift.to_bits(),
            inner_bits: inner.to_bits(),
        }
    }
}

/// One mesh the scatterer can instance.
pub struct ScatterProp {
    /// Imported mesh, materials included.
    pub mesh: Gd<Mesh>,
    /// Metres to raise the instance so its lowest vertex sits on the ground.
    pub lift: f32,
    /// Horizontal bounding radius in metres from the asset manifests.
    pub footprint_radius_m: f32,
}

/// One rigid named sub-mesh extracted from a multi-part glTF prop.
#[derive(Clone)]
pub struct NamedPart {
    /// Node name from the glTF hierarchy (e.g. `Body`, `Head`, `LegFL`).
    pub name: String,
    /// Matte-tuned mesh resource in the part's local joint space.
    pub mesh: Gd<Mesh>,
    /// Rest pivot offset relative to the model's root origin (metres).
    pub rest_offset: Vector3,
}

/// Multi-part rigid glTF prop whose parts animate around their glTF pivots.
#[derive(Clone)]
pub struct PartProp {
    pub parts: Vec<NamedPart>,
    #[allow(dead_code)]
    pub footprint_radius_m: f32,
}

/// Parsed manifest plus a cache of meshes and images loaded so far.
pub struct Catalog {
    entries: Vec<Entry>,
    by_id: HashMap<String, usize>,
    variant_pools: HashMap<String, Vec<usize>>,
    warned: RefCell<HashSet<String>>,
    meshes: RefCell<HashMap<String, Option<ScatterProp>>>,
    skinned_scenes: RefCell<HashMap<String, Option<Gd<PackedScene>>>>,
    rider_part_meshes: RefCell<HashMap<String, Option<PartProp>>>,
    images: RefCell<HashMap<String, Option<Gd<Texture2D>>>>,
    street_paving_materials: RefCell<HashMap<StreetPavingMaterialKey, Gd<ShaderMaterial>>>,
    models_loaded: Cell<i32>,
    textures_loaded: Cell<i32>,
    sky_loaded: Cell<i32>,
    /// When `Some`, at most this many uncached glTF mesh loads may run until the
    /// next `begin_upload_step`. `None` leaves cold loads unlimited (ride streaming).
    cold_mesh_budget: Cell<Option<u32>>,
    /// Paths already handed to `ResourceLoader.load_threaded_request` this process.
    threaded_requested: RefCell<HashSet<String>>,
}

fn default_variant_weight() -> u32 {
    1
}

#[derive(Clone, Deserialize)]
struct Entry {
    id: String,
    kind: String,
    path: String,
    #[serde(default)]
    lift_m: f32,
    #[serde(default)]
    footprint_radius_m: f32,
    #[serde(default)]
    aabb_min_m: Option<[f32; 3]>,
    #[serde(default)]
    aabb_size_m: Option<[f32; 3]>,
    #[serde(default)]
    maps: Maps,
    #[serde(default)]
    tile_m: f32,
    #[serde(default)]
    variant_of: Option<String>,
    #[serde(default = "default_variant_weight")]
    weight: u32,
    #[serde(default)]
    allow_flip_180: bool,
}

#[derive(Clone, Default, Deserialize)]
struct Maps {
    #[serde(default)]
    albedo: String,
    #[serde(default)]
    normal: String,
}

#[derive(Deserialize)]
struct ManifestFile {
    assets: Vec<Entry>,
}

impl Catalog {
    /// Empty catalog. Scatter uses placeholders and the ground stays procedural.
    pub fn empty() -> Self {
        Self {
            entries: Vec::new(),
            by_id: HashMap::new(),
            variant_pools: HashMap::new(),
            warned: RefCell::new(HashSet::new()),
            meshes: RefCell::new(HashMap::new()),
            skinned_scenes: RefCell::new(HashMap::new()),
            rider_part_meshes: RefCell::new(HashMap::new()),
            images: RefCell::new(HashMap::new()),
            street_paving_materials: RefCell::new(HashMap::new()),
            models_loaded: Cell::new(0),
            textures_loaded: Cell::new(0),
            sky_loaded: Cell::new(0),
            cold_mesh_budget: Cell::new(None),
            threaded_requested: RefCell::new(HashSet::new()),
        }
    }

    /// Load manifest family files. A missing directory or a rejected file is an empty catalog.
    pub fn load() -> Self {
        const MANIFESTS_ROOT: &str = "res://assets/manifests";
        let Some(dir) = DirAccess::open(MANIFESTS_ROOT) else {
            godot_error!("Penguin Pass: assets/manifests missing, using placeholders");
            return Self::empty();
        };
        let mut names = Vec::new();
        for index in 0..dir.get_files().len() {
            let Some(name) = dir.get_files().get(index) else {
                continue;
            };
            let name = name.to_string();
            if name.ends_with(".json") {
                names.push(name);
            }
        }
        names.sort();
        let mut entries = Vec::new();
        for name in &names {
            let path = format!("{MANIFESTS_ROOT}/{name}");
            let Some(file) = FileAccess::open(&path, ModeFlags::READ) else {
                godot_error!("Penguin Pass: asset manifest '{path}' missing or unreadable");
                return Self::empty();
            };
            let text = file.get_as_text().to_string();
            match serde_json::from_str::<ManifestFile>(&text) {
                Ok(manifest) => entries.extend(manifest.assets),
                Err(error) => {
                    godot_error!("Penguin Pass: asset manifest '{path}' rejected ({error})");
                    return Self::empty();
                }
            }
        }
        let by_id: HashMap<String, usize> = entries
            .iter()
            .enumerate()
            .map(|(index, entry)| (entry.id.clone(), index))
            .collect();
        if by_id.len() != entries.len() {
            godot_error!("Penguin Pass: duplicate asset ids across manifests, using placeholders");
            return Self::empty();
        }
        let catalog = Self::from_entries(entries);
        catalog.prefetch_g4_spike();
        catalog
    }

    fn from_entries(entries: Vec<Entry>) -> Self {
        let by_id: HashMap<String, usize> = entries
            .iter()
            .enumerate()
            .map(|(index, entry)| (entry.id.clone(), index))
            .collect();
        let mut variant_pools: HashMap<String, Vec<usize>> = HashMap::new();
        for (index, entry) in entries.iter().enumerate() {
            let Some(base_id) = entry.variant_of.as_deref() else {
                continue;
            };
            let Some(&base_index) = by_id.get(base_id) else {
                continue;
            };
            let pool = variant_pools
                .entry(base_id.to_owned())
                .or_insert_with(|| vec![base_index]);
            if !pool.contains(&index) {
                pool.push(index);
            }
        }
        Self {
            entries,
            by_id,
            variant_pools,
            warned: RefCell::new(HashSet::new()),
            meshes: RefCell::new(HashMap::new()),
            skinned_scenes: RefCell::new(HashMap::new()),
            rider_part_meshes: RefCell::new(HashMap::new()),
            images: RefCell::new(HashMap::new()),
            street_paving_materials: RefCell::new(HashMap::new()),
            models_loaded: Cell::new(0),
            textures_loaded: Cell::new(0),
            sky_loaded: Cell::new(0),
            cold_mesh_budget: Cell::new(None),
            threaded_requested: RefCell::new(HashSet::new()),
        }
    }

    /// Cached `street_paving.gdshader` material for one paved band signature.
    pub(crate) fn street_paving_material(
        &self,
        surface: &str,
        tint: [f32; 3],
        lift: f32,
        inner: f32,
    ) -> Gd<ShaderMaterial> {
        let key = StreetPavingMaterialKey::from_band(surface, tint, lift, inner);
        let mut cache = self.street_paving_materials.borrow_mut();
        if let Some(existing) = cache.get(&key) {
            return existing.clone();
        }
        let shader = load_world_shader("street_paving.gdshader");
        let mut material = ShaderMaterial::new_gd();
        material.set_shader(&shader);
        self.bind_road_surface(&mut material, surface);
        material.set_shader_parameter(
            "tint",
            &Vector3::new(tint[0], tint[1], tint[2]).to_variant(),
        );
        material.set_shader_parameter("band_lift", &lift.to_variant());
        material.set_shader_parameter("band_inner", &inner.to_variant());
        register_weather_material(&material, true);
        cache.insert(key, material.clone());
        material
    }

    /// Pace cold glTF loads during one world-upload `step` (see W3).
    pub fn begin_upload_step(&self, max_cold_meshes: u32) {
        self.cold_mesh_budget.set(Some(max_cold_meshes));
    }

    /// Lift cold-load pacing (`flush_sync` and non-upload callers).
    pub fn begin_upload_step_unlimited(&self) {
        self.cold_mesh_budget.set(None);
    }

    /// Ask the importer to decode ready scene and texture sidecars off the pick
    /// frame. Instantiate still happens later on the main thread.
    pub fn prefetch_g4_spike(&self) {
        for entry in &self.entries {
            if scene_import_ready(&entry.path) {
                self.request_threaded(&entry.path, "PackedScene");
            }
            if !entry.maps.albedo.is_empty() && texture_import_ready(&entry.maps.albedo) {
                self.request_threaded(&entry.maps.albedo, "Texture2D");
            }
            if !entry.maps.normal.is_empty() && texture_import_ready(&entry.maps.normal) {
                self.request_threaded(&entry.maps.normal, "Texture2D");
            }
            if (entry.kind == "sky" || entry.kind.contains("texture"))
                && texture_import_ready(&entry.path)
            {
                self.request_threaded(&entry.path, "Texture2D");
            }
        }
    }

    /// Manifest AABB size for `id`, without loading the mesh.
    #[must_use]
    pub fn manifest_aabb_size_m(&self, id: &str) -> Option<[f32; 3]> {
        let entry = self.entry(id)?;
        if let Some(size) = entry.aabb_size_m {
            return Some(size);
        }
        let base = entry.variant_of.as_deref()?;
        self.entry(base).and_then(|base| base.aabb_size_m)
    }

    /// Manifest entry exists but the single-mesh cache has no row yet.
    pub fn mesh_pending(&self, id: &str) -> bool {
        self.by_id.contains_key(id) && !self.meshes.borrow().contains_key(id)
    }

    /// True when `id` or any drop-in variant in `id`'s pool is still uncached.
    pub fn mesh_pool_pending(&self, id: &str) -> bool {
        if let Some(pool) = self.variant_pools.get(id) {
            pool.iter()
                .any(|&index| self.mesh_pending(&self.entries[index].id))
        } else {
            self.mesh_pending(id)
        }
    }

    /// Load at most one pending mesh from `id`'s drop-in variant pool (or `id` itself).
    pub fn touch_prop_pool(&self, id: &str) {
        if let Some(pool) = self.variant_pools.get(id) {
            let pending_id = pool
                .iter()
                .map(|&index| self.entries[index].id.as_str())
                .find(|entry_id| self.mesh_pending(entry_id))
                .map(str::to_owned);
            if let Some(entry_id) = pending_id {
                let _ = self.prop(&entry_id);
            }
        } else {
            let _ = self.prop(id);
        }
    }

    /// Deterministic weighted drop-in variant lookup for `id`, returning `(prop, flip_180)`.
    ///
    /// When no variants are registered for `id`, resolves `id` directly (still honoring
    /// `allow_flip_180` if set on the base entry). Falls back to `id` if a chosen variant
    /// mesh fails to load.
    pub fn prop_variant(&self, id: &str, seed: u64) -> Option<(ScatterProp, bool)> {
        let (chosen_id, flip_180) = self.resolve_variant(id, seed)?;
        if let Some(prop) = self.prop(&chosen_id) {
            return Some((prop, flip_180));
        }
        if chosen_id != id {
            let fallback_flip = self
                .by_id
                .get(id)
                .is_some_and(|&idx| self.entries[idx].allow_flip_180 && flip_180);
            return self.prop(id).map(|prop| (prop, fallback_flip));
        }
        None
    }

    fn resolve_variant(&self, id: &str, seed: u64) -> Option<(String, bool)> {
        let mixed = mix_variant_seed(seed);
        if let Some(pool) = self.variant_pools.get(id) {
            let total_weight: u64 = pool
                .iter()
                .map(|&index| u64::from(self.entries[index].weight.max(1)))
                .sum();
            let mut roll = mixed % total_weight.max(1);
            let mut chosen_index = pool[0];
            for &index in pool {
                let weight = u64::from(self.entries[index].weight.max(1));
                if roll < weight {
                    chosen_index = index;
                    break;
                }
                roll -= weight;
            }
            let entry = &self.entries[chosen_index];
            let flip = entry.allow_flip_180 && ((mixed >> 32) & 1) == 1;
            return Some((entry.id.clone(), flip));
        }
        let &index = self.by_id.get(id)?;
        let entry = &self.entries[index];
        let flip = entry.allow_flip_180 && ((mixed >> 32) & 1) == 1;
        Some((entry.id.clone(), flip))
    }

    /// Manifest entry exists but the skinned-scene cache has no row yet.
    pub fn skinned_scene_pending(&self, id: &str) -> bool {
        self.by_id.contains_key(id) && !self.skinned_scenes.borrow().contains_key(id)
    }

    /// Every scatter id for the layer is cached (success or failure).
    pub fn scatter_layer_meshes_ready(&self, layer: &ScatterLayer) -> bool {
        self.matching(&layer.kind, &layer.ids)
            .iter()
            .all(|index| self.meshes.borrow().contains_key(&self.entries[*index].id))
    }

    fn try_cold_mesh_load(&self) -> bool {
        match self.cold_mesh_budget.get() {
            None => true,
            Some(0) => false,
            Some(n) => {
                self.cold_mesh_budget.set(Some(n - 1));
                true
            }
        }
    }

    /// glTF files that actually loaded. Zero when the library is absent.
    pub fn loaded_models(&self) -> i32 {
        self.models_loaded.get()
    }

    /// Image files that actually loaded, including the sky.
    pub fn loaded_textures(&self) -> i32 {
        self.textures_loaded.get()
    }

    /// 1 when the sky image loaded, otherwise 0.
    pub fn loaded_sky(&self) -> i32 {
        self.sky_loaded.get()
    }

    /// True when this kind (or these ids) names at least one manifest entry.
    pub fn has_models(&self, kind: &str, ids: &[String]) -> bool {
        !self.matching(kind, ids).is_empty()
    }

    /// Loaded meshes for a scatter layer. Failed files are skipped and logged once.
    pub fn props_for(&self, layer: &ScatterLayer) -> Vec<ScatterProp> {
        let mut props = Vec::new();
        for index in self.matching(&layer.kind, &layer.ids) {
            let entry = &self.entries[index];
            let id = entry.id.clone();
            let path = entry.path.clone();
            let lift = entry.lift_m;
            let footprint_radius_m = entry.footprint_radius_m;
            if let Some(cached) = self.meshes.borrow().get(&id) {
                if let Some(prop) = cached {
                    props.push(ScatterProp {
                        mesh: prop.mesh.clone(),
                        lift: prop.lift,
                        footprint_radius_m: prop.footprint_radius_m,
                    });
                }
                continue;
            }
            match self.load_catalog_mesh(&id, &path, lift, footprint_radius_m) {
                MeshLoad::Pending => break,
                MeshLoad::Failed => {}
                MeshLoad::Ready(prop) => props.push(prop),
            }
        }
        if props.is_empty()
            && (!layer.ids.is_empty() || !layer.kind.is_empty())
            && self.scatter_layer_meshes_ready(layer)
        {
            self.warn_once(
                &format!("kind:{}", layer.kind),
                &format!(
                    "no model for scatter kind '{}' — using the placeholder",
                    layer.kind
                ),
            );
        }
        props
    }

    /// Model-space clearance rectangle for street prop planning (manifest AABB or radius).
    #[must_use]
    pub fn prop_footprint_rect(&self, prop_id: &str) -> pp_world::street::PropFootprintRect {
        let Some(&index) = self.by_id.get(prop_id) else {
            return pp_world::street::PropFootprintRect::from_radius(4.0);
        };
        let entry = &self.entries[index];
        if let (Some(min), Some(size)) = (entry.aabb_min_m, entry.aabb_size_m) {
            pp_world::street::PropFootprintRect::from_aabb(min, size)
        } else if entry.footprint_radius_m > 0.0 {
            pp_world::street::PropFootprintRect::from_radius(entry.footprint_radius_m)
        } else {
            pp_world::street::PropFootprintRect::from_radius(4.0)
        }
    }

    /// One manifest prop by id, using the same glTF cache as scatter layers.
    pub fn prop(&self, id: &str) -> Option<ScatterProp> {
        let index = *self.by_id.get(id)?;
        let entry = &self.entries[index];
        let path = entry.path.clone();
        let lift = entry.lift_m;
        let footprint_radius_m = entry.footprint_radius_m;
        if let Some(cached) = self.meshes.borrow().get(id) {
            return cached.as_ref().map(|prop| ScatterProp {
                mesh: prop.mesh.clone(),
                lift: prop.lift,
                footprint_radius_m: prop.footprint_radius_m,
            });
        }
        match self.load_catalog_mesh(id, &path, lift, footprint_radius_m) {
            MeshLoad::Ready(prop) => Some(prop),
            MeshLoad::Failed => None,
            MeshLoad::Pending => {
                // Landmark placers treat `None` as a missing id and do not
                // retry. If the threaded import is still decoding, take the
                // runtime glTF path for this call so the prop still appears.
                if !self.try_cold_mesh_load() {
                    return None;
                }
                match load_gltf(&path) {
                    Some(mesh) => {
                        match self.cache_loaded_mesh(id, mesh, lift, footprint_radius_m) {
                            MeshLoad::Ready(prop) => Some(prop),
                            MeshLoad::Pending | MeshLoad::Failed => None,
                        }
                    }
                    None => {
                        self.warn_once(id, &format!("could not load model '{id}' ({path})"));
                        self.meshes.borrow_mut().insert(id.to_owned(), None);
                        None
                    }
                }
            }
        }
    }

    /// Manifest kind string when the id is in the catalog.
    pub fn manifest_asset_kind(&self, id: &str) -> Option<&str> {
        self.by_id
            .get(id)
            .map(|index| self.entries[*index].kind.as_str())
    }

    /// Door-building classification for kit wall openings (matches occupancy rules).
    pub fn is_kit_door_building(&self, id: &str) -> bool {
        if pp_world::is_kit_door_landmark(id) {
            return true;
        }
        matches!(self.manifest_asset_kind(id), Some("building") | Some("hut"))
    }

    /// Door corridor half-width from manifest footprint (metres, before prop scale).
    pub fn kit_door_corridor_half_width_m(&self, id: &str) -> f32 {
        const MIN: f32 = 3.25;
        const DEFAULT: f32 = 3.5;
        let radius = self
            .by_id
            .get(id)
            .map(|index| self.entries[*index].footprint_radius_m)
            .unwrap_or(0.0);
        if radius > 0.0 {
            radius.max(MIN)
        } else {
            DEFAULT.max(MIN)
        }
    }

    fn load_catalog_mesh(
        &self,
        id: &str,
        path: &str,
        lift: f32,
        footprint_radius_m: f32,
    ) -> MeshLoad {
        if let Some(cached) = self.meshes.borrow().get(id) {
            return match cached {
                Some(prop) => MeshLoad::Ready(ScatterProp {
                    mesh: prop.mesh.clone(),
                    lift: prop.lift,
                    footprint_radius_m: prop.footprint_radius_m,
                }),
                None => MeshLoad::Failed,
            };
        }
        if scene_import_ready(path) {
            match self.threaded_status(path, "PackedScene") {
                THREAD_LOAD_IN_PROGRESS => return MeshLoad::Pending,
                THREAD_LOAD_LOADED => {
                    if !self.try_cold_mesh_load() {
                        return MeshLoad::Pending;
                    }
                    if let Some(packed) = self.take_threaded_scene(path)
                        && let Some(mesh) = mesh_from_packed_scene(&packed)
                    {
                        log_asset_load(path, "imported");
                        return self.cache_loaded_mesh(id, mesh, lift, footprint_radius_m);
                    }
                    self.warn_once(
                        &format!("import:{id}"),
                        &format!("imported load failed for '{id}' ({path}); using GLTFDocument"),
                    );
                    match load_gltf(path) {
                        Some(mesh) => {
                            log_asset_load(path, "raw");
                            return self.cache_loaded_mesh(id, mesh, lift, footprint_radius_m);
                        }
                        None => {
                            self.warn_once(id, &format!("could not load model '{id}' ({path})"));
                            self.meshes.borrow_mut().insert(id.to_owned(), None);
                            return MeshLoad::Failed;
                        }
                    }
                }
                THREAD_LOAD_FAILED | THREAD_LOAD_INVALID => {
                    self.drop_threaded(path);
                    self.warn_once(
                        &format!("import:{id}"),
                        &format!("imported load failed for '{id}' ({path}); using GLTFDocument"),
                    );
                }
                _ => return MeshLoad::Pending,
            }
        }
        if !self.try_cold_mesh_load() {
            return MeshLoad::Pending;
        }
        match load_gltf(path) {
            Some(mesh) => {
                log_asset_load(path, "raw");
                self.cache_loaded_mesh(id, mesh, lift, footprint_radius_m)
            }
            None => {
                self.warn_once(id, &format!("could not load model '{id}' ({path})"));
                self.meshes.borrow_mut().insert(id.to_owned(), None);
                MeshLoad::Failed
            }
        }
    }

    fn cache_loaded_mesh(
        &self,
        id: &str,
        mesh: Gd<Mesh>,
        lift: f32,
        footprint_radius_m: f32,
    ) -> MeshLoad {
        self.models_loaded.set(self.models_loaded.get() + 1);
        let prop = ScatterProp {
            mesh,
            lift,
            footprint_radius_m,
        };
        let out = ScatterProp {
            mesh: prop.mesh.clone(),
            lift: prop.lift,
            footprint_radius_m: prop.footprint_radius_m,
        };
        self.meshes.borrow_mut().insert(id.to_owned(), Some(prop));
        MeshLoad::Ready(out)
    }

    fn request_threaded(&self, path: &str, type_hint: &str) {
        let key = format!("{type_hint}:{path}");
        if !self.threaded_requested.borrow_mut().insert(key) {
            return;
        }
        let mut loader = ResourceLoader::singleton();
        // api-4-8 still hides typed load_threaded_* unless experimental-threads
        // is on, so keep the dynamic ResourceLoader calls.
        let _ = loader.call(
            "load_threaded_request",
            &[
                path.to_variant(),
                type_hint.to_variant(),
                false.to_variant(),
            ],
        );
    }

    fn threaded_status(&self, path: &str, type_hint: &str) -> i64 {
        self.request_threaded(path, type_hint);
        ResourceLoader::singleton()
            .call("load_threaded_get_status", &[path.to_variant()])
            .try_to::<i64>()
            .unwrap_or(0)
    }

    fn take_threaded_scene(&self, path: &str) -> Option<Gd<PackedScene>> {
        ResourceLoader::singleton()
            .call("load_threaded_get", &[path.to_variant()])
            .try_to::<Gd<PackedScene>>()
            .ok()
    }

    fn drop_threaded(&self, path: &str) {
        // Collect the failed request so the loader does not leak it.
        let _ = ResourceLoader::singleton().call("load_threaded_get", &[path.to_variant()]);
    }

    fn poll_threaded_scene(&self, path: &str) -> ThreadedScene {
        match self.threaded_status(path, "PackedScene") {
            THREAD_LOAD_IN_PROGRESS => ThreadedScene::Pending,
            THREAD_LOAD_LOADED => match self.take_threaded_scene(path) {
                Some(packed) => ThreadedScene::Ready(packed),
                None => ThreadedScene::Failed,
            },
            THREAD_LOAD_FAILED | THREAD_LOAD_INVALID => {
                self.drop_threaded(path);
                ThreadedScene::Failed
            }
            _ => ThreadedScene::Pending,
        }
    }

    fn poll_threaded_texture(&self, path: &str) -> ThreadedTexture {
        self.request_threaded(path, "Texture2D");
        let mut loader = ResourceLoader::singleton();
        let status = loader
            .call("load_threaded_get_status", &[path.to_variant()])
            .try_to::<i64>()
            .unwrap_or(0);
        match status {
            THREAD_LOAD_IN_PROGRESS => ThreadedTexture::Pending,
            THREAD_LOAD_LOADED => {
                let resource = loader.call("load_threaded_get", &[path.to_variant()]);
                match resource.try_to::<Gd<Texture2D>>() {
                    Ok(texture) => ThreadedTexture::Ready(texture),
                    Err(_) => ThreadedTexture::Failed,
                }
            }
            THREAD_LOAD_FAILED | THREAD_LOAD_INVALID => {
                let _ = loader.call("load_threaded_get", &[path.to_variant()]);
                ThreadedTexture::Failed
            }
            _ => ThreadedTexture::Pending,
        }
    }

    /// One skinned glTF scene by id (fans and pasture animals).
    pub fn skinned_scene(&self, id: &str) -> Option<Gd<PackedScene>> {
        let index = *self.by_id.get(id)?;
        let entry = &self.entries[index];
        let path = entry.path.clone();
        if let Some(cached) = self.skinned_scenes.borrow().get(id) {
            return cached.clone();
        }
        if !self.try_cold_mesh_load() {
            return None;
        }
        let loaded = self.load_skinned_scene(&path);
        if loaded.is_some() {
            self.models_loaded.set(self.models_loaded.get() + 1);
        }
        if loaded.is_none() {
            self.warn_once(id, &format!("could not load skinned scene '{id}' ({path})"));
        }
        let out = loaded.clone();
        self.skinned_scenes
            .borrow_mut()
            .insert(id.to_owned(), loaded);
        out
    }

    fn load_skinned_scene(&self, path: &str) -> Option<Gd<PackedScene>> {
        if scene_import_ready(path) {
            match self.poll_threaded_scene(path) {
                ThreadedScene::Ready(packed) => {
                    if tune_skinned_packed_scene(&packed) {
                        log_asset_load(path, "imported");
                        return Some(packed);
                    }
                    self.warn_once(
                        &format!("import-skin:{path}"),
                        &format!("imported skinned scene failed for ({path}); using GLTFDocument"),
                    );
                }
                ThreadedScene::Pending | ThreadedScene::Failed => {
                    // Fall through to runtime GLTFDocument while import decodes or after failure.
                }
            }
        }
        let scene = load_gltf_skinned_scene(path)?;
        log_asset_load(path, "raw");
        Some(scene)
    }

    fn load_part_meshes(&self, path: &str) -> Option<Vec<NamedPart>> {
        if scene_import_ready(path) {
            match self.poll_threaded_scene(path) {
                ThreadedScene::Ready(packed) => {
                    if let Some(parts) = parts_from_packed_scene(&packed) {
                        log_asset_load(path, "imported");
                        return Some(parts);
                    }
                    self.warn_once(
                        &format!("import-parts:{path}"),
                        &format!("imported part load failed for ({path}); using GLTFDocument"),
                    );
                }
                ThreadedScene::Pending | ThreadedScene::Failed => {
                    // Named-part callers may not retry. Take the runtime glTF
                    // path for this call so rider kits, animals, and fans still
                    // resolve while decode is in flight or after a failed import.
                }
            }
        }
        let parts = load_gltf_parts(path);
        if parts.is_some() {
            log_asset_load(path, "raw");
        }
        parts
    }

    /// Hero bike or rider glTF by id, preserving Blender PBR roughness and metallic.
    pub fn rider_part_prop(&self, id: &str) -> Option<PartProp> {
        let index = *self.by_id.get(id)?;
        let entry = &self.entries[index];
        let path = entry.path.clone();
        let footprint_radius_m = entry.footprint_radius_m;
        if let Some(cached) = self.rider_part_meshes.borrow().get(id) {
            return cached.clone();
        }
        if !self.try_cold_mesh_load() {
            return None;
        }
        let loaded = self.load_part_meshes(&path).map(|parts| PartProp {
            parts,
            footprint_radius_m,
        });
        if loaded.is_some() {
            self.models_loaded.set(self.models_loaded.get() + 1);
        }
        if loaded.is_none() {
            self.warn_once(id, &format!("could not load model '{id}' ({path})"));
        }
        let out = loaded.clone();
        self.rider_part_meshes
            .borrow_mut()
            .insert(id.to_owned(), loaded);
        out
    }

    /// Whether any of the first four ground layers have a manifest texture entry.
    pub fn has_ground_textures(&self, theme: &crate::theme::Theme) -> bool {
        theme
            .ground
            .iter()
            .take(4)
            .any(|layer| self.entry(&layer.texture).is_some())
    }

    /// Bind up to four ground textures. Returns whether any real image loaded.
    pub fn bind_ground(
        &self,
        material: &mut Gd<godot::classes::ShaderMaterial>,
        theme: &crate::theme::Theme,
    ) -> bool {
        let mut any = false;
        for (index, layer) in theme.ground.iter().take(4).enumerate() {
            let tile = self.tile_of(&layer.texture).unwrap_or(4.0);
            if !layer.normal.is_empty() {
                self.warn_once(
                    &format!("normal:{}", layer.normal),
                    &format!(
                        "ground normal '{}' is named; the terrain shader uses the albedo only",
                        layer.normal
                    ),
                );
            }
            let albedo = self.texture_or_color(&layer.texture, "albedo", layer.color);
            any = any || self.entry(&layer.texture).is_some();
            material.set_shader_parameter(&format!("layer{index}"), &albedo.to_variant());
            material.set_shader_parameter(&format!("tile{index}"), &tile.to_variant());
        }
        for index in theme.ground.len()..4 {
            material.set_shader_parameter(
                &format!("layer{index}"),
                &solid([1.0, 1.0, 1.0]).to_variant(),
            );
            material.set_shader_parameter(&format!("tile{index}"), &4.0_f32.to_variant());
        }
        material.set_shader_parameter("textured", &(if any { 1.0_f32 } else { 0.0 }).to_variant());
        let cliff_id = match theme.ground_style.as_str() {
            "desert_sand" | "vineyard_rows" | "salt_playa" => "cliff_sandstone",
            "jungle_canopy" | "gorge_limestone" => "cliff_karst",
            "cinder_ash" => "cliff_basalt",
            _ => "cliff_granite",
        };
        let cliff_albedo = self.texture_of(cliff_id, "albedo");
        let cliff_normal = self.texture_of(cliff_id, "normal");
        let has_cliff = cliff_albedo.is_some() && cliff_normal.is_some();
        let cliff_tile = self.tile_of(cliff_id).unwrap_or(14.0);
        material.set_shader_parameter(
            "cliff_tex",
            &cliff_albedo
                .unwrap_or_else(|| solid([0.55, 0.55, 0.55]))
                .to_variant(),
        );
        material.set_shader_parameter(
            "cliff_normal",
            &cliff_normal
                .unwrap_or_else(|| solid([0.5, 0.5, 1.0]))
                .to_variant(),
        );
        material.set_shader_parameter("cliff_tile_m", &cliff_tile.to_variant());
        material.set_shader_parameter(
            "has_cliff_tex",
            &(if has_cliff { 1.0_f32 } else { 0.0 }).to_variant(),
        );
        any
    }

    /// Bind asphalt albedo/normal, rare road-wear stamps, and gravel.
    /// Returns whether the asphalt image loaded.
    pub fn bind_road(&self, material: &mut Gd<godot::classes::ShaderMaterial>) -> bool {
        let asphalt = self.texture_of("road_asphalt", "albedo");
        let asphalt_normal = self.texture_of("road_asphalt", "normal");
        let stamps = self.texture_of("road_asphalt_stamps", "albedo");
        let stamps_normal = self.texture_of("road_asphalt_stamps", "normal");
        let gravel = self.texture_of("ground_gravel", "albedo");
        let loaded = asphalt.is_some();
        let normal_loaded = asphalt_normal.is_some();
        let stamps_loaded = stamps.is_some();
        material.set_shader_parameter(
            "asphalt_tex",
            &asphalt
                .unwrap_or_else(|| solid([0.34, 0.34, 0.35]))
                .to_variant(),
        );
        material.set_shader_parameter(
            "asphalt_normal",
            &asphalt_normal
                .unwrap_or_else(|| solid([0.5, 0.5, 1.0]))
                .to_variant(),
        );
        material.set_shader_parameter(
            "stamp_tex",
            &stamps
                .unwrap_or_else(|| solid([0.0, 0.0, 0.0]))
                .to_variant(),
        );
        material.set_shader_parameter(
            "stamp_normal",
            &stamps_normal
                .unwrap_or_else(|| solid([0.5, 0.5, 1.0]))
                .to_variant(),
        );
        material.set_shader_parameter(
            "gravel_tex",
            &gravel
                .unwrap_or_else(|| solid([0.48, 0.42, 0.32]))
                .to_variant(),
        );
        material.set_shader_parameter(
            "asphalt_tile",
            &self.tile_of("road_asphalt").unwrap_or(4.0).to_variant(),
        );
        material.set_shader_parameter(
            "gravel_tile",
            &self.tile_of("ground_gravel").unwrap_or(3.0).to_variant(),
        );
        material.set_shader_parameter(
            "textured",
            &(if loaded { 1.0_f32 } else { 0.0 }).to_variant(),
        );
        material.set_shader_parameter(
            "has_normal",
            &(if normal_loaded { 1.0_f32 } else { 0.0 }).to_variant(),
        );
        material.set_shader_parameter(
            "has_stamps",
            &(if stamps_loaded { 1.0_f32 } else { 0.0 }).to_variant(),
        );
        loaded
    }

    /// Bind a stylized road ribbon: surface albedo/normal, gravel shoulder, and flags.
    pub fn bind_road_surface(
        &self,
        material: &mut Gd<godot::classes::ShaderMaterial>,
        id: &str,
    ) -> bool {
        let albedo = self.texture_of(id, "albedo");
        let normal = self.texture_of(id, "normal");
        let loaded = albedo.is_some();
        let normal_loaded = normal.is_some();
        material.set_shader_parameter(
            "surface_tex",
            &albedo
                .unwrap_or_else(|| solid([0.42, 0.42, 0.44]))
                .to_variant(),
        );
        material.set_shader_parameter(
            "surface_normal",
            &normal
                .unwrap_or_else(|| solid([0.5, 0.5, 1.0]))
                .to_variant(),
        );
        material.set_shader_parameter(
            "surface_tile",
            &self.tile_of(id).unwrap_or(3.0).to_variant(),
        );
        let gravel = self
            .texture_of("road_gravel", "albedo")
            .or_else(|| self.texture_of("ground_gravel", "albedo"));
        material.set_shader_parameter(
            "gravel_tex",
            &gravel
                .unwrap_or_else(|| solid([0.48, 0.42, 0.32]))
                .to_variant(),
        );
        material.set_shader_parameter(
            "gravel_tile",
            &self
                .tile_of("road_gravel")
                .or_else(|| self.tile_of("ground_gravel"))
                .unwrap_or(3.5)
                .to_variant(),
        );
        material.set_shader_parameter(
            "textured",
            &(if loaded { 1.0_f32 } else { 0.0 }).to_variant(),
        );
        material.set_shader_parameter(
            "has_normal",
            &(if normal_loaded { 1.0_f32 } else { 0.0 }).to_variant(),
        );
        loaded
    }

    fn bind_trail_surface(
        &self,
        material: &mut Gd<godot::classes::ShaderMaterial>,
        id: &str,
        fallback_id: &str,
        fallback_color: [f32; 3],
        default_tile: f32,
    ) -> bool {
        let albedo = self
            .texture_of(id, "albedo")
            .or_else(|| self.texture_of(fallback_id, "albedo"));
        let normal = self.texture_of(id, "normal");
        let loaded = albedo.is_some();
        let normal_loaded = normal.is_some();
        material.set_shader_parameter(
            "surface_tex",
            &albedo.unwrap_or_else(|| solid(fallback_color)).to_variant(),
        );
        material.set_shader_parameter(
            "surface_normal",
            &normal
                .unwrap_or_else(|| solid([0.5, 0.5, 1.0]))
                .to_variant(),
        );
        material.set_shader_parameter(
            "surface_tile",
            &self
                .tile_of(id)
                .or_else(|| self.tile_of(fallback_id))
                .unwrap_or(default_tile)
                .to_variant(),
        );
        material.set_shader_parameter(
            "textured",
            &(if loaded { 1.0_f32 } else { 0.0_f32 }).to_variant(),
        );
        material.set_shader_parameter(
            "has_normal",
            &(if normal_loaded { 1.0_f32 } else { 0.0_f32 }).to_variant(),
        );
        loaded
    }

    /// Bind the gravel ground texture for trail ribbon shaders.
    pub fn bind_trail_gravel(&self, material: &mut Gd<godot::classes::ShaderMaterial>) -> bool {
        self.bind_trail_surface(
            material,
            "trail_gravel",
            "ground_gravel",
            [0.56, 0.48, 0.37],
            2.0,
        )
    }

    /// Bind the forest-floor texture as duff for trail dirt shaders.
    pub fn bind_trail_duff(&self, material: &mut Gd<godot::classes::ShaderMaterial>) -> bool {
        self.bind_trail_surface(
            material,
            "trail_dirt",
            "ground_forest",
            [0.42, 0.30, 0.20],
            2.2,
        )
    }

    /// Equirectangular sky, if the manifest names one and the file loads.
    pub fn sky_texture(&self) -> Option<Gd<Texture2D>> {
        let entry = self.entries.iter().find(|entry| entry.kind == "sky")?;
        let path = entry.path.clone();
        let id = entry.id.clone();
        let image = self.image_file(&path);
        if image.is_some() {
            self.sky_loaded.set(1);
        } else {
            self.warn_once(&id, &format!("could not load sky '{id}' ({path})"));
        }
        image
    }

    fn matching(&self, kind: &str, ids: &[String]) -> Vec<usize> {
        if !ids.is_empty() {
            return ids
                .iter()
                .filter_map(|id| self.by_id.get(id).copied())
                .collect();
        }
        self.entries
            .iter()
            .enumerate()
            .filter(|(_, entry)| kind_matches(kind, &entry.kind))
            .map(|(index, _)| index)
            .collect()
    }

    fn entry(&self, id: &str) -> Option<&Entry> {
        self.by_id.get(id).map(|index| &self.entries[*index])
    }

    fn tile_of(&self, id: &str) -> Option<f32> {
        let tile = self.entry(id)?.tile_m;
        (tile > 0.0).then_some(tile)
    }

    fn texture_of(&self, id: &str, slot: &str) -> Option<Gd<Texture2D>> {
        let entry = self.entry(id)?;
        let path = match slot {
            "albedo" => {
                if entry.maps.albedo.is_empty() {
                    entry.path.clone()
                } else {
                    entry.maps.albedo.clone()
                }
            }
            "normal" if !entry.maps.normal.is_empty() => entry.maps.normal.clone(),
            _ => String::new(),
        };
        if path.is_empty() {
            return None;
        }
        let image = self.image_file(&path);
        if image.is_none() {
            self.warn_once(
                &format!("{id}:{slot}"),
                &format!("could not load {slot} for '{id}'"),
            );
        }
        image
    }

    fn texture_or_color(&self, id: &str, slot: &str, color: [f32; 3]) -> Gd<Texture2D> {
        self.texture_of(id, slot).unwrap_or_else(|| solid(color))
    }

    fn image_file(&self, path: &str) -> Option<Gd<Texture2D>> {
        if let Some(cached) = self.images.borrow().get(path) {
            return cached.clone();
        }
        let loaded = self.load_catalog_texture(path);
        if loaded.is_some() {
            self.textures_loaded.set(self.textures_loaded.get() + 1);
        }
        self.images
            .borrow_mut()
            .insert(path.to_string(), loaded.clone());
        loaded
    }

    fn load_catalog_texture(&self, path: &str) -> Option<Gd<Texture2D>> {
        if texture_import_ready(path) {
            match self.poll_threaded_texture(path) {
                ThreadedTexture::Ready(texture) => {
                    log_asset_load(path, "imported");
                    return Some(texture);
                }
                ThreadedTexture::Pending | ThreadedTexture::Failed => {
                    if let Some(texture) = load_imported_texture(path) {
                        log_asset_load(path, "imported");
                        return Some(texture);
                    }
                    self.warn_once(
                        &format!("import-tex:{path}"),
                        &format!("imported texture load failed for ({path}); using Image.load"),
                    );
                }
            }
        }
        let loaded = load_image(path);
        if loaded.is_some() {
            log_asset_load(path, "raw");
        }
        loaded
    }

    fn warn_once(&self, key: &str, message: &str) {
        if self.warned.borrow_mut().insert(key.to_string()) {
            godot_error!("Penguin Pass: {message}");
        }
    }
}

fn kind_matches(wanted: &str, have: &str) -> bool {
    if wanted == have {
        return true;
    }
    wanted == "tree" && have.starts_with("tree")
}

const THREAD_LOAD_INVALID: i64 = 0;
const THREAD_LOAD_IN_PROGRESS: i64 = 1;
const THREAD_LOAD_FAILED: i64 = 2;
const THREAD_LOAD_LOADED: i64 = 3;

enum MeshLoad {
    Pending,
    Failed,
    Ready(ScatterProp),
}

enum ThreadedScene {
    Pending,
    Failed,
    Ready(Gd<PackedScene>),
}

enum ThreadedTexture {
    Pending,
    Failed,
    Ready(Gd<Texture2D>),
}

fn g4_spike_enabled() -> bool {
    let from_os = Os::singleton()
        .get_environment("PENGUIN_PASS_G4_SPIKE")
        .to_string();
    if from_os == "1" {
        return true;
    }
    std::env::var("PENGUIN_PASS_G4_SPIKE").ok().as_deref() == Some("1")
}

fn log_asset_load(path: &str, source: &str) {
    if g4_spike_enabled() {
        godot_print!("PENGUIN_PASS_G4_SPIKE path={path} source={source}");
    }
}

/// Godot 4.8 keeps `Mesh.surface_get_lods` off ClassDB. `ImporterMesh.from_mesh`
/// is the runtime equivalent and copies any LOD index arrays the mesh already has.
fn mesh_lod_count(mesh: &Gd<Mesh>) -> i32 {
    let Some(importer) = ImporterMesh::from_mesh(mesh) else {
        return 0;
    };
    let mut total = 0;
    for surface in 0..importer.get_surface_count() {
        total += importer.get_surface_lod_count(surface);
    }
    total
}

/// Runtime `GLTFDocument` does not generate mesh LODs. Match the 4.8 scene
/// importer (`lods/normal_merge_angle` default 20°) on the main-thread load path.
fn generate_mesh_lods(mesh: Gd<Mesh>) -> Gd<Mesh> {
    if mesh_lod_count(&mesh) > 0 {
        return mesh;
    }
    let Some(mut importer) = ImporterMesh::from_mesh(&mesh) else {
        return mesh;
    };
    let bones = VarArray::new();
    importer.generate_lods(20.0, 60.0, &bones);
    importer
        .get_mesh()
        .map(|lod_mesh| lod_mesh.upcast::<Mesh>())
        .unwrap_or(mesh)
}

/// True only for a real scene import. Export's `importer="keep"` sidecar is
/// not enough: `ResourceLoader.exists` is then true and `load` still fails.
fn scene_import_ready(path: &str) -> bool {
    import_sidecar_has(path, "importer=\"scene\"")
}

/// True only for a real texture import. `importer="keep"` is not ready.
/// UI/2D uses `importer="texture"`. 3D/world maps use
/// `importer="streamed_texture_2d"`.
fn texture_import_ready(path: &str) -> bool {
    import_sidecar_has(path, "importer=\"texture\"")
        || import_sidecar_has(path, "importer=\"streamed_texture_2d\"")
}

fn import_sidecar_has(path: &str, needle: &str) -> bool {
    let sidecar = format!("{path}.import");
    let Some(file) = FileAccess::open(&sidecar, ModeFlags::READ) else {
        return false;
    };
    file.get_as_text().to_string().contains(needle)
}

fn load_imported_texture(path: &str) -> Option<Gd<Texture2D>> {
    let mut loader = ResourceLoader::singleton();
    let resource = loader.load_ex(path).type_hint("Texture2D").done()?;
    resource.try_cast::<Texture2D>().ok()
}

fn mesh_from_packed_scene(packed: &Gd<PackedScene>) -> Option<Gd<Mesh>> {
    let scene = packed.instantiate()?;
    let mut mesh = find_mesh(&scene)?;
    scene.free();
    tune_prop_materials(&mut mesh);
    Some(mesh)
}

const FAN_CLIP_NAMES: &[&str] = &["Idle", "Wave", "Cheer"];

fn tune_skinned_packed_scene(packed: &Gd<PackedScene>) -> bool {
    let Some(scene) = packed.instantiate() else {
        return false;
    };
    if let Some(mut mesh) = find_mesh(&scene) {
        tune_prop_materials(&mut mesh);
    }
    if let Some(player) = find_animation_player(&scene) {
        tune_fan_animation_loops(&player);
    }
    scene.free();
    true
}

fn tune_skinned_raw_scene_graph(scene: &Gd<Node>) {
    if let Some(mesh) = find_mesh(scene) {
        let mut with_lods = generate_mesh_lods(mesh);
        tune_prop_materials(&mut with_lods);
        if let Some(mut mesh_node) = find_mesh_instance(scene) {
            mesh_node.set_mesh(&with_lods);
        }
    }
    if let Some(player) = find_animation_player(scene) {
        tune_fan_animation_loops(&player);
    }
}

fn tune_fan_animation_loops(player: &Gd<AnimationPlayer>) {
    for &clip in FAN_CLIP_NAMES {
        if let Some(mut anim) = fan_animation_resource(player, clip) {
            anim.set_loop_mode(LoopMode::LINEAR);
        }
    }
}

pub(crate) fn fan_animation_length(player: &Gd<AnimationPlayer>, name: &str) -> Option<f64> {
    fan_animation_resource(player, name).map(|anim| anim.get_length())
}

fn fan_animation_resource(player: &Gd<AnimationPlayer>, name: &str) -> Option<Gd<Animation>> {
    let libraries = player.get_animation_library_list();
    for index in 0..libraries.len() {
        let Some(lib_name) = libraries.get(index) else {
            continue;
        };
        let Some(lib) = player.get_animation_library(&lib_name) else {
            continue;
        };
        if let Some(anim) = lib.get_animation(&StringName::from(name)) {
            return Some(anim);
        }
    }
    None
}

fn find_mesh_instance(node: &Gd<Node>) -> Option<Gd<MeshInstance3D>> {
    if let Ok(mesh_node) = node.clone().try_cast::<MeshInstance3D>() {
        return Some(mesh_node);
    }
    for child in node.get_children().iter_shared() {
        if let Some(found) = find_mesh_instance(&child) {
            return Some(found);
        }
    }
    None
}

fn find_animation_player(node: &Gd<Node>) -> Option<Gd<AnimationPlayer>> {
    if let Ok(player) = node.clone().try_cast::<AnimationPlayer>() {
        return Some(player);
    }
    for child in node.get_children().iter_shared() {
        if let Some(found) = find_animation_player(&child) {
            return Some(found);
        }
    }
    None
}

fn load_gltf_skinned_scene(path: &str) -> Option<Gd<PackedScene>> {
    let mut document = GltfDocument::new_gd();
    let state = GltfState::new_gd();
    let error = document.append_from_file(path, &state);
    if error != Error::OK {
        return None;
    }
    let scene = document.generate_scene(&state)?;
    tune_skinned_raw_scene_graph(&scene);
    let mut packed = PackedScene::new_gd();
    if packed.pack(&scene) != Error::OK {
        scene.free();
        return None;
    }
    scene.free();
    Some(packed)
}

fn load_gltf(path: &str) -> Option<Gd<Mesh>> {
    let mut document = GltfDocument::new_gd();
    let state = GltfState::new_gd();
    let error = document.append_from_file(path, &state);
    if error != Error::OK {
        return None;
    }
    // `generate_scene` returns a node that is not in the tree. Dropping the
    // `Gd` does not free it, so the imported graph — and the mesh, materials,
    // and textures it still references — stays alive until shutdown. The
    // renderer then frees those leftover RIDs, and ObjectDB frees the nodes
    // afterwards, which frees the same RIDs again. The release export aborts
    // with "double free or corruption". Take the mesh ref, then free the graph
    // while the engine is still up.
    let scene = document.generate_scene(&state)?;
    let mesh = find_mesh(&scene)?;
    scene.free();
    let mut mesh = generate_mesh_lods(mesh);
    tune_prop_materials(&mut mesh);
    Some(mesh)
}

fn parts_from_packed_scene(packed: &Gd<PackedScene>) -> Option<Vec<NamedPart>> {
    let scene = packed.instantiate()?;
    let mut parts = Vec::new();
    collect_gltf_parts(&scene, Vector3::ZERO, true, &mut parts);
    scene.free();
    (!parts.is_empty()).then_some(parts)
}

fn load_gltf_parts(path: &str) -> Option<Vec<NamedPart>> {
    let mut document = GltfDocument::new_gd();
    let state = GltfState::new_gd();
    let error = document.append_from_file(path, &state);
    if error != Error::OK {
        return None;
    }
    // Same shutdown double-free guard as `load_gltf`: extract meshes and node
    // offsets, then free the unattached scene graph immediately.
    let scene = document.generate_scene(&state)?;
    let mut parts = Vec::new();
    collect_gltf_parts(&scene, Vector3::ZERO, true, &mut parts);
    scene.free();
    for part in &mut parts {
        part.mesh = generate_mesh_lods(part.mesh.clone());
    }
    (!parts.is_empty()).then_some(parts)
}

fn collect_gltf_parts(
    node: &Gd<Node>,
    parent_offset: Vector3,
    is_root: bool,
    out: &mut Vec<NamedPart>,
) {
    let local_offset = if is_root {
        Vector3::ZERO
    } else if let Ok(node3d) = node.clone().try_cast::<Node3D>() {
        node3d.get_position()
    } else {
        Vector3::ZERO
    };
    let offset = parent_offset + local_offset;
    if let Ok(mesh_node) = node.clone().try_cast::<MeshInstance3D>()
        && let Some(mesh) = mesh_node.get_mesh()
    {
        out.push(NamedPart {
            name: mesh_node.get_name().to_string(),
            mesh,
            rest_offset: offset,
        });
    }
    for child in node.get_children().iter_shared() {
        collect_gltf_parts(&child, offset, false, out);
    }
}

fn tune_prop_materials(mesh: &mut Gd<Mesh>) {
    let count = mesh.get_surface_count();
    for surface in 0..count {
        let Some(material) = mesh.surface_get_material(surface) else {
            continue;
        };
        let Ok(mut mat) = material.try_cast::<StandardMaterial3D>() else {
            continue;
        };
        mat.set_specular_mode(SpecularMode::DISABLED);
        mat.set_metallic(0.0);
        mat.set_specular(0.0);
        let roughness = mat.get_roughness().max(0.96);
        mat.set_roughness(roughness);
        // Godot 4.7's GLTFDocument leaves `vertex_color_use_as_albedo` false on
        // surface 0 even when the primitive carries `COLOR_0` (breaking single-
        // material props painted via vertex colours). Enable it whenever the
        // imported surface actually has a vertex-colour array, per glTF 2.0.
        let arrays = mesh.surface_get_arrays(surface);
        let color_slot = ArrayType::COLOR.ord() as usize;
        if color_slot < arrays.len() && !arrays.at(color_slot).is_nil() {
            mat.set_flag(Flags::ALBEDO_FROM_VERTEX_COLOR, true);
        }
        if is_foliage_material(&mat) {
            mat.set_diffuse_mode(DiffuseMode::LAMBERT_WRAP);
        }
        mesh.surface_set_material(surface, &mat.upcast::<Material>());
    }
}

fn is_foliage_material(mat: &Gd<StandardMaterial3D>) -> bool {
    let transparency = mat.get_transparency();
    if transparency == Transparency::ALPHA_SCISSOR || transparency == Transparency::ALPHA_HASH {
        return true;
    }
    const FOLIAGE: &[&str] = &[
        "leaf", "leaves", "grass", "flower", "foliage", "bush", "fern",
    ];
    let label = mat.get("resource_name").to_string();
    let name = label.to_ascii_lowercase();
    FOLIAGE.iter().any(|token| name.contains(token))
}

fn find_mesh(node: &Gd<Node>) -> Option<Gd<Mesh>> {
    if let Ok(mesh_node) = node.clone().try_cast::<MeshInstance3D>()
        && let Some(mesh) = mesh_node.get_mesh()
    {
        return Some(mesh);
    }
    for child in node.get_children().iter_shared() {
        if let Some(mesh) = find_mesh(&child) {
            return Some(mesh);
        }
    }
    None
}

fn load_image(path: &str) -> Option<Gd<Texture2D>> {
    let mut image = Image::new_gd();
    if image.load(path) != Error::OK {
        return None;
    }
    let _mipmaps = image.generate_mipmaps();
    ImageTexture::create_from_image(&image).map(|texture| texture.upcast::<Texture2D>())
}

impl pp_world::street::StreetPropFootprint for Catalog {
    fn footprint_rect(&self, prop_id: &str) -> pp_world::street::PropFootprintRect {
        self.prop_footprint_rect(prop_id)
    }
}

fn solid(color: [f32; 3]) -> Gd<Texture2D> {
    let mut image = Image::create_empty(1, 1, false, godot::classes::image::Format::RGB8)
        .unwrap_or_else(Image::new_gd);
    image.set_pixel(0, 0, Color::from_rgb(color[0], color[1], color[2]));
    ImageTexture::create_from_image(&image)
        .unwrap_or_else(ImageTexture::new_gd)
        .upcast::<Texture2D>()
}

/// Deterministic spatial seed for drop-in prop variant selection at world `(wx, wz)`.
pub fn variant_seed_xz(wx: f32, wz: f32) -> u64 {
    let qx = (wx * 4.0).round() as i64 as u64;
    let qz = (wz * 4.0).round() as i64 as u64;
    mix_variant_seed(qx.wrapping_mul(0x9E37_79B9_7F4A_7C15) ^ qz.rotate_left(27))
}

fn mix_variant_seed(mut z: u64) -> u64 {
    z = z.wrapping_add(0x9E37_79B9_7F4A_7C15);
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    z ^ (z >> 31)
}

#[cfg(test)]
mod variant_tests {
    use super::{Catalog, Entry, Maps, variant_seed_xz};

    fn entry(id: &str, variant_of: Option<&str>, weight: u32, allow_flip_180: bool) -> Entry {
        Entry {
            id: id.to_owned(),
            kind: "landmark".to_owned(),
            path: format!("res://assets/penguin-pass/models/{id}.gltf"),
            lift_m: 0.0,
            footprint_radius_m: 4.0,
            aabb_min_m: None,
            aabb_size_m: None,
            maps: Maps::default(),
            tile_m: 0.0,
            variant_of: variant_of.map(str::to_owned),
            weight,
            allow_flip_180,
        }
    }

    #[test]
    fn drop_in_variant_pool_weights_and_flips_deterministically() {
        let catalog = Catalog::from_entries(vec![
            entry("pp_jungle_ruin_wall", None, 1, true),
            entry(
                "pp_jungle_ruin_wall_intact",
                Some("pp_jungle_ruin_wall"),
                4,
                true,
            ),
            entry(
                "pp_jungle_ruin_wall_mossy",
                Some("pp_jungle_ruin_wall"),
                3,
                true,
            ),
            entry("pp_quay_wall", None, 1, false),
        ]);

        let mut counts = std::collections::HashMap::new();
        let mut flips = 0usize;
        let samples = 800usize;
        for i in 0..samples {
            let seed = variant_seed_xz(i as f32 * 8.0, 12.0);
            let (id, flip) = catalog
                .resolve_variant("pp_jungle_ruin_wall", seed)
                .expect("variant");
            let again = catalog
                .resolve_variant("pp_jungle_ruin_wall", seed)
                .expect("deterministic");
            assert_eq!((id.clone(), flip), again);
            *counts.entry(id).or_insert(0usize) += 1;
            if flip {
                flips += 1;
            }
        }

        let intact = counts
            .get("pp_jungle_ruin_wall_intact")
            .copied()
            .unwrap_or(0);
        let mossy = counts
            .get("pp_jungle_ruin_wall_mossy")
            .copied()
            .unwrap_or(0);
        let hero = counts.get("pp_jungle_ruin_wall").copied().unwrap_or(0);
        assert!(
            intact > mossy,
            "expected intact ({intact}) > mossy ({mossy})"
        );
        assert!(mossy > hero, "expected mossy ({mossy}) > hero ({hero})");
        assert!(
            hero > 40 && hero < 170,
            "expected ~12.5% hero, got {hero}/{samples}"
        );
        assert!(
            flips > 300 && flips < 500,
            "expected ~50% 180-deg flips, got {flips}/{samples}"
        );

        // Non-pooled, non-flippable prop resolves to itself with flip = false.
        for i in 0..20 {
            let (id, flip) = catalog
                .resolve_variant("pp_quay_wall", variant_seed_xz(i as f32 * 8.0, 0.0))
                .expect("quay");
            assert_eq!(id, "pp_quay_wall");
            assert!(!flip);
        }
        assert!(catalog.resolve_variant("pp_missing", 0).is_none());
    }
}
