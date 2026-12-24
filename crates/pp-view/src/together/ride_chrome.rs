use crate::format::{MISSING, format_power_w};
use pp_session::TogetherResult;

use super::types::{
    HumanNameTag, NearbyInput, NearbyLine, NetNotice, RaceResultEntry, RosterGapLine, Row,
};

/// Wrapped gap, in metres, that still counts as nearby on the HUD card.
pub const NEARBY_WINDOW_M: f64 = 1_500.0;
/// Most other riders the HUD card keeps after the nearby window.
pub const NEARBY_CAP: usize = 8;

/// Other riders within [`NEARBY_WINDOW_M`], capped at [`NEARBY_CAP`].
///
/// Each remote distance shifts by whole laps until it is as close as it can
/// be to `own_distance_m`. A lap that is not finite, or not positive, skips
/// that shift. Ahead means the adjusted distance is greater. A rider who
/// lands on the same metre is left out. A wrapped absolute gap greater than
/// [`NEARBY_WINDOW_M`] is left out. Stale riders stay in the list. When more
/// than [`NEARBY_CAP`] riders are inside the window, the ones with the
/// smallest absolute gap stay. Ties keep the earlier input. The kept riders
/// sort by signed gap descending, so the furthest ahead is first and the
/// furthest behind is last.
#[must_use]
pub fn nearby(own_distance_m: f64, lap_m: f64, riders: &[NearbyInput]) -> Vec<NearbyLine> {
    let mut kept: Vec<(usize, f64)> = Vec::new();
    for (index, rider) in riders.iter().enumerate() {
        let Some(distance) = align_distance(own_distance_m, rider.distance_m, lap_m) else {
            continue;
        };
        let delta = distance - own_distance_m;
        if delta == 0.0 {
            continue;
        }
        if delta.abs() > NEARBY_WINDOW_M {
            continue;
        }
        kept.push((index, delta));
    }
    if kept.len() > NEARBY_CAP {
        kept.sort_by(|left, right| {
            left.1
                .abs()
                .partial_cmp(&right.1.abs())
                .unwrap_or(std::cmp::Ordering::Equal)
                .then_with(|| left.0.cmp(&right.0))
        });
        kept.truncate(NEARBY_CAP);
    }
    kept.sort_by(|left, right| {
        right
            .1
            .partial_cmp(&left.1)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| left.0.cmp(&right.0))
    });
    kept.into_iter()
        .map(|(index, delta)| nearby_line(index, &riders[index], delta > 0.0, delta.abs()))
        .collect()
}

/// Right-aligned riders pill/card on the 1280×800 HUD (design frame).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct GroupRideHudLayout {
    /// Right edge of the card, aligned with the Menu chip margin.
    pub right_x: f32,
    /// Top of the card when stacked under the Menu chip.
    pub min_y: f32,
    /// Minimum card width.
    pub min_card_w: f32,
    /// Maximum card width.
    pub max_card_w: f32,
    /// Horizontal padding inside the card.
    pub pad_x: f32,
    /// Gap between the header label and detail columns.
    pub column_gap: f32,
    /// Card height when there are no neighbour rows.
    pub pill_h: f32,
    /// Header band height when neighbour rows are shown.
    pub header_h: f32,
    /// Padding between the header and the first row.
    pub rows_top_pad: f32,
    /// Height of one neighbour row.
    pub row_h: f32,
    /// Padding below the last neighbour row.
    pub rows_bottom_pad: f32,
    /// Text size for the chip and neighbour rows.
    pub font_size: f32,
}

impl GroupRideHudLayout {
    /// Total card height for the given neighbour count.
    #[must_use]
    pub const fn height(&self, neighbour_count: usize) -> f32 {
        if neighbour_count == 0 {
            self.pill_h
        } else {
            self.header_h
                + self.rows_top_pad
                + self.row_h * neighbour_count as f32
                + self.rows_bottom_pad
        }
    }

    /// Baseline for the riders chip header, centred in the pill or header band.
    #[must_use]
    pub fn header_baseline_y(&self, top_y: f32, has_neighbours: bool) -> f32 {
        let band = if has_neighbours {
            self.header_h
        } else {
            self.pill_h
        };
        top_y + band * 0.5 + self.font_size * 0.35
    }

    /// Y of the divider between the header and neighbour rows.
    #[must_use]
    pub fn divider_y(&self, top_y: f32) -> f32 {
        top_y + self.header_h
    }

    /// Baseline for neighbour row `index`.
    #[must_use]
    pub fn row_baseline_y(&self, top_y: f32, index: usize) -> f32 {
        top_y
            + self.header_h
            + self.rows_top_pad
            + self.row_h * index as f32
            + self.row_h * 0.5
            + self.font_size * 0.35
    }
}

