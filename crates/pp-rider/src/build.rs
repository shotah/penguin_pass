//! Body proportions and the named riders a player can pick.
//!
//! [`RiderBuild`] is the shape and the bike fit. [`RiderStyle`] is the
//! colours. A [`RiderPreset`] is one of each, with a stable id for settings.

use crate::style::{KitPattern, RiderStyle};

/// Character species and silhouette anatomy.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
pub enum RiderSpecies {
    /// Grounded human cyclist.
    #[default]
    Human,
    /// Chunky stylized Emperor Penguin mascot.
    Penguin,
    /// Compact hunched aero goblin climber.
    Goblin,
    /// Broad-shouldered powerhouse orc sprinter.
    Orc,
    /// Broad snow-furred alpine yeti climber.
    Yeti,
    /// Sleek retro-futuristic visored aero rider.
    Cyber,
}

/// Headgear silhouette built on the head part.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
pub enum HelmetStyle {
    /// Sleek low-profile aero-vented road helmet.
    #[default]
    VentedRoad,
    /// Smooth closed-top Kamm-tail aero road helmet.
    AeroShell,
    /// Classic cotton cycling cap with upturned peak and racing stripe.
    Casquette,
    /// Chunky knit alpine beanie with folded ribbed cuff and pom-pom.
    Beanie,
    /// Enclosed retro-futuristic aero helmet with cyan visor band.
    VisorAero,
    /// Jaunty tiny cycling cap perched on a penguin head with sport goggles.
    PenguinCap,
}

/// Hair and facial-hair silhouette on the head part.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
pub enum HairStyle {
    /// Short cropped hair showing neatly at the nape and temples.
    #[default]
    Short,
    /// Segmented braid leaving under the helmet tail.
    Braid,
    /// High bun tucked cleanly behind the helmet retention band.
    HighBun,
    /// Flowing tapered ponytail leaving under the helmet tail.
    Ponytail,
    /// Short cropped hair paired with a clean sculpted short beard.
    ShortBeard,
    /// No human hair shell (used by feathered, furred, or enclosed riders).
    None,
}

/// Body proportions and how the bike is fitted to them.
///
/// Lengths are meters. [`RiderBuild::default`] is the reference rider the
/// rest of the crate was drawn around: the same shape `RiderModel::build`
/// has always produced. A preset may change these numbers. Scales of `1`
/// and a pinch of `0` leave that part of the mesh alone.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct RiderBuild {
    /// Half the distance between the hip joints.
    pub hip_half: f32,
    /// Thigh length, hip joint to knee.
    pub thigh: f32,
    /// Shin length, knee to ankle.
    pub shin: f32,
    /// Mid-hip point up to the waist pivot.
    pub waist_up: f32,
    /// Right shoulder joint in torso space: sideways, up the spine, forward
    /// (negative Z).
    pub shoulder: [f32; 3],
    /// Top of the neck in torso space.
    pub head_pivot: [f32; 3],
    /// Upper arm length, shoulder to elbow.
    pub upper_arm: f32,
    /// Forearm length, elbow to wrist.
    pub forearm: f32,
    /// Ankle joint in foot space. The origin is the cleat.
    pub ankle: [f32; 3],
    /// Eye point in head space, after the head's scale.
    pub eye: [f32; 3],
    /// Centre of the bar inside a closed hand, in hand space.
    pub grip: [f32; 3],
    /// Extra scale of the hand mesh. `1` keeps the reference size.
    pub hand: f32,
    /// Scale of the shoe about the cleat. `1` keeps the reference size.
    pub foot: f32,
    /// Scale of the head about the neck pivot. The reference is `1.08`.
    pub head: f32,
    /// Cross-section scale of the thighs and shins. `1` is the reference.
    pub leg_girth: f32,
    /// Cross-section scale of the arms. `1` is the reference.
    pub arm_girth: f32,
    /// Chest and shoulder width of the jersey. `1` is the reference.
    pub torso_width: f32,
    /// Chest depth of the jersey. `1` is the reference.
    pub torso_depth: f32,
    /// How far the waist draws in, from `0` (the reference) toward `1`.
    pub waist_pinch: f32,
    /// Added to the pelvis half-width at the hips, in meters.
    pub hip_flare: f32,
    /// Scale of the torso's height. The shoulder and the neck are stored
    /// already scaled, in [`Self::shoulder`] and [`Self::head_pivot`].
    pub torso_length: f32,
    /// A braid leaving the nape under the helmet tail.
    pub ponytail: bool,
    /// Hair colour, sRGB. `None` is the reference brown.
    pub hair: Option<[f32; 3]>,
    /// Character species and silhouette anatomy.
    pub species: RiderSpecies,
    /// Headgear shape.
    pub helmet: HelmetStyle,
    /// Hair and facial-hair style.
    pub hair_style: HairStyle,
    /// Saddle height along the seat tube, bottom bracket to the saddle top.
    pub saddle_height: f32,
    /// Frame reach.
    pub reach: f32,
    /// Frame stack.
    pub stack: f32,
    /// Seat tube length, bottom bracket to the top of the tube.
    pub seat_tube: f32,
    /// Stem length.
    pub stem_length: f32,
}

