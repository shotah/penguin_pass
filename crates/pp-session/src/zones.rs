//! Coggan power zones and personalized heart-rate zones for the HUD.

/// Resting, max, and threshold heart rates used to pick a zone method.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct HeartProfile {
    /// Resting heart rate, in beats per minute.
    pub resting_bpm: Option<u8>,
    /// Maximum heart rate, in beats per minute.
    pub max_bpm: Option<u8>,
    /// Lactate-threshold heart rate, in beats per minute.
    pub lthr_bpm: Option<u8>,
}

/// One heart-rate training zone.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct HeartZone {
    /// Zone number, from 1 to 5.
    pub index: u8,
    /// Short name, such as `Recovery` or `VO2 max`.
    pub name: &'static str,
}

/// How heart-rate zone boundaries were derived.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum HeartZoneMethod {
    /// Boundaries are fractions of lactate-threshold heart rate.
    Lthr,
    /// Karvonen heart-rate reserve from resting and max.
    Karvonen,
    /// Percent of maximum heart rate.
    MaxHr,
}

const HR_ZONES: [(u8, &str); 5] = [
    (1, "Recovery"),
    (2, "Aerobic"),
    (3, "Tempo"),
    (4, "Threshold"),
    (5, "VO2 max"),
];

fn lthr_bounds(lthr: u8) -> Option<([u8; 4], u8)> {
    if lthr < 100 {
        return None;
    }
    let t81 = pct_round(lthr, 0.81);
    let t89 = pct_round(lthr, 0.89);
    let t93 = pct_round(lthr, 0.93);
    let t99 = pct_round(lthr, 0.99);
    let t100 = pct_round(lthr, 1.00);
    let upper = [t81.saturating_sub(1), t89, t93, t99];
    Some((upper, t100))
}

fn karvonen_bounds(resting: u8, max: u8) -> Option<[u8; 4]> {
    if max <= resting.saturating_add(20) {
        return None;
    }
    let reserve = f64::from(max - resting);
    Some([
        resting.saturating_add(pct_round_reserve(reserve, 0.60)),
        resting.saturating_add(pct_round_reserve(reserve, 0.70)),
        resting.saturating_add(pct_round_reserve(reserve, 0.80)),
        resting.saturating_add(pct_round_reserve(reserve, 0.90)),
    ])
}

fn max_hr_bounds(max: u8) -> Option<[u8; 4]> {
    if max < 120 {
        return None;
    }
    Some([
        pct_round(max, 0.60),
        pct_round(max, 0.70),
        pct_round(max, 0.80),
        pct_round(max, 0.90),
    ])
}

fn pct_round(base: u8, frac: f64) -> u8 {
    (f64::from(base) * frac).round().clamp(0.0, 255.0) as u8
}

fn pct_round_reserve(reserve: f64, frac: f64) -> u8 {
    (reserve * frac).round().clamp(0.0, 255.0) as u8
}

fn zone_from_upper(bpm: u8, upper: [u8; 4], z5_floor: u8) -> Option<HeartZone> {
    let zone_index: u8 = if bpm >= z5_floor {
        5
    } else if bpm > upper[2] {
        4
    } else if bpm > upper[1] {
        3
    } else if bpm > upper[0] {
        2
    } else {
        1
    };
    let (index, name) = HR_ZONES[usize::from(zone_index.saturating_sub(1))];
    Some(HeartZone { index, name })
}

fn zone_from_fracs(bpm: u8, upper: [u8; 4]) -> Option<HeartZone> {
    let zone_index: u8 = if bpm > upper[3] {
        5
    } else if bpm > upper[2] {
        4
    } else if bpm > upper[1] {
        3
    } else if bpm > upper[0] {
        2
    } else {
        1
    };
    let (index, name) = HR_ZONES[usize::from(zone_index.saturating_sub(1))];
    Some(HeartZone { index, name })
}

/// Zone for `bpm` given a [`HeartProfile`].
///
/// Returns `None` when `bpm` is zero or no method has enough data. Lactate
/// threshold beats Karvonen, which beats a max-heart-rate table.
#[must_use]
pub fn heart_zone(bpm: u8, profile: HeartProfile) -> Option<HeartZone> {
    if bpm == 0 {
        return None;
    }
    if let Some(lthr) = profile.lthr_bpm.filter(|l| *l >= 100)
        && let Some((upper, z5_floor)) = lthr_bounds(lthr)
    {
        return zone_from_upper(bpm, upper, z5_floor);
    }
    if let (Some(resting), Some(max)) = (profile.resting_bpm, profile.max_bpm)
        && let Some(upper) = karvonen_bounds(resting, max)
    {
        return zone_from_fracs(bpm, upper);
    }
    if let Some(max) = profile.max_bpm.filter(|m| *m >= 120)
        && let Some(upper) = max_hr_bounds(max)
    {
        return zone_from_fracs(bpm, upper);
    }
    None
}

/// Upper boundary of zones 1 through 4, and which method produced them.
///
/// The companion dashboard uses these integers to print exact beats-per-minute
/// ranges. Returns `None` when no method is available.
#[must_use]
pub fn heart_zone_bounds(profile: HeartProfile) -> Option<(HeartZoneMethod, [u8; 4])> {
    if let Some(lthr) = profile.lthr_bpm.filter(|l| *l >= 100)
        && let Some((upper, _z5)) = lthr_bounds(lthr)
    {
        return Some((HeartZoneMethod::Lthr, upper));
    }
    if let (Some(resting), Some(max)) = (profile.resting_bpm, profile.max_bpm)
        && let Some(upper) = karvonen_bounds(resting, max)
    {
        return Some((HeartZoneMethod::Karvonen, upper));
    }
    if let Some(max) = profile.max_bpm.filter(|m| *m >= 120)
        && let Some(upper) = max_hr_bounds(max)
    {
        return Some((HeartZoneMethod::MaxHr, upper));
    }
    None
}

