//! The bicycle: frame, fork and bars, wheels, crankset, pedals.

use std::f32::consts::{FRAC_PI_2, PI, TAU};

use glam::{Quat, Vec2, Vec3};

use crate::geo::{
    Cap, Geo, PartBuilder, Ring, Slot, block, capsule, circle, cylinder, extrude, extrude_ring,
    lathe, loft, path_frames, rounded_rect, spline, strut, sweep, torus, tube, turned,
};
use crate::mesh::{Part, PartId};
use crate::paint::{self, Paint, styled};
use crate::rig::{CHAINLINE, CRANK_LENGTH, PEDAL_X, Rig, TYRE_RADIUS, WHEEL_RADIUS};
use crate::style::{RiderStyle, StyleColor};

/// Bicycle silhouette and build style. Cosmetic only: every variant shares the
/// same wheelbase, outer tyre radius, bottom bracket, saddle height, and
/// handlebar clamp so rider IK and ride physics stay identical.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
#[allow(dead_code)]
pub enum BikeKind {
    /// Balanced modern carbon climbing road bike.
    #[default]
    AllRounder,
    /// Deep-section aero race bike with dropped seatstays and bladed tubes.
    AeroRace,
    /// Adventure gravel bike with wider tan-wall tyres, flared drops, and bags.
    Gravel,
    /// Slender lugged classic steel road bike with silver rims and leather trim.
    ClassicSteel,
    /// Time-trial / triathlon bike with rear disc wheel and aero extensions.
    TimeTrial,
}

#[allow(dead_code)]
impl BikeKind {
    /// Every bicycle variant in menu display order.
    pub const ALL: [BikeKind; 5] = [
        Self::AllRounder,
        Self::AeroRace,
        Self::Gravel,
        Self::ClassicSteel,
        Self::TimeTrial,
    ];

    /// Slice of every bicycle variant in menu display order.
    #[must_use]
    pub fn all() -> &'static [BikeKind] {
        &Self::ALL
    }

    /// Stable machine identifier used in settings and presets.
    #[must_use]
    pub fn id(self) -> &'static str {
        match self {
            Self::AllRounder => "all-rounder",
            Self::AeroRace => "aero",
            Self::Gravel => "gravel",
            Self::ClassicSteel => "classic-steel",
            Self::TimeTrial => "tt",
        }
    }

    /// Player-facing display name.
    #[must_use]
    pub fn name(self) -> &'static str {
        match self {
            Self::AllRounder => "All-Rounder Road",
            Self::AeroRace => "Aero Race",
            Self::Gravel => "Gravel / Adventure",
            Self::ClassicSteel => "Classic Steel",
            Self::TimeTrial => "TT / Triathlon",
        }
    }

    /// Short player-facing summary of the silhouette.
    #[must_use]
    pub fn description(self) -> &'static str {
        match self {
            Self::AllRounder => {
                "Balanced carbon climbing frame, mid-depth rims, and compact drops."
            }
            Self::AeroRace => {
                "Deep 60 mm carbon rims, bladed aero tubes, dropped seatstays, and integrated cockpit."
            }
            Self::Gravel => {
                "Wider 42 mm tan-wall tyres, flared drop bars, compact frame bag, and saddle pack."
            }
            Self::ClassicSteel => {
                "Slender lugged steel tubes, gleaming silver rims, and vintage tan leather trim."
            }
            Self::TimeTrial => {
                "Solid rear disc wheel, deep front rim, bladed frame, and aero extensions."
            }
        }
    }

    /// Resolve a variant by `id`, falling back to [`Self::AllRounder`].
    #[must_use]
    pub fn get(id: &str) -> BikeKind {
        Self::ALL
            .into_iter()
            .find(|kind| kind.id() == id)
            .unwrap_or(Self::AllRounder)
    }
}

/// Right aero extension grip tip relative to `Rig::bar_clamp` on [`BikeKind::TimeTrial`].
pub(crate) const AERO_EXT_GRIP_FROM_CLAMP: Vec3 = Vec3::new(0.056, 0.068, -0.235);

/// Crease angle for machined and moulded parts, in degrees.
const HARD: f32 = 35.0;
/// Crease angle for rounded tubes, in degrees.
const SOFT: f32 = 50.0;

/// Segments round a wheel. Divisible by 4 so the tyre bottom hits `y = 0` cleanly.
const WHEEL_SEGS: usize = 36;
/// Number of sprockets modelled on the cassette.
const COGS: usize = 7;
/// Radius of the largest and the smallest sprocket, in meters.
const COG_RADII: (f32, f32) = (0.058, 0.024);
/// Sideways position of the inner face of the largest sprocket.
const CASSETTE_INNER: f32 = 0.0278;
/// Sideways pitch between sprockets, in meters.
const COG_PITCH: f32 = 0.0045;
/// Which sprocket the chain runs on, counted from the largest.
const CHAIN_COG: usize = 3;
/// Radius of the chain's centreline on the big chainring, in meters.
const CHAINRING_RADIUS: f32 = 0.1005;
/// Radius of the chain's centreline on a derailleur pulley, in meters.
const PULLEY_RADIUS: f32 = 0.0215;

// Bike-specific fixed materials (stylized matte-satin palette matching `paint.rs`).
/// Polished silver alloy / chrome for classic steel lugs, rims, quill stem, and cranks.
const CHROME: Paint = paint::fixed([0.84, 0.85, 0.88], 0.18, 0.95);
/// Warm vintage cognac-tan leather saddle for classic steel.
const TAN_LEATHER: Paint = paint::fixed([0.52, 0.29, 0.15], 0.72, 0.0);
/// Matte charcoal-olive technical fabric for gravel frame and saddle packs.
const BAG_FABRIC: Paint = paint::fixed([0.22, 0.25, 0.21], 0.88, 0.0);
/// Dark charcoal webbing, straps, and waterproof zipper trim for gravel packs.
const BAG_TRIM: Paint = paint::fixed([0.11, 0.12, 0.11], 0.82, 0.0);
/// Matte dense foam for TT aero armrest elbow pads.
const AERO_PAD: Paint = paint::fixed([0.13, 0.135, 0.15], 0.92, 0.0);
/// Satin metallic accent band on TT carbon disc and aero wheels.
const DISC_BAND: Paint = paint::fixed([0.42, 0.44, 0.48], 0.30, 0.35);
/// Matte dark brake hose and cable housing.
const HOSE: Paint = paint::fixed([0.09, 0.095, 0.105], 0.65, 0.05);

/// Turn a shape made about the Y axis so its axis is X.
fn about_x(geo: Geo) -> Geo {
    geo.rotated(Quat::from_rotation_z(-FRAC_PI_2))
}

fn cog_radius(k: usize) -> f32 {
    COG_RADII.0 + (COG_RADII.1 - COG_RADII.0) * k as f32 / (COGS - 1) as f32
}

/// Upper derailleur pulley centre, in model space.
fn guide_pulley(rig: &Rig) -> Vec3 {
    rig.rear_axle + Vec3::new(CHAINLINE, -0.078, -0.012)
}

/// Lower derailleur pulley centre, in model space.
fn tension_pulley(rig: &Rig) -> Vec3 {
    guide_pulley(rig) + Vec3::new(0.0, -0.062, -0.034)
}

/// Build one wheel about its own axle for [`BikeKind::AllRounder`].
#[allow(dead_code)]
pub(crate) fn wheel(style: &RiderStyle, id: PartId) -> Part {
    wheel_for(style, id, BikeKind::AllRounder)
}

/// Build one wheel about its own axle: the axle is the X axis and the wheel
/// lies in the YZ plane.
pub(crate) fn wheel_for(style: &RiderStyle, id: PartId, bike: BikeKind) -> Part {
    let rear = id == PartId::RearWheel;
    let mut part = PartBuilder::new(id.name());
    let tread = part.slot(styled(style, StyleColor::Tyre, 0.9, 0.0));
    let wall = part.slot(styled(style, StyleColor::TyreWall, 0.85, 0.0));
    let carbon = part.slot(paint::CARBON);
    let decal = part.slot(paint::DECAL);
    let steel = part.slot(paint::STEEL);
    let dark = part.slot(paint::GUNMETAL);
    let chrome = part.slot(CHROME);
    let disc_band = part.slot(DISC_BAND);
    let component = part.slot(paint::COMPONENT);

    // 1. Tyre: outer apex at exact `WHEEL_RADIUS`, closed cleanly inside the rim.
    let (tyre_r, width_scale, arc_steps, arc_deg, tread_lo, tread_hi) = match bike {
        BikeKind::AllRounder => (TYRE_RADIUS, 1.04, 8, 130.0_f32, 2, 6),
        BikeKind::AeroRace => (0.0135, 1.00, 8, 128.0, 2, 6),
        BikeKind::Gravel => (0.0210, 1.05, 10, 132.0, 3, 7),
        BikeKind::ClassicSteel => (0.0130, 1.00, 8, 128.0, 3, 5),
        BikeKind::TimeTrial => (0.0130, 1.00, 8, 128.0, 2, 6),
    };
    let centre = WHEEL_RADIUS - tyre_r;
    let arc_half = arc_deg.to_radians();
    let profile: Vec<Vec2> = (0..=arc_steps)
        .map(|j| {
            let phi = -arc_half + 2.0 * arc_half * j as f32 / arc_steps as f32;
            Vec2::new(
                centre + tyre_r * phi.cos(),
                tyre_r * width_scale * phi.sin(),
            )
        })
        .collect();
    let tyre = lathe(&profile, true, WHEEL_SEGS, |j, _| {
        if (tread_lo..tread_hi).contains(&j) {
            tread
        } else {
            wall
        }
    });
    part.add(&about_x(tyre), 60.0);

    // Gravel shoulder tread blocks: staggered low-profile lugs strictly inside `WHEEL_RADIUS`.
    if bike == BikeKind::Gravel {
        const LUGS: usize = 24;
        let shoulder_phi = 33.0_f32.to_radians();
        let lug_r = centre + tyre_r * shoulder_phi.cos() - 0.0006;
        let lug_x = tyre_r * width_scale * shoulder_phi.sin() + 0.0005;
        let lug_geo = block(Vec3::new(0.0026, 0.0018, 0.0062), 6.0, 4, tread);
        for i in 0..LUGS {
            let side = if i % 2 == 0 { 1.0_f32 } else { -1.0 };
            let angle = (i as f32 + 0.5) * TAU / LUGS as f32;
            let (s, c) = angle.sin_cos();
            let pos = Vec3::new(side * lug_x, lug_r * c, lug_r * s);
            let rot = Quat::from_rotation_x(angle) * Quat::from_rotation_z(-side * 0.48);
            part.add(&lug_geo.clone().rotated(rot).translated(pos), HARD);
        }
    }

    let (flange_l, flange_r, half) = if rear {
        (-0.030, 0.018, 0.066)
    } else {
        (-0.030, 0.030, 0.050)
    };

    // 2. Rim / disc, hub, spokes, valve.
    if bike == BikeKind::TimeTrial && rear {
        let ro = WHEEL_RADIUS - tyre_r - 0.005;
        add_tt_rear_disc(
            &mut part, ro, half, carbon, decal, disc_band, dark, component,
        );
    } else {
        let (ro, ri, rim_geo) = build_rim(bike, tyre_r, carbon, chrome, decal, disc_band);
        part.add(&about_x(rim_geo), 30.0);

        // Hub: classic steel uses gleaming high-flange polished hubs.
        let (hub_slot, flange_r_outer) = match bike {
            BikeKind::ClassicSteel => (chrome, 0.0265),
            _ => (dark, 0.0210),
        };
        let hub_profile = [
            Vec2::new(0.0, -half),
            Vec2::new(0.008, -half),
            Vec2::new(0.009, flange_l - 0.009),
            Vec2::new(flange_r_outer, flange_l - 0.003),
            Vec2::new(flange_r_outer, flange_l + 0.003),
            Vec2::new(0.011, flange_l + 0.010),
            Vec2::new(0.011, flange_r - 0.010),
            Vec2::new(flange_r_outer, flange_r - 0.003),
            Vec2::new(flange_r_outer, flange_r + 0.003),
            Vec2::new(0.009, flange_r + 0.009),
            Vec2::new(0.008, half),
            Vec2::new(0.0, half),
        ];
        part.add(&about_x(turned(&hub_profile, false, 12, hub_slot)), HARD);

        // Spokes: count, thickness/blade profile, and finish tuned per bike.
        let (spoke_count, spoke_r, spoke_slot) = match bike {
            BikeKind::AllRounder => (20, Vec2::splat(0.0013), steel),
            BikeKind::AeroRace => (16, Vec2::new(0.0009, 0.0022), dark),
            BikeKind::Gravel => (24, Vec2::splat(0.0015), dark),
            BikeKind::ClassicSteel => (28, Vec2::splat(0.0011), chrome),
            BikeKind::TimeTrial => (16, Vec2::new(0.0009, 0.0023), dark),
        };
        let hub_spoke_r = flange_r_outer - 0.0015;
        let rim_spoke_r = ri + 0.0015;
        for i in 0..spoke_count {
            let at_rim = (i as f32 + 0.5) * TAU / spoke_count as f32;
            let lead = if (i / 2) % 2 == 0 { 1.0 } else { -1.0 };
            let at_hub = at_rim + lead * 0.85;
            let flange = if i % 2 == 0 { flange_l } else { flange_r };
            let hub_point = Vec3::new(
                flange,
                hub_spoke_r * at_hub.cos(),
                hub_spoke_r * at_hub.sin(),
            );
            let rim_point = Vec3::new(0.0, rim_spoke_r * at_rim.cos(), rim_spoke_r * at_rim.sin());
            part.add(
                &strut(
                    hub_point,
                    rim_point,
                    spoke_r,
                    spoke_r,
                    Vec3::X,
                    4,
                    spoke_slot,
                ),
                HARD,
            );
        }

        // Valve stem, pointing at the hub from the top of the rim.
        let valve_len = (ro - ri).clamp(0.022, 0.032);
        part.add(
            &cylinder(0.0026, ri - valve_len, ri + 0.002, 6, steel),
            HARD,
        );
    }

    // 3. Disc brake rotor on the left (classic steel uses rim brakes instead).
    if bike != BikeKind::ClassicSteel {
        let rotor_outer = if bike == BikeKind::Gravel {
            0.082
        } else {
            0.078
        };
        let x = flange_l - 0.013;
        let rotor = [
            Vec2::new(0.030, x - 0.001),
            Vec2::new(rotor_outer, x - 0.001),
            Vec2::new(rotor_outer, x + 0.001),
            Vec2::new(0.030, x + 0.001),
        ];
        part.add(&about_x(turned(&rotor, true, 16, steel)), HARD);
    }

    // 4. Rear cassette.
    if rear {
        let cassette_slot = if bike == BikeKind::ClassicSteel {
            chrome
        } else {
            steel
        };
        let mut cassette = vec![
            Vec2::new(0.0, CASSETTE_INNER - 0.006),
            Vec2::new(0.030, CASSETTE_INNER - 0.006),
            Vec2::new(0.030, CASSETTE_INNER),
        ];
        for k in 0..COGS {
            let a = CASSETTE_INNER + COG_PITCH * k as f32;
            cassette.push(Vec2::new(cog_radius(k), a));
            cassette.push(Vec2::new(cog_radius(k), a + COG_PITCH));
        }
        let end = CASSETTE_INNER + COG_PITCH * COGS as f32;
        cassette.push(Vec2::new(0.014, end));
        cassette.push(Vec2::new(0.014, end + 0.004));
        cassette.push(Vec2::new(0.0, end + 0.004));
        part.add(&about_x(turned(&cassette, false, 16, cassette_slot)), HARD);
    }

    part.finish()
}