impl Default for RiderBuild {
    /// The reference proportions. These literals are the rig's constants;
    /// `reference_build_matches_the_rig` keeps the two from drifting.
    fn default() -> Self {
        Self {
            hip_half: 0.090,
            thigh: 0.445,
            shin: 0.440,
            waist_up: 0.105,
            shoulder: [0.172, 0.385, -0.125],
            head_pivot: [0.0, 0.497, -0.166],
            upper_arm: 0.320,
            forearm: 0.270,
            ankle: [0.0, 0.100, 0.125],
            eye: [0.0, 0.089, -0.125],
            grip: [0.0, -0.039, -0.118],
            hand: 1.0,
            foot: 1.0,
            head: 1.08,
            leg_girth: 1.0,
            arm_girth: 1.0,
            torso_width: 1.0,
            torso_depth: 1.0,
            waist_pinch: 0.0,
            hip_flare: 0.0,
            torso_length: 1.0,
            ponytail: false,
            hair: None,
            species: RiderSpecies::Human,
            helmet: HelmetStyle::VentedRoad,
            hair_style: HairStyle::Short,
            saddle_height: 0.742,
            reach: 0.390,
            stack: 0.565,
            seat_tube: 0.500,
            stem_length: 0.100,
        }
    }
}

impl RiderBuild {
    /// Sigrid: an athletic climber/all-rounder on a slightly smaller frame.
    fn sigrid() -> Self {
        let torso = 0.90;
        Self {
            hip_half: 0.100,
            thigh: 0.428,
            shin: 0.422,
            waist_up: 0.098,
            shoulder: [0.146, 0.385 * torso, -0.125],
            head_pivot: [0.0, 0.497 * torso, -0.166],
            upper_arm: 0.300,
            forearm: 0.252,
            ankle: [0.0, 0.090, 0.112],
            eye: [0.0, 0.084, -0.118],
            grip: [0.0, -0.033, -0.100],
            hand: 0.86,
            foot: 0.90,
            head: 1.02,
            leg_girth: 1.02,
            arm_girth: 0.90,
            torso_width: 0.88,
            torso_depth: 0.94,
            waist_pinch: 0.15,
            hip_flare: 0.012,
            torso_length: torso,
            ponytail: true,
            hair: Some([0.28, 0.16, 0.10]),
            species: RiderSpecies::Human,
            helmet: HelmetStyle::VentedRoad,
            hair_style: HairStyle::Braid,
            saddle_height: 0.684,
            reach: 0.356,
            stack: 0.530,
            seat_tube: 0.460,
            stem_length: 0.090,
        }
    }

    /// Henrik: tall lean climber with a cycling casquette and short beard.
    fn henrik() -> Self {
        let torso = 1.04;
        Self {
            hip_half: 0.088,
            thigh: 0.462,
            shin: 0.456,
            waist_up: 0.108,
            shoulder: [0.162, 0.385 * torso, -0.125],
            head_pivot: [0.0, 0.497 * torso, -0.166],
            upper_arm: 0.338,
            forearm: 0.284,
            ankle: [0.0, 0.102, 0.126],
            eye: [0.0, 0.089, -0.125],
            grip: [0.0, -0.039, -0.118],
            hand: 1.00,
            foot: 1.02,
            head: 1.06,
            leg_girth: 0.94,
            arm_girth: 0.92,
            torso_width: 0.92,
            torso_depth: 0.94,
            waist_pinch: 0.06,
            hip_flare: 0.0,
            torso_length: torso,
            ponytail: false,
            hair: Some([0.36, 0.24, 0.14]),
            species: RiderSpecies::Human,
            helmet: HelmetStyle::Casquette,
            hair_style: HairStyle::ShortBeard,
            saddle_height: 0.772,
            reach: 0.394,
            stack: 0.585,
            seat_tube: 0.525,
            stem_length: 0.098,
        }
    }