/// Layout for [`GroupRideHud`].
pub const GROUP_RIDE_HUD_LAYOUT: GroupRideHudLayout = GroupRideHudLayout {
    right_x: 1248.0,
    min_y: 76.0,
    min_card_w: 196.0,
    max_card_w: 280.0,
    pad_x: 14.0,
    column_gap: 16.0,
    pill_h: 36.0,
    header_h: 34.0,
    rows_top_pad: 4.0,
    row_h: 28.0,
    rows_bottom_pad: 8.0,
    font_size: 18.0,
};

/// One remote rider for HUD gap math (human or bot).
#[derive(Clone, Debug, PartialEq)]
pub struct PeerSample {
    /// Display name.
    pub name: String,
    /// Odometer on that rider's course, in metres.
    pub distance_m: f64,
    /// The network sample is old.
    pub stale: bool,
    /// Current watts when known.
    pub power_w: Option<f32>,
    /// Computer rider rather than a networked human.
    pub bot: bool,
}

/// One formatted neighbour row for the multiplayer HUD card.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct GroupNeighbour {
    /// Rider display name.
    pub name: String,
    /// Formatted signed gap (`+12 m`, `−8 m`, `+1.2 km`, or `—`). Bot rows may
    /// append `  {watts} W`. The You row stores current watts here.
    pub gap: String,
    /// The network sample is old; paint dimmed.
    pub stale: bool,
}

/// Riders chip and neighbour rows for one HUD frame.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct GroupRideHud {
    /// Chip label. Empty hides the chip.
    pub chip_label: String,
    /// Chip detail, usually a count.
    pub chip_detail: String,
    /// Neighbour rows for drawing, including You when the card is open.
    pub neighbours: Vec<GroupNeighbour>,
}

/// Map smoothed peers into [`NearbyInput`].
#[must_use]
pub fn peer_nearby_inputs(peers: &[PeerSample]) -> Vec<NearbyInput> {
    peers
        .iter()
        .map(|peer| NearbyInput {
            name: peer.name.clone(),
            distance_m: peer.distance_m,
            stale: peer.stale,
        })
        .collect()
}

/// Signed gaps for the pause rider list.
#[must_use]
pub fn roster_gap_lines(
    own_distance_m: f64,
    lap_m: f64,
    peers: &[PeerSample],
) -> Vec<RosterGapLine> {
    peer_nearby_inputs(peers)
        .iter()
        .filter_map(|peer| {
            let remote = align_distance(own_distance_m, peer.distance_m, lap_m)?;
            Some(RosterGapLine {
                name: peer.name.clone(),
                gap_m: remote - own_distance_m,
                stale: peer.stale,
            })
        })
        .collect()
}

/// Riders chip and nearby neighbour rows, with You in the middle.
///
/// The chip is hidden only when the room is closed and there are no peers.
/// With bots but no room, the chip shows [`riders_chip`] with `riding_solo`
/// treated as false so the count is visible. `other_humans` is the number of
/// other riders on the listing (peer count) for the chip detail.
/// `own_power_w` is the local rider's current watts for the You row.
#[must_use]
pub fn group_ride_hud(
    room_open: bool,
    riding_solo: bool,
    other_humans: usize,
    own_distance_m: f64,
    lap_m: f64,
    own_power_w: f32,
    peers: &[PeerSample],
) -> GroupRideHud {
    if !room_open && peers.is_empty() {
        return GroupRideHud::default();
    }
    let inputs = peer_nearby_inputs(peers);
    let (chip_label, chip_detail) = if room_open {
        riders_chip(other_humans, riding_solo)
    } else {
        riders_chip(other_humans, false)
    };
    let lines = nearby(own_distance_m, lap_m, &inputs);
    let mut neighbours = Vec::new();
    if !lines.is_empty() {
        let mut you_inserted = false;
        for line in &lines {
            if !you_inserted && !line.ahead {
                neighbours.push(you_neighbour(own_power_w));
                you_inserted = true;
            }
            let peer = peers.get(line.peer_index);
            neighbours.push(GroupNeighbour {
                name: line.name.clone(),
                gap: neighbour_row_gap(line, peer),
                stale: line.stale,
            });
        }
        if !you_inserted {
            neighbours.push(you_neighbour(own_power_w));
        }
    }
    GroupRideHud {
        chip_label,
        chip_detail,
        neighbours,
    }
}

fn you_neighbour(own_power_w: f32) -> GroupNeighbour {
    GroupNeighbour {
        name: "You".to_owned(),
        gap: if own_power_w.is_finite() {
            format!("{} W", format_power_w(own_power_w))
        } else {
            MISSING.to_owned()
        },
        stale: false,
    }
}