/// Build the rim `Geo` and return `(rim_outer, rim_inner, geo)`.
fn build_rim(
    bike: BikeKind,
    tyre_r: f32,
    carbon: Slot,
    chrome: Slot,
    decal: Slot,
    disc_band: Slot,
) -> (f32, f32, Geo) {
    match bike {
        BikeKind::AllRounder => {
            let ro = WHEEL_RADIUS - tyre_r - 0.006;
            let ri = ro - 0.045;
            let w = 0.0125;
            let profile = [
                Vec2::new(ro, -w),
                Vec2::new(ro, w),
                Vec2::new(ro - 0.014, w),
                Vec2::new(ro - 0.034, 0.0075),
                Vec2::new(ri + 0.003, 0.0035),
                Vec2::new(ri, 0.0),
                Vec2::new(ri + 0.003, -0.0035),
                Vec2::new(ro - 0.034, -0.0075),
                Vec2::new(ro - 0.014, -w),
            ];
            let geo = lathe(&profile, true, WHEEL_SEGS, |j, k| {
                let on_wall = j == 2 || j == 7;
                let patch = (6..12).contains(&k) || (24..30).contains(&k);
                if on_wall && patch { decal } else { carbon }
            });
            (ro, ri, geo)
        }
        BikeKind::AeroRace => {
            let ro = WHEEL_RADIUS - tyre_r - 0.005;
            let ri = ro - 0.060;
            let w = 0.0138;
            let profile = [
                Vec2::new(ro, -w),
                Vec2::new(ro, w),
                Vec2::new(ro - 0.016, w + 0.0008),
                Vec2::new(ro - 0.044, 0.0110),
                Vec2::new(ri + 0.004, 0.0048),
                Vec2::new(ri, 0.0),
                Vec2::new(ri + 0.004, -0.0048),
                Vec2::new(ro - 0.044, -0.0110),
                Vec2::new(ro - 0.016, -(w + 0.0008)),
            ];
            let geo = lathe(&profile, true, WHEEL_SEGS, |j, k| {
                let on_wall = j == 2 || j == 7;
                let patch = (2..6).contains(&k) || (14..18).contains(&k) || (26..30).contains(&k);
                if on_wall && patch { decal } else { carbon }
            });
            (ro, ri, geo)
        }
        BikeKind::Gravel => {
            let ro = WHEEL_RADIUS - tyre_r - 0.004;
            let ri = ro - 0.028;
            let w = 0.0155;
            let profile = [
                Vec2::new(ro, -w),
                Vec2::new(ro, w),
                Vec2::new(ro - 0.010, w),
                Vec2::new(ro - 0.021, 0.0095),
                Vec2::new(ri + 0.002, 0.0045),
                Vec2::new(ri, 0.0),
                Vec2::new(ri + 0.002, -0.0045),
                Vec2::new(ro - 0.021, -0.0095),
                Vec2::new(ro - 0.010, -w),
            ];
            let geo = lathe(&profile, true, WHEEL_SEGS, |j, k| {
                let on_wall = j == 2 || j == 7;
                let patch = (8..11).contains(&k) || (26..29).contains(&k);
                if on_wall && patch { decal } else { carbon }
            });
            (ro, ri, geo)
        }
        BikeKind::ClassicSteel => {
            let ro = WHEEL_RADIUS - tyre_r - 0.005;
            let ri = ro - 0.022;
            let w = 0.0108;
            let profile = [
                Vec2::new(ro, -w),
                Vec2::new(ro, w),
                Vec2::new(ro - 0.011, w),
                Vec2::new(ro - 0.018, 0.0072),
                Vec2::new(ri, 0.0042),
                Vec2::new(ri, -0.0042),
                Vec2::new(ro - 0.018, -0.0072),
                Vec2::new(ro - 0.011, -w),
            ];
            let geo = lathe(&profile, true, WHEEL_SEGS, |_, _| chrome);
            (ro, ri, geo)
        }
        BikeKind::TimeTrial => {
            // Deep 75 mm carbon front aero rim.
            let ro = WHEEL_RADIUS - tyre_r - 0.005;
            let ri = ro - 0.075;
            let w = 0.0135;
            let profile = [
                Vec2::new(ro, -w),
                Vec2::new(ro, w),
                Vec2::new(ro - 0.018, w + 0.0008),
                Vec2::new(ro - 0.056, 0.0105),
                Vec2::new(ri + 0.005, 0.0048),
                Vec2::new(ri, 0.0),
                Vec2::new(ri + 0.005, -0.0048),
                Vec2::new(ro - 0.056, -0.0105),
                Vec2::new(ro - 0.018, -(w + 0.0008)),
            ];
            let geo = lathe(&profile, true, WHEEL_SEGS, |j, k| {
                if j == 2 || j == 7 {
                    let patch =
                        (2..7).contains(&k) || (14..19).contains(&k) || (26..31).contains(&k);
                    if patch { decal } else { carbon }
                } else if j == 3 || j == 6 {
                    disc_band
                } else {
                    carbon
                }
            });
            (ro, ri, geo)
        }
    }
}

/// Add the solid lenticular rear disc wheel for [`BikeKind::TimeTrial`].
#[allow(clippy::too_many_arguments)]
fn add_tt_rear_disc(
    part: &mut PartBuilder,
    ro: f32,
    half: f32,
    carbon: Slot,
    decal: Slot,
    disc_band: Slot,
    dark: Slot,
    component: Slot,
) {
    // Smooth convex lenticular disc profile revolved about Y, staying inside
    // rotor clearance (-0.043) on the left and cassette clearance (+0.0218) on the right.
    let profile = [
        Vec2::new(0.0, -0.0240),
        Vec2::new(0.032, -0.0240),
        Vec2::new(0.095, -0.0215),
        Vec2::new(0.160, -0.0185),
        Vec2::new(0.220, -0.0155),
        Vec2::new(0.275, -0.0132),
        Vec2::new(ro, -0.0122),
        Vec2::new(ro, 0.0122),
        Vec2::new(0.275, 0.0130),
        Vec2::new(0.220, 0.0148),
        Vec2::new(0.160, 0.0168),
        Vec2::new(0.095, 0.0185),
        Vec2::new(0.032, 0.0195),
        Vec2::new(0.0, 0.0195),
    ];
    let disc = lathe(&profile, false, WHEEL_SEGS, |j, k| {
        let on_outer_band = j == 4 || j == 8;
        let on_mid_band = j == 3 || j == 9;
        let patch = (3..9).contains(&k) || (21..27).contains(&k);
        if on_outer_band && patch {
            decal
        } else if on_mid_band {
            disc_band
        } else {
            carbon
        }
    });
    part.add(&about_x(disc), 35.0);

    // Subtle valve cover recess patch on the non-drive face near the rim.
    let cover = extrude(
        &rounded_rect(Vec2::new(0.012, 0.022), 0.005, 2),
        -0.0022,
        0.0022,
        0.0008,
        component,
    )
    .rotated(Quat::from_rotation_y(-FRAC_PI_2))
    .translated(Vec3::new(-0.0142, 0.252, 0.0));
    part.add(&cover, HARD);

    // Axle spindle extending out to the dropouts.
    part.add(&about_x(cylinder(0.0095, -half, half, 12, dark)), HARD);
}

/// Build the frame with everything bolted to it for [`BikeKind::AllRounder`].
#[allow(dead_code)]
pub(crate) fn frame(style: &RiderStyle, rig: &Rig) -> Part {
    frame_for(style, rig, BikeKind::AllRounder)
}