    /// Maya: compact explosive sprinter in an aero helmet with a high bun.
    fn maya() -> Self {
        let torso = 0.89;
        Self {
            hip_half: 0.096,
            thigh: 0.422,
            shin: 0.416,
            waist_up: 0.096,
            shoulder: [0.152, 0.385 * torso, -0.125],
            head_pivot: [0.0, 0.497 * torso, -0.166],
            upper_arm: 0.296,
            forearm: 0.250,
            ankle: [0.0, 0.090, 0.112],
            eye: [0.0, 0.084, -0.118],
            grip: [0.0, -0.034, -0.102],
            hand: 0.88,
            foot: 0.90,
            head: 1.03,
            leg_girth: 1.10,
            arm_girth: 0.96,
            torso_width: 0.90,
            torso_depth: 0.96,
            waist_pinch: 0.14,
            hip_flare: 0.010,
            torso_length: torso,
            ponytail: false,
            hair: Some([0.09, 0.07, 0.06]),
            species: RiderSpecies::Human,
            helmet: HelmetStyle::AeroShell,
            hair_style: HairStyle::HighBun,
            saddle_height: 0.674,
            reach: 0.354,
            stack: 0.522,
            seat_tube: 0.455,
            stem_length: 0.090,
        }
    }

    /// Tomas: broad-shouldered puncheur.
    fn tomas() -> Self {
        let torso = 1.01;
        Self {
            hip_half: 0.094,
            thigh: 0.448,
            shin: 0.442,
            waist_up: 0.106,
            shoulder: [0.182, 0.385 * torso, -0.125],
            head_pivot: [0.0, 0.497 * torso, -0.166],
            upper_arm: 0.324,
            forearm: 0.274,
            ankle: [0.0, 0.100, 0.125],
            eye: [0.0, 0.089, -0.125],
            grip: [0.0, -0.040, -0.120],
            hand: 1.03,
            foot: 1.02,
            head: 1.08,
            leg_girth: 1.06,
            arm_girth: 1.06,
            torso_width: 1.07,
            torso_depth: 1.04,
            waist_pinch: 0.0,
            hip_flare: 0.0,
            torso_length: torso,
            ponytail: false,
            hair: Some([0.08, 0.07, 0.06]),
            species: RiderSpecies::Human,
            helmet: HelmetStyle::VentedRoad,
            hair_style: HairStyle::Short,
            saddle_height: 0.746,
            reach: 0.394,
            stack: 0.568,
            seat_tube: 0.505,
            stem_length: 0.102,
        }
    }

    /// Emperor Penguin: chunky determined mascot on a compact road frame.
    fn penguin() -> Self {
        let torso = 0.90;
        Self {
            hip_half: 0.098,
            thigh: 0.416,
            shin: 0.410,
            waist_up: 0.095,
            shoulder: [0.184, 0.375 * torso, -0.115],
            head_pivot: [0.0, 0.476 * torso, -0.152],
            upper_arm: 0.300,
            forearm: 0.256,
            ankle: [0.0, 0.088, 0.112],
            eye: [0.0, 0.090, -0.126],
            grip: [0.0, -0.036, -0.108],
            hand: 0.96,
            foot: 0.96,
            head: 1.14,
            leg_girth: 1.10,
            arm_girth: 1.04,
            torso_width: 1.12,
            torso_depth: 1.14,
            waist_pinch: 0.0,
            hip_flare: 0.008,
            torso_length: torso,
            ponytail: false,
            hair: None,
            species: RiderSpecies::Penguin,
            helmet: HelmetStyle::PenguinCap,
            hair_style: HairStyle::None,
            saddle_height: 0.662,
            reach: 0.364,
            stack: 0.530,
            seat_tube: 0.445,
            stem_length: 0.092,
        }
    }

