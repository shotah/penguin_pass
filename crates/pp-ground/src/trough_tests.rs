use pp_course::TroughChannel;

use super::*;

fn straight_fjord() -> Trough {
    let wall = TroughWall {
        apron_m: 100.0,
        apron_rise_m: 30.0,
        run_m: 400.0,
        rim_m: 600.0,
        shelf_m: 0.0,
        shelf_rise_m: 0.0,
    };
    let station = |z: f32| TroughStation {
        x: 0.0,
        z,
        half_width_m: 300.0,
        floor_m: -50.0,
        left: wall,
        right: wall,
    };
    Trough {
        seed: 3,
        channels: vec![TroughChannel {
            stations: vec![station(-3000.0), station(0.0), station(3000.0)],
        }],
        peaks: Vec::new(),
        terraces: Vec::new(),
        glaciers: Vec::new(),
        meadows: Vec::new(),
        props: Vec::new(),
    }
}

#[test]
fn channel_is_drowned_between_high_walls() {
    let land = TroughLand::new(&straight_fjord(), 10.0);
    assert!(land.height(0.0, 0.0) < -20.0);
    for x in [-1000.0, 1000.0] {
        assert!(land.height(x, 0.0) > 400.0, "wall at {x}");
    }
    assert!((land.channel_length(0) - 6000.0).abs() < 1.0);
}

#[test]
fn frames_and_poses_agree() {
    let land = TroughLand::new(&straight_fjord(), 0.0);
    let pose = land.pose(0, 2000.0);
    let (x, z) = pose.at(150.0);
    let frame = land.frame(0, x, z);
    assert!((frame.along_m - 2000.0).abs() < 1.0);
    assert!((frame.offset_m - 150.0).abs() < 1.0);
}

#[test]
fn terraces_level_and_fill() {
    let mut spec = straight_fjord();
    let terrace = TroughTerrace {
        x: 0.0,
        z: 0.0,
        half_length_m: 100.0,
        half_width_m: 100.0,
        heading_deg: 0.0,
        top_m: 5.0,
        blend_m: 20.0,
        tilt: 0.0,
        fill_only: false,
    };
    spec.terraces.push(terrace);
    spec.terraces.push(TroughTerrace {
        x: 1500.0,
        fill_only: true,
        ..terrace
    });
    let land = TroughLand::new(&spec, 0.0);
    assert!((land.height(20.0, 20.0) - 5.0).abs() < 1.0e-3);
    assert!(land.shape(1500.0, 0.0) > 400.0, "fill must not cut");
}

#[test]
fn meadows_clear_the_forest() {
    let mut spec = straight_fjord();
    let open = TroughLand::new(&spec, 0.0);
    let (x, z) = (0..400)
        .map(|i| (1200.0 + (i % 20) as f32 * 50.0, (i / 20) as f32 * 50.0))
        .find(|&(x, z)| open.forest(x, z, 100.0, 0.1, 560.0) > 0.5)
        .expect("some forest");
    spec.meadows.push(TroughArea {
        x,
        z,
        radius_m: 80.0,
    });
    let mut cleared = open;
    cleared.set_dressing(&spec);
    assert_eq!(cleared.forest(x, z, 100.0, 0.1, 560.0), 0.0);
}