/// Build the frame with everything bolted to it for `bike`.
pub(crate) fn frame_for(style: &RiderStyle, rig: &Rig, bike: BikeKind) -> Part {
    let mut part = PartBuilder::new(PartId::Frame.name());
    let (rough, metal) = match bike {
        BikeKind::ClassicSteel => (0.24, 0.42),
        BikeKind::Gravel => (0.44, 0.12),
        _ => (0.32, 0.25),
    };
    let paint_slot = part.slot(styled(style, StyleColor::Frame, rough, metal));
    let component = part.slot(paint::COMPONENT);
    let rubber = part.slot(paint::RUBBER);
    let steel = part.slot(paint::STEEL);
    let dark = part.slot(paint::GUNMETAL);
    let chain_slot = part.slot(paint::CHAIN);
    let bottle = part.slot(paint::BOTTLE);
    let accent = part.slot(styled(style, StyleColor::JerseyAccent, 0.45, 0.0));
    let light = part.slot(paint::TAIL_LIGHT);
    let panel = part.slot(paint::DECAL);
    let chrome = part.slot(CHROME);
    let leather = part.slot(TAN_LEATHER);
    let bag_fabric = part.slot(BAG_FABRIC);
    let bag_trim = part.slot(BAG_TRIM);

    let bb = rig.bb;
    let up = Vec3::Y;
    let head_low = rig.head_bottom + rig.steer_axis * 0.042;
    let head_high = rig.head_top - rig.steer_axis * 0.032;
    let seat_top_eff = match bike {
        BikeKind::ClassicSteel => rig.seat_top + rig.seat_dir * 0.042,
        BikeKind::TimeTrial => rig.seat_top + rig.seat_dir * 0.048,
        _ => rig.seat_top,
    };
    let seat_join = match bike {
        BikeKind::Gravel => rig.seat_top - rig.seat_dir * 0.055,
        BikeKind::ClassicSteel => seat_top_eff - rig.seat_dir * 0.018,
        BikeKind::TimeTrial => seat_top_eff - rig.seat_dir * 0.022,
        _ => rig.seat_top - rig.seat_dir * 0.030,
    };

    // 1. Main triangle & bottom bracket shell.
    match bike {
        BikeKind::AllRounder => {
            // Sculpted hourglass tapered head tube + clean headset collars.
            let ht_pts = [
                rig.head_bottom,
                rig.head_bottom.lerp(rig.head_top, 0.35),
                rig.head_bottom.lerp(rig.head_top, 0.72),
                rig.head_top,
            ];
            let ht_r = [
                Vec2::splat(0.0280),
                Vec2::splat(0.0248),
                Vec2::splat(0.0242),
                Vec2::splat(0.0245),
            ];
            part.add(
                &sweep(
                    &ht_pts,
                    -Vec3::Z,
                    |i| ht_r[i],
                    14,
                    Cap::Flat,
                    Cap::Flat,
                    |_, _| paint_slot,
                ),
                SOFT,
            );
            // Hydroformed down tube with crisp graphic logo band.
            let down_tube: Vec<Vec3> = [0.0, 0.32, 0.74, 1.0]
                .iter()
                .map(|t| bb.lerp(head_low, *t))
                .collect();
            part.add(
                &sweep(
                    &down_tube,
                    up,
                    |i| {
                        Vec2::new(0.0275, 0.0265)
                            .lerp(Vec2::new(0.0245, 0.0245), [0.0, 0.32, 0.74, 1.0][i])
                    },
                    12,
                    Cap::Flat,
                    Cap::Flat,
                    |row, _| if row == 1 { panel } else { paint_slot },
                ),
                SOFT,
            );
            part.add(
                &strut(
                    bb,
                    seat_top_eff,
                    Vec2::new(0.020, 0.022),
                    Vec2::new(0.0165, 0.018),
                    Vec3::Z,
                    12,
                    paint_slot,
                ),
                SOFT,
            );
            part.add(
                &strut(
                    seat_join,
                    head_high,
                    Vec2::new(0.0175, 0.0160),
                    Vec2::new(0.0220, 0.0195),
                    up,
                    12,
                    paint_slot,
                ),
                SOFT,
            );
            // Bottom bracket shell with subtle machined bearing cups.
            part.add(
                &about_x(cylinder(0.0275, -0.036, 0.036, 14, paint_slot)).translated(bb),
                SOFT,
            );
            part.add(
                &about_x(cylinder(0.0235, -0.042, 0.042, 12, dark)).translated(bb),
                HARD,
            );
        }
        BikeKind::AeroRace => {
            // Deep Kammtail / airfoil bladed tubes: narrow in X, elongated fore-aft.
            part.add(
                &strut(
                    rig.head_bottom,
                    rig.head_top,
                    Vec2::new(0.019, 0.042),
                    Vec2::new(0.018, 0.038),
                    -Vec3::Z,
                    14,
                    paint_slot,
                ),
                SOFT,
            );
            let down_tube: Vec<Vec3> = [0.0, 0.28, 0.74, 1.0]
                .iter()
                .map(|t| bb.lerp(head_low, *t))
                .collect();
            part.add(
                &sweep(
                    &down_tube,
                    up,
                    |i| {
                        Vec2::new(0.0185, 0.043)
                            .lerp(Vec2::new(0.0165, 0.039), [0.0, 0.28, 0.74, 1.0][i])
                    },
                    12,
                    Cap::Flat,
                    Cap::Flat,
                    |row, _| if row == 1 { panel } else { paint_slot },
                ),
                SOFT,
            );
            part.add(
                &strut(
                    bb,
                    seat_top_eff,
                    Vec2::new(0.016, 0.036),
                    Vec2::new(0.014, 0.032),
                    Vec3::Z,
                    12,
                    paint_slot,
                ),
                SOFT,
            );
            part.add(
                &strut(
                    seat_join,
                    head_high + rig.steer_axis * 0.008,
                    Vec2::new(0.015, 0.022),
                    Vec2::new(0.018, 0.028),
                    up,
                    12,
                    paint_slot,
                ),
                SOFT,
            );
            part.add(
                &about_x(cylinder(0.030, -0.038, 0.038, 14, paint_slot)).translated(bb),
                SOFT,
            );
        }
        BikeKind::Gravel => {
            // Sturdy round-squircle adventure tubes with sloping top tube.
            part.add(
                &strut(
                    rig.head_bottom,
                    rig.head_top,
                    Vec2::splat(0.0285),
                    Vec2::splat(0.0250),
                    -Vec3::Z,
                    14,
                    paint_slot,
                ),
                SOFT,
            );
            let down_tube: Vec<Vec3> = [0.0, 0.34, 0.74, 1.0]
                .iter()
                .map(|t| bb.lerp(head_low, *t))
                .collect();
            part.add(
                &sweep(
                    &down_tube,
                    up,
                    |i| {
                        Vec2::new(0.0295, 0.0275)
                            .lerp(Vec2::new(0.0270, 0.0255), [0.0, 0.34, 0.74, 1.0][i])
                    },
                    12,
                    Cap::Flat,
                    Cap::Flat,
                    |row, _| if row == 1 { panel } else { paint_slot },
                ),
                SOFT,
            );
            part.add(
                &strut(
                    bb,
                    seat_top_eff,
                    Vec2::new(0.020, 0.021),
                    Vec2::new(0.0175, 0.0185),
                    Vec3::Z,
                    12,
                    paint_slot,
                ),
                SOFT,
            );
            part.add(
                &strut(
                    seat_join,
                    head_high,
                    Vec2::new(0.0185, 0.0175),
                    Vec2::new(0.0230, 0.0205),
                    up,
                    12,
                    paint_slot,
                ),
                SOFT,
            );
            part.add(
                &about_x(cylinder(0.0285, -0.038, 0.038, 14, paint_slot)).translated(bb),
                SOFT,
            );
        }
        BikeKind::ClassicSteel => {
            // Slender cylindrical steel tubing + gleaming chrome lugs.
            part.add(
                &strut(
                    rig.head_bottom,
                    rig.head_top,
                    Vec2::splat(0.0175),
                    Vec2::splat(0.0175),
                    -Vec3::Z,
                    12,
                    paint_slot,
                ),
                SOFT,
            );
            let down_tube: Vec<Vec3> = [0.0, 0.30, 0.72, 1.0]
                .iter()
                .map(|t| bb.lerp(head_low, *t))
                .collect();
            part.add(
                &sweep(
                    &down_tube,
                    up,
                    |_| Vec2::splat(0.0155),
                    12,
                    Cap::Flat,
                    Cap::Flat,
                    |row, _| if row == 1 { panel } else { paint_slot },
                ),
                SOFT,
            );
            part.add(
                &strut(
                    bb,
                    seat_top_eff,
                    Vec2::splat(0.0150),
                    Vec2::splat(0.0150),
                    Vec3::Z,
                    12,
                    paint_slot,
                ),
                SOFT,
            );
            part.add(
                &strut(
                    seat_join,
                    head_high,
                    Vec2::splat(0.0140),
                    Vec2::splat(0.0140),
                    up,
                    12,
                    paint_slot,
                ),
                SOFT,
            );
            // Machined chrome lugs at head-tube, seat-cluster, and bottom-bracket junctions.
            let tt_dir = (head_high - seat_join).normalize();
            let dt_dir = (head_low - bb).normalize();
            let add_lug = |part: &mut PartBuilder, a: Vec3, b: Vec3, r: f32, u: Vec3| {
                part.add(
                    &strut(a, b, Vec2::splat(r), Vec2::splat(r), u, 12, chrome),
                    HARD,
                );
            };
            // Head-tube upper & lower lugs.
            add_lug(
                &mut part,
                head_high - rig.steer_axis * 0.018,
                rig.head_top + rig.steer_axis * 0.002,
                0.0198,
                -Vec3::Z,
            );
            add_lug(&mut part, head_high, head_high - tt_dir * 0.032, 0.0160, up);
            add_lug(
                &mut part,
                rig.head_bottom - rig.steer_axis * 0.002,
                head_low + rig.steer_axis * 0.018,
                0.0198,
                -Vec3::Z,
            );
            add_lug(&mut part, head_low, head_low - dt_dir * 0.034, 0.0175, up);
            // Seat-cluster lug.
            add_lug(
                &mut part,
                seat_join - rig.seat_dir * 0.022,
                seat_top_eff + rig.seat_dir * 0.004,
                0.0176,
                Vec3::Z,
            );
            add_lug(&mut part, seat_join, seat_join + tt_dir * 0.030, 0.0160, up);
            // Bottom-bracket chrome lug shell + sleeves.
            part.add(
                &about_x(cylinder(0.0235, -0.035, 0.035, 14, chrome)).translated(bb),
                HARD,
            );
            add_lug(&mut part, bb, bb + rig.seat_dir * 0.032, 0.0172, Vec3::Z);
            add_lug(&mut part, bb, bb + dt_dir * 0.034, 0.0176, up);
        }
        BikeKind::TimeTrial => {
            // Aggressive deep-section bladed TT frame + head-tube nose fairing + rear-wheel cutout.
            let nose_shift = rig.steer_fwd * 0.012;
            part.add(
                &strut(
                    rig.head_bottom + nose_shift,
                    rig.head_top + nose_shift,
                    Vec2::new(0.017, 0.052),
                    Vec2::new(0.017, 0.048),
                    -Vec3::Z,
                    14,
                    paint_slot,
                ),
                SOFT,
            );
            // Massive bladed aero down tube.
            let down_tube: Vec<Vec3> = [0.0, 0.25, 0.76, 1.0]
                .iter()
                .map(|t| bb.lerp(head_low + nose_shift * 0.5, *t))
                .collect();
            part.add(
                &sweep(
                    &down_tube,
                    up,
                    |i| {
                        Vec2::new(0.0165, 0.050)
                            .lerp(Vec2::new(0.0155, 0.046), [0.0, 0.25, 0.76, 1.0][i])
                    },
                    12,
                    Cap::Flat,
                    Cap::Flat,
                    |row, _| if row == 1 { panel } else { paint_slot },
                ),
                SOFT,
            );
            // Horizontal deep-bladed TT top tube.
            part.add(
                &strut(
                    seat_join,
                    rig.head_top - rig.steer_axis * 0.020 + nose_shift * 0.4,
                    Vec2::new(0.0145, 0.025),
                    Vec2::new(0.0165, 0.028),
                    up,
                    12,
                    paint_slot,
                ),
                SOFT,
            );
            // Deep bladed airfoil seat tube.
            part.add(
                &strut(
                    bb,
                    seat_top_eff,
                    Vec2::new(0.014, 0.044),
                    Vec2::new(0.013, 0.038),
                    Vec3::Z,
                    12,
                    paint_slot,
                ),
                SOFT,
            );
            // Sculpted rear-wheel cutout fairing fin hugging the front arc of the rear tyre.
            let cutout_r = WHEEL_RADIUS + 0.022;
            let arc_pts: Vec<Vec3> = (0..=5)
                .map(|i| {
                    let deg = -15.0 + 50.0 * i as f32 / 5.0;
                    let a = deg.to_radians();
                    rig.rear_axle + Vec3::new(0.0, cutout_r * a.sin(), -cutout_r * a.cos())
                })
                .collect();
            part.add(
                &sweep(
                    &arc_pts,
                    Vec3::Z,
                    |i| {
                        let t = i as f32 / 5.0;
                        Vec2::new(0.0135, 0.018).lerp(Vec2::new(0.0115, 0.014), t)
                    },
                    8,
                    Cap::Flat,
                    Cap::Flat,
                    |_, _| paint_slot,
                ),
                SOFT,
            );
            part.add(
                &about_x(cylinder(0.031, -0.038, 0.038, 14, paint_slot)).translated(bb),
                SOFT,
            );
        }
    }

    // 2. Rear triangle (chainstays, seatstays, dropouts, rear brake).
    let (cs_ra, cs_rb, ss_drop, ss_ra, ss_rb, stay_bow) = match bike {
        BikeKind::AllRounder => (
            Vec2::new(0.0095, 0.0165),
            Vec2::new(0.0075, 0.0095),
            0.075,
            Vec2::new(0.0080, 0.0095),
            Vec2::new(0.0070, 0.0080),
            0.0,
        ),
        BikeKind::AeroRace => (
            Vec2::new(0.0090, 0.0225),
            Vec2::new(0.0070, 0.0115),
            0.175, // Dropped seatstays (~35% down seat tube)
            Vec2::new(0.0062, 0.0125),
            Vec2::new(0.0055, 0.0095),
            0.0,
        ),
        BikeKind::Gravel => (
            Vec2::new(0.0105, 0.0175),
            Vec2::new(0.0085, 0.0105),
            0.070,
            Vec2::new(0.0085, 0.0100),
            Vec2::new(0.0075, 0.0085),
            0.007, // Bowed outward for wide 42 mm tyre clearance
        ),
        BikeKind::ClassicSteel => (
            Vec2::splat(0.0078),
            Vec2::splat(0.0060),
            0.016, // Classic top-cluster seatstay join
            Vec2::splat(0.0068),
            Vec2::splat(0.0058),
            0.0,
        ),
        BikeKind::TimeTrial => (
            Vec2::new(0.0095, 0.0255),
            Vec2::new(0.0075, 0.0125),
            0.205, // Low aero dropped seatstays
            Vec2::new(0.0060, 0.0135),
            Vec2::new(0.0055, 0.0100),
            0.0,
        ),
    };
    let stay_join_centre = seat_join - rig.seat_dir * ss_drop;
    for side in [-1.0_f32, 1.0] {
        let dropout = rig.rear_axle + Vec3::new(side * 0.066, 0.0, 0.0);
        let stay = [
            bb + Vec3::new(side * 0.024, 0.0, 0.012),
            bb + Vec3::new(side * (0.028 + stay_bow), 0.012, 0.130),
            bb + Vec3::new(side * (0.051 + stay_bow * 0.7), 0.040, 0.280),
            dropout + Vec3::new(0.0, -0.004, -0.006),
        ];
        let path = spline(&stay, 2);
        let last = (path.len() - 1) as f32;
        let chainstay = sweep(
            &path,
            up,
            |i| cs_ra.lerp(cs_rb, i as f32 / last),
            8,
            Cap::Flat,
            Cap::Flat,
            |_, _| paint_slot,
        );
        part.add(&chainstay, SOFT);

        let ss_start = stay_join_centre + Vec3::new(side * 0.0125, 0.0, 0.004);
        let ss_end = dropout + Vec3::new(0.0, 0.010, -0.002);
        if stay_bow > 0.0 {
            let ss_mid = ss_start.lerp(ss_end, 0.45) + Vec3::new(side * 0.008, 0.0, 0.0);
            let ss_path = spline(&[ss_start, ss_mid, ss_end], 2);
            let ss_last = (ss_path.len() - 1) as f32;
            part.add(
                &sweep(
                    &ss_path,
                    up,
                    |i| ss_ra.lerp(ss_rb, i as f32 / ss_last),
                    8,
                    Cap::Flat,
                    Cap::Flat,
                    |_, _| paint_slot,
                ),
                SOFT,
            );
        } else {
            part.add(
                &strut(ss_start, ss_end, ss_ra, ss_rb, up, 8, paint_slot),
                SOFT,
            );
        }
        let dropout_slot = if bike == BikeKind::ClassicSteel {
            chrome
        } else {
            paint_slot
        };
        part.add(
            &about_x(cylinder(0.014, -0.007, 0.007, 10, dropout_slot)).translated(dropout),
            HARD,
        );
    }

    // Rear brake: classic rim-brake caliper on a seatstay bridge, or flat-mount disc caliper.
    if bike == BikeKind::ClassicSteel {
        let bridge_y = rig.rear_axle.y + WHEEL_RADIUS + 0.022;
        let bridge_z = rig.rear_axle.z - 0.135;
        part.add(
            &about_x(cylinder(0.0055, -0.036, 0.036, 8, paint_slot))
                .translated(Vec3::new(0.0, bridge_y, bridge_z)),
            SOFT,
        );
        part.add(
            &block(Vec3::new(0.024, 0.014, 0.011), 4.0, 10, chrome).translated(Vec3::new(
                0.0,
                bridge_y - 0.008,
                bridge_z + 0.012,
            )),
            HARD,
        );
    } else {
        part.add(
            &block(Vec3::new(0.011, 0.016, 0.024), 4.0, 8, component)
                .rotated(Quat::from_rotation_x(0.5))
                .translated(rig.rear_axle + Vec3::new(-0.046, 0.030, -0.078)),
            HARD,
        );
    }

    // 3. Seatpost, collar, saddle, and tail light.
    let post_top = rig.saddle_top - rig.seat_dir * 0.046;
    let (post_r, post_slot, has_round_collar) = match bike {
        BikeKind::AllRounder | BikeKind::Gravel => (Vec2::splat(0.0136), component, true),
        BikeKind::AeroRace => (Vec2::new(0.0100, 0.0245), component, false),
        BikeKind::ClassicSteel => (Vec2::splat(0.0132), chrome, false),
        BikeKind::TimeTrial => (Vec2::new(0.0095, 0.0300), component, false),
    };
    part.add(
        &strut(
            seat_top_eff - rig.seat_dir * 0.020,
            post_top,
            post_r,
            post_r,
            Vec3::Z,
            12,
            post_slot,
        ),
        SOFT,
    );
    if has_round_collar {
        let r = Vec2::splat(0.0205);
        part.add(
            &strut(
                seat_top_eff - rig.seat_dir * 0.012,
                seat_top_eff + rig.seat_dir * 0.006,
                r,
                r,
                Vec3::Z,
                12,
                component,
            ),
            HARD,
        );
    }

    add_saddle(
        &mut part, rig, bike, rubber, leather, steel, chrome, component,
    );

    // Tail light (mounted on the gravel saddle pack tail, or on the seatpost otherwise).
    if bike != BikeKind::Gravel {
        let light_at = seat_top_eff + rig.seat_dir * 0.095;
        let light_z = match bike {
            BikeKind::AeroRace => 0.028,
            BikeKind::TimeTrial => 0.033,
            _ => 0.019,
        };
        part.add(
            &extrude(
                &rounded_rect(Vec2::new(0.014, 0.024), 0.007, 3),
                -0.008,
                0.008,
                0.003,
                light,
            )
            .rotated(Quat::from_rotation_arc(Vec3::Y, rig.seat_dir))
            .translated(light_at + Vec3::new(0.0, -0.004, light_z)),
            HARD,
        );
    }

    // 4. Bottles, cages, and adventure bags.
    let down = (head_low - bb).normalize();
    let inward_down = Vec3::new(0.0, -down.z, down.y);
    let to_down = Quat::from_rotation_arc(Vec3::Y, down);
    match bike {
        BikeKind::AllRounder => {
            // Dual refined climbing bottles: down tube + compact seat tube.
            let base_dt = bb + down * 0.235 + inward_down * (0.0235 + 0.0415);
            add_bottle(
                &mut part,
                base_dt,
                to_down,
                down,
                inward_down,
                1.0,
                bottle,
                accent,
                component,
                false,
            );
            let inward_st = Vec3::new(0.0, rig.seat_dir.z, -rig.seat_dir.y);
            let to_st = Quat::from_rotation_arc(Vec3::Y, rig.seat_dir);
            let base_st = bb + rig.seat_dir * 0.145 + inward_st * (0.019 + 0.038);
            add_bottle(
                &mut part,
                base_st,
                to_st,
                rig.seat_dir,
                inward_st,
                0.86,
                bottle,
                accent,
                component,
                false,
            );
        }
        BikeKind::AeroRace => {
            let base_dt = bb + down * 0.220 + inward_down * (0.038 + 0.036);
            add_bottle(
                &mut part,
                base_dt,
                to_down,
                down,
                inward_down,
                0.94,
                bottle,
                accent,
                component,
                true,
            );
        }
        BikeKind::Gravel => {
            // Low-mounted down-tube bottle cleanly below the main-triangle frame bag.
            let base_dt = bb + down * 0.140 + inward_down * (0.026 + 0.039);
            add_bottle(
                &mut part,
                base_dt,
                to_down,
                down,
                inward_down,
                0.86,
                bottle,
                accent,
                component,
                false,
            );
            add_gravel_bags(
                &mut part, rig, seat_join, head_high, head_low, bag_fabric, bag_trim, light,
            );
        }
        BikeKind::ClassicSteel => {
            let base_dt = bb + down * 0.215 + inward_down * (0.016 + 0.041);
            add_bottle(
                &mut part,
                base_dt,
                to_down,
                down,
                inward_down,
                0.96,
                bottle,
                accent,
                chrome,
                false,
            );
        }
        BikeKind::TimeTrial => {
            let base_dt = bb + down * 0.210 + inward_down * (0.046 + 0.032);
            add_bottle(
                &mut part,
                base_dt,
                to_down,
                down,
                inward_down,
                0.90,
                bottle,
                accent,
                component,
                true,
            );
        }
    }

    // 5. Drivetrain: rear derailleur, front derailleur, closed belt chain.
    add_drivetrain(&mut part, rig, bike, dark, component, chrome, chain_slot);

    part.finish()
}