    /// Goblin: compact hunched aero climber with pointed ears.
    fn goblin() -> Self {
        let torso = 0.88;
        Self {
            hip_half: 0.086,
            thigh: 0.416,
            shin: 0.410,
            waist_up: 0.094,
            shoulder: [0.154, 0.382 * torso, -0.132],
            head_pivot: [0.0, 0.488 * torso, -0.174],
            upper_arm: 0.300,
            forearm: 0.256,
            ankle: [0.0, 0.088, 0.112],
            eye: [0.0, 0.084, -0.120],
            grip: [0.0, -0.035, -0.106],
            hand: 0.92,
            foot: 0.92,
            head: 1.08,
            leg_girth: 0.90,
            arm_girth: 0.86,
            torso_width: 0.90,
            torso_depth: 0.92,
            waist_pinch: 0.08,
            hip_flare: 0.0,
            torso_length: torso,
            ponytail: false,
            hair: Some([0.14, 0.18, 0.10]),
            species: RiderSpecies::Goblin,
            helmet: HelmetStyle::VentedRoad,
            hair_style: HairStyle::Short,
            saddle_height: 0.664,
            reach: 0.366,
            stack: 0.515,
            seat_tube: 0.448,
            stem_length: 0.094,
        }
    }

    /// Orc: broad-shouldered powerhouse sprinter with lower tusks.
    fn orc() -> Self {
        let torso = 1.02;
        Self {
            hip_half: 0.098,
            thigh: 0.452,
            shin: 0.446,
            waist_up: 0.108,
            shoulder: [0.194, 0.385 * torso, -0.125],
            head_pivot: [0.0, 0.495 * torso, -0.166],
            upper_arm: 0.330,
            forearm: 0.278,
            ankle: [0.0, 0.102, 0.128],
            eye: [0.0, 0.092, -0.128],
            grip: [0.0, -0.041, -0.122],
            hand: 1.08,
            foot: 1.04,
            head: 1.12,
            leg_girth: 1.14,
            arm_girth: 1.16,
            torso_width: 1.16,
            torso_depth: 1.10,
            waist_pinch: 0.0,
            hip_flare: 0.0,
            torso_length: torso,
            ponytail: false,
            hair: Some([0.08, 0.08, 0.09]),
            species: RiderSpecies::Orc,
            helmet: HelmetStyle::VentedRoad,
            hair_style: HairStyle::Short,
            saddle_height: 0.752,
            reach: 0.398,
            stack: 0.574,
            seat_tube: 0.508,
            stem_length: 0.102,
        }
    }

    /// Alpine Yeti: broad snow-furred mountain climber in a bright orange beanie and scarf.
    fn yeti() -> Self {
        let torso = 1.03;
        Self {
            hip_half: 0.098,
            thigh: 0.456,
            shin: 0.450,
            waist_up: 0.108,
            shoulder: [0.194, 0.385 * torso, -0.125],
            head_pivot: [0.0, 0.495 * torso, -0.166],
            upper_arm: 0.332,
            forearm: 0.280,
            ankle: [0.0, 0.102, 0.128],
            eye: [0.0, 0.092, -0.128],
            grip: [0.0, -0.041, -0.122],
            hand: 1.08,
            foot: 1.04,
            head: 1.12,
            leg_girth: 1.12,
            arm_girth: 1.14,
            torso_width: 1.15,
            torso_depth: 1.12,
            waist_pinch: 0.0,
            hip_flare: 0.0,
            torso_length: torso,
            ponytail: false,
            hair: Some([0.90, 0.93, 0.96]),
            species: RiderSpecies::Yeti,
            helmet: HelmetStyle::Beanie,
            hair_style: HairStyle::None,
            saddle_height: 0.758,
            reach: 0.400,
            stack: 0.580,
            seat_tube: 0.514,
            stem_length: 0.104,
        }
    }

