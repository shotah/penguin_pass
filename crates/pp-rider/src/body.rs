//! The rider: pelvis, torso, head, arms, hands, legs, feet.
//!
//! Each part is built in its own local space. Limbs hang down -Y from the
//! joint at their origin, with the front of the limb toward -Z, so the pose
//! only has to aim them. Parts overlap at rounded joints instead of being
//! skinned.

use std::f32::consts::PI;

use glam::{Quat, Vec2, Vec3};

use crate::build::{HairStyle, HelmetStyle, RiderBuild, RiderSpecies};
use crate::geo::{
    Cap, Geo, PartBuilder, Ring, Slot, block, cap, capsule, cylinder, ellipsoid, keyed, loft,
    loft_points, strut, sweep, torus,
};
use crate::mesh::{Part, PartId};
use crate::paint::{self, Paint, styled};
use crate::style::{KitPattern, RiderStyle, StyleColor};

/// Crease angle for skin and cloth, in degrees.
const SOFT: f32 = 60.0;
/// Crease angle for hard goods: helmet, glasses, shoes, graphic accents.
const HARD: f32 = 38.0;

/// Roughness of cloth.
const CLOTH: f32 = 0.82;
/// Roughness of the bib shorts: matte-satin discipline without plastic glare.
const LYCRA: f32 = 0.64;
/// Roughness of skin.
const SKIN: f32 = 0.64;

/// Build one part of the rider in its own local space.
pub(crate) fn part(style: &RiderStyle, build: &RiderBuild, id: PartId) -> Part {
    match id {
        PartId::Pelvis => pelvis(style, build),
        PartId::Torso => torso(style, build),
        PartId::Head => head(style, build),
        PartId::UpperArmL | PartId::UpperArmR => upper_arm(style, build, id),
        PartId::ForearmL | PartId::ForearmR => forearm(style, build, id),
        PartId::HandL | PartId::HandR => hand(style, build, id),
        PartId::ThighL | PartId::ThighR => thigh(style, build, id),
        PartId::ShinL | PartId::ShinR => shin(style, build, id),
        PartId::FootL | PartId::FootR => foot(style, build, id),
        _ => unreachable!("{} is not a part of the rider", id.name()),
    }
}

/// `base` when `scale` is 1, so the reference mesh keeps its exact bits.
fn scaled(base: f32, scale: f32) -> f32 {
    if scale == 1.0 { base } else { base * scale }
}

/// Widen a limb's cross-section. The third key is how far the section sits
/// toward the back, and that stays put.
fn girth(keys: &[(f32, [f32; 3])], scale: f32) -> Vec<(f32, [f32; 3])> {
    if scale == 1.0 {
        return keys.to_vec();
    }
    keys.iter()
        .map(|&(t, [width, depth, back])| (t, [width * scale, depth * scale, back]))
        .collect()
}

/// One cross-section of a limb: how far down it is (0 at the joint, 1 at
/// the far end), the material of the skin below it, and extra thickness
/// for cloth, in meters.
type Station = (f32, Slot, f32);

/// A limb hanging down -Y. `keys` shape it: at each `t` the half-width,
/// the half-depth, and how far the section sits toward the back, in meters.
fn limb(
    length: f32,
    keys: &[(f32, [f32; 3])],
    stations: &[Station],
    segs: usize,
    top: Cap,
    bottom: Cap,
) -> Geo {
    let rings: Vec<Ring> = stations
        .iter()
        .map(|&(t, _, pad)| {
            let [half_width, half_depth, back] = keyed(keys, t);
            Ring::ellipse(
                Vec3::new(0.0, -t * length, back),
                Vec3::X * (half_width + pad),
                Vec3::Z * (half_depth + pad),
            )
        })
        .collect();
    loft(&rings, segs, top, bottom, |row, _| stations[row].1)
}

/// A thin closed-manifold ribbon hugging a curved surface along `points`
/// with outward unit `normals`. Used for razor-sharp travel-poster chevron
/// and diagonal sash jersey panels.
fn surface_ribbon(
    points: &[Vec3],
    normals: &[Vec3],
    half_thick: f32,
    half_width: f32,
    slot: Slot,
) -> Geo {
    let n = points.len();
    debug_assert!(n >= 2 && n == normals.len());
    let rings: Vec<Ring> = (0..n)
        .map(|i| {
            let a = points[i.saturating_sub(1)];
            let b = points[(i + 1).min(n - 1)];
            let tangent = (b - a).normalize();
            let norm = (normals[i] - tangent * normals[i].dot(tangent)).normalize();
            let across = tangent.cross(norm).normalize();
            // norm × across == tangent, so loft faces point outward.
            Ring::squircle(
                points[i] + norm * 0.0008,
                norm * half_thick,
                across * half_width,
                3.2,
            )
        })
        .collect();
    loft(&rings, 6, Cap::Flat, Cap::Flat, |_, _| slot)
}

/// A crisp geometric faceted polka dot seated cleanly proud of a surface.
fn polka_dot(pos: Vec3, normal: Vec3, radius: f32, slot: Slot) -> Geo {
    let n = normal.normalize();
    cylinder(radius, -0.0030, 0.0005, 10, slot)
        .rotated(Quat::from_rotation_arc(Vec3::Y, n))
        .translated(pos + n * 0.0025)
}

fn thigh(style: &RiderStyle, build: &RiderBuild, id: PartId) -> Part {
    let mut part = PartBuilder::new(id.name());
    let bibs = part.slot(styled(style, StyleColor::Bibs, LYCRA, 0.0));
    let band = part.slot(styled(style, StyleColor::JerseyAccent, CLOTH, 0.0));
    let skin = part.slot(styled(style, StyleColor::Skin, SKIN, 0.0));
    let leg_lower = match build.species {
        RiderSpecies::Yeti => part.slot(paint::YETI_FUR),
        RiderSpecies::Cyber => part.slot(paint::CYBER_SUIT_DARK),
        _ => skin,
    };

    // Sculpted teardrop quadriceps bulge (-Z) above the knee, tapering cleanly
    // into the knee joint.
    let keys = [
        (0.00, [0.077, 0.086, 0.004]),
        (0.18, [0.086, 0.095, 0.002]),
        (0.42, [0.083, 0.092, -0.005]),
        (0.62, [0.075, 0.082, -0.008]),
        (0.82, [0.062, 0.066, -0.003]),
        (0.92, [0.056, 0.059, 0.000]),
        (1.00, [0.054, 0.056, 0.000]),
    ];
    let pad = 0.0035;
    let gripper = 0.0045;
    let stations = match build.species {
        RiderSpecies::Yeti => vec![
            (0.00, bibs, pad),
            (0.12, bibs, pad),
            (0.26, bibs, pad),
            (0.42, bibs, pad),
            (0.56, bibs, pad),
            (0.66, bibs, pad),
            (0.67, band, gripper),
            (0.735, band, gripper),
            (0.74, leg_lower, 0.002),
            (0.88, leg_lower, 0.002),
            (0.94, leg_lower, 0.001),
            (1.00, leg_lower, 0.001),
        ],
        RiderSpecies::Cyber => vec![
            (0.00, bibs, pad),
            (0.12, bibs, pad),
            (0.26, bibs, pad),
            (0.42, bibs, pad),
            (0.56, bibs, pad),
            (0.66, bibs, pad),
            (0.67, band, gripper),
            (0.735, band, gripper),
            (0.74, leg_lower, 0.002),
            (0.88, leg_lower, 0.001),
            (0.93, skin, 0.0),
            (1.00, skin, 0.0),
        ],
        _ => vec![
            (0.00, bibs, pad),
            (0.12, bibs, pad),
            (0.26, bibs, pad),
            (0.42, bibs, pad),
            (0.56, bibs, pad),
            (0.66, bibs, pad),
            (0.67, band, gripper),
            (0.735, band, gripper),
            (0.74, skin, 0.0),
            (0.86, skin, 0.0),
            (0.94, skin, 0.0),
            (1.00, skin, 0.0),
        ],
    };
    let keys = girth(&keys, build.leg_girth);
    let geo = limb(
        build.thigh,
        &keys,
        &stations,
        12,
        Cap::Round(scaled(0.080, build.leg_girth)),
        Cap::Round(scaled(0.054, build.leg_girth)),
    );
    part.add(&geo, SOFT);
    part.finish()
}

fn shin(style: &RiderStyle, build: &RiderBuild, id: PartId) -> Part {
    let mut part = PartBuilder::new(id.name());
    let skin = part.slot(styled(style, StyleColor::Skin, SKIN, 0.0));
    let sock = part.slot(styled(style, StyleColor::Socks, CLOTH, 0.0));
    let cuff = part.slot(styled(style, StyleColor::JerseyAccent, CLOTH, 0.0));
    let calf_upper = match build.species {
        RiderSpecies::Yeti => part.slot(paint::YETI_FUR),
        RiderSpecies::Cyber => part.slot(paint::CYBER_SUIT_DARK),
        _ => skin,
    };

    // Defined gastrocnemius calf belly (+Z) tapering sharply to a slender Achilles tendon.
    let keys = [
        (0.00, [0.053, 0.055, 0.000]),
        (0.12, [0.051, 0.055, 0.005]),
        (0.28, [0.058, 0.067, 0.019]),
        (0.44, [0.052, 0.059, 0.015]),
        (0.62, [0.040, 0.044, 0.006]),
        (0.78, [0.032, 0.035, 0.001]),
        (0.92, [0.030, 0.033, 0.000]),
        (1.00, [0.033, 0.036, 0.000]),
    ];
    let pad = 0.004;
    let stations = match build.species {
        RiderSpecies::Yeti => vec![
            (0.00, calf_upper, 0.001),
            (0.08, calf_upper, 0.002),
            (0.20, calf_upper, 0.003),
            (0.32, calf_upper, 0.003),
            (0.46, calf_upper, 0.002),
            (0.60, calf_upper, 0.002),
            (0.69, calf_upper, 0.001),
            (0.70, cuff, pad),
            (0.74, sock, pad),
            (0.84, sock, pad),
            (0.93, sock, pad),
            (1.00, sock, pad),
        ],
        RiderSpecies::Cyber => vec![
            (0.00, skin, 0.0),
            (0.08, calf_upper, 0.002),
            (0.20, calf_upper, 0.003),
            (0.32, calf_upper, 0.003),
            (0.46, calf_upper, 0.002),
            (0.60, calf_upper, 0.001),
            (0.69, skin, 0.0),
            (0.70, cuff, pad),
            (0.74, sock, pad),
            (0.84, sock, pad),
            (0.93, sock, pad),
            (1.00, sock, pad),
        ],
        _ => vec![
            (0.00, skin, 0.0),
            (0.10, skin, 0.0),
            (0.20, skin, 0.0),
            (0.31, skin, 0.0),
            (0.44, skin, 0.0),
            (0.58, skin, 0.0),
            (0.69, skin, 0.0),
            (0.70, cuff, pad),
            (0.74, sock, pad),
            (0.84, sock, pad),
            (0.93, sock, pad),
            (1.00, sock, pad),
        ],
    };
    let keys = girth(&keys, build.leg_girth);
    let geo = limb(
        build.shin,
        &keys,
        &stations,
        12,
        Cap::Round(scaled(0.053, build.leg_girth)),
        Cap::Round(scaled(0.036, build.leg_girth)),
    );
    part.add(&geo, SOFT);
    part.finish()
}

/// Height of the bottom of the shoe's sole above the pedal axle, in meters.
const SOLE_Y: f32 = 0.012;

