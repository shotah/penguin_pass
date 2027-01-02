//! The fjord itself: a winding main channel from the open sea to a headwall,
//! a side glen behind the ferry village, and hanging valleys.

use pp_course::{
    Trough, TroughArea, TroughChannel, TroughPeak, TroughStation, TroughTerrace, TroughWall,
};

pub const WATER_Y: f32 = -3.0;
/// Centre and height of the Shelf Stair ramp.
pub const RAMP: (f32, f32, f32) = (1180.0, 3150.0, 205.0);
pub const RAMP_TILT: f32 = 0.32;

pub fn wall(apron_m: f32, apron_rise_m: f32, run_m: f32, rim_m: f32) -> TroughWall {
    TroughWall {
        apron_m,
        apron_rise_m,
        run_m,
        rim_m,
        shelf_m: 0.0,
        shelf_rise_m: 0.0,
    }
}

pub fn shelved(mut w: TroughWall, shelf_m: f32, shelf_rise_m: f32) -> TroughWall {
    w.shelf_m = shelf_m;
    w.shelf_rise_m = shelf_rise_m;
    w
}

fn st(
    x: f32,
    z: f32,
    half_width_m: f32,
    floor_m: f32,
    left: TroughWall,
    right: TroughWall,
) -> TroughStation {
    TroughStation {
        x,
        z,
        half_width_m,
        floor_m,
        left,
        right,
    }
}

fn both(x: f32, z: f32, hw: f32, floor: f32, w: TroughWall) -> TroughStation {
    st(x, z, hw, floor, w, w)
}

fn peak(x: f32, z: f32, radius_m: f32, top_m: f32) -> TroughPeak {
    TroughPeak {
        x,
        z,
        radius_m,
        top_m,
    }
}

pub fn area(x: f32, z: f32, radius_m: f32) -> TroughArea {
    TroughArea { x, z, radius_m }
}

/// Levels the quay on the landward side of the road and dredges a harbour beside it.
/// Also lays the glen delta and the summit lay-by.
pub fn harbour(trough: &mut Trough, road: &crate::road::Road) {
    // Silt from the glen river fills the bight behind the return road.
    let (qx, _, _) = road.pose(0.0);
    let mut delta = terrace(qx as f32 + 260.0, -1620.0, 330.0, 200.0, 106.0, -0.8, 70.0);
    delta.fill_only = true;
    trough.terraces.push(delta);
    // A lay-by at road level for the summit café.
    let s = road.tag("summit") + 40.0;
    let (x, z) = road.side(s, 24.0);
    let heading = road.pose(s).2.to_degrees() as f32;
    trough.terraces.push(terrace(
        x as f32,
        z as f32,
        50.0,
        22.0,
        heading,
        road.y(s) as f32,
        45.0,
    ));
    let s = 130.0;
    let heading = road.pose(s).2.to_degrees() as f32;
    let mut put = |off: f64, half: f32, width: f32, top: f32, blend: f32| {
        let (x, z) = road.side(s, off);
        trough.terraces.push(terrace(
            x as f32, z as f32, half, width, heading, top, blend,
        ));
    };
    put(-60.0, 250.0, 72.0, -0.3, 160.0);
    put(214.0, 230.0, 200.0, WATER_Y - 40.0, 8.0);
    // Square off the ends so the quay runs the full length of the village.
    put(64.0, 245.0, 50.0, WATER_Y - 40.0, 8.0);
}

pub fn terrace(
    x: f32,
    z: f32,
    hl: f32,
    hw: f32,
    heading_deg: f32,
    top: f32,
    blend: f32,
) -> TroughTerrace {
    TroughTerrace {
        x,
        z,
        half_length_m: hl,
        half_width_m: hw,
        heading_deg,
        top_m: top - WATER_Y,
        blend_m: blend,
        tilt: 0.0,
        fill_only: false,
    }
}