/// Sculpted saddle matching each bike style, keeping exact `rig.saddle_top.y`.
#[allow(clippy::too_many_arguments)]
fn add_saddle(
    part: &mut PartBuilder,
    rig: &Rig,
    bike: BikeKind,
    rubber: Slot,
    leather: Slot,
    steel: Slot,
    chrome: Slot,
    component: Slot,
) {
    type SaddleStation = (f32, f32, f32, f32);
    let (stations, saddle_slot, rail_slot): (&[SaddleStation], Slot, Slot) = match bike {
        BikeKind::TimeTrial => (
            // Stubby split-nose triathlon saddle, flat top at `rig.saddle_top.y`.
            &[
                (-0.095, 0.024, -0.002, 0.014),
                (-0.060, 0.028, 0.000, 0.015),
                (-0.015, 0.036, 0.000, 0.015),
                (0.035, 0.056, 0.000, 0.015),
                (0.075, 0.068, 0.002, 0.014),
                (0.106, 0.062, 0.004, 0.012),
                (0.120, 0.042, 0.005, 0.009),
            ],
            rubber,
            steel,
        ),
        BikeKind::ClassicSteel => (
            // Slightly broader vintage leather profile with classic gentle dip and tail.
            &[
                (-0.132, 0.016, -0.004, 0.012),
                (-0.090, 0.022, -0.002, 0.014),
                (-0.030, 0.032, 0.000, 0.014),
                (0.030, 0.056, 0.000, 0.015),
                (0.078, 0.074, 0.004, 0.016),
                (0.112, 0.072, 0.009, 0.014),
                (0.130, 0.050, 0.012, 0.011),
            ],
            leather,
            chrome,
        ),
        _ => (
            &[
                (-0.130, 0.015, -0.005, 0.011),
                (-0.090, 0.021, -0.002, 0.013),
                (-0.030, 0.031, 0.000, 0.014),
                (0.030, 0.053, 0.000, 0.015),
                (0.075, 0.069, 0.003, 0.015),
                (0.106, 0.066, 0.008, 0.013),
                (0.124, 0.046, 0.011, 0.010),
            ],
            rubber,
            steel,
        ),
    };
    let rings: Vec<Ring> = stations
        .iter()
        .map(|&(z, half_width, top, thick)| Ring {
            c: rig.saddle_top + Vec3::new(0.0, top - thick, z),
            u: Vec3::X * half_width,
            v: Vec3::Y * thick,
            vn: 0.75,
            e: [2.6, 2.2],
            phase: 0.0,
        })
        .collect();
    part.add(
        &loft(&rings, 14, Cap::Round(0.008), Cap::Round(0.006), |_, _| {
            saddle_slot
        }),
        SOFT,
    );

    // Classic leather saddle tail rivets.
    if bike == BikeKind::ClassicSteel {
        for &(rx, rz) in &[(-0.036_f32, 0.108_f32), (0.0, 0.118), (0.036, 0.108)] {
            part.add(
                &cylinder(0.0040, 0.006, 0.0115, 6, chrome)
                    .translated(rig.saddle_top + Vec3::new(rx, 0.0, rz)),
                HARD,
            );
        }
    }

    let rail_front_z = if bike == BikeKind::TimeTrial {
        -0.078
    } else {
        -0.100
    };
    for side in [-1.0_f32, 1.0] {
        let rail = [
            Vec3::new(side * 0.010, -0.014, rail_front_z),
            Vec3::new(side * 0.019, -0.038, -0.055),
            Vec3::new(side * 0.023, -0.038, 0.035),
            Vec3::new(side * 0.034, -0.016, 0.092),
        ];
        let path: Vec<Vec3> = spline(&rail, 3)
            .into_iter()
            .map(|p| p + rig.saddle_top)
            .collect();
        part.add(&tube(&path, 0.0036, 5, rail_slot), SOFT);
    }
    let clamp_slot = if bike == BikeKind::ClassicSteel {
        chrome
    } else {
        component
    };
    part.add(
        &block(Vec3::new(0.021, 0.011, 0.024), 4.0, 12, clamp_slot)
            .translated(rig.saddle_top + Vec3::new(0.0, -0.041, -0.010)),
        HARD,
    );
}