fn foot(style: &RiderStyle, build: &RiderBuild, id: PartId) -> Part {
    if build.species == RiderSpecies::Penguin {
        return penguin_foot(style, build, id);
    }

    let mut part = PartBuilder::new(id.name());
    let upper = part.slot(styled(style, StyleColor::Shoes, 0.48, 0.0));
    let sole = part.slot(paint::SOLE);
    let mark = part.slot(paint::DECAL);
    let dark = part.slot(paint::COMPONENT);

    // Toe to heel: half-width, height above the sole, and toe spring.
    let stations: [(f32, f32, f32, f32); 9] = [
        (-0.092, 0.025, 0.027, 0.006),
        (-0.070, 0.039, 0.038, 0.003),
        (-0.030, 0.048, 0.049, 0.000),
        (0.010, 0.048, 0.061, 0.000),
        (0.055, 0.044, 0.077, 0.000),
        (0.100, 0.042, 0.088, 0.000),
        (0.140, 0.041, 0.090, 0.000),
        (0.175, 0.036, 0.082, 0.001),
        (0.196, 0.026, 0.059, 0.003),
    ];
    let sole_thick = 0.013;
    let rings: Vec<Ring> = stations
        .iter()
        .map(|&(z, half_width, height, lift)| {
            let above = height - sole_thick;
            Ring {
                c: Vec3::new(0.0, SOLE_Y + sole_thick + lift, z),
                u: Vec3::X * half_width,
                v: Vec3::Y * above,
                vn: sole_thick / above,
                e: [2.2, 4.5],
                phase: 0.0,
            }
        })
        .collect();
    const SEGS: usize = 14;
    let mut geo = loft(
        &rings,
        SEGS,
        Cap::Round(0.014),
        Cap::Round(0.010),
        |_, k| if k < SEGS / 2 { upper } else { sole },
    );
    // Heel tab, BOA closure dial on the outside, and the pedal cleat.
    geo.append(
        &block(Vec3::new(0.011, 0.022, 0.004), 4.0, 8, mark).translated(Vec3::new(
            0.0,
            SOLE_Y + 0.052,
            0.203,
        )),
    );
    geo.append(&capsule(
        Vec3::new(0.034, SOLE_Y + 0.066, 0.045),
        Vec3::new(0.041, SOLE_Y + 0.070, 0.045),
        0.011,
        0.011,
        8,
        dark,
    ));
    geo.append(
        &block(Vec3::new(0.024, 0.007, 0.032), 4.0, 8, sole)
            .translated(Vec3::new(0.0, 0.007, 0.002)),
    );
    if id == PartId::FootL {
        geo = geo.mirrored_x();
    }
    if build.foot != 1.0 {
        geo = geo.scaled(Vec3::splat(build.foot));
    }
    part.add(&geo, HARD);
    part.finish()
}

/// Bright orange webbed penguin foot clipped cleanly to the pedal.
fn penguin_foot(style: &RiderStyle, build: &RiderBuild, id: PartId) -> Part {
    let mut part = PartBuilder::new(id.name());
    let web = part.slot(styled(style, StyleColor::Shoes, 0.52, 0.0));
    let sole = part.slot(paint::SOLE);

    // Flared webbed foot body: wide fan at the front, snug ankle cuff at the rear.
    let stations: [(f32, f32, f32, f32); 7] = [
        (-0.088, 0.060, 0.022, 0.006),
        (-0.055, 0.064, 0.028, 0.003),
        (-0.010, 0.056, 0.038, 0.000),
        (0.040, 0.046, 0.054, 0.000),
        (0.095, 0.042, 0.074, 0.000),
        (0.145, 0.038, 0.076, 0.000),
        (0.180, 0.026, 0.052, 0.002),
    ];
    let sole_thick = 0.011;
    let rings: Vec<Ring> = stations
        .iter()
        .map(|&(z, half_width, height, lift)| {
            let above = height - sole_thick;
            Ring {
                c: Vec3::new(0.0, SOLE_Y + sole_thick + lift, z),
                u: Vec3::X * half_width,
                v: Vec3::Y * above,
                vn: sole_thick / above,
                e: [2.4, 4.0],
                phase: 0.0,
            }
        })
        .collect();
    let mut geo = loft(&rings, 12, Cap::Blunt(0.012), Cap::Blunt(0.010), |_, _| web);

    // Three distinct webbed penguin toes fanning forward.
    for &(tx, tz, rad) in &[
        (-0.038_f32, -0.094_f32, 0.014_f32),
        (0.000, -0.104, 0.015),
        (0.038, -0.094, 0.014),
    ] {
        geo.append(&capsule(
            Vec3::new(tx * 0.55, SOLE_Y + 0.019, -0.030),
            Vec3::new(tx, SOLE_Y + 0.018, tz),
            rad,
            rad * 0.72,
            8,
            web,
        ));
    }
    // Pedal cleat underneath.
    geo.append(
        &block(Vec3::new(0.024, 0.007, 0.032), 4.0, 8, sole)
            .translated(Vec3::new(0.0, 0.007, 0.002)),
    );
    if id == PartId::FootL {
        geo = geo.mirrored_x();
    }
    if build.foot != 1.0 {
        geo = geo.scaled(Vec3::splat(build.foot));
    }
    part.add(&geo, SOFT);
    part.finish()
}

fn pelvis(style: &RiderStyle, build: &RiderBuild) -> Part {
    let mut part = PartBuilder::new(PartId::Pelvis.name());
    let bibs = part.slot(styled(style, StyleColor::Bibs, LYCRA, 0.0));
    let seam = part.slot(paint::BIB_SEAM);

    // Athletic natural hip profile that transitions smoothly into the jersey hem
    // without ballooning or creating a harsh waist step.
    let flare = build.hip_flare;
    let widest = if flare == 0.0 {
        build.hip_half + 0.056
    } else {
        build.hip_half + 0.056 + flare * 0.85
    };
    let above = if flare == 0.0 {
        0.128
    } else {
        0.128 + flare * 0.45
    };
    let waist_w = (0.122 * build.torso_width.clamp(0.86, 1.14)).max(0.112);
    let waist_d = (0.086 * build.torso_depth.clamp(0.92, 1.12)).max(0.082);
    let stations: [(f32, f32, f32, f32); 6] = [
        (-0.080, 0.078, 0.062, 0.000),
        (-0.045, above, 0.090, 0.004),
        (0.005, widest, 0.097, 0.005),
        (0.055, (widest + waist_w) * 0.50, 0.092, 0.003),
        (build.waist_up - 0.005, waist_w, waist_d, 0.000),
        (
            build.waist_up + 0.032,
            waist_w * 0.86,
            waist_d * 0.88,
            0.000,
        ),
    ];
    let rings: Vec<Ring> = stations
        .iter()
        .map(|&(y, half_width, half_depth, back)| {
            Ring::squircle(
                Vec3::new(0.0, y, back),
                Vec3::X * half_width,
                -Vec3::Z * half_depth,
                2.4,
            )
        })
        .collect();
    part.add(
        &loft(&rings, 16, Cap::Round(0.022), Cap::Round(0.026), |_, _| {
            bibs
        }),
        SOFT,
    );

    // Subtle rear bib-short panel seams read cleanly from the chase camera.
    for angle in [238.0_f32, 302.0] {
        let path: Vec<Vec3> = rings[1..=4]
            .iter()
            .map(|ring| ring.point(angle.to_radians()))
            .collect();
        part.add(
            &sweep(
                &path,
                Vec3::X,
                |_| Vec2::splat(0.0022),
                4,
                Cap::Flat,
                Cap::Flat,
                |_, _| seam,
            ),
            SOFT,
        );
    }
    part.finish()
}

/// Shape of the torso at height `y` above the waist pivot: half-width,
/// half-depth, and the centre's Z (negative is forward), in meters.
fn torso_section(y: f32, build: &RiderBuild) -> [f32; 3] {
    // Smooth waist hem transition and natural athletic upper-yoke breadth that
    // flows directly into the deltoid caps without a blocky shoulder step.
    const KEYS: [(f32, [f32; 3]); 10] = [
        (-0.070, [0.124, 0.088, 0.003]),
        (-0.052, [0.136, 0.096, 0.003]),
        (-0.015, [0.138, 0.098, 0.001]),
        (0.060, [0.139, 0.100, -0.006]),
        (0.150, [0.145, 0.103, -0.024]),
        (0.240, [0.155, 0.107, -0.056]),
        (0.320, [0.166, 0.106, -0.090]),
        (0.375, [0.165, 0.098, -0.118]),
        (0.415, [0.124, 0.080, -0.138]),
        (0.442, [0.070, 0.062, -0.152]),
    ];
    let [half_width, half_depth, z] = keyed(&KEYS, y);
    if build.torso_width == 1.0 && build.torso_depth == 1.0 && build.waist_pinch == 0.0 {
        return [half_width, half_depth, z];
    }
    let along = ((0.24 - y) / 0.22).clamp(0.0, 1.0);
    let waist = along * along * (3.0 - 2.0 * along);
    let width = build.torso_width * (1.0 - build.waist_pinch * waist);
    [half_width * width, half_depth * build.torso_depth, z]
}

/// The torso's cross-section at height `y`, square to its curved centreline.
/// `bulge` pushes the back out, in meters, for the jersey pockets.
fn torso_ring(y: f32, bulge: f32, build: &RiderBuild) -> Ring {
    let [half_width, half_depth, z] = torso_section(y, build);
    let step = 0.004;
    let slope = if build.torso_length == 1.0 {
        (torso_section(y + step, build)[2] - torso_section(y - step, build)[2]) / (2.0 * step)
    } else {
        (torso_section(y + step, build)[2] - torso_section(y - step, build)[2])
            / (build.torso_length * 2.0 * step)
    };
    let tangent = Vec3::new(0.0, 1.0, slope).normalize();
    let front = Vec3::new(0.0, tangent.z, -tangent.y);
    let y_pos = if build.torso_length == 1.0 {
        y
    } else {
        y * build.torso_length
    };
    Ring {
        c: Vec3::new(0.0, y_pos, z),
        u: Vec3::X * half_width,
        v: front * half_depth,
        vn: 1.0 + bulge / half_depth,
        e: [2.5, 2.5],
        phase: 0.0,
    }
}

/// Point and exact local outward normal on the torso surface at height `y`
/// and circumferential angle `deg` (0° = right, 90° = chest, 180° = left,
/// 270° = spine).
fn torso_surface(y: f32, bulge: f32, deg: f32, build: &RiderBuild) -> (Vec3, Vec3) {
    let rad = deg.to_radians();
    let ring = torso_ring(y, bulge, build);
    let p = ring.point(rad);
    let d_rad = 2.0_f32.to_radians();
    let t_circ = (ring.point(rad + d_rad) - ring.point(rad - d_rad)).normalize();
    let dy = 0.004;
    let p_up = torso_ring(y + dy, bulge, build).point(rad);
    let p_dn = torso_ring(y - dy, bulge, build).point(rad);
    let t_up = (p_up - p_dn).normalize();
    let mut n = t_circ.cross(t_up).normalize();
    if n.dot(p - ring.c) < 0.0 {
        n = -n;
    }
    (p, n)
}

