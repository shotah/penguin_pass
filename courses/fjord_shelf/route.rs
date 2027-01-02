//! Road plan: out along the shore, up the Shelf Stair at the head of the fjord,
//! back along the high shelf, and down the glen to the ferry quay.

use pp_ground::TroughLand;

use crate::land::{RAMP, RAMP_TILT};
use crate::road::{Road, Way};

pub struct Planner<'a> {
    pub land: &'a TroughLand,
    pub ways: Vec<Way>,
}

impl Planner<'_> {
    pub fn xz(&mut self, x: f64, z: f64, r: f64, y: Option<f64>, tag: &'static str) {
        self.ways.push(Way { x, z, r, y, tag });
    }
    /// Finds the x on the east bank at `z` where the smooth land reaches `y`.
    pub fn bank_x(&self, z: f64, y: f64, from: f64) -> f64 {
        let mut x = from;
        while x < 3000.0 {
            if f64::from(self.land.shape(x as f32, z as f32)) >= y {
                return x;
            }
            x += 5.0;
        }
        x
    }

    /// Waypoint on the east bank at `z`, on the `y` contour shifted by `dx`.
    pub fn bank(&mut self, z: f64, y: f64, dx: f64, r: f64, tag: &'static str) {
        let along = self.land.frame(0, -100.0, z as f32).along_m;
        let from = f64::from(self.land.pose(0, along).x);
        let mut x = self.bank_x(z, y, from) + dx;
        // Settle toward the real ground so cuts and fills stay modest.
        let miss = |x: f64| {
            let mut sum = 0.0;
            for k in -2..=2 {
                sum += f64::from(self.land.height(x as f32, (z + f64::from(k) * 25.0) as f32)) - y;
            }
            (sum / 5.0).abs()
        };
        let x0 = x;
        let mut best = miss(x0);
        for k in -12..=12 {
            let c = x0 + f64::from(k) * 5.0;
            let m = miss(c) + (c - x0).abs() * 0.12;
            if m < best {
                best = m;
                x = c;
            }
        }
        self.xz(x, z, r, Some(y), tag);
    }

    /// Same, without pinning the height.
    pub fn via(&mut self, z: f64, y: f64, dx: f64, r: f64, tag: &'static str) {
        self.bank(z, y, dx, r, tag);
        self.ways.last_mut().unwrap().y = None;
    }
}

/// Easting of the Shelf Stair ramp at height `y`.
fn ramp_x(y: f64) -> f64 {
    f64::from(RAMP.0) + (y - f64::from(RAMP.2)) / f64::from(RAMP_TILT)
}

