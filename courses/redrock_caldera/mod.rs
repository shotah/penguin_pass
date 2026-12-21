pub mod badlands;
pub mod canyon;
pub mod oasis;
pub mod town;

use crate::{CourseLayout, ZoneContribution};

pub fn collect(layout: &CourseLayout) -> ZoneContribution {
    let mut merged = ZoneContribution::default();
    for contrib in [
        oasis::build(layout),
        town::build(layout),
        badlands::build(layout),
        canyon::build(layout),
    ] {
        merged.rivers.extend(contrib.rivers);
        merged.landmarks.extend(contrib.landmarks);
        merged.zones.extend(contrib.zones);
        merged.surfaces.extend(contrib.surfaces);
        merged.named_segments.extend(contrib.named_segments);
    }
    merged
}