/// Add a water bottle and cage along a frame tube.
#[allow(clippy::too_many_arguments)]
fn add_bottle(
    part: &mut PartBuilder,
    base: Vec3,
    to_tube: Quat,
    along: Vec3,
    inward: Vec3,
    height_scale: f32,
    bottle: Slot,
    accent: Slot,
    cage: Slot,
    aero: bool,
) {
    let h = height_scale;
    let r_scale = if aero { 0.86 } else { 1.0 };
    let profile = [
        Vec2::new(0.0, 0.0),
        Vec2::new(0.033 * r_scale, 0.0),
        Vec2::new(0.0365 * r_scale, 0.006 * h),
        Vec2::new(0.0365 * r_scale, 0.128 * h),
        Vec2::new(0.031 * r_scale, 0.150 * h),
        Vec2::new(0.022 * r_scale, 0.160 * h),
        Vec2::new(0.022 * r_scale, 0.178 * h),
        Vec2::new(0.013 * r_scale, 0.184 * h),
        Vec2::new(0.013 * r_scale, 0.198 * h),
        Vec2::new(0.0, 0.198 * h),
    ];
    let mut bottle_geo = lathe(
        &profile,
        false,
        10,
        |j, _| if j >= 4 { accent } else { bottle },
    );
    if aero {
        // Flatten sideways along X for a frame-hugging aero bottle silhouette.
        bottle_geo = bottle_geo.scaled(Vec3::new(0.76, 1.0, 1.16));
    }
    part.add(&bottle_geo.rotated(to_tube).translated(base), HARD);

    let ring_r = 0.0385 * r_scale;
    for y in [0.030 * h, 0.098 * h] {
        let mut ring = torus(ring_r, 0.0030, 10, 4, cage);
        if aero {
            ring = ring.scaled(Vec3::new(0.76, 1.0, 1.16));
        }
        part.add(
            &ring
                .translated(Vec3::Y * y)
                .rotated(to_tube)
                .translated(base),
            SOFT,
        );
    }
    let spine_offset = if aero { 0.035 } else { 0.039 };
    let r = Vec2::new(0.0075, 0.0040);
    part.add(
        &strut(
            base - inward * spine_offset - along * 0.006,
            base - inward * spine_offset + along * (0.130 * h),
            r,
            r,
            inward,
            6,
            cage,
        ),
        HARD,
    );
}

/// Add the gravel adventure packs: a compact main-triangle frame bag tucked
/// beneath the top tube and a compact under-saddle pack with rear light.
#[allow(clippy::too_many_arguments)]
fn add_gravel_bags(
    part: &mut PartBuilder,
    rig: &Rig,
    seat_join: Vec3,
    head_high: Vec3,
    head_low: Vec3,
    fabric: Slot,
    trim: Slot,
    light: Slot,
) {
    // 1. Compact main-triangle frame bag built directly from `Rig` points.
    let tt_a = seat_join.lerp(head_high, 0.06);
    let tt_b = seat_join.lerp(head_high, 0.92);
    let p_front_top = tt_b - Vec3::Y * 0.020;
    let p_back_top = tt_a - Vec3::Y * 0.020;
    let p_back_bot = seat_join - rig.seat_dir * 0.120 + Vec3::new(0.0, 0.0, -0.025);
    let p_front_bot = head_low.lerp(rig.bb, 0.14) + Vec3::new(0.0, 0.026, 0.018);

    // Polygon in 2D `(forward = -z, up = y)`, strictly counter-clockwise.
    let outline = [
        flat(p_front_top),
        flat(p_back_top),
        flat(p_back_bot),
        flat(p_front_bot),
    ];
    let bag_half_w = 0.025;
    let bag = extrude(&outline, -bag_half_w, bag_half_w, 0.006, fabric)
        .rotated(Quat::from_rotation_y(FRAC_PI_2));
    part.add(&bag, SOFT);

    // Side waterproof zipper strips on both faces of the frame bag.
    let zip_a = p_back_top.lerp(p_back_bot, 0.34);
    let zip_b = p_front_top.lerp(p_front_bot, 0.34);
    for side in [-1.0_f32, 1.0] {
        let offset = Vec3::X * (side * (bag_half_w + 0.001));
        part.add(
            &strut(
                zip_a + offset,
                zip_b + offset,
                Vec2::new(0.0022, 0.0045),
                Vec2::new(0.0022, 0.0045),
                Vec3::Y,
                4,
                trim,
            ),
            HARD,
        );
    }
    // Three crisp Velcro top-tube straps anchoring the frame bag.
    for t in [0.22_f32, 0.50, 0.78] {
        let centre = seat_join.lerp(head_high, t);
        let tt_dir = (head_high - seat_join).normalize();
        part.add(
            &strut(
                centre - tt_dir * 0.010,
                centre + tt_dir * 0.010,
                Vec2::new(0.0245, 0.0240),
                Vec2::new(0.0245, 0.0240),
                Vec3::Y,
                10,
                trim,
            ),
            HARD,
        );
    }

    // 2. Compact under-saddle adventure pack tucked behind the seatpost.
    let pack_stations: [(f32, f32, f32, f32); 4] = [
        (0.020, 0.026, -0.048, 0.022),
        (0.068, 0.040, -0.046, 0.030),
        (0.122, 0.044, -0.042, 0.032),
        (0.168, 0.034, -0.037, 0.025),
    ];
    let pack_rings: Vec<Ring> = pack_stations
        .iter()
        .map(|&(z, hw, cy, hh)| {
            Ring::squircle(
                rig.saddle_top + Vec3::new(0.0, cy, z),
                Vec3::X * hw,
                Vec3::Y * hh,
                3.2,
            )
        })
        .collect();
    part.add(
        &loft(
            &pack_rings,
            12,
            Cap::Round(0.008),
            Cap::Round(0.010),
            |_, _| fabric,
        ),
        SOFT,
    );
    // Compression strap around the saddle pack belly.
    let strap_rings = [
        Ring::squircle(
            rig.saddle_top + Vec3::new(0.0, -0.044, 0.088),
            Vec3::X * 0.045,
            Vec3::Y * 0.034,
            3.2,
        ),
        Ring::squircle(
            rig.saddle_top + Vec3::new(0.0, -0.043, 0.106),
            Vec3::X * 0.046,
            Vec3::Y * 0.034,
            3.2,
        ),
    ];
    part.add(
        &loft(&strap_rings, 12, Cap::Flat, Cap::Flat, |_, _| trim),
        HARD,
    );
    // Tail light clipped cleanly to the rear of the saddle pack.
    part.add(
        &extrude(
            &rounded_rect(Vec2::new(0.013, 0.021), 0.006, 2),
            -0.006,
            0.006,
            0.002,
            light,
        )
        .translated(rig.saddle_top + Vec3::new(0.0, -0.036, 0.178)),
        HARD,
    );
}

/// Add rear derailleur, front derailleur, and closed chain belt.
fn add_drivetrain(
    part: &mut PartBuilder,
    rig: &Rig,
    bike: BikeKind,
    dark: Slot,
    component: Slot,
    chrome: Slot,
    chain_slot: Slot,
) {
    let mech = if bike == BikeKind::ClassicSteel {
        chrome
    } else {
        dark
    };
    let mech_body = if bike == BikeKind::ClassicSteel {
        chrome
    } else {
        component
    };

    let guide = guide_pulley(rig);
    let tension = tension_pulley(rig);
    let hanger_top = rig.rear_axle + Vec3::new(0.070, -0.004, 0.004);
    let hanger_low = rig.rear_axle + Vec3::new(0.072, -0.036, 0.010);
    let r = Vec2::new(0.004, 0.009);
    part.add(&strut(hanger_top, hanger_low, r, r, Vec3::Z, 6, mech), HARD);
    part.add(
        &strut(
            hanger_low + Vec3::new(0.004, 0.006, 0.0),
            guide + Vec3::new(0.022, 0.004, 0.004),
            Vec2::new(0.010, 0.014),
            Vec2::new(0.009, 0.012),
            Vec3::Z,
            8,
            mech_body,
        ),
        HARD,
    );
    for centre in [guide, tension] {
        part.add(
            &about_x(cylinder(PULLEY_RADIUS - 0.004, -0.0035, 0.0035, 10, dark)).translated(centre),
            HARD,
        );
    }
    for x in [-0.0075_f32, 0.0085] {
        let offset = Vec3::X * x;
        let lean = (tension - guide).normalize();
        let r = Vec2::new(0.0015, 0.0105);
        part.add(
            &strut(
                guide - lean * 0.012 + offset,
                tension + lean * 0.012 + offset,
                r,
                r,
                Vec3::Z,
                6,
                mech_body,
            ),
            HARD,
        );
    }

    // Front derailleur cage over the big ring, clamped to the seat tube.
    let cage_at = rig.bb + Vec3::new(CHAINLINE + 0.002, 0.123, -0.010);
    part.add(
        &block(Vec3::new(0.0075, 0.011, 0.034), 5.0, 8, mech).translated(cage_at),
        HARD,
    );
    let r = Vec2::new(0.007, 0.010);
    part.add(
        &strut(
            cage_at + Vec3::new(-0.006, 0.006, 0.028),
            rig.bb + rig.seat_dir * 0.135,
            r,
            r,
            Vec3::Y,
            6,
            mech,
        ),
        HARD,
    );

    // Chain: one closed run round the big ring, both pulleys, and a sprocket.
    let cog_r = cog_radius(CHAIN_COG) + 0.003;
    let wheels = [
        (flat(rig.bb), CHAINRING_RADIUS, -1.0),
        (flat(tension), PULLEY_RADIUS, -1.0),
        (flat(guide), PULLEY_RADIUS, 1.0),
        (flat(rig.rear_axle), cog_r, -1.0),
    ];
    let path: Vec<Vec3> = belt(&wheels)
        .into_iter()
        .map(|p| Vec3::new(CHAINLINE, p.y, -p.x))
        .collect();
    let frames = path_frames(&path, Vec3::X);
    let rings: Vec<Ring> = frames
        .iter()
        .zip(&path)
        .map(|(&(_, u, v), &c)| Ring {
            phase: 0.5,
            ..Ring::squircle(c, u * 0.0046, v * 0.0034, 40.0)
        })
        .collect();
    part.add(
        &loft(&rings, 4, Cap::Flat, Cap::Flat, |_, _| chain_slot),
        HARD,
    );
}

/// A model-space point in the chain's plane: forward and up.
fn flat(p: Vec3) -> Vec2 {
    Vec2::new(-p.z, p.y)
}

/// Path of a belt round a ring of wheels, in a plane.
///
/// Each wheel is `(centre, radius, turn)` with `turn` +1 when the belt wraps
/// it counter-clockwise and -1 for clockwise. The path starts and ends at
/// the same point, half-way along the straight into the first wheel.
fn belt(wheels: &[(Vec2, f32, f32)]) -> Vec<Vec2> {
    let n = wheels.len();
    let tangent = |i: usize| -> (Vec2, Vec2) {
        let (ca, ra, sa) = wheels[i];
        let (cb, rb, sb) = wheels[(i + 1) % n];
        let d = cb - ca;
        let (rho_a, rho_b) = (sa * ra, sb * rb);
        let phi = ((rho_a - rho_b) / d.length()).clamp(-1.0, 1.0).acos();
        let angle = d.y.atan2(d.x) - phi;
        let normal = Vec2::new(angle.cos(), angle.sin());
        (ca + normal * rho_a, cb + normal * rho_b)
    };
    let mut out = Vec::new();
    let (leave_last, land_first) = tangent(n - 1);
    let start = (leave_last + land_first) * 0.5;
    out.push(start);
    for (i, &(centre, radius, turn)) in wheels.iter().enumerate() {
        let (_, land) = tangent((i + n - 1) % n);
        let (leave, next_land) = tangent(i);
        let a0 = (land - centre).y.atan2((land - centre).x);
        let a1 = (leave - centre).y.atan2((leave - centre).x);
        let mut sweep_angle = (a1 - a0) * turn;
        while sweep_angle < 0.0 {
            sweep_angle += TAU;
        }
        let steps = (sweep_angle / 0.30).ceil().max(1.0) as usize;
        for s in 0..=steps {
            let a = a0 + turn * sweep_angle * s as f32 / steps as f32;
            out.push(centre + Vec2::new(a.cos(), a.sin()) * radius);
        }
        if i + 1 < n {
            out.push((leave + next_land) * 0.5);
        }
    }
    out.push(start);
    out
}

/// The drop handlebar's centreline for the right side, relative to the clamp.
fn bar_path_for(bike: BikeKind) -> Vec<Vec3> {
    let points = match bike {
        BikeKind::Gravel => [
            // Flared drop bars (~13 deg flare below the hooks while hoods & hook grip stay exact).
            Vec3::new(0.0, 0.0, 0.0),
            Vec3::new(0.070, 0.0, 0.0),
            Vec3::new(0.140, 0.0, 0.0),
            Vec3::new(0.178, 0.0, -0.006),
            Vec3::new(0.198, -0.002, -0.030),
            Vec3::new(0.200, -0.006, -0.066),
            Vec3::new(0.200, -0.030, -0.094),
            Vec3::new(0.203, -0.064, -0.092),
            Vec3::new(0.219, -0.098, -0.066),
            Vec3::new(0.236, -0.122, -0.022),
            Vec3::new(0.246, -0.128, 0.030),
        ],
        _ => [
            Vec3::new(0.0, 0.0, 0.0),
            Vec3::new(0.070, 0.0, 0.0),
            Vec3::new(0.140, 0.0, 0.0),
            Vec3::new(0.178, 0.0, -0.006),
            Vec3::new(0.198, -0.002, -0.030),
            Vec3::new(0.200, -0.006, -0.066),
            Vec3::new(0.200, -0.030, -0.094),
            Vec3::new(0.201, -0.068, -0.090),
            Vec3::new(0.202, -0.100, -0.064),
            Vec3::new(0.204, -0.122, -0.022),
            Vec3::new(0.205, -0.128, 0.030),
        ],
    };
    spline(&points, 2)
}