    /// Cyber-Rider: sleek retro-futuristic visored aero rider.
    fn cyber() -> Self {
        Self {
            hip_half: 0.088,
            thigh: 0.446,
            shin: 0.440,
            waist_up: 0.104,
            shoulder: [0.168, 0.385, -0.128],
            head_pivot: [0.0, 0.495, -0.168],
            upper_arm: 0.326,
            forearm: 0.274,
            ankle: [0.0, 0.100, 0.125],
            eye: [0.0, 0.089, -0.125],
            grip: [0.0, -0.039, -0.118],
            hand: 0.98,
            foot: 1.00,
            head: 1.06,
            leg_girth: 0.98,
            arm_girth: 0.96,
            torso_width: 0.98,
            torso_depth: 0.96,
            waist_pinch: 0.04,
            hip_flare: 0.0,
            torso_length: 1.0,
            ponytail: false,
            hair: None,
            species: RiderSpecies::Cyber,
            helmet: HelmetStyle::VisorAero,
            hair_style: HairStyle::None,
            saddle_height: 0.744,
            reach: 0.386,
            stack: 0.556,
            seat_tube: 0.500,
            stem_length: 0.098,
        }
    }
}

/// One rider the player can choose: an id for the settings file, a display
/// name, a build, and a kit.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct RiderPreset {
    /// Stable id stored in settings. Does not change when the display name does.
    pub id: &'static str,
    /// Name shown in the settings menu.
    pub name: &'static str,
    /// Body proportions and bike fit.
    pub build: RiderBuild,
    /// Kit and bike colours.
    pub style: RiderStyle,
}

impl RiderPreset {
    /// Every preset, reference rider first: 5 Tier-1 human riders followed by
    /// 5 Tier-2 unlockable character riders.
    #[must_use]
    pub fn all() -> [RiderPreset; 10] {
        [
            Self::nils(),
            Self::sigrid(),
            Self::henrik(),
            Self::maya(),
            Self::tomas(),
            Self::penguin(),
            Self::goblin(),
            Self::orc(),
            Self::yeti(),
            Self::cyber(),
        ]
    }

    /// The preset with this id, if it is one of [`Self::all`].
    #[must_use]
    pub fn get(id: &str) -> Option<RiderPreset> {
        Self::all().into_iter().find(|preset| preset.id == id)
    }

    /// `true` for the 5 grounded Tier-1 human riders, `false` for the 5 Tier-2
    /// character riders.
    #[must_use]
    pub fn is_classic(&self) -> bool {
        self.build.species == RiderSpecies::Human
    }

    /// The reference rider. Dark kit, the build [`RiderModel::build`](crate::RiderModel::build) uses.
    #[must_use]
    pub fn nils() -> Self {
        Self {
            id: "nils",
            name: "Nils",
            build: RiderBuild::default(),
            style: RiderStyle::default(),
        }
    }

    /// Sigrid: athletic climber/all-rounder.
    #[must_use]
    pub fn sigrid() -> Self {
        Self {
            id: "sigrid",
            name: "Sigrid",
            build: RiderBuild::sigrid(),
            style: sigrid_style(),
        }
    }

    /// Henrik: tall lean climber in a cycling casquette.
    #[must_use]
    pub fn henrik() -> Self {
        Self {
            id: "henrik",
            name: "Henrik",
            build: RiderBuild::henrik(),
            style: henrik_style(),
        }
    }

    /// Maya: compact explosive sprinter in an aero helmet.
    #[must_use]
    pub fn maya() -> Self {
        Self {
            id: "maya",
            name: "Maya",
            build: RiderBuild::maya(),
            style: maya_style(),
        }
    }

    /// Tomas: broad-shouldered puncheur.
    #[must_use]
    pub fn tomas() -> Self {
        Self {
            id: "tomas",
            name: "Tomas",
            build: RiderBuild::tomas(),
            style: tomas_style(),
        }
    }

    /// Emperor Penguin: the chunky determined mascot of Penguin Pass.
    #[must_use]
    pub fn penguin() -> Self {
        Self {
            id: "penguin",
            name: "Emperor Penguin",
            build: RiderBuild::penguin(),
            style: penguin_style(),
        }
    }

    /// Goblin: compact hunched aero climber.
    #[must_use]
    pub fn goblin() -> Self {
        Self {
            id: "goblin",
            name: "Goblin",
            build: RiderBuild::goblin(),
            style: goblin_style(),
        }
    }

    /// Orc: broad-shouldered powerhouse sprinter.
    #[must_use]
    pub fn orc() -> Self {
        Self {
            id: "orc",
            name: "Orc",
            build: RiderBuild::orc(),
            style: orc_style(),
        }
    }

