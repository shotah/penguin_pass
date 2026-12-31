//! Shared lateral/along frames for [`crate::Cliff`] and [`crate::Slope`] operators.

use crate::relief;

pub(crate) struct FaceLocal {
    pub d: f32,
    pub env_along: f32,
}

pub(crate) struct DesignedFace<'a> {
    pub x: f32,
    pub z: f32,
    pub dir_x: f32,
    pub dir_z: f32,
    pub half_length_m: f32,
    pub cliff_side: i8,
    pub toe_m: f32,
    pub crest_m: f32,
    pub fade_m: f32,
    pub span_xz: &'a [[f32; 2]],
    pub along_taper_m: f32,
}

pub(crate) fn designed_face_local_frame(
    face: &DesignedFace<'_>,
    x: f32,
    z: f32,
) -> Option<FaceLocal> {
    if face.span_xz.len() >= 2 {
        return designed_face_span_frame(face, x, z);
    }
    let along = (x - face.x) * face.dir_x + (z - face.z) * face.dir_z;
    let abs_along = along.abs();
    let taper_end = face.half_length_m + face.along_taper_m;
    if abs_along >= taper_end {
        return None;
    }
    let right_x = -face.dir_z;
    let right_z = face.dir_x;
    let across = (x - face.x) * right_x + (z - face.z) * right_z;
    let d = if face.cliff_side == 0 {
        across.abs()
    } else {
        across * f32::from(face.cliff_side)
    };
    let lateral_max = face.crest_m + face.fade_m;
    if d > lateral_max {
        return None;
    }
    let env_along = if abs_along <= face.half_length_m {
        1.0
    } else {
        1.0 - relief::smoothstep(face.half_length_m, taper_end, abs_along)
    };
    Some(FaceLocal { d, env_along })
}

fn designed_face_span_frame(face: &DesignedFace<'_>, x: f32, z: f32) -> Option<FaceLocal> {
    let seg_count = face.span_xz.len().saturating_sub(1);
    if seg_count == 0 {
        return None;
    }
    let mut best_d_sq = f32::MAX;
    let mut best_px = face.span_xz[0][0];
    let mut best_pz = face.span_xz[0][1];
    let mut best_dir_x = face.dir_x;
    let mut best_dir_z = face.dir_z;
    let mut best_seg = 0usize;
    let mut best_t = 0.0_f32;
    let mut span_len = 0.0_f32;
    for (seg_idx, pair) in face.span_xz.windows(2).enumerate() {
        let ax = pair[0][0];
        let az = pair[0][1];
        let bx = pair[1][0];
        let bz = pair[1][1];
        let sx = bx - ax;
        let sz = bz - az;
        let seg_len = (sx * sx + sz * sz).sqrt();
        if seg_len <= 1.0e-4 {
            continue;
        }
        let t = (((x - ax) * sx + (z - az) * sz) / (seg_len * seg_len)).clamp(0.0, 1.0);
        let px = ax + sx * t;
        let pz = az + sz * t;
        let dx = x - px;
        let dz = z - pz;
        let d_sq = dx * dx + dz * dz;
        if d_sq < best_d_sq {
            best_d_sq = d_sq;
            best_px = px;
            best_pz = pz;
            best_dir_x = sx / seg_len;
            best_dir_z = sz / seg_len;
            best_seg = seg_idx;
            best_t = t;
        }
        span_len += seg_len;
    }
    if span_len <= 1.0e-3 {
        return None;
    }
    let span_dist = best_d_sq.sqrt();
    let at_start = best_seg == 0 && best_t <= 1.0e-5;
    let at_end = best_seg + 1 == seg_count && best_t >= 1.0 - 1.0e-5;
    let env_along = designed_face_span_along_env(face, span_dist, x, z, at_start, at_end)?;
    if env_along <= 0.0 {
        return None;
    }
    let right_x = -best_dir_z;
    let right_z = best_dir_x;
    let across = (x - best_px) * right_x + (z - best_pz) * right_z;
    let d = if face.cliff_side == 0 {
        across.abs()
    } else {
        across * f32::from(face.cliff_side)
    };
    let lateral_max = face.crest_m + face.fade_m;
    if d <= face.toe_m || d > lateral_max {
        return None;
    }
    Some(FaceLocal { d, env_along })
}

fn designed_face_span_along_env(
    face: &DesignedFace<'_>,
    span_dist_m: f32,
    x: f32,
    z: f32,
    at_start: bool,
    at_end: bool,
) -> Option<f32> {
    let lateral_max = face.crest_m + face.fade_m + face.along_taper_m;
    if span_dist_m > lateral_max {
        return None;
    }
    let first = face.span_xz.first()?;
    let second = face.span_xz.get(1)?;
    let last = face.span_xz.last()?;
    let prev = face.span_xz.get(face.span_xz.len().saturating_sub(2))?;
    let start_dir_x = second[0] - first[0];
    let start_dir_z = second[1] - first[1];
    let start_len = (start_dir_x * start_dir_x + start_dir_z * start_dir_z).sqrt();
    let end_dir_x = last[0] - prev[0];
    let end_dir_z = last[1] - prev[1];
    let end_len = (end_dir_x * end_dir_x + end_dir_z * end_dir_z).sqrt();
    if start_len <= 1.0e-4 || end_len <= 1.0e-4 {
        return None;
    }
    if at_start {
        let before = -((x - first[0]) * start_dir_x + (z - first[1]) * start_dir_z) / start_len;
        if before > 0.0 {
            let env = 1.0 - relief::smoothstep(0.0, face.along_taper_m, before);
            return (env > 0.0).then_some(env);
        }
    }
    if at_end {
        let after = ((x - last[0]) * end_dir_x + (z - last[1]) * end_dir_z) / end_len;
        if after > 0.0 {
            let env = 1.0 - relief::smoothstep(0.0, face.along_taper_m, after);
            return (env > 0.0).then_some(env);
        }
    }
    Some(1.0)
}