fn torso(style: &RiderStyle, build: &RiderBuild) -> Part {
    let mut part = PartBuilder::new(PartId::Torso.name());
    let primary = part.slot(styled(style, StyleColor::JerseyPrimary, CLOTH, 0.0));
    let secondary = part.slot(styled(style, StyleColor::JerseySecondary, CLOTH, 0.0));
    let accent = part.slot(styled(style, StyleColor::JerseyAccent, CLOTH, 0.0));
    let skin = part.slot(styled(style, StyleColor::Skin, SKIN, 0.0));
    let seam = part.slot(paint::SEAM);
    let zipper = part.slot(paint::ZIPPER);

    // Heights of the sections, and how far the pockets push the back out.
    const POCKET: f32 = 0.010;
    let stations: [(f32, f32); 16] = [
        (-0.070, 0.0),
        (-0.054, 0.45 * POCKET),
        (-0.036, POCKET),
        (0.005, POCKET),
        (0.055, POCKET),
        (0.105, POCKET),
        (0.122, POCKET * 1.10),
        (0.138, POCKET * 0.90),
        (0.142, 0.0),
        (0.195, 0.0),
        (0.245, 0.0),
        (0.275, 0.0),
        (0.320, 0.0),
        (0.375, 0.0),
        (0.415, 0.0),
        (0.442, 0.0),
    ];
    let rings: Vec<Ring> = stations
        .iter()
        .map(|&(y, bulge)| torso_ring(y, bulge, build))
        .collect();

    const SEGS: usize = 20;
    let pattern = style.pattern;
    let body = loft(
        &rings,
        SEGS,
        Cap::Round(0.018),
        Cap::Round(0.012),
        |row, k| {
            let back = (11..=18).contains(&k);
            // Penguin gets a clean snow-white front belly band peeking below the chest.
            if row == 0 || row >= 13 {
                primary
            } else if row == 1 {
                secondary
            } else if back && (row == 6 || row == 7) {
                // Crisp elastic pocket-top trim across the rear pockets.
                accent
            } else {
                match pattern {
                    KitPattern::ClassicBand => {
                        if !back {
                            if row == 10 { accent } else { secondary }
                        } else if row == 10 {
                            secondary
                        } else if row == 11 {
                            accent
                        } else {
                            primary
                        }
                    }
                    KitPattern::Hoops => {
                        if row == 9 || row == 11 {
                            secondary
                        } else if row == 10 {
                            accent
                        } else if !back && row < 8 {
                            secondary
                        } else {
                            primary
                        }
                    }
                    KitPattern::Chevron | KitPattern::DiagonalSash => {
                        if !back {
                            secondary
                        } else {
                            primary
                        }
                    }
                    KitPattern::PolkaDots => {
                        if !back && row == 2 {
                            secondary
                        } else {
                            primary
                        }
                    }
                }
            }
        },
    );
    part.add(&body, SOFT);

    // Sculpted graphic kit pattern geometry (crisp closed-manifold travel-poster panels).
    match pattern {
        KitPattern::Chevron => {
            // Bold alpine V-chevron across the back: snow/secondary primary V + accent upper V.
            let back_angles: [f32; 7] = [212.0, 232.0, 252.0, 270.0, 288.0, 308.0, 328.0];
            let back_ys_sec: [f32; 7] = [0.332, 0.285, 0.236, 0.200, 0.236, 0.285, 0.332];
            let back_ys_acc: [f32; 7] = [0.362, 0.316, 0.268, 0.232, 0.268, 0.316, 0.362];
            let (pts_s, nrm_s): (Vec<_>, Vec<_>) = back_angles
                .iter()
                .zip(back_ys_sec)
                .map(|(&a, y)| torso_surface(y, 0.0, a, build))
                .unzip();
            part.add(
                &surface_ribbon(&pts_s, &nrm_s, 0.0026, 0.017, secondary),
                HARD,
            );
            let (pts_a, nrm_a): (Vec<_>, Vec<_>) = back_angles
                .iter()
                .zip(back_ys_acc)
                .map(|(&a, y)| torso_surface(y, 0.0, a, build))
                .unzip();
            part.add(&surface_ribbon(&pts_a, &nrm_a, 0.0026, 0.010, accent), HARD);

            // Matching crisp front chest V-chevron.
            let front_angles: [f32; 5] = [44.0, 68.0, 90.0, 112.0, 136.0];
            let front_ys: [f32; 5] = [0.338, 0.282, 0.244, 0.282, 0.338];
            let (pts_f, nrm_f): (Vec<_>, Vec<_>) = front_angles
                .iter()
                .zip(front_ys)
                .map(|(&a, y)| torso_surface(y, 0.0, a, build))
                .unzip();
            part.add(&surface_ribbon(&pts_f, &nrm_f, 0.0024, 0.013, accent), HARD);
        }
        KitPattern::DiagonalSash => {
            // Crisp diagonal racing sash sweeping from left shoulder to right pocket top.
            let back_pts: [(f32, f32); 6] = [
                (214.0, 0.366),
                (236.0, 0.322),
                (258.0, 0.278),
                (282.0, 0.234),
                (304.0, 0.192),
                (326.0, 0.154),
            ];
            let (pts_s, nrm_s): (Vec<_>, Vec<_>) = back_pts
                .iter()
                .map(|&(a, y)| torso_surface(y, 0.0, a, build))
                .unzip();
            part.add(
                &surface_ribbon(&pts_s, &nrm_s, 0.0026, 0.022, secondary),
                HARD,
            );
            let (pts_a, nrm_a): (Vec<_>, Vec<_>) = back_pts
                .iter()
                .map(|&(a, y)| torso_surface((y + 0.028).min(0.392), 0.0, a, build))
                .unzip();
            part.add(&surface_ribbon(&pts_a, &nrm_a, 0.0024, 0.008, accent), HARD);

            // Matching front diagonal sash across the chest.
            let front_pts: [(f32, f32); 5] = [
                (140.0, 0.362),
                (115.0, 0.304),
                (90.0, 0.246),
                (65.0, 0.188),
                (40.0, 0.132),
            ];
            let (pts_f, nrm_f): (Vec<_>, Vec<_>) = front_pts
                .iter()
                .map(|&(a, y)| torso_surface(y, 0.0, a, build))
                .unzip();
            part.add(&surface_ribbon(&pts_f, &nrm_f, 0.0024, 0.016, accent), HARD);
        }
        KitPattern::PolkaDots => {
            // Crisp geometric polka dots staggered across the back, pockets, and chest,
            // clear of pocket seams (242°/298°) and front zipper (90°).
            let dots: [(f32, f32, f32, f32); 15] = [
                // Upper back row (3 dots)
                (0.344, 0.0, 232.0, 0.019),
                (0.354, 0.0, 270.0, 0.020),
                (0.344, 0.0, 308.0, 0.019),
                // Mid back row (2 dots)
                (0.268, 0.0, 246.0, 0.020),
                (0.268, 0.0, 294.0, 0.020),
                // Lower back row above pockets (3 dots)
                (0.194, 0.0, 228.0, 0.019),
                (0.196, 0.0, 270.0, 0.020),
                (0.194, 0.0, 312.0, 0.019),
                // Three rear pocket dots centred on each pocket
                (0.052, POCKET, 224.0, 0.018),
                (0.052, POCKET, 270.0, 0.019),
                (0.052, POCKET, 316.0, 0.018),
                // Front chest dots staggered clear of the centre zipper
                (0.312, 0.0, 60.0, 0.018),
                (0.312, 0.0, 120.0, 0.018),
                (0.215, 0.0, 72.0, 0.018),
                (0.215, 0.0, 108.0, 0.018),
            ];
            for &(y, bulge, deg, radius) in &dots {
                let (p, n) = torso_surface(y, bulge, deg, build);
                part.add(&polka_dot(p, n, radius, accent), HARD);
            }
        }
        KitPattern::ClassicBand | KitPattern::Hoops => {}
    }

    // Two curved seams split the rear pocket profile into three pockets.
    for angle in [242.0_f32, 298.0] {
        let path: Vec<Vec3> = rings[2..=7]
            .iter()
            .map(|ring| ring.point(angle.to_radians()))
            .collect();
        part.add(
            &sweep(
                &path,
                Vec3::X,
                |_| Vec2::splat(0.0026),
                4,
                Cap::Flat,
                Cap::Flat,
                |_, _| seam,
            ),
            SOFT,
        );
    }

    // Subtle front vertical zipper strip down the chest centreline (90 deg).
    let zip_path: Vec<Vec3> = [2usize, 5, 9, 12, 14]
        .iter()
        .map(|&i| rings[i].point(90.0_f32.to_radians()))
        .collect();
    part.add(
        &sweep(
            &zip_path,
            Vec3::X,
            |_| Vec2::new(0.0024, 0.0020),
            4,
            Cap::Flat,
            Cap::Flat,
            |_, _| zipper,
        ),
        HARD,
    );

    // Sculpted integrated deltoid/trapezius shoulder caps tucked smoothly into
    // the upper torso yoke — avoids protruding action-figure shoulder bulbs
    // while keeping zero notch when the arms steer or tuck.
    let shoulder = Vec3::from_array(build.shoulder);
    let deltoid_r = Vec3::new(
        scaled(0.052, build.arm_girth),
        scaled(0.056, build.arm_girth),
        scaled(0.057, build.arm_girth),
    );
    for side in [-1.0_f32, 1.0] {
        let joint = Vec3::new(
            side * (shoulder.x - 0.008),
            shoulder.y + 0.002,
            shoulder.z + 0.002,
        );
        let slope = Quat::from_rotation_z(-side * 0.24);
        part.add(
            &ellipsoid(deltoid_r, 10, 4, primary)
                .rotated(slope)
                .translated(joint),
            SOFT,
        );
    }

    // Species-specific torso accents.
    match build.species {
        RiderSpecies::Penguin => {
            // White penguin belly panel peeking cleanly on front lower chest.
            let belly = part.slot(paint::PENGUIN_WHITE);
            let belly_pts: [(f32, f32); 4] =
                [(90.0, 0.020), (90.0, 0.105), (90.0, 0.190), (90.0, 0.265)];
            let (pts, nrms): (Vec<_>, Vec<_>) = belly_pts
                .iter()
                .map(|&(a, y)| torso_surface(y, 0.0, a, build))
                .unzip();
            part.add(&surface_ribbon(&pts, &nrms, 0.005, 0.072, belly), SOFT);
        }
        RiderSpecies::Cyber => {
            // Sleek matte dark-indigo dorsal aero ridge along the upper spine.
            let dark_tech = part.slot(paint::CYBER_SUIT_DARK);
            let ridge: Vec<Vec3> = [9usize, 11, 13, 14]
                .iter()
                .map(|&i| rings[i].point(270.0_f32.to_radians()))
                .collect();
            part.add(
                &sweep(
                    &ridge,
                    Vec3::X,
                    |i| Vec2::new(0.011 - 0.002 * i as f32, 0.009),
                    6,
                    Cap::Blunt(0.006),
                    Cap::Blunt(0.006),
                    |_, _| dark_tech,
                ),
                HARD,
            );
        }
        _ => {}
    }

    // Neck ending inside the head, plus crisp standing cycling collar with piping.
    let neck_base = Vec3::new(0.0, scaled(0.412, build.torso_length), -0.146);
    let head_pivot = Vec3::from_array(build.head_pivot);
    let neck_slot = if build.species == RiderSpecies::Yeti {
        // Keep `StyleColor::Skin` on the upper neck while wrapping snow fur lower down.
        let fur = part.slot(paint::YETI_FUR);
        let mid = neck_base.lerp(head_pivot, 0.55);
        part.add(&capsule(neck_base, mid, 0.060, 0.054, 10, fur), SOFT);
        part.add(&capsule(mid, head_pivot, 0.050, 0.048, 10, skin), SOFT);
        skin
    } else {
        part.add(
            &capsule(neck_base, head_pivot, 0.051, 0.047, 10, skin),
            SOFT,
        );
        skin
    };
    let _ = neck_slot;
    let neck_dir = (head_pivot - neck_base).normalize();
    let collar_rot = Quat::from_rotation_arc(Vec3::Y, neck_dir);
    part.add(
        &torus(0.056, 0.011, 12, 5, primary)
            .rotated(collar_rot)
            .translated(neck_base + neck_dir * 0.022),
        SOFT,
    );
    part.add(
        &torus(0.054, 0.0065, 12, 4, accent)
            .rotated(collar_rot)
            .translated(neck_base + neck_dir * 0.036),
        SOFT,
    );

    // Alpine Yeti's cozy draped orange knit neck scarf hugging the upper back slope.
    if build.species == RiderSpecies::Yeti {
        let scarf = part.slot(paint::YETI_SCARF);
        part.add(
            &torus(0.068, 0.020, 12, 6, scarf)
                .rotated(collar_rot)
                .translated(neck_base + neck_dir * 0.028),
            SOFT,
        );
        // Short cozy scarf tails draped flush along the upper-back torso surface.
        let long_tail: [(f32, f32); 5] = [
            (0.426, 250.0),
            (0.392, 246.0),
            (0.352, 241.0),
            (0.310, 237.0),
            (0.268, 234.0),
        ];
        let short_tail: [(f32, f32); 4] = [
            (0.424, 264.0),
            (0.390, 261.0),
            (0.352, 258.0),
            (0.314, 255.0),
        ];
        for (samples, lift, width) in [
            (&long_tail[..], 0.0075_f32, 0.020_f32),
            (&short_tail[..], 0.0055_f32, 0.017_f32),
        ] {
            let (pts, nrms): (Vec<Vec3>, Vec<Vec3>) = samples
                .iter()
                .map(|&(y, deg)| {
                    let (p, n) = torso_surface(y, 0.0, deg, build);
                    (p + n * lift, n)
                })
                .unzip();
            part.add(&surface_ribbon(&pts, &nrms, 0.0055, width, scarf), SOFT);
        }
    }

    part.finish()
}