    /// Alpine Yeti: broad snow-furred mountain climber in an orange beanie and scarf.
    #[must_use]
    pub fn yeti() -> Self {
        Self {
            id: "yeti",
            name: "Alpine Yeti",
            build: RiderBuild::yeti(),
            style: yeti_style(),
        }
    }

    /// Cyber-Rider: sleek retro-futuristic visored aero rider.
    #[must_use]
    pub fn cyber() -> Self {
        Self {
            id: "cyber",
            name: "Cyber-Rider",
            build: RiderBuild::cyber(),
            style: cyber_style(),
        }
    }
}

/// Sigrid's kit: sky blue back with snow/sun-yellow chevron and alpine green frame.
fn sigrid_style() -> RiderStyle {
    RiderStyle {
        jersey_primary: [0.239, 0.518, 0.769],
        jersey_secondary: [0.957, 0.973, 1.0],
        jersey_accent: [1.0, 0.820, 0.400],
        bibs: [0.071, 0.125, 0.247],
        helmet: [1.0, 0.820, 0.400],
        shoes: [0.086, 0.243, 0.420],
        socks: [0.957, 0.973, 1.0],
        skin: [0.86, 0.64, 0.50],
        frame: [0.110, 0.420, 0.282],
        bar_tape: [0.071, 0.125, 0.247],
        tyre: [0.06, 0.06, 0.065],
        tyre_wall: [0.78, 0.62, 0.42],
        pattern: KitPattern::Chevron,
    }
}

/// Henrik's kit: warm sage-olive, cream, and terracotta diagonal sash on a brushed copper frame.
fn henrik_style() -> RiderStyle {
    RiderStyle {
        jersey_primary: [0.32, 0.44, 0.30],
        jersey_secondary: [0.94, 0.92, 0.86],
        jersey_accent: [0.84, 0.38, 0.22],
        bibs: [0.12, 0.15, 0.13],
        helmet: [0.32, 0.44, 0.30],
        shoes: [0.84, 0.38, 0.22],
        socks: [0.94, 0.92, 0.86],
        skin: [0.85, 0.65, 0.52],
        frame: [0.72, 0.40, 0.22],
        bar_tape: [0.24, 0.16, 0.12],
        tyre: [0.06, 0.06, 0.065],
        tyre_wall: [0.78, 0.62, 0.42],
        pattern: KitPattern::DiagonalSash,
    }
}

/// Maya's kit: crimson, charcoal, and gold hoops on a pearl-white frame.
fn maya_style() -> RiderStyle {
    RiderStyle {
        jersey_primary: [0.78, 0.14, 0.20],
        jersey_secondary: [0.16, 0.17, 0.20],
        jersey_accent: [0.95, 0.74, 0.20],
        bibs: [0.10, 0.10, 0.12],
        helmet: [0.92, 0.93, 0.95],
        shoes: [0.78, 0.14, 0.20],
        socks: [0.95, 0.95, 0.94],
        skin: [0.54, 0.34, 0.22],
        frame: [0.90, 0.91, 0.93],
        bar_tape: [0.14, 0.14, 0.16],
        tyre: [0.06, 0.06, 0.065],
        tyre_wall: [0.78, 0.62, 0.42],
        pattern: KitPattern::Hoops,
    }
}

/// Tomas's kit: deep alpine teal, sand, and coral band on a titanium-slate frame.
fn tomas_style() -> RiderStyle {
    RiderStyle {
        jersey_primary: [0.08, 0.42, 0.46],
        jersey_secondary: [0.92, 0.87, 0.76],
        jersey_accent: [0.94, 0.40, 0.30],
        bibs: [0.09, 0.12, 0.14],
        helmet: [0.92, 0.87, 0.76],
        shoes: [0.94, 0.40, 0.30],
        socks: [0.92, 0.87, 0.76],
        skin: [0.34, 0.20, 0.13],
        frame: [0.44, 0.48, 0.54],
        bar_tape: [0.10, 0.11, 0.12],
        tyre: [0.06, 0.06, 0.065],
        tyre_wall: [0.78, 0.62, 0.42],
        pattern: KitPattern::ClassicBand,
    }
}