/// One training zone.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PowerZone {
    /// Zone number, from 1 to 7.
    pub index: u8,
    /// Short name, such as `Recovery` or `Sprint`.
    pub name: &'static str,
}

/// Zone for `power_w` given a functional threshold power.
///
/// The boundaries are Andrew Coggan's seven levels, as stated in
/// `docs/ui.md`: a power is in the highest zone whose lower bound it
/// exceeds. Z2 starts above 55 % of FTP, Z3 above 75 %, Z4 above 90 %,
/// Z5 above 105 %, Z6 above 120 %, and Z7 above 150 %. An exact boundary
/// stays in the lower zone: 55 % of FTP is still Z1, and 75 % is still Z2.
/// The table's "56 to 75 %" wording is that same rule rounded to whole
/// percents.
///
/// A non-finite power, a negative power, or an FTP of 0 is Z1. Zero watts
/// is Z1; the HUD hides the ladder itself when the rider is coasting.
#[must_use]
pub fn power_zone(power_w: f32, ftp_w: u16) -> PowerZone {
    let ratio = if ftp_w == 0 || !power_w.is_finite() || power_w <= 0.0 {
        0.0
    } else {
        power_w / f32::from(ftp_w)
    };
    const ZONES: [(f32, u8, &str); 7] = [
        (1.50, 7, "Sprint"),
        (1.20, 6, "Anaerobic"),
        (1.05, 5, "VO2 max"),
        (0.90, 4, "Threshold"),
        (0.75, 3, "Tempo"),
        (0.55, 2, "Endurance"),
        (0.0, 1, "Recovery"),
    ];
    for (bound, index, name) in ZONES {
        if ratio > bound {
            return PowerZone { index, name };
        }
    }
    PowerZone {
        index: 1,
        name: "Recovery",
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn heart_zones_lthr_boundaries_and_priority() {
        let profile = HeartProfile {
            resting_bpm: Some(50),
            max_bpm: Some(190),
            lthr_bpm: Some(170),
        };
        let (method, upper) = heart_zone_bounds(profile).expect("lthr bounds");
        assert_eq!(method, HeartZoneMethod::Lthr);
        assert_eq!(upper, [137, 151, 158, 168]);
        assert_eq!(heart_zone(137, profile).unwrap().index, 1);
        assert_eq!(heart_zone(138, profile).unwrap().index, 2);
        assert_eq!(heart_zone(170, profile).unwrap().index, 5);
        assert!(heart_zone(0, profile).is_none());
        // LTHR beats Karvonen.
        assert_eq!(heart_zone_bounds(profile).unwrap().0, HeartZoneMethod::Lthr);
    }

    #[test]
    fn heart_zones_karvonen() {
        let profile = HeartProfile {
            resting_bpm: Some(50),
            max_bpm: Some(190),
            lthr_bpm: None,
        };
        let (method, upper) = heart_zone_bounds(profile).expect("karvonen");
        assert_eq!(method, HeartZoneMethod::Karvonen);
        assert_eq!(upper, [134, 148, 162, 176]);
        assert_eq!(heart_zone(134, profile).unwrap().index, 1);
        assert_eq!(heart_zone(135, profile).unwrap().index, 2);
        assert_eq!(heart_zone(177, profile).unwrap().index, 5);
    }

    #[test]
    fn heart_zones_max_hr_only() {
        let profile = HeartProfile {
            resting_bpm: None,
            max_bpm: Some(180),
            lthr_bpm: None,
        };
        let (method, upper) = heart_zone_bounds(profile).expect("max hr");
        assert_eq!(method, HeartZoneMethod::MaxHr);
        assert_eq!(upper, [108, 126, 144, 162]);
        assert_eq!(heart_zone(163, profile).unwrap().index, 5);
    }

    #[test]
    fn heart_zones_none_without_data() {
        let profile = HeartProfile::default();
        assert!(heart_zone(120, profile).is_none());
        assert!(heart_zone_bounds(profile).is_none());
    }

    #[test]
    fn boundaries_stay_in_the_lower_zone() {
        let ftp = 200_u16;
        let cases = [
            (0.0, 1, "Recovery"),
            (110.0, 1, "Recovery"),
            (111.0, 2, "Endurance"),
            (150.0, 2, "Endurance"),
            (151.0, 3, "Tempo"),
            (180.0, 3, "Tempo"),
            (181.0, 4, "Threshold"),
            (210.0, 4, "Threshold"),
            (211.0, 5, "VO2 max"),
            (240.0, 5, "VO2 max"),
            (241.0, 6, "Anaerobic"),
            (300.0, 6, "Anaerobic"),
            (301.0, 7, "Sprint"),
            (900.0, 7, "Sprint"),
        ];
        for (power, index, name) in cases {
            let zone = power_zone(power, ftp);
            assert_eq!(zone.index, index, "{power} W");
            assert_eq!(zone.name, name, "{power} W");
        }
        assert_eq!(power_zone(f32::NAN, ftp).index, 1);
        assert_eq!(power_zone(-5.0, ftp).index, 1);
        assert_eq!(power_zone(500.0, 0).index, 1);
    }
}