fn upper_arm(style: &RiderStyle, build: &RiderBuild, id: PartId) -> Part {
    let mut part = PartBuilder::new(id.name());
    let sleeve = part.slot(styled(style, StyleColor::JerseyPrimary, CLOTH, 0.0));
    let secondary = part.slot(styled(style, StyleColor::JerseySecondary, CLOTH, 0.0));
    let cuff = part.slot(styled(style, StyleColor::JerseyAccent, CLOTH, 0.0));
    let skin = part.slot(styled(style, StyleColor::Skin, SKIN, 0.0));
    let lower_arm = match build.species {
        RiderSpecies::Yeti => part.slot(paint::YETI_FUR),
        RiderSpecies::Cyber => part.slot(paint::CYBER_SUIT_DARK),
        _ => skin,
    };

    // Sculpted athletic deltoid/bicep/tricep contour, or sleek tapered penguin wing.
    let keys = if build.species == RiderSpecies::Penguin {
        [
            (0.00, [0.044, 0.064, 0.000]),
            (0.24, [0.036, 0.064, 0.002]),
            (0.60, [0.027, 0.056, 0.002]),
            (1.00, [0.022, 0.046, 0.000]),
        ]
    } else {
        [
            (0.00, [0.052, 0.057, 0.000]),
            (0.22, [0.055, 0.060, 0.003]),
            (0.58, [0.046, 0.050, 0.001]),
            (1.00, [0.039, 0.041, 0.000]),
        ]
    };
    let pad = 0.0038;
    let hoop_band = if style.pattern == KitPattern::Hoops {
        secondary
    } else {
        sleeve
    };
    let stations = match build.species {
        RiderSpecies::Yeti => vec![
            (0.00, sleeve, pad),
            (0.14, sleeve, pad),
            (0.26, hoop_band, pad),
            (0.38, sleeve, pad),
            (0.41, cuff, pad + 0.0008),
            (0.47, cuff, pad + 0.0008),
            (0.475, lower_arm, 0.002),
            (0.76, lower_arm, 0.002),
            (0.88, lower_arm, 0.001),
            (1.00, lower_arm, 0.001),
        ],
        RiderSpecies::Cyber => vec![
            (0.00, sleeve, pad),
            (0.14, sleeve, pad),
            (0.26, hoop_band, pad),
            (0.38, sleeve, pad),
            (0.41, cuff, pad + 0.0008),
            (0.47, cuff, pad + 0.0008),
            (0.475, lower_arm, 0.002),
            (0.76, lower_arm, 0.001),
            (0.88, skin, 0.0),
            (1.00, skin, 0.0),
        ],
        _ => vec![
            (0.00, sleeve, pad),
            (0.14, sleeve, pad),
            (0.26, hoop_band, pad),
            (0.38, sleeve, pad),
            (0.41, cuff, pad + 0.0008),
            (0.47, cuff, pad + 0.0008),
            (0.475, skin, 0.0),
            (0.66, skin, 0.0),
            (0.84, skin, 0.0),
            (1.00, skin, 0.0),
        ],
    };
    let keys = girth(&keys, build.arm_girth);
    let bottom_cap = if build.species == RiderSpecies::Penguin {
        Cap::Round(scaled(0.024, build.arm_girth))
    } else {
        Cap::Round(scaled(0.039, build.arm_girth))
    };
    let geo = limb(
        build.upper_arm,
        &keys,
        &stations,
        10,
        Cap::Round(scaled(0.055, build.arm_girth)),
        bottom_cap,
    );
    part.add(&geo, SOFT);

    // Matching crisp polka dots on the outer sleeve for `KitPattern::PolkaDots`.
    if style.pattern == KitPattern::PolkaDots {
        let side = if id == PartId::UpperArmL { -1.0 } else { 1.0 };
        for &t in &[0.16_f32, 0.33] {
            let [hw, _hd, back] = keyed(&keys, t);
            let pos = Vec3::new(side * (hw + pad), -t * build.upper_arm, back);
            let normal = Vec3::new(side, 0.0, 0.0);
            part.add(&polka_dot(pos, normal, 0.017, cuff), HARD);
        }
    }
    part.finish()
}

fn forearm(style: &RiderStyle, build: &RiderBuild, id: PartId) -> Part {
    let mut part = PartBuilder::new(id.name());
    let skin = part.slot(styled(style, StyleColor::Skin, SKIN, 0.0));
    let upper = match build.species {
        RiderSpecies::Yeti => part.slot(paint::YETI_FUR),
        RiderSpecies::Cyber => part.slot(paint::CYBER_SUIT_DARK),
        _ => skin,
    };

    if build.species == RiderSpecies::Penguin {
        // Sleek tapered hydrofoil penguin flipper forearm with crisp white leading edge.
        let belly = part.slot(paint::PENGUIN_WHITE);
        let keys = [
            (0.00, [0.022, 0.046, 0.000]),
            (0.28, [0.020, 0.052, 0.002]),
            (0.68, [0.016, 0.044, 0.001]),
            (1.00, [0.013, 0.032, 0.000]),
        ];
        let keys = girth(&keys, build.arm_girth);
        let rings: Vec<Ring> = [0.0_f32, 0.20, 0.45, 0.72, 1.0]
            .iter()
            .map(|&t| {
                let [hw, hd, back] = keyed(&keys, t);
                Ring::ellipse(
                    Vec3::new(0.0, -t * build.forearm, back),
                    Vec3::X * hw,
                    Vec3::Z * hd,
                )
            })
            .collect();
        let side_l = id == PartId::ForearmL;
        let geo = loft(
            &rings,
            10,
            Cap::Round(scaled(0.022, build.arm_girth)),
            Cap::Round(scaled(0.016, build.arm_girth)),
            |_, k| {
                // White leading underside edge of the penguin flipper.
                let inner = if side_l {
                    (0..=3).contains(&k)
                } else {
                    (5..=8).contains(&k)
                };
                if inner { belly } else { skin }
            },
        );
        part.add(&geo, SOFT);
        return part.finish();
    }

    // Athletic brachioradialis taper to a lean cycling wrist.
    let keys = [
        (0.00, [0.039, 0.041, 0.000]),
        (0.20, [0.046, 0.050, 0.003]),
        (0.48, [0.039, 0.042, 0.002]),
        (0.78, [0.030, 0.033, 0.000]),
        (1.00, [0.027, 0.029, 0.000]),
    ];
    let stations = match build.species {
        RiderSpecies::Yeti => vec![
            (0.00, upper, 0.001),
            (0.20, upper, 0.002),
            (0.45, upper, 0.002),
            (0.72, upper, 0.002),
            (0.88, upper, 0.001),
            (1.00, upper, 0.001),
        ],
        RiderSpecies::Cyber => vec![
            (0.00, upper, 0.001),
            (0.20, upper, 0.002),
            (0.45, upper, 0.002),
            (0.72, upper, 0.001),
            (0.86, skin, 0.0),
            (1.00, skin, 0.0),
        ],
        _ => vec![
            (0.00, skin, 0.0),
            (0.16, skin, 0.0),
            (0.34, skin, 0.0),
            (0.56, skin, 0.0),
            (0.78, skin, 0.0),
            (1.00, skin, 0.0),
        ],
    };
    let keys = girth(&keys, build.arm_girth);
    let geo = limb(
        build.forearm,
        &keys,
        &stations,
        10,
        Cap::Round(scaled(0.039, build.arm_girth)),
        Cap::Round(scaled(0.028, build.arm_girth)),
    );
    part.add(&geo, SOFT);
    part.finish()
}

/// Hands are drawn a little large, so they read from the chase camera.
const HAND_SCALE: f32 = 1.15;

/// A hand built for the right side: the wrist at the origin, the fingers
/// toward -Z, the palm facing -Y, the thumb on the -X side.
fn hand(style: &RiderStyle, build: &RiderBuild, id: PartId) -> Part {
    if build.species == RiderSpecies::Penguin {
        return penguin_hand(style, build, id);
    }

    let mut part = PartBuilder::new(id.name());
    let skin = part.slot(styled(style, StyleColor::Skin, SKIN, 0.0));
    let glove = part.slot(styled(style, StyleColor::JerseyPrimary, CLOTH, 0.0));
    let tab = part.slot(styled(style, StyleColor::JerseyAccent, CLOTH, 0.0));

    // Fingerless cycling glove over the wrist & palm, with clean accent cuff
    // and sculpted skin knuckles/fingers emerging to grip the hoods.
    let stations: [(f32, f32, f32, Slot); 5] = [
        (0.012, 0.025, 0.017, tab),
        (-0.008, 0.032, 0.018, glove),
        (-0.042, 0.040, 0.017, glove),
        (-0.072, 0.041, 0.0155, glove),
        (-0.090, 0.039, 0.013, skin),
    ];
    let rings: Vec<Ring> = stations
        .iter()
        .map(|&(z, half_width, half_thick, _)| {
            Ring::squircle(
                Vec3::new(0.0, 0.0, z),
                Vec3::Y * half_thick,
                Vec3::X * half_width,
                2.8,
            )
        })
        .collect();
    let mut geo = loft(
        &rings,
        10,
        Cap::Blunt(0.013),
        Cap::Blunt(0.008),
        |row, _| stations[row].3,
    );

    // Crisp wrist velcro closure tab on the back of the glove.
    geo.append(
        &block(Vec3::new(0.022, 0.004, 0.009), 4.0, 6, tab)
            .translated(Vec3::new(0.0, 0.018, -0.006)),
    );

    // Four sleeker tapered skin fingers curling cleanly around the hood.
    for (i, x) in [-0.0295_f32, -0.0098, 0.0098, 0.0295]
        .into_iter()
        .enumerate()
    {
        let reach = [0.98, 1.05, 0.99, 0.86][i];
        let curl = [
            Vec3::new(x, -0.001, -0.080),
            Vec3::new(x, -0.005, -0.080 - 0.029 * reach),
            Vec3::new(x, -0.025, -0.080 - 0.047 * reach),
            Vec3::new(x, -0.050, -0.080 - 0.043 * reach),
            Vec3::new(x, -0.066, -0.080 - 0.023 * reach),
        ];
        geo.append(&sweep(
            &curl,
            Vec3::Y,
            |seg| {
                let r = 0.0102 - 0.0005 * seg as f32;
                Vec2::splat(r)
            },
            6,
            Cap::Flat,
            Cap::Blunt(0.007),
            |_, _| skin,
        ));
    }
    // Thumb hooked round the inside of the hood (gloved base, skin tip).
    geo.append(&sweep(
        &[
            Vec3::new(-0.030, -0.002, -0.016),
            Vec3::new(-0.047, -0.010, -0.048),
            Vec3::new(-0.050, -0.026, -0.080),
        ],
        Vec3::Y,
        |i| Vec2::splat([0.0140, 0.0124, 0.0108][i]),
        6,
        Cap::Blunt(0.009),
        Cap::Blunt(0.008),
        |row, _| if row == 0 { glove } else { skin },
    ));
    let hand_scale = if build.hand == 1.0 {
        HAND_SCALE
    } else {
        HAND_SCALE * build.hand
    };
    geo = geo.scaled(Vec3::splat(hand_scale));
    if id == PartId::HandL {
        geo = geo.mirrored_x();
    }
    part.add(&geo, 80.0);
    part.finish()
}

