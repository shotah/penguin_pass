use pp_world::{LandmarkRequest, SiteKind};

use crate::theme::Theme;

fn parse_site_kind(site: &str) -> SiteKind {
    match site {
        "bend" => SiteKind::Bend,
        "vista" => SiteKind::Vista,
        "roadside" => SiteKind::Roadside,
        "crest" => SiteKind::Crest,
        "summit" => SiteKind::Summit,
        "valley" => SiteKind::Valley,
        _ => SiteKind::Straight,
    }
}

pub(crate) fn requests_for_theme(theme: &Theme) -> Vec<LandmarkRequest> {
    theme
        .landmarks
        .iter()
        .filter(|entry| entry.enabled)
        .map(|entry| LandmarkRequest {
            id: entry.id.clone(),
            footprint_m: entry.footprint_m,
            road_m: entry.road_m,
            site: parse_site_kind(&entry.site),
            rarity: entry.rarity,
            spans_road: entry.spans_road,
        })
        .collect()
}