/// Build the fork, stem, bars, and brake hoods for [`BikeKind::AllRounder`].
#[allow(dead_code)]
pub(crate) fn fork_bars(style: &RiderStyle, rig: &Rig) -> Part {
    fork_bars_for(style, rig, BikeKind::AllRounder)
}

/// Build the fork, stem, bars, and cockpit for `bike`, with the bars straight.
pub(crate) fn fork_bars_for(style: &RiderStyle, rig: &Rig, bike: BikeKind) -> Part {
    let mut part = PartBuilder::new(PartId::ForkBars.name());
    let (rough, metal) = match bike {
        BikeKind::ClassicSteel => (0.24, 0.42),
        BikeKind::Gravel => (0.44, 0.12),
        _ => (0.32, 0.25),
    };
    let paint_slot = part.slot(styled(style, StyleColor::Frame, rough, metal));
    let tape = part.slot(styled(style, StyleColor::BarTape, 0.9, 0.0));
    let component = part.slot(paint::COMPONENT);
    let rubber = part.slot(paint::RUBBER);
    let carbon = part.slot(paint::CARBON);
    let screen = part.slot(paint::SCREEN);
    let lever_slot = part.slot(paint::ALLOY);
    let chrome = part.slot(CHROME);
    let hose = part.slot(HOSE);
    let pad = part.slot(AERO_PAD);

    let axis = rig.steer_axis;
    let fwd = rig.steer_fwd;
    let to_axis = Quat::from_rotation_arc(Vec3::Y, axis);

    // 1. Fork crown, blades, dropouts, and front brake.
    let crown = rig.head_bottom - axis * 0.017;
    let (crown_half, crown_slot, blade_top_x, blade_tip_x, blade_ra, blade_rb) = match bike {
        BikeKind::AllRounder => (
            Vec3::new(0.054, 0.015, 0.024),
            paint_slot,
            0.041,
            0.053,
            Vec2::new(0.012, 0.022),
            Vec2::new(0.0085, 0.011),
        ),
        BikeKind::AeroRace => (
            Vec3::new(0.052, 0.018, 0.036),
            paint_slot,
            0.040,
            0.053,
            Vec2::new(0.0095, 0.033),
            Vec2::new(0.0075, 0.018),
        ),
        BikeKind::Gravel => (
            Vec3::new(0.060, 0.017, 0.026),
            paint_slot,
            0.047,
            0.055,
            Vec2::new(0.014, 0.024),
            Vec2::new(0.010, 0.013),
        ),
        BikeKind::ClassicSteel => (
            Vec3::new(0.046, 0.012, 0.017),
            chrome,
            0.037,
            0.052,
            Vec2::new(0.0095, 0.0135),
            Vec2::new(0.0068, 0.0085),
        ),
        BikeKind::TimeTrial => (
            Vec3::new(0.050, 0.020, 0.044),
            paint_slot,
            0.039,
            0.053,
            Vec2::new(0.0085, 0.038),
            Vec2::new(0.0070, 0.020),
        ),
    };
    let crown_pos = if bike == BikeKind::TimeTrial {
        crown + fwd * 0.009
    } else {
        crown
    };
    part.add(
        &block(crown_half, 3.0, 14, crown_slot)
            .rotated(to_axis)
            .translated(crown_pos),
        SOFT,
    );

    for side in [-1.0_f32, 1.0] {
        let top = crown_pos + Vec3::new(side * blade_top_x, 0.0, 0.0);
        let tip = rig.front_axle + Vec3::new(side * blade_tip_x, 0.0, 0.0);
        if bike == BikeKind::ClassicSteel {
            // Classic J-curved steel fork blades sweeping forward near the dropouts.
            let mid1 = top.lerp(tip, 0.55) - fwd * 0.015;
            let mid2 = top.lerp(tip, 0.82) - fwd * 0.010;
            let curve = spline(&[top, mid1, mid2, tip], 2);
            let last = (curve.len() - 1) as f32;
            part.add(
                &sweep(
                    &curve,
                    fwd,
                    |i| blade_ra.lerp(blade_rb, i as f32 / last),
                    10,
                    Cap::Flat,
                    Cap::Flat,
                    |_, _| paint_slot,
                ),
                SOFT,
            );
        } else {
            part.add(
                &strut(top, tip, blade_ra, blade_rb, fwd, 10, paint_slot),
                SOFT,
            );
        }
        // Subtle 3-pack fork-blade mounting bosses on gravel.
        if bike == BikeKind::Gravel {
            for t in [0.34_f32, 0.50, 0.66] {
                let p = top.lerp(tip, t) + Vec3::X * (side * 0.0125);
                part.add(
                    &about_x(cylinder(0.0038, -0.0035, 0.0035, 6, lever_slot)).translated(p),
                    HARD,
                );
            }
        }
        let tip_slot = if bike == BikeKind::ClassicSteel {
            chrome
        } else {
            paint_slot
        };
        part.add(
            &about_x(cylinder(0.0125, -0.006, 0.006, 10, tip_slot)).translated(tip),
            HARD,
        );
    }

    // Front brake caliper (classic chrome rim brake at crown, or disc caliper on left blade).
    if bike == BikeKind::ClassicSteel {
        part.add(
            &block(Vec3::new(0.025, 0.014, 0.011), 4.0, 10, chrome)
                .rotated(to_axis)
                .translated(crown + fwd * 0.024 - axis * 0.010),
            HARD,
        );
    } else {
        part.add(
            &block(Vec3::new(0.011, 0.024, 0.014), 4.0, 8, component)
                .rotated(to_axis)
                .translated(rig.front_axle + Vec3::new(-0.046, 0.078, 0.036)),
            HARD,
        );
    }

    // 2. Headset, stem, and handlebars/cockpit.
    let clamp = (rig.stem_base - rig.head_top).length();
    match bike {
        BikeKind::ClassicSteel => {
            // Threaded chrome headset + classic curved quill stem.
            let headset = [
                Vec2::new(0.0, 0.0),
                Vec2::new(0.021, 0.0),
                Vec2::new(0.021, 0.012),
                Vec2::new(0.017, 0.018),
                Vec2::new(0.0112, 0.018),
                Vec2::new(0.0112, clamp + 0.004),
                Vec2::new(0.0, clamp + 0.004),
            ];
            part.add(
                &turned(&headset, false, 14, chrome)
                    .rotated(to_axis)
                    .translated(rig.head_top),
                HARD,
            );
            let stem_dir = (rig.bar_clamp - rig.stem_base).normalize();
            let quill = spline(
                &[
                    rig.head_top + axis * 0.016,
                    rig.stem_base - axis * 0.008,
                    rig.stem_base + stem_dir * 0.020,
                    rig.bar_clamp,
                ],
                3,
            );
            part.add(&tube(&quill, 0.0115, 10, chrome), SOFT);
            part.add(
                &about_x(cylinder(0.0175, -0.018, 0.018, 12, chrome)).translated(rig.bar_clamp),
                HARD,
            );
            add_drop_bars(&mut part, rig, bike, chrome, tape, rubber, chrome, hose);
        }
        BikeKind::TimeTrial => {
            add_tt_cockpit(
                &mut part, rig, clamp, to_axis, component, carbon, tape, lever_slot, screen, pad,
            );
        }
        BikeKind::AeroRace => {
            // Flush aero spacer stack + sleek integrated aero stem + flat-top aero bars.
            let aero_stack = strut(
                rig.head_top,
                rig.stem_base + axis * 0.016,
                Vec2::new(0.0175, 0.035),
                Vec2::new(0.0165, 0.032),
                -Vec3::Z,
                12,
                component,
            );
            part.add(&aero_stack, HARD);
            part.add(
                &strut(
                    rig.stem_base - fwd * 0.006,
                    rig.bar_clamp,
                    Vec2::new(0.019, 0.016),
                    Vec2::new(0.022, 0.013),
                    axis,
                    12,
                    component,
                ),
                SOFT,
            );
            add_head_unit(
                &mut part,
                rig.bar_clamp + Vec3::new(0.0, 0.012, -0.076),
                rig.bar_clamp,
                component,
                screen,
            );
            add_drop_bars(&mut part, rig, bike, carbon, tape, rubber, lever_slot, hose);
        }
        BikeKind::AllRounder | BikeKind::Gravel => {
            // Modern headset cover, spacers, stem clamp, top cap.
            let profile = [
                Vec2::new(0.0, 0.0),
                Vec2::new(0.0245, 0.0),
                Vec2::new(0.0185, 0.012),
                Vec2::new(0.0185, clamp - 0.021),
                Vec2::new(0.022, clamp - 0.021),
                Vec2::new(0.022, clamp + 0.021),
                Vec2::new(0.017, clamp + 0.021),
                Vec2::new(0.015, clamp + 0.026),
                Vec2::new(0.0, clamp + 0.026),
            ];
            part.add(
                &turned(&profile, false, 14, component)
                    .rotated(to_axis)
                    .translated(rig.head_top),
                HARD,
            );
            part.add(
                &strut(
                    rig.stem_base,
                    rig.bar_clamp,
                    Vec2::new(0.0165, 0.0185),
                    Vec2::new(0.0185, 0.0175),
                    axis,
                    10,
                    component,
                ),
                SOFT,
            );
            part.add(
                &about_x(cylinder(0.0215, -0.022, 0.022, 12, component)).translated(rig.bar_clamp),
                HARD,
            );
            add_head_unit(
                &mut part,
                rig.bar_clamp + Vec3::new(0.0, 0.014, -0.078),
                rig.bar_clamp,
                component,
                screen,
            );
            add_drop_bars(&mut part, rig, bike, carbon, tape, rubber, lever_slot, hose);
        }
    }

    part.finish()
}

/// Add an out-front cycling computer and mount.
fn add_head_unit(
    part: &mut PartBuilder,
    unit: Vec3,
    mount_from: Vec3,
    component: Slot,
    screen: Slot,
) {
    let r = Vec2::new(0.0065, 0.0045);
    part.add(
        &strut(
            mount_from + Vec3::new(0.012, 0.0, -0.015),
            unit + Vec3::new(0.0, -0.008, 0.020),
            r,
            r,
            Vec3::Y,
            6,
            component,
        ),
        HARD,
    );
    let lay_flat = Quat::from_rotation_x(0.22 - FRAC_PI_2);
    part.add(
        &extrude(
            &rounded_rect(Vec2::new(0.027, 0.043), 0.007, 3),
            -0.0075,
            0.0075,
            0.002,
            component,
        )
        .rotated(lay_flat)
        .translated(unit),
        HARD,
    );
    part.add(
        &extrude(
            &rounded_rect(Vec2::new(0.021, 0.035), 0.004, 2),
            0.0070,
            0.0086,
            0.0,
            screen,
        )
        .rotated(lay_flat)
        .translated(unit),
        HARD,
    );
}