/// Sleek tapered black-and-white penguin flipper paddle gripping the brake hood.
fn penguin_hand(style: &RiderStyle, build: &RiderBuild, id: PartId) -> Part {
    let mut part = PartBuilder::new(id.name());
    let outer = part.slot(styled(style, StyleColor::Skin, SKIN, 0.0));
    let belly = part.slot(paint::PENGUIN_WHITE);

    let path = [
        Vec3::new(0.0, 0.002, 0.010),
        Vec3::new(0.0, 0.001, -0.034),
        Vec3::new(0.0, -0.009, -0.078),
        Vec3::new(0.0, -0.029, -0.114),
        Vec3::new(0.0, -0.048, -0.132),
    ];
    let mut geo = sweep(
        &path,
        Vec3::Y,
        |i| {
            let (w, t) = [
                (0.030, 0.0125),
                (0.038, 0.0120),
                (0.038, 0.0105),
                (0.025, 0.0085),
                (0.011, 0.0060),
            ][i];
            Vec2::new(w, t)
        },
        10,
        Cap::Blunt(0.010),
        Cap::Blunt(0.008),
        |_, k| if k >= 5 { belly } else { outer },
    );
    let hand_scale = HAND_SCALE * build.hand;
    geo = geo.scaled(Vec3::splat(hand_scale));
    if id == PartId::HandL {
        geo = geo.mirrored_x();
    }
    part.add(&geo, SOFT);
    part.finish()
}

/// Sleek low-profile aero-vented road helmet with sharper vent channels and
/// rear exhaust diffuser ports.
fn helmet_vented_road(shell: Slot, stripe: Slot, dark: Slot) -> Geo {
    const ARCH: usize = 13;
    // Lower-profile, less mushroom-like stations: z, half-width, crown height, brim y.
    let stations: [(f32, f32, f32, f32); 8] = [
        (-0.144, 0.064, 0.040, 0.122),
        (-0.122, 0.086, 0.066, 0.112),
        (-0.076, 0.100, 0.096, 0.102),
        (-0.016, 0.107, 0.118, 0.095),
        (0.048, 0.106, 0.122, 0.088),
        (0.102, 0.096, 0.114, 0.076),
        (0.142, 0.074, 0.090, 0.068),
        (0.164, 0.046, 0.056, 0.074),
    ];
    let mut geo = Geo::default();
    let ring = ARCH + 1;
    for &(z, half_width, height, brim) in &stations {
        for j in 0..=ARCH {
            let (sin, cos) = (PI * j as f32 / ARCH as f32).sin_cos();
            let rise = sin.max(0.0).powf(0.82);
            geo.vert(Vec3::new(half_width * cos, brim + height * rise, z));
        }
    }
    let rows = stations.len() - 1;
    for row in 0..rows {
        for j in 0..ring {
            let j2 = (j + 1) % ring;
            let quad = [
                (row * ring + j) as u32,
                (row * ring + j2) as u32,
                ((row + 1) * ring + j2) as u32,
                ((row + 1) * ring + j) as u32,
            ];
            let slot_channel = matches!(j, 2 | 4 | 6 | 8 | 10);
            let long_vent = slot_channel && (1..=4).contains(&row);
            let exhaust = matches!(j, 3 | 6 | 9) && row == 5;
            if long_vent || exhaust {
                pit(&mut geo, quad, 0.22, 0.013, dark);
            } else {
                let slot = if j == 5 || j == 7 { stripe } else { shell };
                geo.quad(quad[0], quad[1], quad[2], quad[3], slot);
            }
        }
    }
    cap(&mut geo, 0, ring, Cap::Round(0.012), true, |_| shell);
    cap(
        &mut geo,
        (rows * ring) as u32,
        ring,
        Cap::Round(0.010),
        false,
        |_| shell,
    );
    geo
}

/// Smooth closed-top Kamm-tail aero road helmet with racing stripes & rear exhaust.
fn helmet_aero_shell(shell: Slot, stripe: Slot, accent: Slot, dark: Slot) -> Geo {
    const ARCH: usize = 13;
    let stations: [(f32, f32, f32, f32); 8] = [
        (-0.146, 0.062, 0.042, 0.120),
        (-0.120, 0.088, 0.072, 0.108),
        (-0.070, 0.103, 0.102, 0.098),
        (-0.008, 0.107, 0.118, 0.092),
        (0.056, 0.103, 0.118, 0.086),
        (0.112, 0.092, 0.106, 0.080),
        (0.156, 0.072, 0.084, 0.078),
        (0.184, 0.048, 0.054, 0.084),
    ];
    let mut geo = Geo::default();
    let ring = ARCH + 1;
    for &(z, half_width, height, brim) in &stations {
        for j in 0..=ARCH {
            let (sin, cos) = (PI * j as f32 / ARCH as f32).sin_cos();
            let rise = sin.max(0.0).powf(0.86);
            geo.vert(Vec3::new(half_width * cos, brim + height * rise, z));
        }
    }
    let rows = stations.len() - 1;
    for row in 0..rows {
        for j in 0..ring {
            let j2 = (j + 1) % ring;
            let quad = [
                (row * ring + j) as u32,
                (row * ring + j2) as u32,
                ((row + 1) * ring + j2) as u32,
                ((row + 1) * ring + j) as u32,
            ];
            let intake = matches!(j, 4 | 8) && row == 1;
            let exhaust = matches!(j, 5 | 7) && row == 6;
            if intake || exhaust {
                pit(&mut geo, quad, 0.22, 0.011, dark);
            } else {
                let slot = if j == 6 {
                    accent
                } else if j == 5 || j == 7 {
                    stripe
                } else {
                    shell
                };
                geo.quad(quad[0], quad[1], quad[2], quad[3], slot);
            }
        }
    }
    cap(&mut geo, 0, ring, Cap::Round(0.012), true, |_| shell);
    cap(
        &mut geo,
        (rows * ring) as u32,
        ring,
        Cap::Blunt(0.008),
        false,
        |_| dark,
    );
    geo
}

/// Classic cotton cycling cap with upturned peak/brim and centre racing stripe.
fn helmet_casquette(shell: Slot, stripe: Slot, accent: Slot) -> Geo {
    const ARCH: usize = 12;
    // Snug dome with >= 0.012 m clearance over the skull crown (y = 0.198) and sides.
    let stations: [(f32, f32, f32, f32); 7] = [
        (-0.128, 0.068, 0.052, 0.112),
        (-0.102, 0.096, 0.084, 0.104),
        (-0.056, 0.108, 0.114, 0.098),
        (-0.006, 0.111, 0.122, 0.094),
        (0.052, 0.106, 0.116, 0.088),
        (0.096, 0.092, 0.096, 0.082),
        (0.124, 0.062, 0.060, 0.084),
    ];
    let mut geo = Geo::default();
    let ring = ARCH + 1;
    for &(z, half_width, height, brim) in &stations {
        for j in 0..=ARCH {
            let (sin, cos) = (PI * j as f32 / ARCH as f32).sin_cos();
            let rise = sin.max(0.0).powf(0.84);
            geo.vert(Vec3::new(half_width * cos, brim + height * rise, z));
        }
    }
    let rows = stations.len() - 1;
    for row in 0..rows {
        for j in 0..ring {
            let j2 = (j + 1) % ring;
            let quad = [
                (row * ring + j) as u32,
                (row * ring + j2) as u32,
                ((row + 1) * ring + j2) as u32,
                ((row + 1) * ring + j) as u32,
            ];
            let slot = if j == 6 {
                accent
            } else if j == 5 || j == 7 {
                stripe
            } else {
                shell
            };
            geo.quad(quad[0], quad[1], quad[2], quad[3], slot);
        }
    }
    cap(&mut geo, 0, ring, Cap::Round(0.010), true, |_| shell);
    cap(
        &mut geo,
        (rows * ring) as u32,
        ring,
        Cap::Round(0.012),
        false,
        |_| shell,
    );

    // Classic upturned cycling casquette peak/brim!
    let peak_rings: Vec<Ring> = [
        (-0.118_f32, 0.112_f32, 0.078_f32, 0.006_f32),
        (-0.148, 0.123, 0.070, 0.005),
        (-0.174, 0.140, 0.054, 0.0045),
    ]
    .iter()
    .map(|&(z, y, half_w, half_t)| {
        // Loft goes forward (-Z): X × Y = +Z, so use -X and +Y for (-X)×(+Y) = -Z!
        Ring::squircle(
            Vec3::new(0.0, y, z),
            -Vec3::X * half_w,
            Vec3::Y * half_t,
            3.5,
        )
    })
    .collect();
    geo.append(&loft(
        &peak_rings,
        10,
        Cap::Flat,
        Cap::Blunt(0.004),
        |row, _| if row == 1 { accent } else { shell },
    ));
    geo
}

/// Chunky knit alpine beanie with folded ribbed cuff and faceted pom-pom.
fn helmet_beanie(shell: Slot, stripe: Slot) -> Geo {
    // Knit crown rising snugly from brow to rounded top.
    let stations: [(f32, f32, f32, f32, Slot); 8] = [
        (0.088, 0.110, 0.122, -0.008, shell),
        (0.106, 0.112, 0.124, -0.008, stripe),
        (0.122, 0.111, 0.123, -0.008, shell),
        (0.130, 0.103, 0.115, -0.008, shell),
        (0.158, 0.098, 0.110, -0.004, shell),
        (0.186, 0.084, 0.094, 0.002, shell),
        (0.212, 0.060, 0.068, 0.010, shell),
        (0.228, 0.032, 0.038, 0.016, shell),
    ];
    let rings: Vec<Ring> = stations
        .iter()
        .map(|&(y, hw, hd, z, _)| {
            Ring::squircle(Vec3::new(0.0, y, z), Vec3::X * hw, -Vec3::Z * hd, 2.2)
        })
        .collect();
    let mut geo = loft(
        &rings,
        14,
        Cap::Round(0.010),
        Cap::Round(0.014),
        |row, _| stations[row].4,
    );
    // Chunky faceted pom-pom perched on top!
    geo.append(
        &ellipsoid(Vec3::splat(0.036), 8, 5, stripe).translated(Vec3::new(0.0, 0.254, 0.022)),
    );
    geo
}

