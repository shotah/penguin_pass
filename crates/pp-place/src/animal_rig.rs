//! Skeleton of a pasture animal: joint positions, leg solving, and bone turns.
//!
//! `tools/models/pp_animals_base.py` writes `animal_rigs.json` whenever it
//! exports an animal, so reshaping a model needs no hand-copied numbers here.

use std::collections::HashMap;
use std::sync::OnceLock;

use crate::animals::{AnimalPose, AnimalSpecies};

/// Bone names shared by every animal model, parents before children.
pub const ANIMAL_BONES: [&str; 23] = [
    "Body", "Belly", "Neck", "Neck2", "Head", "Jaw", "EarL", "EarR", "Tail", "Tail2", "Tail3",
    "LegFL", "ShinFL", "HoofFL", "LegFR", "ShinFR", "HoofFR", "LegBL", "ShinBL", "HoofBL", "LegBR",
    "ShinBR", "HoofBR",
];

/// Share of each hoof's travel that the hip slides along with it.
const HIP_GLIDE: f32 = 0.4;

/// One joint seen from the side: `[forward_m, up_m]`.
type Joint = [f32; 2];

#[derive(Clone, Copy, Debug, serde::Deserialize)]
struct LegRig {
    hip: Joint,
    knee: Joint,
    ankle: Joint,
}

/// Joints and grazing pose of one animal model.
#[derive(Clone, Copy, Debug, serde::Deserialize)]
pub(crate) struct AnimalRig {
    body: Joint,
    front: LegRig,
    back: LegRig,
    graze_neck_rad: f32,
    neck_split: f32,
    graze_head_rad: f32,
    graze_dip_rad: f32,
    graze_drop_m: f32,
}

fn rigs() -> &'static HashMap<String, AnimalRig> {
    static RIGS: OnceLock<HashMap<String, AnimalRig>> = OnceLock::new();
    RIGS.get_or_init(|| {
        serde_json::from_str(include_str!("../animal_rigs.json")).expect("animal_rigs.json")
    })
}

/// Turn of one bone away from its rest pose, relative to its parent.
///
/// Applied in Y-X-Z order in the animal's own axes.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct BoneTurn {
    /// Around **+X**. Positive lifts the nose and swings a hoof forward.
    pub pitch_rad: f32,
    /// Around **+Y**. Positive turns left.
    pub yaw_rad: f32,
    /// Around **+Z**. Positive lifts the right side.
    pub roll_rad: f32,
    /// Forward slide of the joint in metres.
    pub shift_m: f32,
}

const fn turn(pitch_rad: f32, yaw_rad: f32, roll_rad: f32) -> BoneTurn {
    BoneTurn {
        pitch_rad,
        yaw_rad,
        roll_rad,
        shift_m: 0.0,
    }
}

/// Solved angles of one leg.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct LegPose {
    /// Upper leg pitch relative to the body.
    pub hip_rad: f32,
    /// Lower leg pitch relative to the upper leg.
    pub knee_rad: f32,
    /// Hoof pitch relative to the lower leg.
    pub hoof_rad: f32,
    /// Forward slide of the hip in metres.
    pub shift_m: f32,
}

/// Angle of a side-view vector, zero pointing down and positive forward.
fn hang(v: Joint) -> f32 {
    v[0].atan2(-v[1])
}

fn sub(a: Joint, b: Joint) -> Joint {
    [a[0] - b[0], a[1] - b[1]]
}

fn len(v: Joint) -> f32 {
    v[0].hypot(v[1])
}

impl LegRig {
    /// Solve for a hoof `fwd_m` ahead of and `up_m` above its rest spot.
    fn solve(&self, goal: Joint, shift_m: f32, dip_rad: f32, fold_rad: f32, bend: f32) -> LegPose {
        let hip = [self.hip[0] + shift_m, self.hip[1]];
        let (upper, lower) = (sub(self.knee, self.hip), sub(self.ankle, self.knee));
        let (l1, l2) = (len(upper), len(lower));
        let reach = sub(goal, hip);
        let rest = len(sub(self.ankle, self.hip));
        let d = len(reach).clamp(0.3 * (l1 + l2), ((l1 + l2) * 0.9995).max(rest));
        let cos = ((l1 * l1 + d * d - l2 * l2) / (2.0 * l1 * d)).clamp(-1.0, 1.0);
        let a1 = hang(reach) + bend * cos.acos();
        let knee = [hip[0] + l1 * a1.sin(), hip[1] - l1 * a1.cos()];
        let r1 = a1 - hang(upper);
        let r2 = hang(sub(goal, knee)) - hang(lower);
        LegPose {
            hip_rad: r1,
            knee_rad: r2 - r1,
            hoof_rad: -r2 - dip_rad - fold_rad,
            shift_m,
        }
    }
}

impl AnimalRig {
    pub(crate) fn of(species: AnimalSpecies) -> &'static Self {
        &rigs()[species.manifest_id()]
    }

    /// Height of the body joint, a measure of the animal's size.
    pub(crate) fn size_m(&self) -> f32 {
        self.body[1]
    }

    /// Total downward bend of neck and head while grazing.
    pub(crate) fn graze_pitch_rad(&self) -> f32 {
        self.graze_head_rad
    }

    /// Body lean and sink for `graze` in `0..=1`.
    pub(crate) fn graze_dip(&self, graze: f32) -> (f32, f32) {
        (self.graze_dip_rad * graze, self.graze_drop_m * graze)
    }

    /// Place hoof `leg` (FL, FR, BL, BR) relative to its rest spot.
    pub(crate) fn leg(
        &self,
        leg: usize,
        step: [f32; 3],
        body_pitch_rad: f32,
        body_bob_m: f32,
    ) -> LegPose {
        let (rig, bend) = if leg < 2 {
            (&self.front, 1.0)
        } else {
            (&self.back, -1.0)
        };
        let [fwd, up, fold] = step;
        // Undo the body's lean and bob so the hoof stays put on the ground.
        let rel = sub(
            [rig.ankle[0] + fwd, rig.ankle[1] + up - body_bob_m],
            self.body,
        );
        let (s, c) = (-body_pitch_rad).sin_cos();
        let goal = [
            self.body[0] + rel[0] * c - rel[1] * s,
            self.body[1] + rel[0] * s + rel[1] * c,
        ];
        rig.solve(goal, fwd * HIP_GLIDE, body_pitch_rad, fold, bend)
    }
}