/// Add drop handlebars, hoods, brake levers, and neat brake hoses.
#[allow(clippy::too_many_arguments)]
fn add_drop_bars(
    part: &mut PartBuilder,
    rig: &Rig,
    bike: BikeKind,
    bare_bar: Slot,
    tape: Slot,
    rubber: Slot,
    lever_slot: Slot,
    hose: Slot,
) {
    let path = bar_path_for(bike);
    let bar = sweep(
        &path,
        Vec3::Y,
        |i| {
            let x = path[i].x;
            match bike {
                BikeKind::AeroRace => {
                    // Flat-top aero wing across the tops (`u` = fore-aft, `v` = vertical).
                    if x < 0.042 {
                        Vec2::new(0.019, 0.0135)
                    } else if x < 0.145 {
                        Vec2::new(0.0225, 0.0102)
                    } else if x < 0.175 {
                        let t = (x - 0.145) / 0.030;
                        Vec2::new(0.0225, 0.0102).lerp(Vec2::splat(0.0155), t)
                    } else {
                        Vec2::splat(0.0155)
                    }
                }
                BikeKind::Gravel => {
                    let r = if x < 0.045 {
                        0.0158
                    } else if x < 0.072 {
                        0.0132
                    } else {
                        0.0165
                    };
                    Vec2::splat(r)
                }
                BikeKind::ClassicSteel => {
                    let r = if x < 0.040 {
                        0.0132
                    } else if x < 0.078 {
                        0.0118
                    } else {
                        0.0145
                    };
                    Vec2::splat(r)
                }
                _ => {
                    let r = if x < 0.045 {
                        0.0158
                    } else if x < 0.075 {
                        0.0128
                    } else {
                        0.0155
                    };
                    Vec2::splat(r)
                }
            }
        },
        8,
        Cap::Flat,
        Cap::Round(0.006),
        |row, _| {
            let bare_limit = if bike == BikeKind::AeroRace {
                0.135
            } else {
                0.075
            };
            if path[row].x < bare_limit {
                bare_bar
            } else {
                tape
            }
        },
    );

    let hood_path = [
        Vec3::new(0.200, -0.004, -0.050),
        Vec3::new(0.200, 0.002, -0.090),
        Vec3::new(0.200, 0.010, -0.118),
        Vec3::new(0.200, 0.032, -0.140),
        Vec3::new(0.200, 0.054, -0.149),
    ];
    let hood_scale = if bike == BikeKind::ClassicSteel {
        0.88
    } else {
        1.0
    };
    let hood_radii = [
        Vec2::new(0.0180, 0.021) * hood_scale,
        Vec2::new(0.0180, 0.024) * hood_scale,
        Vec2::new(0.0175, 0.023) * hood_scale,
        Vec2::new(0.0160, 0.018) * hood_scale,
        Vec2::new(0.0130, 0.012) * hood_scale,
    ];
    let hood = sweep(
        &hood_path,
        Vec3::Y,
        |i| hood_radii[i],
        10,
        Cap::Round(0.010),
        Cap::Round(0.008),
        |_, _| rubber,
    );
    let lever_path = spline(
        &[
            Vec3::new(0.2015, 0.004, -0.146),
            Vec3::new(0.2030, -0.045, -0.152),
            Vec3::new(0.2060, -0.090, -0.138),
            Vec3::new(0.2080, -0.124, -0.116),
        ],
        2,
    );
    let last = (lever_path.len() - 1) as f32;
    let lever = sweep(
        &lever_path,
        Vec3::X,
        |i| Vec2::new(0.0085, 0.0085).lerp(Vec2::new(0.0050, 0.0060), i as f32 / last),
        6,
        Cap::Blunt(0.004),
        Cap::Blunt(0.004),
        |_, _| lever_slot,
    );

    // Sleek brake hoses curving from behind the tops into the head tube
    // (hidden internally on AeroRace).
    let cable_geo = if bike != BikeKind::AeroRace {
        let port = rig.head_top - rig.steer_axis * 0.026 + rig.steer_fwd * 0.020 - rig.bar_clamp;
        let pts = if bike == BikeKind::ClassicSteel {
            // Classic looping vintage brake cable arching up from the hood.
            [
                Vec3::new(0.194, 0.044, -0.132),
                Vec3::new(0.145, 0.088, -0.095),
                Vec3::new(0.062, 0.050, -0.020),
                port + Vec3::new(0.014, -0.010, 0.0),
            ]
        } else {
            // Neat modern hose exiting under the bar tape into the head tube.
            [
                Vec3::new(0.080, -0.013, -0.005),
                Vec3::new(0.056, -0.026, 0.022),
                Vec3::new(0.032, port.y + 0.012, port.z * 0.55),
                port + Vec3::new(0.016, 0.0, 0.0),
            ]
        };
        Some(tube(&spline(&pts, 2), 0.0024, 4, hose))
    } else {
        None
    };

    for mirror in [false, true] {
        for geo in [&bar, &hood, &lever] {
            let mut geo = geo.clone();
            if mirror {
                geo = geo.mirrored_x();
            }
            part.add(&geo.translated(rig.bar_clamp), SOFT);
        }
        if let Some(ref cable) = cable_geo {
            let mut c = cable.clone();
            if mirror {
                c = c.mirrored_x();
            }
            part.add(&c.translated(rig.bar_clamp), SOFT);
        }
    }
}

/// Add the integrated TT cockpit: flat aero basebar, bullhorn grips, twin carbon
/// aero extensions, forearm elbow pads, and central head unit.
#[allow(clippy::too_many_arguments)]
fn add_tt_cockpit(
    part: &mut PartBuilder,
    rig: &Rig,
    clamp: f32,
    to_axis: Quat,
    component: Slot,
    carbon: Slot,
    tape: Slot,
    lever_slot: Slot,
    screen: Slot,
    pad: Slot,
) {
    let axis = rig.steer_axis;
    let fwd = rig.steer_fwd;
    // Flush aero headset fairing + integrated low-profile TT stem.
    part.add(
        &strut(
            rig.head_top,
            rig.head_top + axis * (clamp + 0.010),
            Vec2::new(0.0165, 0.044),
            Vec2::new(0.0155, 0.038),
            -Vec3::Z,
            12,
            component,
        ),
        HARD,
    );
    part.add(
        &strut(
            rig.stem_base - fwd * 0.012,
            rig.bar_clamp,
            Vec2::new(0.018, 0.015),
            Vec2::new(0.022, 0.013),
            axis,
            12,
            component,
        ),
        SOFT,
    );
    let _ = to_axis;

    // Flat aero basebar wing out to bullhorn grips passing right through `HOOD_FROM_CLAMP`.
    let base_pts = spline(
        &[
            Vec3::new(0.0, 0.0, 0.0),
            Vec3::new(0.085, 0.0, 0.0),
            Vec3::new(0.165, 0.0, -0.008),
            Vec3::new(0.198, 0.008, -0.042),
            Vec3::new(0.200, 0.022, -0.094),
            Vec3::new(0.200, 0.028, -0.128),
        ],
        3,
    );
    let basebar = sweep(
        &base_pts,
        Vec3::Y,
        |i| {
            let p = base_pts[i];
            if p.x < 0.165 {
                Vec2::new(0.026, 0.0095)
            } else {
                Vec2::splat(0.0145)
            }
        },
        8,
        Cap::Flat,
        Cap::Round(0.006),
        |row, _| {
            if base_pts[row].x < 0.165 {
                carbon
            } else {
                tape
            }
        },
    );
    // Stubby TT bullhorn brake lever at the tip.
    let tt_lever = strut(
        Vec3::new(0.200, 0.024, -0.126),
        Vec3::new(0.200, 0.010, -0.168),
        Vec2::new(0.0065, 0.0080),
        Vec2::new(0.0045, 0.0050),
        Vec3::Y,
        6,
        lever_slot,
    );

    // Twin forward ski-bend carbon aero extensions + riser pedestals.
    let ext_x = AERO_EXT_GRIP_FROM_CLAMP.x;
    let riser = strut(
        Vec3::new(ext_x, 0.002, 0.0),
        Vec3::new(ext_x, 0.030, -0.014),
        Vec2::new(0.0075, 0.018),
        Vec2::new(0.0065, 0.015),
        -Vec3::Z,
        8,
        component,
    );
    let ext_pts = spline(
        &[
            Vec3::new(ext_x, 0.028, -0.004),
            Vec3::new(ext_x, 0.028, -0.095),
            Vec3::new(ext_x, 0.036, -0.168),
            AERO_EXT_GRIP_FROM_CLAMP,
            AERO_EXT_GRIP_FROM_CLAMP + Vec3::new(0.0, 0.015, -0.018),
        ],
        3,
    );
    let extension = sweep(
        &ext_pts,
        Vec3::Y,
        |i| {
            let z = ext_pts[i].z;
            let r = if z < -0.165 { 0.0128 } else { 0.0112 };
            Vec2::splat(r)
        },
        8,
        Cap::Round(0.005),
        Cap::Round(0.005),
        |row, _| {
            if ext_pts[row].z < -0.165 {
                tape
            } else {
                carbon
            }
        },
    );

    // Forearm elbow pad cradle and mounting bracket.
    let pad_x = 0.088;
    let pad_bracket = strut(
        Vec3::new(ext_x, 0.024, -0.012),
        Vec3::new(pad_x, 0.032, -0.012),
        Vec2::new(0.008, 0.005),
        Vec2::new(0.008, 0.005),
        Vec3::Y,
        6,
        component,
    );
    let pad_rings = [
        Ring::squircle(
            Vec3::new(pad_x, 0.040, -0.056),
            Vec3::X * 0.032,
            Vec3::Y * 0.009,
            3.0,
        ),
        Ring::squircle(
            Vec3::new(pad_x, 0.038, -0.012),
            Vec3::X * 0.036,
            Vec3::Y * 0.011,
            3.0,
        ),
        Ring::squircle(
            Vec3::new(pad_x, 0.042, 0.032),
            Vec3::X * 0.031,
            Vec3::Y * 0.010,
            3.0,
        ),
    ];
    let elbow_pad = loft(
        &pad_rings,
        10,
        Cap::Round(0.005),
        Cap::Round(0.005),
        |_, _| pad,
    );

    for mirror in [false, true] {
        for geo in [
            &basebar,
            &tt_lever,
            &riser,
            &extension,
            &pad_bracket,
            &elbow_pad,
        ] {
            let mut geo = geo.clone();
            if mirror {
                geo = geo.mirrored_x();
            }
            part.add(&geo.translated(rig.bar_clamp), SOFT);
        }
    }

    // Compact head unit nestled cleanly between the twin aero extensions.
    add_head_unit(
        part,
        rig.bar_clamp + Vec3::new(0.0, 0.030, -0.118),
        rig.bar_clamp + Vec3::new(0.0, 0.022, -0.030),
        component,
        screen,
    );
}

/// Build the crankset about the bottom bracket for [`BikeKind::AllRounder`].
#[allow(dead_code)]
pub(crate) fn crankset() -> Part {
    crankset_for(BikeKind::AllRounder)
}

/// Build the crankset about the bottom bracket for `bike`: the axle is the X axis
/// and the right crank points to -Z.
pub(crate) fn crankset_for(bike: BikeKind) -> Part {
    let mut part = PartBuilder::new(PartId::Crankset.name());
    let carbon = part.slot(paint::CARBON);
    let dark = part.slot(paint::GUNMETAL);
    let steel = part.slot(paint::STEEL);
    let chrome = part.slot(CHROME);

    let (arm_slot, spider_slot, outer_ring_slot, inner_ring_slot) = match bike {
        BikeKind::ClassicSteel => (chrome, chrome, chrome, chrome),
        BikeKind::Gravel => (dark, dark, dark, steel),
        _ => (carbon, carbon, dark, steel),
    };

    part.add(&about_x(cylinder(0.012, -0.060, 0.060, 10, dark)), HARD);

    // Right arm, from behind the axle out to the pedal eye.
    let length = CRANK_LENGTH;
    let width_scale = match bike {
        BikeKind::ClassicSteel => 0.84,
        BikeKind::TimeTrial | BikeKind::AeroRace => 1.12,
        _ => 1.0,
    };
    let stations: [(f32, f32, f32); 6] = [
        (-0.022, 0.012 * width_scale, 0.0065),
        (0.0, 0.021 * width_scale, 0.0085),
        (0.035, 0.0175 * width_scale, 0.0080),
        (length - 0.030, 0.0125 * width_scale, 0.0070),
        (length, 0.0135 * width_scale, 0.0070),
        (length + 0.013, 0.0085 * width_scale, 0.0060),
    ];
    let rings: Vec<Ring> = stations
        .iter()
        .map(|&(s, half_width, half_thick)| {
            let x = 0.059 + 0.009 * (s / length).clamp(0.0, 1.0);
            Ring::squircle(
                Vec3::new(x, 0.0, -s),
                Vec3::Y * half_width,
                Vec3::X * half_thick,
                3.0,
            )
        })
        .collect();
    let arm = loft(&rings, 10, Cap::Round(0.006), Cap::Round(0.005), |_, _| {
        arm_slot
    });
    part.add(&arm, SOFT);
    part.add(&arm.clone().rotated(Quat::from_rotation_y(PI)), SOFT);

    // Spider and chainrings on the right.
    part.add(
        &about_x(cylinder(0.030, CHAINLINE - 0.004, 0.058, 14, spider_slot)),
        HARD,
    );

    if bike == BikeKind::TimeTrial {
        // Solid aero TT disc chainring plate.
        let plate = [
            Vec2::new(0.026, CHAINLINE - 0.0022),
            Vec2::new(0.098, CHAINLINE - 0.0022),
            Vec2::new(0.098, CHAINLINE + 0.0032),
            Vec2::new(0.026, CHAINLINE + 0.0032),
        ];
        part.add(&about_x(turned(&plate, true, 24, carbon)), HARD);
    } else {
        let spider_arms = if bike == BikeKind::ClassicSteel { 5 } else { 4 };
        let arm_w = match bike {
            BikeKind::ClassicSteel => 0.0075,
            BikeKind::AeroRace => 0.0165,
            _ => 0.0125,
        };
        for k in 0..spider_arms {
            let a = TAU * (k as f32 + 0.5) / spider_arms as f32;
            let dir = Vec3::new(0.0, a.sin(), a.cos());
            part.add(
                &strut(
                    Vec3::new(CHAINLINE + 0.004, 0.0, 0.0) + dir * 0.015,
                    Vec3::new(CHAINLINE + 0.0025, 0.0, 0.0) + dir * 0.089,
                    Vec2::new(arm_w, 0.0035),
                    Vec2::new(arm_w * 0.70, 0.0025),
                    Vec3::X,
                    6,
                    spider_slot,
                ),
                HARD,
            );
        }
    }

    const TEETH: usize = 26;
    let outer: Vec<Vec2> = (0..TEETH * 2)
        .map(|i| {
            let a = TAU * i as f32 / (TEETH * 2) as f32;
            let r = if i % 2 == 0 { 0.1070 } else { 0.1010 };
            Vec2::new(r * a.cos(), r * a.sin())
        })
        .collect();
    let inner_r = match bike {
        BikeKind::AeroRace => 0.068,
        BikeKind::TimeTrial => 0.090,
        _ => 0.084,
    };
    let inner = circle(inner_r, TEETH * 2);
    let ring = extrude_ring(&outer, &inner, -0.0018, 0.0018, outer_ring_slot)
        .rotated(Quat::from_rotation_y(FRAC_PI_2))
        .translated(Vec3::X * CHAINLINE);
    part.add(&ring, HARD);

    let x = CHAINLINE - 0.009;
    let small = [
        Vec2::new(0.058, x - 0.0015),
        Vec2::new(0.0715, x - 0.0015),
        Vec2::new(0.0715, x + 0.0015),
        Vec2::new(0.058, x + 0.0015),
    ];
    part.add(&about_x(turned(&small, true, 24, inner_ring_slot)), HARD);

    part.finish()
}