/// Emperor Penguin's kit: dark slate-navy, snow, and warm orange trim, bright orange webbed feet.
fn penguin_style() -> RiderStyle {
    RiderStyle {
        jersey_primary: [0.14, 0.18, 0.28],
        jersey_secondary: [0.95, 0.96, 0.97],
        jersey_accent: [0.98, 0.56, 0.10],
        bibs: [0.09, 0.10, 0.13],
        helmet: [0.16, 0.52, 0.80],
        shoes: [0.96, 0.48, 0.08],
        socks: [0.96, 0.96, 0.95],
        skin: [0.13, 0.14, 0.18],
        frame: [0.10, 0.58, 0.84],
        bar_tape: [0.10, 0.10, 0.12],
        tyre: [0.06, 0.06, 0.065],
        tyre_wall: [0.78, 0.62, 0.42],
        pattern: KitPattern::ClassicBand,
    }
}

/// Goblin's kit: moss-charcoal, ochre, and gold chevron on a dark rust-bronze frame.
fn goblin_style() -> RiderStyle {
    RiderStyle {
        jersey_primary: [0.20, 0.26, 0.18],
        jersey_secondary: [0.84, 0.70, 0.34],
        jersey_accent: [0.95, 0.74, 0.16],
        bibs: [0.11, 0.13, 0.10],
        helmet: [0.76, 0.46, 0.16],
        shoes: [0.64, 0.32, 0.14],
        socks: [0.86, 0.78, 0.56],
        skin: [0.44, 0.56, 0.32],
        frame: [0.50, 0.26, 0.16],
        bar_tape: [0.14, 0.12, 0.10],
        tyre: [0.06, 0.06, 0.065],
        tyre_wall: [0.72, 0.54, 0.34],
        pattern: KitPattern::Chevron,
    }
}

/// Orc's kit: iron-charcoal, bone, and crimson hoops on a dark steel frame.
fn orc_style() -> RiderStyle {
    RiderStyle {
        jersey_primary: [0.22, 0.23, 0.26],
        jersey_secondary: [0.88, 0.85, 0.78],
        jersey_accent: [0.80, 0.16, 0.18],
        bibs: [0.10, 0.10, 0.12],
        helmet: [0.22, 0.23, 0.26],
        shoes: [0.80, 0.16, 0.18],
        socks: [0.88, 0.85, 0.78],
        skin: [0.36, 0.48, 0.30],
        frame: [0.30, 0.33, 0.38],
        bar_tape: [0.12, 0.10, 0.10],
        tyre: [0.06, 0.06, 0.065],
        tyre_wall: [0.12, 0.12, 0.13],
        pattern: KitPattern::Hoops,
    }
}

/// Alpine Yeti's kit: ice-slate, snow, and bright alpine orange chevron & beanie on a glacier-ice frame.
fn yeti_style() -> RiderStyle {
    RiderStyle {
        jersey_primary: [0.24, 0.40, 0.56],
        jersey_secondary: [0.92, 0.95, 0.98],
        jersey_accent: [0.96, 0.44, 0.10],
        bibs: [0.12, 0.18, 0.26],
        helmet: [0.96, 0.44, 0.10],
        shoes: [0.20, 0.36, 0.52],
        socks: [0.92, 0.95, 0.98],
        skin: [0.46, 0.56, 0.68],
        frame: [0.64, 0.84, 0.94],
        bar_tape: [0.96, 0.44, 0.10],
        tyre: [0.06, 0.06, 0.065],
        tyre_wall: [0.78, 0.62, 0.42],
        pattern: KitPattern::Chevron,
    }
}

/// Cyber-Rider's kit: matte dark-indigo skinsuit with crisp cyan and coral diagonal sash.
fn cyber_style() -> RiderStyle {
    RiderStyle {
        jersey_primary: [0.16, 0.14, 0.30],
        jersey_secondary: [0.22, 0.84, 0.92],
        jersey_accent: [0.96, 0.36, 0.44],
        bibs: [0.10, 0.09, 0.20],
        helmet: [0.16, 0.14, 0.30],
        shoes: [0.22, 0.84, 0.92],
        socks: [0.16, 0.14, 0.30],
        skin: [0.78, 0.60, 0.48],
        frame: [0.18, 0.16, 0.36],
        bar_tape: [0.22, 0.84, 0.92],
        tyre: [0.06, 0.06, 0.075],
        tyre_wall: [0.16, 0.15, 0.26],
        pattern: KitPattern::DiagonalSash,
    }
}