fn neighbour_row_gap(line: &NearbyLine, peer: Option<&PeerSample>) -> String {
    let gap = format_gap_m(line.gap_m, line.ahead);
    let Some(peer) = peer else {
        return gap;
    };
    if !peer.bot {
        return gap;
    }
    let Some(watts) = peer.power_w.filter(|w| w.is_finite()) else {
        return gap;
    };
    format!("{gap}  {} W", format_power_w(watts))
}

/// Toast when this rider finishes a race.
#[must_use]
pub fn race_finished_toast(elapsed_ms: u32) -> String {
    let seconds = f64::from(elapsed_ms) / 1000.0;
    match result_clock(seconds) {
        Some(clock) => format!("Race finished in {clock}"),
        None => "Race finished".to_owned(),
    }
}

/// Map session results into [`RaceResultEntry`].
#[must_use]
pub fn race_entries(rows: &[TogetherResult]) -> Vec<RaceResultEntry> {
    rows.iter()
        .map(|row| RaceResultEntry {
            name: row.name.clone(),
            elapsed_s: row.elapsed_ms.map(|ms| f64::from(ms) / 1000.0),
            avg_power_w: (row.avg_power_w > 0).then_some(row.avg_power_w),
            local: row.local,
        })
        .collect()
}

/// Dim human meshes and tags when the sample is stale.
#[must_use]
pub fn human_draw_alpha(stale: bool) -> f32 {
    if stale { 0.45 } else { 1.0 }
}

/// Riders chip beside the trainer chip.
///
/// `(name, detail)`. Solo is `("Solo", "")`, including when `others` is 0.
/// A group is `("Riders", "3")` with the count of other humans.
#[must_use]
pub fn riders_chip(others: usize, solo: bool) -> (String, String) {
    if solo || others == 0 {
        ("Solo".to_owned(), String::new())
    } else {
        ("Riders".to_owned(), others.to_string())
    }
}

/// Toast text. Countdown, riding solo, host lost, joined ride, and a refusal ignore `name`.
#[must_use]
pub fn toast(name: &str, notice: &NetNotice) -> String {
    match notice {
        NetNotice::Joined => format!("{name} joined"),
        NetNotice::JoinedRide => "Joined the ride".to_owned(),
        NetNotice::Left => format!("{name} left"),
        NetNotice::Lost => format!("{name} lost connection"),
        NetNotice::HostLost => "The host lost connection".to_owned(),
        NetNotice::NewHost => format!("{name} is the host"),
        NetNotice::Countdown { seconds } => format!("Starting in {seconds} s"),
        NetNotice::Finished => format!("{name} finished"),
        NetNotice::RidingSolo => "Riding solo".to_owned(),
        NetNotice::Refused(reason) => reason.clone(),
    }
}

/// Signed gap for the HUD: `+12 m` ahead, `−8 m` behind, `1.2 km` from 1000 m, em dash when not finite.
#[must_use]
pub fn format_gap_m(gap_m: f64, ahead: bool) -> String {
    let Some(magnitude) = gap_magnitude(gap_m) else {
        return MISSING.to_owned();
    };
    if ahead {
        format!("+{magnitude}")
    } else {
        format!("{MINUS_SIGN}{magnitude}")
    }
}

/// Signed gap on one odometer: `+12 m`, `−8 m`, or an em dash.
#[must_use]
pub fn format_signed_gap_m(gap_m: f64) -> String {
    if !gap_m.is_finite() {
        return MISSING.to_owned();
    }
    if gap_m.abs() < f64::EPSILON {
        return format!(
            "+{}",
            gap_magnitude(0.0).unwrap_or_else(|| "0 m".to_owned())
        );
    }
    let Some(magnitude) = gap_magnitude(gap_m.abs()) else {
        return MISSING.to_owned();
    };
    if gap_m > 0.0 {
        format!("+{magnitude}")
    } else {
        format!("{MINUS_SIGN}{magnitude}")
    }
}

/// HUD neighbour line: name and a signed gap.
#[must_use]
pub fn neighbour_line(line: &NearbyLine) -> String {
    format!("{}  {}", line.name, format_gap_m(line.gap_m, line.ahead))
}

/// Floating tag for a human on the road.
#[must_use]
pub fn human_name_tag(name: &str, real_trainer: bool, stale: bool) -> HumanNameTag {
    let text = if real_trainer {
        name.to_owned()
    } else {
        format!("{name} keyboard")
    };
    HumanNameTag { text, stale }
}

/// Pause-menu rider list, furthest ahead to furthest behind.
#[must_use]
pub fn pause_roster_rows(lines: &[RosterGapLine]) -> Vec<Row> {
    let mut sorted = lines.to_vec();
    sorted.sort_by(|left, right| {
        right
            .gap_m
            .partial_cmp(&left.gap_m)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| left.name.cmp(&right.name))
    });
    sorted
        .into_iter()
        .map(|line| {
            let gap = format_signed_gap_m(line.gap_m);
            let detail = if line.stale {
                if gap == MISSING {
                    "weak".to_owned()
                } else {
                    format!("{gap} · weak")
                }
            } else {
                gap
            };
            Row {
                label: line.name,
                detail,
            }
        })
        .collect()
}