/// Build a pedal about its axle. The origin is the middle of the pedal,
/// where the cleat sits; the crank is on the inboard side.
pub(crate) fn pedal(id: PartId) -> Part {
    let mut part = PartBuilder::new(id.name());
    let component = part.slot(paint::COMPONENT);
    let steel = part.slot(paint::STEEL);
    let inboard = -(PEDAL_X - 0.072);
    let mut geo = about_x(cylinder(0.0065, inboard, -0.020, 8, steel));
    geo.append(
        &block(Vec3::new(0.033, 0.009, 0.042), 4.0, 12, component)
            .translated(Vec3::new(0.0, -0.004, 0.004)),
    );
    geo.append(&capsule(
        Vec3::new(-0.030, -0.003, 0.0),
        Vec3::new(-0.018, -0.003, 0.0),
        0.011,
        0.011,
        8,
        component,
    ));
    if id == PartId::PedalL {
        geo = geo.mirrored_x();
    }
    part.add(&geo, HARD);
    part.finish()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::check;
    use crate::rig::DROP_FROM_CLAMP;

    fn bike_parts(bike: BikeKind, style: &RiderStyle, rig: &Rig) -> [(PartId, Part); 7] {
        [
            (PartId::Frame, frame_for(style, rig, bike)),
            (PartId::ForkBars, fork_bars_for(style, rig, bike)),
            (
                PartId::FrontWheel,
                wheel_for(style, PartId::FrontWheel, bike),
            ),
            (PartId::RearWheel, wheel_for(style, PartId::RearWheel, bike)),
            (PartId::Crankset, crankset_for(bike)),
            (PartId::PedalL, pedal(PartId::PedalL)),
            (PartId::PedalR, pedal(PartId::PedalR)),
        ]
    }

    #[test]
    fn belt_is_a_closed_loop_that_hugs_each_wheel() {
        let wheels = [
            (Vec2::new(0.0, 0.0), 0.10, -1.0),
            (Vec2::new(-0.36, -0.07), 0.02, -1.0),
            (Vec2::new(-0.39, -0.01), 0.02, 1.0),
            (Vec2::new(-0.40, 0.07), 0.04, -1.0),
        ];
        let path = belt(&wheels);
        assert!(path[0].distance(path[path.len() - 1]) < 1.0e-6);
        for (centre, radius, _) in wheels {
            let touching = path
                .iter()
                .filter(|p| (p.distance(centre) - radius).abs() < 1.0e-5)
                .count();
            assert!(touching >= 2, "belt misses the wheel at {centre:?}");
        }
        for p in &path {
            for (centre, radius, _) in wheels {
                assert!(p.distance(centre) > radius - 1.0e-4);
            }
        }
        for w in path.windows(3) {
            let (a, b) = (w[1] - w[0], w[2] - w[1]);
            assert!(a.dot(b) > 0.0, "belt folds back at {:?}", w[1]);
        }
    }

    #[test]
    fn bike_kind_metadata_and_lookup() {
        assert_eq!(BikeKind::all(), &BikeKind::ALL);
        assert_eq!(BikeKind::all().len(), 5);
        assert_eq!(BikeKind::default(), BikeKind::AllRounder);
        assert_eq!(BikeKind::get("unknown-bike"), BikeKind::AllRounder);
        for &bike in BikeKind::all() {
            assert_eq!(BikeKind::get(bike.id()), bike);
            assert!(!bike.name().is_empty());
            assert!(!bike.description().is_empty());
        }
    }

    #[test]
    fn every_bike_kind_has_valid_closed_outward_shells() {
        let style = RiderStyle::default();
        let rig = Rig::new();
        for &bike in BikeKind::all() {
            for (_, part) in bike_parts(bike, &style, &rig) {
                assert!(
                    !part.surfaces().is_empty(),
                    "{bike:?} {}: no geometry",
                    part.name()
                );
                check::assert_part_valid(&part);
                for shell in check::shells(&part) {
                    assert!(
                        shell.closed,
                        "{bike:?} {}: open shell of {} tris near {:?}",
                        part.name(),
                        shell.triangles,
                        shell.sample
                    );
                    assert!(
                        shell.volume_m3 > 0.0,
                        "{bike:?} {}: inward shell of {} tris near {:?} (vol {})",
                        part.name(),
                        shell.triangles,
                        shell.sample,
                        shell.volume_m3
                    );
                }
            }
        }
    }

    #[test]
    fn every_bike_kind_tyres_hit_wheel_radius_and_touch_ground() {
        let style = RiderStyle::default();
        for &bike in BikeKind::all() {
            for id in [PartId::FrontWheel, PartId::RearWheel] {
                let part = wheel_for(&style, id, bike);
                let max_r = part
                    .surfaces()
                    .iter()
                    .flat_map(|s| &s.positions)
                    .map(|p| p[1].hypot(p[2]))
                    .fold(0.0_f32, f32::max);
                assert!(
                    (max_r - WHEEL_RADIUS).abs() < 1.0e-5,
                    "{bike:?} {}: outer radius {max_r} != {WHEEL_RADIUS}",
                    id.name()
                );
                let min_y = part
                    .surfaces()
                    .iter()
                    .flat_map(|s| &s.positions)
                    .map(|p| p[1] + WHEEL_RADIUS)
                    .fold(f32::MAX, f32::min);
                assert!(
                    min_y.abs() < 1.0e-4,
                    "{bike:?} {}: lowest point {min_y}",
                    id.name()
                );
            }
        }
    }

    #[test]
    fn every_bike_kind_carries_required_style_colors() {
        let style = RiderStyle::default();
        let rig = Rig::new();
        for &bike in BikeKind::all() {
            let parts = bike_parts(bike, &style, &rig);
            let check_colors = |id: PartId, required: &[StyleColor]| {
                let part = &parts[id.index()].1;
                for &color in required {
                    assert!(
                        part.surfaces()
                            .iter()
                            .any(|s| s.style_color == Some(color) && s.triangle_count() > 0),
                        "{bike:?} {} missing {color:?}",
                        id.name()
                    );
                }
            };
            check_colors(PartId::Frame, &[StyleColor::Frame]);
            check_colors(PartId::ForkBars, &[StyleColor::Frame, StyleColor::BarTape]);
            check_colors(
                PartId::FrontWheel,
                &[StyleColor::Tyre, StyleColor::TyreWall],
            );
            check_colors(PartId::RearWheel, &[StyleColor::Tyre, StyleColor::TyreWall]);
        }
    }

    #[test]
    fn every_bike_kind_hits_saddle_and_hood_anchors() {
        let style = RiderStyle::default();
        let rig = Rig::new();
        for &bike in BikeKind::all() {
            let frame_part = frame_for(&style, &rig, bike);
            let saddle_y = frame_part
                .surfaces()
                .iter()
                .flat_map(|s| &s.positions)
                .map(|p| Vec3::from_array(*p))
                .filter(|p| p.x.abs() < 0.03 && (p.z - rig.saddle_top.z).abs() < 0.04)
                .map(|p| p.y)
                .fold(f32::MIN, f32::max);
            assert!(
                (saddle_y - rig.saddle_top.y).abs() < 0.004,
                "{bike:?}: saddle top {saddle_y} vs {}",
                rig.saddle_top.y
            );

            let fork_part = fork_bars_for(&style, &rig, bike);
            for side in [-1.0_f32, 1.0] {
                let hood = rig.hood(side);
                let nearest_hood = fork_part
                    .surfaces()
                    .iter()
                    .flat_map(|s| &s.positions)
                    .map(|p| Vec3::from_array(*p).distance(hood))
                    .fold(f32::MAX, f32::min);
                assert!(
                    nearest_hood < 0.012,
                    "{bike:?} side {side}: hood anchor is {nearest_hood} m from bars"
                );
            }
            if bike != BikeKind::TimeTrial {
                let drop_pt = rig.bar_clamp + DROP_FROM_CLAMP;
                let nearest_drop = fork_part
                    .surfaces()
                    .iter()
                    .filter(|s| s.style_color == Some(StyleColor::BarTape))
                    .flat_map(|s| &s.positions)
                    .map(|p| Vec3::from_array(*p).distance(drop_pt))
                    .fold(f32::MAX, f32::min);
                assert!(
                    nearest_drop < 0.02,
                    "{bike:?}: drop grip is {nearest_drop} m from bar tape"
                );
            } else {
                let ext_tip = rig.bar_clamp + AERO_EXT_GRIP_FROM_CLAMP;
                let nearest_ext = fork_part
                    .surfaces()
                    .iter()
                    .filter(|s| s.style_color == Some(StyleColor::BarTape))
                    .flat_map(|s| &s.positions)
                    .map(|p| Vec3::from_array(*p).distance(ext_tip))
                    .fold(f32::MAX, f32::min);
                assert!(
                    nearest_ext < 0.015,
                    "TimeTrial: aero extension grip is {nearest_ext} m from tape"
                );
            }
        }
    }

    #[test]
    fn every_pair_of_bike_kinds_has_distinct_geometry() {
        let style = RiderStyle::default();
        let rig = Rig::new();
        let built: Vec<(BikeKind, [(PartId, Part); 7])> = BikeKind::all()
            .iter()
            .map(|&bike| (bike, bike_parts(bike, &style, &rig)))
            .collect();
        for i in 0..built.len() {
            for j in (i + 1)..built.len() {
                let (a_kind, ref a_parts) = built[i];
                let (b_kind, ref b_parts) = built[j];
                // Frame, ForkBars, and Wheels should all differ between every pair.
                assert_ne!(
                    a_parts[PartId::Frame.index()].1,
                    b_parts[PartId::Frame.index()].1,
                    "{a_kind:?} and {b_kind:?} have identical frames"
                );
                assert_ne!(
                    a_parts[PartId::ForkBars.index()].1,
                    b_parts[PartId::ForkBars.index()].1,
                    "{a_kind:?} and {b_kind:?} have identical fork_bars"
                );
                assert_ne!(
                    a_parts[PartId::RearWheel.index()].1,
                    b_parts[PartId::RearWheel.index()].1,
                    "{a_kind:?} and {b_kind:?} have identical rear wheels"
                );
            }
        }
    }

    #[test]
    fn every_bike_kind_stays_within_triangle_budget() {
        let style = RiderStyle::default();
        let rig = Rig::new();
        for &bike in BikeKind::all() {
            let parts = bike_parts(bike, &style, &rig);
            let total: usize = parts.iter().map(|(_, p)| p.triangle_count()).sum();
            println!(
                "{bike:?}: {total} tris (frame {}, fork {}, front {}, rear {}, crank {})",
                parts[0].1.triangle_count(),
                parts[1].1.triangle_count(),
                parts[2].1.triangle_count(),
                parts[3].1.triangle_count(),
                parts[4].1.triangle_count(),
            );
            assert!(
                (9_500..=14_500).contains(&total),
                "{bike:?}: {total} triangles outside 9,500..=14,500 budget"
            );
        }
    }

    #[test]
    fn every_bike_kind_fits_compact_rider_rig() {
        let style = RiderStyle::default();
        let compact_rig = Rig::from_build(&crate::build::RiderPreset::sigrid().build);
        for &bike in BikeKind::all() {
            for (_, part) in bike_parts(bike, &style, &compact_rig) {
                check::assert_part_valid(&part);
                for shell in check::shells(&part) {
                    assert!(
                        shell.closed && shell.volume_m3 > 0.0,
                        "{bike:?} {} compact rig invalid shell near {:?}",
                        part.name(),
                        shell.sample
                    );
                }
            }
        }
    }
}