/// The main channel runs inland toward +Z. Its left bank (+X) carries the road.
pub fn trough() -> Trough {
    // Roadless far shore: sheer walls straight out of the water.
    let far = |rim: f32| wall(50.0, 30.0, 430.0, rim);
    let far_soft = |rim: f32| wall(200.0, 90.0, 520.0, rim);
    let outer = |rim: f32| wall(120.0, 50.0, 520.0, rim);

    let main = vec![
        both(
            -4200.0,
            -12500.0,
            2000.0,
            -60.0,
            wall(200.0, 20.0, 700.0, 160.0),
        ),
        both(-3000.0, -10200.0, 900.0, -60.0, outer(320.0)),
        st(
            -1000.0,
            -8800.0,
            620.0,
            -60.0,
            outer(460.0),
            far_soft(520.0),
        ),
        st(1300.0, -7400.0, 500.0, -60.0, far(600.0), far_soft(640.0)),
        st(1900.0, -5400.0, 430.0, -60.0, far_soft(680.0), far(720.0)),
        st(1100.0, -3700.0, 400.0, -60.0, far(740.0), far(760.0)),
        st(200.0, -2500.0, 400.0, -60.0, far_soft(740.0), far(780.0)),
        st(
            -180.0,
            -1600.0,
            420.0,
            -60.0,
            shelved(wall(300.0, 70.0, 640.0, 720.0), 220.0, 120.0),
            far(800.0),
        ),
        // Farm flats below a broad shelf.
        st(
            -260.0,
            -700.0,
            430.0,
            -60.0,
            shelved(wall(300.0, 45.0, 600.0, 760.0), 320.0, 150.0),
            far_soft(820.0),
        ),
        // A headland pushes the shore west.
        st(
            -480.0,
            250.0,
            360.0,
            -60.0,
            shelved(wall(220.0, 45.0, 600.0, 800.0), 360.0, 190.0),
            far(860.0),
        ),
        // Narrows: the low road clings under the cliff.
        st(
            -160.0,
            1250.0,
            310.0,
            -60.0,
            shelved(wall(90.0, 45.0, 560.0, 840.0), 220.0, 240.0),
            far(900.0),
        ),
        st(
            180.0,
            2100.0,
            340.0,
            -60.0,
            shelved(wall(140.0, 70.0, 600.0, 820.0), 240.0, 285.0),
            far(940.0),
        ),
        st(
            260.0,
            2900.0,
            380.0,
            -60.0,
            shelved(wall(300.0, 120.0, 900.0, 760.0), 500.0, 300.0),
            far(960.0),
        ),
        // The head swings west and closes in a steep amphitheatre.
        st(
            -80.0,
            3650.0,
            330.0,
            -50.0,
            wall(500.0, 260.0, 650.0, 860.0),
            wall(120.0, 70.0, 460.0, 1000.0),
        ),
    ];

    // Hanging valley above the headwall.
    let head = vec![
        both(-520.0, 4250.0, 90.0, 480.0, wall(140.0, 60.0, 420.0, 380.0)),
        both(
            -800.0,
            4900.0,
            160.0,
            560.0,
            wall(200.0, 80.0, 450.0, 380.0),
        ),
        both(
            -800.0,
            5800.0,
            220.0,
            680.0,
            wall(240.0, 90.0, 480.0, 340.0),
        ),
        both(
            -500.0,
            6800.0,
            260.0,
            860.0,
            wall(300.0, 100.0, 500.0, 280.0),
        ),
    ];

    // Side glen climbing inland behind the village.
    let glen_w = wall(380.0, 110.0, 480.0, 560.0);
    let glen = vec![
        both(0.0, -1650.0, 200.0, -10.0, glen_w),
        both(400.0, -1730.0, 190.0, 4.0, glen_w),
        both(1000.0, -1850.0, 170.0, 30.0, glen_w),
        both(1600.0, -1880.0, 160.0, 78.0, glen_w),
        both(2200.0, -1780.0, 130.0, 150.0, glen_w),
        both(3000.0, -1400.0, 110.0, 340.0, glen_w),
    ];

    // Hanging corrie on the east side that the high road swings into.
    let corrie_w = wall(200.0, 70.0, 420.0, 480.0);
    let corrie = vec![
        both(600.0, 700.0, 120.0, 190.0, corrie_w),
        both(1200.0, 800.0, 170.0, 215.0, corrie_w),
        both(1800.0, 1000.0, 200.0, 250.0, corrie_w),
        both(2500.0, 1300.0, 180.0, 360.0, corrie_w),
    ];

    // A side arm opening off the far shore.
    let arm = vec![
        both(1500.0, -4500.0, 280.0, -50.0, far(700.0)),
        both(-200.0, -4800.0, 280.0, -50.0, far(720.0)),
        both(-2200.0, -4600.0, 260.0, -50.0, far(740.0)),
        both(-3800.0, -3600.0, 240.0, -50.0, far(740.0)),
        both(-5000.0, -2000.0, 200.0, -30.0, far(740.0)),
    ];

    // Hanging valleys above the far shore feed the great falls.
    let hang_w = wall(130.0, 60.0, 420.0, 380.0);
    let hang = vec![
        both(-450.0, 1900.0, 80.0, 420.0, hang_w),
        both(-1100.0, 2000.0, 130.0, 500.0, hang_w),
        both(-1900.0, 2350.0, 170.0, 620.0, hang_w),
        both(-2600.0, 2900.0, 200.0, 820.0, hang_w),
    ];
    let hang2 = vec![
        both(-900.0, -500.0, 70.0, 380.0, hang_w),
        both(-1500.0, -600.0, 120.0, 460.0, hang_w),
        both(-2300.0, -400.0, 160.0, 680.0, hang_w),
    ];

    let channels = [main, glen, head, corrie, arm, hang, hang2]
        .into_iter()
        .map(|stations| TroughChannel { stations })
        .collect();

    // The Shelf Stair climbs this ramp on the flank of the head.
    let mut ramp = terrace(RAMP.0, RAMP.1, 560.0, 400.0, 90.0, RAMP.2, 600.0);
    // Heading +Z: right is -X, so a negative tilt rises toward +X.
    ramp.tilt = -RAMP_TILT;

    Trough {
        seed: 41,
        channels,
        peaks: vec![
            peak(-2300.0, 800.0, 1200.0, 1400.0),
            peak(-1700.0, 3900.0, 1000.0, 1500.0),
            peak(900.0, 6400.0, 1300.0, 1600.0),
            peak(-2200.0, 6200.0, 1300.0, 1550.0),
            peak(3400.0, 4600.0, 1200.0, 1450.0),
            peak(3200.0, 200.0, 1200.0, 1350.0),
            peak(-2000.0, -2700.0, 1000.0, 1300.0),
            peak(3400.0, -3600.0, 1100.0, 1300.0),
            peak(-300.0, -6600.0, 1200.0, 1250.0),
            peak(4200.0, -7000.0, 1400.0, 1150.0),
            peak(3800.0, 2600.0, 900.0, 1350.0),
            // Skerries.
            peak(-330.0, -1000.0, 100.0, 12.0),
            peak(-250.0, -1150.0, 55.0, 5.0),
            peak(-420.0, 300.0, 70.0, 8.0),
            peak(500.0, -2900.0, 170.0, 34.0),
            peak(680.0, -3100.0, 80.0, 9.0),
        ],
        terraces: vec![ramp],
        glaciers: vec![
            area(-3200.0, 3400.0, 1000.0),
            area(-400.0, 7300.0, 1100.0),
            area(-3400.0, 0.0, 700.0),
        ],
        meadows: Vec::new(),
        props: Vec::new(),
    }
}
