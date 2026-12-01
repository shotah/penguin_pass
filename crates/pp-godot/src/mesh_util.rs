//! Materials and box meshes shared by the rider and the roadside furniture.

use godot::classes::mesh::{ArrayType, PrimitiveType};
use godot::classes::{ArrayMesh, BoxMesh, Material, Mesh, MeshInstance3D, StandardMaterial3D};
use godot::obj::Gd;
use godot::prelude::*;

use crate::world::bake::MeshData;

/// One `ArrayMesh` surface from pure-Rust vertex buffers (same winding as `SurfaceTool`).
pub(crate) fn upload_mesh(data: &MeshData) -> Gd<ArrayMesh> {
    let mut mesh = ArrayMesh::new_gd();
    if data.positions.is_empty() {
        return mesh;
    }
    let positions: PackedVector3Array = data
        .positions
        .iter()
        .map(|[x, y, z]| Vector3::new(*x, *y, *z))
        .collect();
    let normals: PackedVector3Array = if data.normals.len() == data.positions.len() {
        data.normals
            .iter()
            .map(|[x, y, z]| Vector3::new(*x, *y, *z))
            .collect()
    } else {
        PackedVector3Array::new()
    };
    let mut arrays = VarArray::new();
    arrays.resize(ArrayType::MAX.ord() as usize, &Variant::nil());
    arrays.set(ArrayType::VERTEX.ord() as usize, &positions.to_variant());
    if normals.len() == data.positions.len() {
        arrays.set(ArrayType::NORMAL.ord() as usize, &normals.to_variant());
    }
    if data.colors.len() == data.positions.len() {
        let colors: PackedColorArray = data
            .colors
            .iter()
            .map(|[r, g, b, a]| Color::from_rgba(*r, *g, *b, *a))
            .collect();
        arrays.set(ArrayType::COLOR.ord() as usize, &colors.to_variant());
    }
    if data.uvs.len() == data.positions.len() {
        let uvs: PackedVector2Array = data.uvs.iter().map(|[u, v]| Vector2::new(*u, *v)).collect();
        arrays.set(ArrayType::TEX_UV.ord() as usize, &uvs.to_variant());
    }
    if data.tangents.len() == data.positions.len() * 4 {
        let tangents: PackedFloat32Array = data.tangents.iter().copied().collect();
        arrays.set(ArrayType::TANGENT.ord() as usize, &tangents.to_variant());
    }
    if !data.indices.is_empty() {
        let indices: PackedInt32Array = data.indices.iter().copied().collect();
        arrays.set(ArrayType::INDEX.ord() as usize, &indices.to_variant());
    }
    mesh.add_surface_from_arrays(PrimitiveType::TRIANGLES, &arrays);
    mesh
}

/// Opaque PBR material.
pub fn standard_material(albedo: Color, roughness: f32, metallic: f32) -> Gd<StandardMaterial3D> {
    let mut material = StandardMaterial3D::new_gd();
    material.set_albedo(albedo);
    material.set_roughness(roughness);
    material.set_metallic(metallic);
    material
}

/// Box centered on `position`. Local axes match the parent.
pub fn add_box(
    parent: &mut Gd<Node3D>,
    name: &str,
    size: Vector3,
    position: Vector3,
    material: &Gd<StandardMaterial3D>,
) -> Gd<MeshInstance3D> {
    let mut mesh = BoxMesh::new_gd();
    mesh.set_size(size);
    add_instance(parent, name, mesh.upcast::<Mesh>(), position, material)
}

fn add_instance(
    parent: &mut Gd<Node3D>,
    name: &str,
    mesh: Gd<Mesh>,
    position: Vector3,
    material: &Gd<StandardMaterial3D>,
) -> Gd<MeshInstance3D> {
    let mut instance = MeshInstance3D::new_alloc();
    instance.set_name(name);
    instance.set_mesh(&mesh);
    instance.set_position(position);
    instance.set_surface_override_material(0, &material.clone().upcast::<Material>());
    parent.add_child(&instance);
    instance
}