/// Enclosed retro-futuristic aero helmet with bold full-face cyan visor shield and Kamm-tail.
fn helmet_visor_aero(shell: Slot, accent: Slot, visor: Slot, dark: Slot) -> Geo {
    const ARCH: usize = 14;
    // Raised crown (~0.222 m apex) and widened shell completely enclosing the skull.
    let stations: [(f32, f32, f32, f32); 9] = [
        (-0.144, 0.072, 0.064, 0.114),
        (-0.118, 0.098, 0.096, 0.106),
        (-0.070, 0.112, 0.126, 0.092),
        (-0.008, 0.116, 0.144, 0.078),
        (0.054, 0.112, 0.146, 0.074),
        (0.114, 0.098, 0.132, 0.076),
        (0.162, 0.076, 0.106, 0.080),
        (0.198, 0.052, 0.074, 0.086),
        (0.220, 0.030, 0.046, 0.094),
    ];
    let mut geo = Geo::default();
    let ring = ARCH + 1;
    for &(z, half_width, height, brim) in &stations {
        for j in 0..=ARCH {
            let (sin, cos) = (PI * j as f32 / ARCH as f32).sin_cos();
            let rise = sin.max(0.0).powf(0.84);
            geo.vert(Vec3::new(half_width * cos, brim + height * rise, z));
        }
    }
    let rows = stations.len() - 1;
    for row in 0..rows {
        for j in 0..ring {
            let j2 = (j + 1) % ring;
            let quad = [
                (row * ring + j) as u32,
                (row * ring + j2) as u32,
                ((row + 1) * ring + j2) as u32,
                ((row + 1) * ring + j) as u32,
            ];
            let slot = if j == 7 && (1..=6).contains(&row) {
                accent
            } else if matches!(j, 0 | 1 | 13 | 14) && (2..=5).contains(&row) {
                dark
            } else {
                shell
            };
            geo.quad(quad[0], quad[1], quad[2], quad[3], slot);
        }
    }
    cap(&mut geo, 0, ring, Cap::Round(0.010), true, |_| shell);
    cap(
        &mut geo,
        (rows * ring) as u32,
        ring,
        Cap::Flat,
        false,
        |_| dark,
    );

    // Bold sweeping full-visor glossy cyan TT shield wrapping cleanly over the eye line
    // (y ~ 0.052..0.118) and proud of both face and helmet brow.
    let mut visor_rings: Vec<Vec<Vec3>> = Vec::with_capacity(11);
    let sq = |v: f32| v.signum() * v.abs().powf(0.80);
    for i in 0..=10 {
        let deg = -82.0 + 16.4 * i as f32;
        let frac = (i as f32 - 5.0).abs() / 5.0;
        let (sin, cos) = deg.to_radians().sin_cos();
        let (sx, cz) = (sq(sin), sq(cos));
        let out = Vec3::new(sin, 0.0, -cos).normalize();
        let nose_arch = (-((i as f32 - 5.0) / 1.1).powi(2)).exp();
        let y_top = 0.118 - 0.024 * frac * frac;
        let y_bot = 0.052 + 0.014 * frac * frac + 0.007 * nose_arch;
        let c_top = Vec3::new(0.118 * sx, y_top, -0.012 - 0.140 * cz);
        let c_bot = Vec3::new(0.112 * sx, y_bot, -0.012 - 0.130 * cz);
        let thick = 0.0055;
        // Counter-clockwise along +X loft direction: (-out) × (-Y) = out × Y = +X.
        visor_rings.push(vec![
            c_top + out * thick,
            c_top - out * (thick * 0.5),
            c_bot - out * (thick * 0.5),
            c_bot + out * thick,
        ]);
    }
    geo.append(&loft_points(&visor_rings, Cap::Flat, Cap::Flat, |_, _| {
        visor
    }));
    geo
}

/// Jaunty tiny cycling cap perched snugly on top of the Emperor Penguin's crown.
fn helmet_penguin_cap(shell: Slot, stripe: Slot, accent: Slot) -> Geo {
    helmet_casquette(shell, stripe, accent)
        .scaled(Vec3::new(0.86, 0.76, 0.86))
        .rotated(Quat::from_rotation_z(0.06) * Quat::from_rotation_x(-0.06))
        .translated(Vec3::new(-0.003, 0.064, 0.002))
}

/// Replace a quad with a sunken pocket: four walls down to a smaller floor.
fn pit(geo: &mut Geo, quad: [u32; 4], inset: f32, depth: f32, slot: Slot) {
    let p = quad.map(|i| geo.pos[i as usize]);
    let centre = (p[0] + p[1] + p[2] + p[3]) * 0.25;
    let normal = (p[2] - p[0]).cross(p[3] - p[1]).normalize();
    let floor = p.map(|q| geo.vert(q + (centre - q) * inset - normal * depth));
    for e in 0..4 {
        let f = (e + 1) % 4;
        geo.quad(quad[e], quad[f], floor[f], floor[e], slot);
    }
    geo.quad(floor[0], floor[1], floor[2], floor[3], slot);
}

/// Sculpted wrap-around cycling shield sunglasses with brow rim, nose-bridge
/// notch, contoured glossy shield lens, and swept temple arms.
fn cycling_shield_glasses(part: &mut Scaled, lens: Slot, rim: Slot) {
    let lens_y = 0.080;
    let wrap = |deg: f32, y_off: f32, r_extra: f32| {
        let (sin, cos) = deg.to_radians().sin_cos();
        Vec3::new(
            (0.102 + r_extra) * sin,
            lens_y + y_off,
            -0.011 - (0.114 + r_extra) * cos,
        )
    };

    // Contoured shield lens built from 9 vertical cross-section slices (-74° to +74°),
    // arching over the cheeks with a distinct nose-bridge cutout at 0°.
    let mut lens_rings: Vec<Vec<Vec3>> = Vec::with_capacity(9);
    for i in 0..=8 {
        let deg = -74.0 + 18.5 * i as f32;
        let frac = (i as f32 - 4.0).abs() / 4.0; // 0 at nose, 1 at temples
        let (sin, cos) = deg.to_radians().sin_cos();
        let out = Vec3::new(sin, 0.0, -cos).normalize();
        // Top curves gently up over brow; bottom dips over cheeks & notches at nose!
        let y_top = 0.019 - 0.005 * frac * frac;
        let nose_notch = (-((i as f32 - 4.0) / 0.85).powi(2)).exp();
        let y_bot = -0.021 + 0.008 * frac * frac + 0.016 * nose_notch;
        let thick = 0.0048;
        let c_top = wrap(deg, y_top, 0.0);
        let c_bot = wrap(deg, y_bot, 0.0);
        // Counter-clockwise when looking along +X (from left to right):
        // front-top -> back-top -> back-bot -> front-bot.
        // Check: (front-top -> back-top) is -out, (back-top -> back-bot) is -Y;
        // (-out) × (-Y) = out × Y = +X (loft direction!).
        lens_rings.push(vec![
            c_top + out * thick,
            c_top - out * (thick * 0.4),
            c_bot - out * (thick * 0.4),
            c_bot + out * thick,
        ]);
    }
    part.add(
        &loft_points(&lens_rings, Cap::Flat, Cap::Flat, |_, _| lens),
        HARD,
    );

    // Crisp sculpted top brow rim frame hugging the upper edge of the shield.
    let rim_path: Vec<Vec3> = (0..=8)
        .map(|i| {
            let deg = -76.0 + 19.0 * i as f32;
            let frac = (i as f32 - 4.0).abs() / 4.0;
            let y_top = 0.021 - 0.005 * frac * frac;
            wrap(deg, y_top, 0.003)
        })
        .collect();
    part.add(
        &sweep(
            &rim_path,
            Vec3::Y,
            |_| Vec2::new(0.0040, 0.0042),
            4,
            Cap::Blunt(0.003),
            Cap::Blunt(0.003),
            |_, _| rim,
        ),
        HARD,
    );

    // Swept aerodynamic temple arms curving cleanly back over the ears.
    for side in [-1.0_f32, 1.0] {
        let temple = [
            wrap(side * 73.0, 0.012, 0.002),
            Vec3::new(side * 0.102, lens_y + 0.005, -0.012),
            Vec3::new(side * 0.098, lens_y - 0.005, 0.018),
        ];
        part.add(
            &sweep(
                &temple,
                Vec3::Y,
                |i| Vec2::new(0.0028, 0.0052 - 0.0008 * i as f32),
                4,
                Cap::Flat,
                Cap::Blunt(0.002),
                |_, _| rim,
            ),
            HARD,
        );
    }
}

/// Helmet Y-straps and rear retention dial for road/aero helmets.
fn helmet_straps_and_dial(part: &mut Scaled, dark: Slot) {
    for side in [-1.0_f32, 1.0] {
        let under_ear = Vec3::new(side * 0.090, 0.012, -0.012);
        let r = Vec2::new(0.0060, 0.0020);
        for from in [
            Vec3::new(side * 0.102, 0.104, -0.050),
            Vec3::new(side * 0.102, 0.096, 0.048),
        ] {
            part.add(&strut(from, under_ear, r, r, Vec3::X, 4, dark), HARD);
        }
        part.add(
            &strut(
                under_ear,
                Vec3::new(side * 0.032, -0.056, -0.056),
                r,
                r,
                Vec3::X,
                4,
                dark,
            ),
            HARD,
        );
        part.add(
            &strut(
                Vec3::new(side * 0.060, 0.080, 0.100),
                Vec3::new(side * 0.014, 0.044, 0.103),
                r,
                r,
                Vec3::Z,
                4,
                dark,
            ),
            HARD,
        );
    }
    part.add(
        &ellipsoid(Vec3::new(0.016, 0.012, 0.008), 8, 4, dark)
            .translated(Vec3::new(0.0, 0.040, 0.104)),
        HARD,
    );
}

/// The head is drawn a little large, as a stylized character's is.
const HEAD_SCALE: f32 = 1.08;

/// A part builder that scales every shape about the part's origin.
struct Scaled {
    part: PartBuilder,
    scale: f32,
}

impl Scaled {
    fn slot(&mut self, paint: paint::Paint) -> Slot {
        self.part.slot(paint)
    }

    fn add(&mut self, geo: &Geo, crease_deg: f32) {
        self.part
            .add(&geo.clone().scaled(Vec3::splat(self.scale)), crease_deg);
    }
}