/// Race results for the summary: finishers by time, then dropouts.
#[must_use]
pub fn ordered_result_lines(entries: &[RaceResultEntry]) -> Vec<String> {
    let mut finishers: Vec<&RaceResultEntry> = entries
        .iter()
        .filter(|entry| entry.elapsed_s.is_some())
        .collect();
    finishers.sort_by(|left, right| {
        let left_t = left.elapsed_s.unwrap_or(f64::MAX);
        let right_t = right.elapsed_s.unwrap_or(f64::MAX);
        left_t
            .partial_cmp(&right_t)
            .unwrap_or(std::cmp::Ordering::Equal)
            .then_with(|| left.name.cmp(&right.name))
    });
    let dropouts: Vec<&RaceResultEntry> = entries
        .iter()
        .filter(|entry| entry.elapsed_s.is_none())
        .collect();
    let mut lines = Vec::with_capacity(entries.len());
    let mut place = 1u32;
    for entry in finishers {
        lines.push(result_line(
            place,
            &entry.name,
            entry.elapsed_s,
            entry.avg_power_w,
        ));
        place = place.saturating_add(1);
    }
    for entry in dropouts {
        lines.push(result_line(place, &entry.name, None, entry.avg_power_w));
        place = place.saturating_add(1);
    }
    lines
}

/// Big start-line digits: `10` through `1`, then `Go`, then nothing.
#[must_use]
pub fn start_line_text(seconds_remaining: f32) -> Option<String> {
    if !seconds_remaining.is_finite() || seconds_remaining <= 0.0 {
        return None;
    }
    if seconds_remaining <= 1.0 {
        return Some("Go".to_owned());
    }
    let whole = seconds_remaining.floor() as u32;
    if whole > 10 {
        return None;
    }
    if whole < 1 {
        Some("Go".to_owned())
    } else {
        Some(whole.to_string())
    }
}

/// Whole seconds for a countdown toast.
#[must_use]
pub fn countdown_seconds(seconds_remaining: f32) -> Option<u32> {
    if !seconds_remaining.is_finite() || seconds_remaining <= 0.0 {
        return None;
    }
    if seconds_remaining <= 1.0 {
        return Some(1);
    }
    let whole = seconds_remaining.floor() as u32;
    if whole > 10 {
        return None;
    }
    Some(whole.max(1))
}

const MINUS_SIGN: char = '\u{2212}';

fn gap_magnitude(gap_m: f64) -> Option<String> {
    if !gap_m.is_finite() {
        return None;
    }
    let abs = gap_m.abs();
    if abs >= 1000.0 {
        Some(format!("{:.1} km", abs / 1000.0))
    } else {
        Some(format!("{:.0} m", abs.round()))
    }
}

/// One results row: place, name, clock, and average power.
///
/// Under an hour the clock is `m:ss`. From an hour up it is `h:mm:ss`.
/// Seconds round to the nearest whole second. A missing time, or a time that
/// is not a real duration, is an em dash in place of both the place and the
/// clock: `—  Ada  —`. Power is omitted when it is missing.
#[must_use]
pub fn result_line(
    place: u32,
    name: &str,
    elapsed_s: Option<f64>,
    avg_power_w: Option<u16>,
) -> String {
    let Some(elapsed_s) = elapsed_s else {
        return dropout_line(name);
    };
    let Some(clock) = result_clock(elapsed_s) else {
        return dropout_line(name);
    };
    match avg_power_w {
        Some(watts) => format!("{place}  {name}  {clock}  {watts} W"),
        None => format!("{place}  {name}  {clock}"),
    }
}

fn dropout_line(name: &str) -> String {
    format!("{MISSING}  {name}  {MISSING}")
}

fn result_clock(elapsed_s: f64) -> Option<String> {
    crate::format::try_format_result_clock(elapsed_s)
}

fn align_distance(own: f64, remote: f64, lap: f64) -> Option<f64> {
    if !own.is_finite() || !remote.is_finite() {
        return None;
    }
    if !lap.is_finite() || lap <= 0.0 {
        return Some(remote);
    }
    let steps = ((own - remote) / lap).round();
    if !steps.is_finite() {
        return None;
    }
    let adjusted = remote + steps * lap;
    adjusted.is_finite().then_some(adjusted)
}

fn nearby_line(peer_index: usize, rider: &NearbyInput, ahead: bool, gap_m: f64) -> NearbyLine {
    NearbyLine {
        peer_index,
        name: rider.name.clone(),
        ahead,
        gap_m,
        stale: rider.stale,
    }
}