impl AnimalPose {
    /// Turn of every bone in [`ANIMAL_BONES`].
    #[must_use]
    pub fn bone_turns(&self) -> [BoneTurn; ANIMAL_BONES.len()] {
        let rig = AnimalRig::of(self.species);
        let mut out = [BoneTurn::default(); ANIMAL_BONES.len()];
        out[0] = turn(self.body_pitch_rad, 0.0, self.body_roll_rad);

        // `head_pitch_rad` is where the head ends up; the neck carries most of it.
        let carried = self.head_pitch_rad - self.body_pitch_rad;
        let nod = carried * 0.6;
        let bend = rig.graze_neck_rad * self.graze - nod;
        let base = bend * rig.neck_split;
        let yaw = self.head_yaw_rad;
        out[2] = turn(-base, yaw * 0.35, 0.0);
        out[3] = turn(base - bend, yaw * 0.35, 0.0);
        out[4] = turn(carried + bend, yaw * 0.3, self.head_roll_rad);
        out[5] = turn(-self.chew_rad.abs() * 0.6, self.chew_rad, 0.0);
        let [left, right] = self.ear_flick_rad;
        out[6] = turn(0.0, left, -left * 0.6);
        out[7] = turn(0.0, -right, right * 0.6);

        for (i, swish) in self.tail_swish_rad.iter().enumerate() {
            let pitch = if i == 0 { self.tail_pitch_rad } else { 0.0 };
            out[8 + i] = turn(pitch, self.tail_yaw_rad, *swish);
        }
        for (i, leg) in self.legs.iter().enumerate() {
            out[11 + i * 3] = BoneTurn {
                shift_m: leg.shift_m,
                ..turn(leg.hip_rad, 0.0, 0.0)
            };
            out[12 + i * 3] = turn(leg.knee_rad, 0.0, 0.0);
            out[13 + i * 3] = turn(leg.hoof_rad, 0.0, 0.0);
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const ALL: [AnimalSpecies; 4] = [
        AnimalSpecies::CowHolstein,
        AnimalSpecies::CowBrown,
        AnimalSpecies::Sheep,
        AnimalSpecies::Pig,
    ];

    #[test]
    fn rest_pose_leaves_legs_unturned() {
        for s in ALL {
            for leg in 0..4 {
                let p = AnimalRig::of(s).leg(leg, [0.0; 3], 0.0, 0.0);
                assert!(
                    p.hip_rad.abs() < 1e-2 && p.knee_rad.abs() < 1e-2,
                    "{s:?} {p:?}"
                );
            }
        }
    }

    #[test]
    fn solved_hoof_lands_on_its_target() {
        for s in ALL {
            let rig = AnimalRig::of(s);
            let k = rig.size_m();
            for leg in [0, 2] {
                let l = if leg < 2 { rig.front } else { rig.back };
                let (fwd, up, dip, bob) = (0.1 * k, 0.08 * k, -0.04, -0.01 * k);
                let p = rig.leg(leg, [fwd, up, 0.0], dip, bob);
                let rot = |v: Joint, a: f32| {
                    [
                        v[0] * a.cos() - v[1] * a.sin(),
                        v[0] * a.sin() + v[1] * a.cos(),
                    ]
                };
                let u = rot(sub(l.knee, l.hip), p.hip_rad);
                let w = rot(sub(l.ankle, l.knee), p.hip_rad + p.knee_rad);
                let local = [l.hip[0] + p.shift_m + u[0] + w[0], l.hip[1] + u[1] + w[1]];
                let world = rot(sub(local, rig.body), dip);
                let got = [rig.body[0] + world[0], rig.body[1] + world[1] + bob];
                let miss = len(sub(got, [l.ankle[0] + fwd, l.ankle[1] + up]));
                assert!(miss < 0.005, "{s:?} leg {leg} missed by {miss}");
            }
        }
    }

    #[test]
    fn every_model_has_the_shared_bones_and_matching_joints() {
        for s in ALL {
            let path = format!(
                "{}/../../godot/assets/penguin-pass/models/{}.gltf",
                env!("CARGO_MANIFEST_DIR"),
                s.manifest_id()
            );
            let doc: serde_json::Value =
                serde_json::from_str(&std::fs::read_to_string(path).expect("model")).expect("gltf");
            let nodes = doc["nodes"].as_array().expect("nodes");
            let find = |name: &str| {
                nodes
                    .iter()
                    .find(|n| n["name"] == name)
                    .unwrap_or_else(|| panic!("{s:?} lacks bone {name}"))
            };
            for b in ANIMAL_BONES {
                find(b);
            }
            let body = find("Body")["translation"].as_array().expect("translation");
            let up = body[1].as_f64().expect("y") as f32;
            assert!((up - AnimalRig::of(s).size_m()).abs() < 1e-3);
        }
    }
}