fn head(style: &RiderStyle, build: &RiderBuild) -> Part {
    if build.species == RiderSpecies::Penguin {
        return penguin_head(style, build);
    }

    let mut part = Scaled {
        part: PartBuilder::new(PartId::Head.name()),
        scale: if build.head == HEAD_SCALE {
            HEAD_SCALE
        } else {
            build.head
        },
    };
    let skin = part.slot(styled(style, StyleColor::Skin, SKIN, 0.0));
    let shell = part.slot(styled(style, StyleColor::Helmet, 0.36, 0.0));
    let stripe = part.slot(styled(style, StyleColor::JerseySecondary, 0.36, 0.0));
    let accent = part.slot(styled(style, StyleColor::JerseyAccent, 0.42, 0.0));
    let dark = part.slot(paint::HELMET_DARK);
    let lens = part.slot(paint::LENS);
    let rim = part.slot(paint::EYEGLASS_RIM);
    let hair = part.slot(hair_paint(build));
    let lips = part.slot(paint::LIPS);

    // Sculpted skull with species-aware jawline (clean athletic jaw for humans,
    // sharp chin for goblin, broad powerhouse jaw for orc/yeti).
    let jaw_w = match build.species {
        RiderSpecies::Orc | RiderSpecies::Yeti => 1.12,
        RiderSpecies::Goblin => 0.90,
        _ => 1.0,
    };
    let chin_z = match build.species {
        RiderSpecies::Goblin => -0.056,
        RiderSpecies::Orc => -0.052,
        _ => -0.047,
    };
    let stations: [(f32, f32, f32, f32); 7] = [
        (-0.060, 0.039 * jaw_w, 0.048, chin_z),
        (-0.028, 0.066 * jaw_w, 0.077, -0.032),
        (0.016, 0.088 * (0.5 + 0.5 * jaw_w), 0.098, -0.018),
        (0.060, 0.095, 0.107, -0.011),
        (0.104, 0.096, 0.109, -0.009),
        (0.148, 0.087, 0.100, -0.009),
        (0.178, 0.063, 0.074, -0.009),
    ];
    let rings: Vec<Ring> = stations
        .iter()
        .map(|&(y, half_width, half_depth, z)| {
            Ring::squircle(
                Vec3::new(0.0, y, z),
                Vec3::X * half_width,
                -Vec3::Z * half_depth,
                2.3,
            )
        })
        .collect();
    part.add(
        &loft(&rings, 16, Cap::Round(0.013), Cap::Round(0.020), |_, _| {
            skin
        }),
        SOFT,
    );

    // Sculpted stylized nose bridge (instead of a stuck-on pill).
    let nose_reach = if build.species == RiderSpecies::Goblin {
        0.034
    } else {
        0.022
    };
    // Loft goes down -Y; X × Z = -Y gives outward normals.
    let nose_rings = [
        Ring::squircle(
            Vec3::new(0.0, 0.072, -0.106),
            Vec3::X * 0.007,
            Vec3::Z * 0.010,
            2.6,
        ),
        Ring::squircle(
            Vec3::new(0.0, 0.037, -0.104 - nose_reach),
            Vec3::X * 0.012,
            Vec3::Z * (0.015 + nose_reach * 0.35),
            2.6,
        ),
        Ring::squircle(
            Vec3::new(0.0, 0.025, -0.106 - nose_reach * 0.35),
            Vec3::X * 0.010,
            Vec3::Z * 0.010,
            2.6,
        ),
    ];
    part.add(
        &loft(
            &nose_rings,
            8,
            Cap::Blunt(0.004),
            Cap::Blunt(0.004),
            |_, _| skin,
        ),
        SOFT,
    );

    // Ears: long expressive pointed goblin ears, or clean sculpted human/orc ears.
    if build.species == RiderSpecies::Goblin {
        for side in [-1.0_f32, 1.0] {
            let ear = [
                Vec3::new(side * 0.086, 0.056, 0.002),
                Vec3::new(side * 0.122, 0.064, 0.018),
                Vec3::new(side * 0.156, 0.074, 0.036),
                Vec3::new(side * 0.184, 0.086, 0.054),
            ];
            part.add(
                &sweep(
                    &ear,
                    Vec3::Y,
                    |i| {
                        let (w, h) = [
                            (0.012, 0.022),
                            (0.010, 0.018),
                            (0.007, 0.012),
                            (0.003, 0.005),
                        ][i];
                        Vec2::new(w, h)
                    },
                    6,
                    Cap::Blunt(0.006),
                    Cap::Blunt(0.004),
                    |_, _| skin,
                ),
                SOFT,
            );
        }
    } else if build.species != RiderSpecies::Cyber {
        for side in [-1.0_f32, 1.0] {
            part.add(
                &ellipsoid(Vec3::new(0.008, 0.020, 0.013), 8, 4, skin).translated(Vec3::new(
                    side * 0.094,
                    0.056,
                    0.004,
                )),
                SOFT,
            );
        }
    }

    // Subtle brow ridge / eyebrows (absent inside enclosed cyber helmet).
    if build.helmet != HelmetStyle::VisorAero {
        let brow_slot = if build.species == RiderSpecies::Yeti {
            part.slot(paint::YETI_FUR)
        } else {
            hair
        };
        let brow_thick = match build.species {
            RiderSpecies::Orc | RiderSpecies::Yeti => 0.0065,
            RiderSpecies::Goblin => 0.0050,
            _ => 0.0036,
        };
        let brow_tilt = if matches!(build.species, RiderSpecies::Goblin | RiderSpecies::Orc) {
            0.008
        } else {
            0.002
        };
        for side in [-1.0_f32, 1.0] {
            let brow = [
                Vec3::new(side * 0.014, 0.105 - brow_tilt * 0.5, -0.111),
                Vec3::new(side * 0.036, 0.109, -0.107),
                Vec3::new(side * 0.056, 0.106 + brow_tilt, -0.098),
            ];
            part.add(
                &sweep(
                    &brow,
                    Vec3::Y,
                    |_| Vec2::new(0.0042, brow_thick),
                    4,
                    Cap::Blunt(0.002),
                    Cap::Blunt(0.002),
                    |_, _| brow_slot,
                ),
                SOFT,
            );
        }
    }

    // Clean sculpted mouth.
    let mouth: Vec<Vec3> = [
        (-0.020, -0.009, -0.106),
        (-0.010, -0.0125, -0.109),
        (0.000, -0.0135, -0.110),
        (0.010, -0.0125, -0.109),
        (0.020, -0.009, -0.106),
    ]
    .iter()
    .map(|&(x, y, z)| Vec3::new(x, y, z))
    .collect();
    part.add(
        &sweep(
            &mouth,
            Vec3::Y,
            |_| Vec2::new(0.0024, 0.0030),
            5,
            Cap::Blunt(0.002),
            Cap::Blunt(0.002),
            |_, _| lips,
        ),
        SOFT,
    );

    // Orc: two crisp ivory lower tusks poking cleanly up beside the mouth corners.
    if build.species == RiderSpecies::Orc {
        let ivory = part.slot(paint::IVORY);
        for side in [-1.0_f32, 1.0] {
            let tusk = [
                Vec3::new(side * 0.027, -0.022, -0.104),
                Vec3::new(side * 0.032, -0.008, -0.113),
                Vec3::new(side * 0.030, 0.011, -0.117),
            ];
            part.add(
                &sweep(
                    &tusk,
                    Vec3::X,
                    |i| Vec2::splat([0.0072, 0.0054, 0.0024][i]),
                    6,
                    Cap::Flat,
                    Cap::Blunt(0.003),
                    |_, _| ivory,
                ),
                HARD,
            );
        }
    }

    // Alpine Yeti: chunky faceted snow-white fur ruff/beard framing the slate-blue face.
    if build.species == RiderSpecies::Yeti {
        let fur = part.slot(paint::YETI_FUR);
        let ruff_rings: Vec<Ring> = [
            (-0.068_f32, 0.072_f32, 0.078_f32, -0.026_f32),
            (-0.028, 0.104, 0.102, -0.006),
            (0.024, 0.112, 0.108, 0.006),
            (0.076, 0.108, 0.112, 0.004),
            (0.112, 0.102, 0.114, -0.004),
        ]
        .iter()
        .map(|&(y, hw, hd, z)| Ring {
            c: Vec3::new(0.0, y, z),
            u: Vec3::X * hw,
            v: -Vec3::Z * (hd * 0.45),
            vn: 1.05 / 0.45,
            e: [2.4, 2.4],
            phase: 0.0,
        })
        .collect();
        part.add(
            &loft(
                &ruff_rings,
                14,
                Cap::Round(0.014),
                Cap::Blunt(0.008),
                |_, _| fur,
            ),
            SOFT,
        );
        // Sculpted Yeti chin beard tuft.
        part.add(
            &ellipsoid(Vec3::new(0.056, 0.036, 0.044), 10, 4, fur)
                .translated(Vec3::new(0.0, -0.058, -0.054)),
            SOFT,
        );
    }

    // Sculpted wrap-around cycling shield sunglasses (unless helmet already has an enclosed visor).
    if build.helmet != HelmetStyle::VisorAero {
        cycling_shield_glasses(&mut part, lens, rim);
    }

    // Headgear selected by `HelmetStyle`.
    match build.helmet {
        HelmetStyle::VentedRoad => {
            let mut helm = helmet_vented_road(shell, stripe, dark);
            if build.species == RiderSpecies::Goblin {
                // Cheeky slight backward tilt so Goblin's brow & ears stand out.
                helm = helm
                    .rotated(Quat::from_rotation_x(0.08))
                    .translated(Vec3::new(0.0, 0.004, 0.006));
            }
            part.add(&helm, 50.0);
            helmet_straps_and_dial(&mut part, dark);
        }
        HelmetStyle::AeroShell => {
            part.add(&helmet_aero_shell(shell, stripe, accent, dark), 50.0);
            helmet_straps_and_dial(&mut part, dark);
        }
        HelmetStyle::Casquette => {
            part.add(&helmet_casquette(shell, stripe, accent), 54.0);
        }
        HelmetStyle::Beanie => {
            part.add(&helmet_beanie(shell, stripe), 54.0);
        }
        HelmetStyle::VisorAero => {
            let visor = part.slot(paint::CYBER_VISOR);
            let dark_tech = part.slot(paint::CYBER_SUIT_DARK);
            part.add(&helmet_visor_aero(shell, accent, visor, dark_tech), 44.0);
        }
        HelmetStyle::PenguinCap => {
            part.add(&helmet_penguin_cap(shell, stripe, accent), 54.0);
        }
    }

    // Hair & facial hair selected by `HairStyle` (respecting legacy `build.ponytail`).
    let hair_style = if build.ponytail && build.hair_style == HairStyle::Short {
        HairStyle::Braid
    } else {
        build.hair_style
    };
    if hair_style != HairStyle::None {
        // Nape & temple hair shell peeking cleanly beneath the helmet/cap.
        let hair_rings: Vec<Ring> = stations[2..=5]
            .iter()
            .map(|&(y, half_width, half_depth, z)| Ring {
                c: Vec3::new(0.0, y, z),
                u: Vec3::X * (half_width * 1.04),
                v: -Vec3::Z * (half_depth * 0.22),
                vn: 1.07 / 0.22,
                e: [2.3, 2.3],
                phase: 0.0,
            })
            .collect();
        part.add(
            &loft(
                &hair_rings,
                16,
                Cap::Blunt(0.006),
                Cap::Blunt(0.006),
                |_, _| hair,
            ),
            SOFT,
        );
    }

    match hair_style {
        HairStyle::Braid => {
            // Refined segmented braid leaving cleanly under the helmet tail.
            let tie = part.slot(styled(style, StyleColor::JerseyAccent, 0.45, 0.0));
            let path = [
                Vec3::new(0.000, 0.022, 0.145),
                Vec3::new(0.007, 0.008, 0.184),
                Vec3::new(0.013, -0.012, 0.222),
                Vec3::new(0.018, -0.042, 0.258),
                Vec3::new(0.020, -0.076, 0.290),
                Vec3::new(0.015, -0.112, 0.312),
                Vec3::new(0.008, -0.148, 0.326),
            ];
            let last = (path.len() - 1) as f32;
            part.add(
                &sweep(
                    &path,
                    Vec3::X,
                    |i| {
                        let t = i as f32 / last;
                        let base = 0.021 - 0.011 * t;
                        // Subtle alternating braid segment pinch for clear silhouette read.
                        let lobe = if i % 2 == 1 { 1.14 } else { 0.88 };
                        Vec2::new(base * lobe, base * 0.92)
                    },
                    8,
                    Cap::Blunt(0.009),
                    Cap::Blunt(0.006),
                    |_, _| hair,
                ),
                SOFT,
            );
            let out = (path[2] - path[1]).normalize();
            part.add(
                &torus(0.020, 0.0045, 10, 5, tie)
                    .rotated(Quat::from_rotation_arc(Vec3::Y, out))
                    .translated(path[1]),
                HARD,
            );
        }
        HairStyle::HighBun => {
            let tie = part.slot(styled(style, StyleColor::JerseyAccent, 0.45, 0.0));
            part.add(
                &ellipsoid(Vec3::new(0.042, 0.036, 0.038), 10, 5, hair)
                    .translated(Vec3::new(0.0, 0.056, 0.144)),
                SOFT,
            );
            part.add(
                &torus(0.036, 0.0065, 10, 5, tie)
                    .rotated(Quat::from_rotation_x(1.32))
                    .translated(Vec3::new(0.0, 0.058, 0.126)),
                HARD,
            );
        }
        HairStyle::Ponytail => {
            let tie = part.slot(styled(style, StyleColor::JerseyAccent, 0.45, 0.0));
            let path = [
                Vec3::new(0.000, 0.044, 0.136),
                Vec3::new(0.000, 0.030, 0.205),
                Vec3::new(0.000, -0.012, 0.270),
                Vec3::new(0.000, -0.068, 0.308),
            ];
            let last = (path.len() - 1) as f32;
            part.add(
                &sweep(
                    &path,
                    Vec3::X,
                    |i| {
                        let t = i as f32 / last;
                        Vec2::new(0.026 - 0.016 * t, 0.020 - 0.012 * t)
                    },
                    8,
                    Cap::Blunt(0.008),
                    Cap::Blunt(0.005),
                    |_, _| hair,
                ),
                SOFT,
            );
            let out = (path[1] - path[0]).normalize();
            part.add(
                &torus(0.022, 0.005, 10, 5, tie)
                    .rotated(Quat::from_rotation_arc(Vec3::Y, out))
                    .translated(path[0] + out * 0.012),
                HARD,
            );
        }
        HairStyle::ShortBeard => {
            // Sculpted cyclist short beard hugging the jawline and chin cleanly.
            let beard_rings: Vec<Ring> = [
                (-0.066_f32, 0.046_f32, 0.054_f32, -0.048_f32),
                (-0.042, 0.066, 0.072, -0.040),
                (-0.018, 0.078, 0.080, -0.030),
                (0.008, 0.084, 0.072, -0.022),
            ]
            .iter()
            .map(|&(y, hw, hd, z)| Ring {
                c: Vec3::new(0.0, y, z),
                u: Vec3::X * hw,
                v: -Vec3::Z * hd,
                vn: 0.35,
                e: [2.4, 2.4],
                phase: 0.0,
            })
            .collect();
            part.add(
                &loft(
                    &beard_rings,
                    12,
                    Cap::Round(0.010),
                    Cap::Blunt(0.006),
                    |_, _| hair,
                ),
                SOFT,
            );
        }
        HairStyle::Short | HairStyle::None => {}
    }

    part.part.finish()
}

