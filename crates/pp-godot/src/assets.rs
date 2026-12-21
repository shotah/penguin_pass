//! Runtime asset library. Reads `res://assets/manifests/*.json` and loads glTF
//! and images with `GLTFDocument` and `Image.load`. A missing manifests
//! directory, a broken file, duplicate ids, or an unknown id falls back to the
//! procedural placeholders. The game still starts when `godot/assets/` is absent.

use std::cell::{Cell, RefCell};
use std::collections::{HashMap, HashSet};

use godot::classes::base_material_3d::{DiffuseMode, Flags, SpecularMode, Transparency};
use godot::classes::file_access::ModeFlags;
use godot::classes::mesh::ArrayType;
use godot::classes::{
    DirAccess, FileAccess, GltfDocument, GltfState, Image, ImageTexture, Material, Mesh,
    MeshInstance3D, Node, Node3D, StandardMaterial3D,
};
use godot::global::Error;
use godot::obj::Gd;
use godot::prelude::*;
use serde::Deserialize;

use crate::theme::ScatterLayer;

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
    warned: RefCell<HashSet<String>>,
    meshes: RefCell<HashMap<String, Option<ScatterProp>>>,
    part_meshes: RefCell<HashMap<String, Option<PartProp>>>,
    rider_part_meshes: RefCell<HashMap<String, Option<PartProp>>>,
    images: RefCell<HashMap<String, Option<Gd<ImageTexture>>>>,
    models_loaded: Cell<i32>,
    textures_loaded: Cell<i32>,
    sky_loaded: Cell<i32>,
    /// When `Some`, at most this many uncached glTF mesh loads may run until the
    /// next `begin_upload_step`. `None` leaves cold loads unlimited (ride streaming).
    cold_mesh_budget: Cell<Option<u32>>,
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
    maps: Maps,
    #[serde(default)]
    tile_m: f32,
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
            warned: RefCell::new(HashSet::new()),
            meshes: RefCell::new(HashMap::new()),
            part_meshes: RefCell::new(HashMap::new()),
            rider_part_meshes: RefCell::new(HashMap::new()),
            images: RefCell::new(HashMap::new()),
            models_loaded: Cell::new(0),
            textures_loaded: Cell::new(0),
            sky_loaded: Cell::new(0),
            cold_mesh_budget: Cell::new(None),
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
        Self::from_entries(entries)
    }

    fn from_entries(entries: Vec<Entry>) -> Self {
        let by_id = entries
            .iter()
            .enumerate()
            .map(|(index, entry)| (entry.id.clone(), index))
            .collect();
        Self {
            entries,
            by_id,
            warned: RefCell::new(HashSet::new()),
            meshes: RefCell::new(HashMap::new()),
            part_meshes: RefCell::new(HashMap::new()),
            rider_part_meshes: RefCell::new(HashMap::new()),
            images: RefCell::new(HashMap::new()),
            models_loaded: Cell::new(0),
            textures_loaded: Cell::new(0),
            sky_loaded: Cell::new(0),
            cold_mesh_budget: Cell::new(None),
        }
    }

    /// Pace cold glTF loads during one world-upload `step` (see W3).
    pub fn begin_upload_step(&self, max_cold_meshes: u32) {
        self.cold_mesh_budget.set(Some(max_cold_meshes));
    }

    /// Lift cold-load pacing (`flush_sync` and non-upload callers).
    pub fn begin_upload_step_unlimited(&self) {
        self.cold_mesh_budget.set(None);
    }

    /// Manifest entry exists but the single-mesh cache has no row yet.
    pub fn mesh_pending(&self, id: &str) -> bool {
        self.by_id.contains_key(id) && !self.meshes.borrow().contains_key(id)
    }

    /// Manifest entry exists but the part-mesh cache has no row yet.
    pub fn part_mesh_pending(&self, id: &str) -> bool {
        self.by_id.contains_key(id) && !self.part_meshes.borrow().contains_key(id)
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
            if !self.try_cold_mesh_load() {
                break;
            }
            let loaded = load_gltf(&path).map(|mesh| ScatterProp {
                mesh,
                lift,
                footprint_radius_m,
            });
            if loaded.is_some() {
                self.models_loaded.set(self.models_loaded.get() + 1);
            }
            if loaded.is_none() {
                self.warn_once(&id, &format!("could not load model '{id}' ({path})"));
            }
            if let Some(prop) = &loaded {
                props.push(ScatterProp {
                    mesh: prop.mesh.clone(),
                    lift: prop.lift,
                    footprint_radius_m: prop.footprint_radius_m,
                });
            }
            self.meshes.borrow_mut().insert(id, loaded);
        }
        if props.is_empty() && (!layer.ids.is_empty() || !layer.kind.is_empty()) {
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
        if !self.try_cold_mesh_load() {
            return None;
        }
        let loaded = load_gltf(&path).map(|mesh| ScatterProp {
            mesh,
            lift,
            footprint_radius_m,
        });
        if loaded.is_some() {
            self.models_loaded.set(self.models_loaded.get() + 1);
        }
        if loaded.is_none() {
            self.warn_once(id, &format!("could not load model '{id}' ({path})"));
        }
        let out = loaded.as_ref().map(|prop| ScatterProp {
            mesh: prop.mesh.clone(),
            lift: prop.lift,
            footprint_radius_m: prop.footprint_radius_m,
        });
        self.meshes.borrow_mut().insert(id.to_owned(), loaded);
        out
    }

    /// One multi-part rigid glTF prop by id, preserving named sub-meshes and pivots.
    pub fn part_prop(&self, id: &str) -> Option<PartProp> {
        let index = *self.by_id.get(id)?;
        let entry = &self.entries[index];
        let path = entry.path.clone();
        let footprint_radius_m = entry.footprint_radius_m;
        if let Some(cached) = self.part_meshes.borrow().get(id) {
            return cached.clone();
        }
        if !self.try_cold_mesh_load() {
            return None;
        }
        let loaded = load_gltf_parts(&path, true).map(|parts| PartProp {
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
        self.part_meshes.borrow_mut().insert(id.to_owned(), loaded);
        out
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
        let loaded = load_gltf_parts(&path, false).map(|parts| PartProp {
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
        any
    }

    /// Bind asphalt and gravel. Returns whether the asphalt image loaded.
    pub fn bind_road(&self, material: &mut Gd<godot::classes::ShaderMaterial>) -> bool {
        let asphalt = self.texture_of("road_asphalt", "albedo");
        let gravel = self.texture_of("ground_gravel", "albedo");
        let loaded = asphalt.is_some();
        material.set_shader_parameter(
            "asphalt_tex",
            &asphalt
                .unwrap_or_else(|| solid([0.34, 0.34, 0.35]))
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
    pub fn sky_texture(&self) -> Option<Gd<ImageTexture>> {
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

    fn texture_of(&self, id: &str, slot: &str) -> Option<Gd<ImageTexture>> {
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

    fn texture_or_color(&self, id: &str, slot: &str, color: [f32; 3]) -> Gd<ImageTexture> {
        self.texture_of(id, slot).unwrap_or_else(|| solid(color))
    }

    fn image_file(&self, path: &str) -> Option<Gd<ImageTexture>> {
        if let Some(cached) = self.images.borrow().get(path) {
            return cached.clone();
        }
        let loaded = load_image(path);
        if loaded.is_some() {
            self.textures_loaded.set(self.textures_loaded.get() + 1);
        }
        self.images
            .borrow_mut()
            .insert(path.to_string(), loaded.clone());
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
    let mut mesh = find_mesh(&scene)?;
    scene.free();
    tune_prop_materials(&mut mesh);
    Some(mesh)
}

fn load_gltf_parts(path: &str, tune_matte: bool) -> Option<Vec<NamedPart>> {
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
    if tune_matte {
        for part in &mut parts {
            tune_prop_materials(&mut part.mesh);
        }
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

fn load_image(path: &str) -> Option<Gd<ImageTexture>> {
    let mut image = Image::new_gd();
    if image.load(path) != Error::OK {
        return None;
    }
    let _mipmaps = image.generate_mipmaps();
    ImageTexture::create_from_image(&image)
}

fn solid(color: [f32; 3]) -> Gd<ImageTexture> {
    let mut image = Image::create_empty(1, 1, false, godot::classes::image::Format::RGB8)
        .unwrap_or_else(Image::new_gd);
    image.set_pixel(0, 0, Color::from_rgb(color[0], color[1], color[2]));
    ImageTexture::create_from_image(&image).unwrap_or_else(ImageTexture::new_gd)
}