pub fn plan(land: &TroughLand) -> Road {
    let mut p = Planner {
        land,
        ways: Vec::new(),
    };
    // Ferry quay.
    let qx = p.bank_x(-1000.0, -2.0, -400.0) + 4.0;
    p.xz(qx + 20.0, -1260.0, 130.0, Some(0.0), "quay_in");
    p.xz(qx, -780.0, 160.0, Some(0.0), "quay_out");
    // Shore farms, weaving between hay meadows.
    p.via(-610.0, 2.0, 70.0, 130.0, "");
    p.via(-430.0, 4.0, 15.0, 140.0, "farms");
    p.bank(-250.0, 7.0, 60.0, 150.0, "beck");
    p.via(-60.0, 10.0, 5.0, 140.0, "");
    p.via(110.0, 13.0, 30.0, 160.0, "brook");
    p.bank(330.0, 17.0, 20.0, 150.0, "");
    p.via(500.0, 20.0, -15.0, 140.0, "cove");
    p.via(660.0, 24.0, 30.0, 150.0, "");
    p.via(800.0, 28.0, 10.0, 220.0, "cascade");
    // Under the narrows cliff.
    p.bank(1040.0, 36.0, 0.0, 220.0, "ledge");
    p.via(1200.0, 42.0, 22.0, 150.0, "");
    p.via(1360.0, 48.0, 0.0, 220.0, "tunnel");
    p.bank(1640.0, 59.0, 0.0, 220.0, "");
    p.via(1800.0, 66.0, 25.0, 150.0, "");
    p.via(1950.0, 72.0, -5.0, 150.0, "");
    p.via(2100.0, 79.0, 10.0, 220.0, "falls");
    p.bank(2380.0, 92.0, 0.0, 220.0, "stair");
    // Shelf Stair: legs across the ramp above the head of the fjord.
    p.xz(ramp_x(104.0) + 10.0, 2640.0, 150.0, None, "");
    p.xz(ramp_x(118.0) - 25.0, 2960.0, 160.0, None, "");
    p.xz(ramp_x(134.0) - 10.0, 3300.0, 160.0, None, "");
    let pin = |p: &mut Planner, y: f64, z: f64, gap: f64, skew: f64, tag| {
        let r = gap * 0.44;
        p.xz(ramp_x(y) - gap * 0.5, z, r, Some(y), tag);
        p.xz(ramp_x(y) + gap * 0.5, z + skew, r, None, "");
    };
    pin(&mut p, 152.0, 3640.0, 96.0, 10.0, "h1");
    p.xz(ramp_x(168.0) + 40.0, 3360.0, 150.0, None, "");
    p.xz(ramp_x(184.0) - 10.0, 3120.0, 160.0, None, "stair_mid");
    p.xz(ramp_x(195.0) - 5.0, 2930.0, 150.0, None, "");
    pin(&mut p, 210.0, 2700.0, 110.0, -20.0, "h2");
    p.xz(ramp_x(228.0) - 5.0, 2950.0, 150.0, None, "");
    p.xz(ramp_x(244.0) + 5.0, 3220.0, 160.0, None, "");
    pin(&mut p, 264.0, 3520.0, 124.0, 20.0, "h3");
    p.xz(ramp_x(284.0) + 5.0, 3260.0, 160.0, None, "");
    p.xz(ramp_x(300.0), 3000.0, 200.0, Some(300.0), "summit");
    // Balcony and high shelf.
    p.xz(ramp_x(302.0) - 40.0, 2780.0, 160.0, Some(302.0), "balcony");
    p.xz(ramp_x(300.0) - 30.0, 2560.0, 160.0, None, "");
    p.xz(1330.0, 2420.0, 160.0, None, "");
    p.bank(2280.0, 292.0, 0.0, 240.0, "viaduct");
    p.via(1960.0, 280.0, 0.0, 240.0, "");
    p.via(1780.0, 272.0, 35.0, 150.0, "");
    p.bank(1600.0, 268.0, 0.0, 220.0, "high_tunnel");
    // Round the nose of the ridge and swing into the corrie.
    p.xz(720.0, 1180.0, 150.0, None, "");
    p.xz(1100.0, 1040.0, 160.0, Some(246.0), "corrie");
    p.xz(1380.0, 1090.0, 130.0, None, "");
    p.xz(1580.0, 1050.0, 90.0, None, "");
    p.xz(1640.0, 860.0, 90.0, Some(228.0), "tarn");
    p.xz(1250.0, 640.0, 180.0, None, "seter");
    p.xz(950.0, 560.0, 150.0, None, "");
    p.xz(650.0, 520.0, 150.0, None, "");
    p.bank(400.0, 202.0, 80.0, 220.0, "brook_hi");
    p.via(80.0, 189.0, 60.0, 220.0, "");
    p.via(-80.0, 181.0, 110.0, 140.0, "");
    p.bank(-300.0, 170.0, 50.0, 150.0, "shelf_farm");
    p.via(-520.0, 159.0, 120.0, 140.0, "");
    p.via(-740.0, 147.0, 60.0, 150.0, "");
    p.bank(-1000.0, 134.0, 120.0, 160.0, "glen_top");
    // Down the north wall of the glen and back along its floor.
    p.xz(900.0, -1260.0, 140.0, None, "");
    p.xz(1150.0, -1400.0, 140.0, Some(112.0), "");
    p.xz(1330.0, -1580.0, 130.0, None, "");
    p.xz(1560.0, -1640.0, 100.0, None, "glen");
    p.xz(1700.0, -1880.0, 90.0, Some(84.0), "glen_bridge");
    p.xz(1520.0, -2030.0, 120.0, None, "");
    p.xz(1330.0, -1985.0, 140.0, None, "");
    p.xz(1140.0, -2030.0, 150.0, Some(48.0), "");
    p.xz(900.0, -1950.0, 160.0, None, "mill");
    p.xz(680.0, -1920.0, 150.0, Some(13.0), "delta");
    p.xz(qx + 150.0, -1760.0, 130.0, Some(1.5), "return");
    p.xz(qx + 60.0, -1520.0, 260.0, Some(0.0), "");
    let mut road = Road::new(p.ways, 80.0);
    road.build_profile();
    road
}