/// Bespoke stylized Emperor Penguin head: sleek rounded slate-black plumage,
/// sweeping golden-orange auricular cheek/neck patches, snow-white throat,
/// crisp two-tone downward-curving beak facing -Z, dark-lens alpine sport
/// goggles, and jaunty tiny cycling cap!
fn penguin_head(style: &RiderStyle, build: &RiderBuild) -> Part {
    let mut part = Scaled {
        part: PartBuilder::new(PartId::Head.name()),
        scale: build.head,
    };
    // `StyleColor::Skin` carries the dark penguin plumage so style recolouring works.
    let plumage = part.slot(styled(style, StyleColor::Skin, SKIN, 0.0));
    let shell = part.slot(styled(style, StyleColor::Helmet, 0.38, 0.0));
    let stripe = part.slot(styled(style, StyleColor::JerseySecondary, 0.38, 0.0));
    let accent = part.slot(styled(style, StyleColor::JerseyAccent, 0.42, 0.0));
    let gold = part.slot(paint::PENGUIN_GOLD);
    let white = part.slot(paint::PENGUIN_WHITE);
    let mut beak_top_paint = paint::PENGUIN_BLACK;
    beak_top_paint.material.base_color = [0.07, 0.08, 0.10];
    beak_top_paint.material.roughness = 0.22;
    beak_top_paint.material.metallic = 0.05;
    let beak_top = part.slot(beak_top_paint);
    let beak_low = part.slot(paint::PENGUIN_BEAK);
    let mut goggle_paint = paint::GOGGLE_LENS;
    goggle_paint.material.base_color = [0.04, 0.06, 0.10];
    let goggle_lens = part.slot(goggle_paint);
    let rim = part.slot(paint::EYEGLASS_RIM);
    let strap = part.slot(paint::GOGGLE_STRAP);

    // Smooth rounded Emperor Penguin skull and neck (no human jaw or nose lumps).
    let stations: [(f32, f32, f32, f32); 8] = [
        (-0.062, 0.074, 0.078, -0.010),
        (-0.028, 0.086, 0.092, -0.012),
        (0.012, 0.098, 0.106, -0.013),
        (0.056, 0.104, 0.112, -0.012),
        (0.100, 0.100, 0.108, -0.009),
        (0.140, 0.088, 0.095, -0.005),
        (0.170, 0.066, 0.072, -0.002),
        (0.186, 0.036, 0.040, 0.000),
    ];
    let rings: Vec<Ring> = stations
        .iter()
        .map(|&(y, hw, hd, z)| {
            Ring::squircle(Vec3::new(0.0, y, z), Vec3::X * hw, -Vec3::Z * hd, 2.0)
        })
        .collect();
    part.add(
        &loft(&rings, 18, Cap::Round(0.014), Cap::Round(0.012), |_, _| {
            plumage
        }),
        SOFT,
    );

    // Helper: sample a point and outward normal on the penguin head/neck loft.
    let head_surf = |y: f32, deg_from_front: f32| -> (Vec3, Vec3) {
        let keys: [(f32, [f32; 3]); 8] = stations.map(|(sy, hw, hd, z)| (sy, [hw, hd, z]));
        let [hw, hd, zc] = keyed(&keys, y);
        let rad = deg_from_front.to_radians();
        let (s, c) = rad.sin_cos();
        let p = Vec3::new(hw * s, y, zc - hd * c);
        let n = Vec3::new(s / hw, 0.0, -c / hd).normalize();
        (p, n)
    };

    // Warm golden-orange auricular cheek/neck patches sweeping cleanly along both
    // sides of the head/neck into the snow-white lower throat.
    let patch_samples: [(f32, f32, f32); 5] = [
        (0.066, 86.0, 0.014),
        (0.036, 72.0, 0.025),
        (0.002, 56.0, 0.026),
        (-0.028, 38.0, 0.020),
        (-0.052, 20.0, 0.012),
    ];
    for side in [-1.0_f32, 1.0] {
        let path: Vec<Vec3> = patch_samples
            .iter()
            .map(|&(y, deg, _)| {
                let (p, n) = head_surf(y, side * deg);
                p + n * 0.0025
            })
            .collect();
        let nrms: Vec<Vec3> = patch_samples
            .iter()
            .map(|&(y, deg, _)| head_surf(y, side * deg).1)
            .collect();
        let patch_rings: Vec<Ring> = (0..path.len())
            .map(|i| {
                let a = path[i.saturating_sub(1)];
                let b = path[(i + 1).min(path.len() - 1)];
                let tangent = (b - a).normalize();
                let norm = (nrms[i] - tangent * nrms[i].dot(tangent)).normalize();
                let across = tangent.cross(norm).normalize();
                Ring::squircle(path[i], norm * 0.0045, across * patch_samples[i].2, 2.4)
            })
            .collect();
        part.add(
            &loft(
                &patch_rings,
                8,
                Cap::Round(0.006),
                Cap::Round(0.005),
                |_, _| gold,
            ),
            SOFT,
        );
    }

    // Crisp snow-white front throat/chest crescent sweeping cleanly below the black chin.
    let throat_samples: [(f32, f32); 4] = [
        (-0.062, 0.036),
        (-0.044, 0.046),
        (-0.024, 0.040),
        (-0.008, 0.024),
    ];
    let throat_rings: Vec<Ring> = throat_samples
        .iter()
        .enumerate()
        .map(|(i, &(y, half_w))| {
            let (p, n) = head_surf(y, 0.0);
            let a = head_surf(throat_samples[i.saturating_sub(1)].0, 0.0).0;
            let b = head_surf(throat_samples[(i + 1).min(throat_samples.len() - 1)].0, 0.0).0;
            let tangent = (b - a).normalize();
            let norm = (n - tangent * n.dot(tangent)).normalize();
            let across = tangent.cross(norm).normalize();
            Ring::squircle(p + norm * 0.0022, norm * 0.0048, across * half_w, 2.4)
        })
        .collect();
    part.add(
        &loft(
            &throat_rings,
            8,
            Cap::Round(0.006),
            Cap::Round(0.006),
            |_, _| white,
        ),
        SOFT,
    );

    // Sculpted two-tone Emperor Penguin beak facing -Z: sleek glossy black upper
    // mandible curving slightly downward + warm orange-gold lower mandible plate.
    // Loft goes forward (-Z): (-X) × (+Y) = -Z!
    let upper_beak = [
        Ring::squircle(
            Vec3::new(0.0, 0.048, -0.098),
            -Vec3::X * 0.024,
            Vec3::Y * 0.016,
            2.3,
        ),
        Ring::squircle(
            Vec3::new(0.0, 0.047, -0.128),
            -Vec3::X * 0.020,
            Vec3::Y * 0.015,
            2.3,
        ),
        Ring::squircle(
            Vec3::new(0.0, 0.042, -0.162),
            -Vec3::X * 0.014,
            Vec3::Y * 0.011,
            2.3,
        ),
        Ring::squircle(
            Vec3::new(0.0, 0.032, -0.192),
            -Vec3::X * 0.008,
            Vec3::Y * 0.0065,
            2.3,
        ),
        Ring::squircle(
            Vec3::new(0.0, 0.021, -0.212),
            -Vec3::X * 0.003,
            Vec3::Y * 0.003,
            2.3,
        ),
    ];
    part.add(
        &loft(&upper_beak, 10, Cap::Flat, Cap::Blunt(0.003), |_, _| {
            beak_top
        }),
        HARD,
    );

    let lower_beak = [
        Ring::squircle(
            Vec3::new(0.0, 0.034, -0.098),
            -Vec3::X * 0.021,
            Vec3::Y * 0.011,
            2.3,
        ),
        Ring::squircle(
            Vec3::new(0.0, 0.033, -0.128),
            -Vec3::X * 0.018,
            Vec3::Y * 0.010,
            2.3,
        ),
        Ring::squircle(
            Vec3::new(0.0, 0.031, -0.162),
            -Vec3::X * 0.012,
            Vec3::Y * 0.0075,
            2.3,
        ),
        Ring::squircle(
            Vec3::new(0.0, 0.025, -0.190),
            -Vec3::X * 0.006,
            Vec3::Y * 0.0045,
            2.3,
        ),
        Ring::squircle(
            Vec3::new(0.0, 0.020, -0.204),
            -Vec3::X * 0.0025,
            Vec3::Y * 0.002,
            2.3,
        ),
    ];
    part.add(
        &loft(&lower_beak, 10, Cap::Flat, Cap::Blunt(0.0025), |_, _| {
            beak_low
        }),
        HARD,
    );

    // Alpine sport goggles with dark lenses resting cleanly above the beak.
    let goggle_y = 0.092;
    let wrap = |deg: f32, y_off: f32, r_extra: f32| {
        let (sin, cos) = deg.to_radians().sin_cos();
        Vec3::new(
            (0.104 + r_extra) * sin,
            goggle_y + y_off,
            -0.010 - (0.114 + r_extra) * cos,
        )
    };
    let mut goggle_rings: Vec<Vec<Vec3>> = Vec::with_capacity(9);
    for i in 0..=8 {
        let deg = -68.0 + 17.0 * i as f32;
        let frac = (i as f32 - 4.0).abs() / 4.0;
        let (sin, cos) = deg.to_radians().sin_cos();
        let out = Vec3::new(sin, 0.0, -cos).normalize();
        let y_top = 0.019 - 0.004 * frac * frac;
        let bridge = (-((i as f32 - 4.0) / 0.9).powi(2)).exp();
        let y_bot = -0.019 + 0.005 * frac * frac + 0.008 * bridge;
        let c_top = wrap(deg, y_top, 0.002);
        let c_bot = wrap(deg, y_bot, 0.002);
        let thick = 0.0055;
        goggle_rings.push(vec![
            c_top + out * thick,
            c_top - out * (thick * 0.4),
            c_bot - out * (thick * 0.4),
            c_bot + out * thick,
        ]);
    }
    part.add(
        &loft_points(&goggle_rings, Cap::Flat, Cap::Flat, |_, _| goggle_lens),
        HARD,
    );
    // Crisp top & bottom goggle frame rims plus elastic head strap.
    for &(y_edge, rad_x) in &[(0.021_f32, 0.0045_f32), (-0.020, 0.0040)] {
        let rim_path: Vec<Vec3> = (0..=8)
            .map(|i| {
                let deg = -70.0 + 17.5 * i as f32;
                let frac = (i as f32 - 4.0).abs() / 4.0;
                let y = if y_edge > 0.0 {
                    y_edge - 0.004 * frac * frac
                } else {
                    let bridge = (-((i as f32 - 4.0) / 0.9).powi(2)).exp();
                    y_edge + 0.005 * frac * frac + 0.008 * bridge
                };
                wrap(deg, y, 0.005)
            })
            .collect();
        part.add(
            &sweep(
                &rim_path,
                Vec3::Y,
                |_| Vec2::new(rad_x, 0.0042),
                4,
                Cap::Blunt(0.003),
                Cap::Blunt(0.003),
                |_, _| rim,
            ),
            HARD,
        );
    }
    part.add(
        &torus(0.104, 0.007, 14, 4, strap)
            .scaled(Vec3::new(1.0, 1.35, 1.07))
            .translated(Vec3::new(0.0, goggle_y, -0.010)),
        SOFT,
    );

    // Jaunty tiny cycling cap perched snugly atop the penguin's crown!
    part.add(&helmet_penguin_cap(shell, stripe, accent), 54.0);
    part.part.finish()
}

fn hair_paint(build: &RiderBuild) -> Paint {
    match build.hair {
        Some(rgb) => paint::fixed(rgb, 0.8, 0.0),
        None => paint::HAIR,
    }
}
