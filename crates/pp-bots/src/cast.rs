//! Fixed cast of twelve riders. Count picks how many of the first rows ride.

/// How this rider moves when overtaking.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum PassManner {
    Patient,
    Early,
    Cutting,
}

/// One row of the cast table.
#[derive(Debug, Clone, Copy)]
pub(crate) struct CastRow {
    pub name: &'static str,
    pub preset: &'static str,
    pub kit: &'static str,
    pub bike: &'static str,
    pub mass_kg: f32,
    pub flat_wkg: f32,
    pub climb_bias: f32,
    pub surge: f32,
    pub pass: PassManner,
    pub home_slot: f32,
}

/// Cast indices swapped to Tier-2 presets when [`crate::config::BotConfig::all_riders`] is set.
pub(crate) const ALL_RIDERS_SWAP: [(usize, &str); 5] = [
    (2, "penguin"),
    (5, "goblin"),
    (7, "orc"),
    (9, "yeti"),
    (11, "cyber"),
];

/// Tier-2 preset ids cycled for replacement riders in the full cast.
#[allow(dead_code)]
const TIER2_PRESETS: [&str; 5] = ["penguin", "goblin", "orc", "yeti", "cyber"];

/// Preset for a cast row, honoring the Bot riders preference.
#[must_use]
pub(crate) fn cast_preset(cast_index: usize, row: &CastRow, all_riders: bool) -> &'static str {
    if all_riders
        && let Some((_, preset)) = ALL_RIDERS_SWAP
            .iter()
            .find(|(index, _)| *index == cast_index)
    {
        return preset;
    }
    row.preset
}

/// Tier-2 preset for a replacement rider. Classic keeps the table preset.
#[must_use]
#[allow(dead_code)]
pub(crate) fn replacement_preset(
    cast_index: usize,
    row: &CastRow,
    all_riders: bool,
    replacement_count: usize,
) -> &'static str {
    if !all_riders {
        return row.preset;
    }
    if ALL_RIDERS_SWAP
        .iter()
        .any(|(index, _)| *index == cast_index)
    {
        return cast_preset(cast_index, row, true);
    }
    TIER2_PRESETS[replacement_count % TIER2_PRESETS.len()]
}

/// Signe through Leif, in menu order.
pub(crate) const CAST: [CastRow; 12] = [
    CastRow {
        name: "Signe",
        preset: "sigrid",
        kit: "kit-kom-dots",
        bike: "classic-steel",
        mass_kg: 58.0,
        flat_wkg: 3.6,
        climb_bias: 0.30,
        surge: 0.02,
        pass: PassManner::Patient,
        home_slot: 3.0,
    },
    CastRow {
        name: "Lars",
        preset: "nils",
        kit: "kit-sunrise",
        bike: "aero",
        mass_kg: 92.0,
        flat_wkg: 3.3,
        climb_bias: -0.25,
        surge: 0.02,
        pass: PassManner::Early,
        home_slot: 5.0,
    },
    CastRow {
        name: "Linnea",
        preset: "maya",
        kit: "default",
        bike: "gravel",
        mass_kg: 70.0,
        flat_wkg: 2.6,
        climb_bias: -0.40,
        surge: 0.03,
        pass: PassManner::Patient,
        home_slot: 6.0,
    },
    CastRow {
        name: "Otto",
        preset: "tomas",
        kit: "kit-glacier",
        bike: "all-rounder",
        mass_kg: 76.0,
        flat_wkg: 2.8,
        climb_bias: 0.0,
        surge: 0.0,
        pass: PassManner::Patient,
        home_slot: 4.0,
    },
    CastRow {
        name: "Freya",
        preset: "sigrid",
        kit: "kit-sunrise",
        bike: "aero",
        mass_kg: 64.0,
        flat_wkg: 3.2,
        climb_bias: 0.10,
        surge: 0.14,
        pass: PassManner::Early,
        home_slot: 2.0,
    },
    CastRow {
        name: "Hugo",
        preset: "nils",
        kit: "default",
        bike: "tt",
        mass_kg: 80.0,
        flat_wkg: 2.5,
        climb_bias: -0.05,
        surge: 0.02,
        pass: PassManner::Cutting,
        home_slot: 5.0,
    },
    CastRow {
        name: "Ingrid",
        preset: "henrik",
        kit: "kit-fuchsia",
        bike: "all-rounder",
        mass_kg: 68.0,
        flat_wkg: 3.4,
        climb_bias: 0.08,
        surge: 0.02,
        pass: PassManner::Patient,
        home_slot: 3.0,
    },
    CastRow {
        name: "Peder",
        preset: "henrik",
        kit: "kit-kom-dots",
        bike: "gravel",
        mass_kg: 98.0,
        flat_wkg: 2.4,
        climb_bias: -0.20,
        surge: 0.02,
        pass: PassManner::Patient,
        home_slot: 7.0,
    },
    CastRow {
        name: "Astrid",
        preset: "sigrid",
        kit: "kit-glacier",
        bike: "classic-steel",
        mass_kg: 52.0,
        flat_wkg: 3.2,
        climb_bias: 0.45,
        surge: 0.02,
        pass: PassManner::Patient,
        home_slot: 2.0,
    },
    CastRow {
        name: "Jonas",
        preset: "nils",
        kit: "kit-plum",
        bike: "aero",
        mass_kg: 86.0,
        flat_wkg: 3.7,
        climb_bias: -0.32,
        surge: 0.10,
        pass: PassManner::Early,
        home_slot: 4.0,
    },
    CastRow {
        name: "Hanna",
        preset: "maya",
        kit: "kit-lime",
        bike: "all-rounder",
        mass_kg: 73.0,
        flat_wkg: 3.1,
        climb_bias: 0.04,
        surge: 0.0,
        pass: PassManner::Patient,
        home_slot: 6.0,
    },
    CastRow {
        name: "Leif",
        preset: "tomas",
        kit: "kit-cobalt",
        bike: "gravel",
        mass_kg: 77.0,
        flat_wkg: 2.9,
        climb_bias: -0.08,
        surge: 0.06,
        pass: PassManner::Cutting,
        home_slot: 1.0,
    },
];
