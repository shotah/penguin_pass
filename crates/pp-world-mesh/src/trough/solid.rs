//! Small solid-modelling helpers for baked trough dressing.

use crate::geom::{vec3_add, vec3_cross, vec3_dot, vec3_normalize, vec3_scale, vec3_sub};
use crate::types::MeshData;

pub(super) type V3 = [f32; 3];

/// sRGB colour from a hex literal.
pub(super) const fn hex(c: u32) -> V3 {
    [
        ((c >> 16) & 0xFF) as f32 / 255.0,
        ((c >> 8) & 0xFF) as f32 / 255.0,
        (c & 0xFF) as f32 / 255.0,
    ]
}

pub(super) fn shade(c: V3, k: f32) -> V3 {
    c.map(|v| (v * k).clamp(0.0, 1.0))
}

pub(super) fn mix(a: V3, b: V3, t: f32) -> V3 {
    std::array::from_fn(|i| a[i] + (b[i] - a[i]) * t)
}

pub(super) fn at(o: V3, d: V3, k: f32) -> V3 {
    vec3_add(o, vec3_scale(d, k))
}

pub(super) fn up(o: V3, k: f32) -> V3 {
    [o[0], o[1] + k, o[2]]
}

/// Vertex-coloured mesh under construction. `COLOR` is sRGB, `COLOR.a` is
/// foliage weight, `UV.x` is sky visibility.
pub(super) struct Solid {
    pub mesh: MeshData,
    pub leaf: f32,
    pub sky: f32,
}

impl Default for Solid {
    fn default() -> Self {
        Self::new()
    }
}

impl Solid {
    pub fn new() -> Self {
        Self {
            mesh: MeshData::default(),
            leaf: 0.0,
            sky: 1.0,
        }
    }

    pub fn vert(&mut self, p: V3, n: V3, c: V3) -> i32 {
        self.mesh.positions.push(p);
        self.mesh.normals.push(n);
        self.mesh.colors.push([c[0], c[1], c[2], self.leaf]);
        self.mesh.uvs.push([self.sky, 0.0]);
        self.mesh.positions.len() as i32 - 1
    }

    /// Indexed triangle facing the way its vertex normals point.
    pub fn tri(&mut self, a: i32, b: i32, c: i32) {
        let p = |i: i32| self.mesh.positions[i as usize];
        let face = vec3_cross(vec3_sub(p(b), p(a)), vec3_sub(p(c), p(a)));
        let n = vec3_add(
            vec3_add(self.mesh.normals[a as usize], self.mesh.normals[b as usize]),
            self.mesh.normals[c as usize],
        );
        // Godot winds front faces clockwise.
        if vec3_dot(face, n) > 0.0 {
            self.mesh.indices.extend([a, c, b]);
        } else {
            self.mesh.indices.extend([a, b, c]);
        }
    }

    /// Flat quad facing away from `inside`.
    pub fn quad(&mut self, q: [V3; 4], inside: V3, c: V3) {
        let mut n = vec3_normalize(
            vec3_cross(vec3_sub(q[2], q[0]), vec3_sub(q[3], q[1])),
            [0.0, 1.0, 0.0],
        );
        let mid = mix(q[0], q[2], 0.5);
        if vec3_dot(n, vec3_sub(mid, inside)) < 0.0 {
            n = vec3_scale(n, -1.0);
        }
        let i: [i32; 4] = std::array::from_fn(|k| self.vert(q[k], n, c));
        self.tri(i[0], i[1], i[2]);
        self.tri(i[0], i[2], i[3]);
    }

    /// Hexahedron from a bottom ring and a top ring.
    pub fn hexa(&mut self, lo: [V3; 4], hi: [V3; 4], c: V3) {
        let mid = mix(mix(lo[0], lo[2], 0.5), mix(hi[0], hi[2], 0.5), 0.5);
        for k in 0..4 {
            let j = (k + 1) % 4;
            self.quad([lo[k], lo[j], hi[j], hi[k]], mid, c);
        }
        self.quad(hi, mid, shade(c, 1.08));
    }

    /// Box centred on `o` with half extents along `ax`, up, and `az`.
    pub fn cuboid(&mut self, o: V3, ax: V3, az: V3, half: V3, c: V3) {
        let ring = |y: f32| {
            [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)]
                .map(|(a, b)| up(at(at(o, ax, a * half[0]), az, b * half[2]), y))
        };
        self.hexa(ring(-half[1]), ring(half[1]), c);
    }

    /// Square-section beam from `a` to `b`.
    pub fn beam(&mut self, a: V3, b: V3, w: f32, h: f32, c: V3) {
        let d = vec3_normalize(vec3_sub(b, a), [1.0, 0.0, 0.0]);
        let s = vec3_normalize(vec3_cross(d, [0.0, 1.0, 0.0]), [1.0, 0.0, 0.0]);
        let u = vec3_cross(s, d);
        let ring = |o: V3| {
            [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)]
                .map(|(i, j)| at(at(o, s, i * w * 0.5), u, j * h * 0.5))
        };
        let (r0, r1) = (ring(a), ring(b));
        let mid = mix(a, b, 0.5);
        for k in 0..4 {
            let j = (k + 1) % 4;
            self.quad([r0[k], r0[j], r1[j], r1[k]], mid, c);
        }
    }

    /// Tapered upright prism.
    pub fn post(&mut self, o: V3, r0: f32, r1: f32, h: f32, sides: i32, c: V3) {
        let mid = up(o, h * 0.5);
        let pt = |k: i32, r: f32, y: f32| {
            let (s, co) = (k as f32 / sides as f32 * std::f32::consts::TAU + 0.4).sin_cos();
            [o[0] + co * r, o[1] + y, o[2] + s * r]
        };
        let top = self.vert(up(o, h), [0.0, 1.0, 0.0], shade(c, 1.08));
        for k in 0..sides {
            self.quad(
                [
                    pt(k, r0, 0.0),
                    pt(k + 1, r0, 0.0),
                    pt(k + 1, r1, h),
                    pt(k, r1, h),
                ],
                mid,
                c,
            );
            let a = self.vert(pt(k, r1, h), [0.0, 1.0, 0.0], shade(c, 1.08));
            let b = self.vert(pt(k + 1, r1, h), [0.0, 1.0, 0.0], shade(c, 1.08));
            self.tri(top, a, b);
        }
    }
}
