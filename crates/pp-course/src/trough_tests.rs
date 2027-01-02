use super::*;
use crate::Course;

fn fjord() -> Course {
    include_str!("../../../godot/routes/fjord_shelf/route.json")
        .parse()
        .expect("fjord shelf route")
}

#[test]
fn shipped_trough_round_trips_and_survives_reversal() {
    let course = fjord();
    let trough = course.trough().expect("trough");
    trough.validate().expect("valid trough");
    let text = serde_json::to_string(trough).expect("serialize");
    let back: Trough = serde_json::from_str(&text).expect("parse");
    assert_eq!(&back, trough);
    assert_eq!(course.reversed().trough(), Some(trough));
    assert!(Course::penguin_pass().trough().is_none());
}

#[test]
fn validation_rejects_broken_troughs() {
    let good = fjord().trough().expect("trough").clone();
    let broken = |edit: fn(&mut Trough)| {
        let mut t = good.clone();
        edit(&mut t);
        assert!(t.validate().is_err());
    };
    broken(|t| t.channels.clear());
    broken(|t| t.channels[0].stations.truncate(1));
    broken(|t| t.channels[0].stations[0].half_width_m = 0.0);
    broken(|t| t.channels[0].stations[0].left.rim_m = -1.0);
    broken(|t| t.peaks[0].radius_m = f32::NAN);
    broken(|t| t.terraces[0].blend_m = 0.0);
    broken(|t| t.meadows[0].radius_m = -5.0);
    broken(|t| t.props[0].id.clear());
    broken(|t| t.props[0].scale = 0.0);
}
