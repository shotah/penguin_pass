use pp_course::Course;
use pp_theme::Theme;
use pp_world::plan;

use crate::terrain::{closed_course_field, sample_centerline};

use super::{MAX_ROADSIDE_POCKETS, MIN_POCKET_SEPARATION_M, PreparedCrowd};

#[test]
fn plan_course_crowds() {
    let course = Course::penguin_pass();
    let theme = Theme::builtin();
    let samples = sample_centerline(&course);
    let raw: Vec<[f32; 3]> = samples.iter().map(|s| s.position).collect();
    let mut field = closed_course_field(&course, &raw, &theme);
    field.set_branch_roads(&course);
    let ground_plan = plan(&field);

    let first = super::plan_course_crowds(&course, &field, &ground_plan, &theme);
    let second = super::plan_course_crowds(&course, &field, &ground_plan, &theme);
    assert_eq!(first, second);

    let pockets: Vec<&PreparedCrowd> = first
        .iter()
        .filter(|c| c.name.starts_with("Pocket_"))
        .collect();
    assert!(
        pockets.len() >= 2,
        "expected several climb/sprinkle pockets on Penguin Pass, got {}",
        pockets.len()
    );
    assert!(
        pockets.len() <= MAX_ROADSIDE_POCKETS,
        "at most {MAX_ROADSIDE_POCKETS} pockets, got {}",
        pockets.len()
    );
    for i in 0..pockets.len() {
        for j in (i + 1)..pockets.len() {
            let sep = (pockets[i].distance_m - pockets[j].distance_m).abs();
            assert!(
                sep >= MIN_POCKET_SEPARATION_M - f64::EPSILON,
                "pockets {i} and {j} only {sep:.1} m apart"
            );
        }
    }
    for pocket in pockets {
        let pos = course.position_at(pocket.distance_m);
        for (a, b) in pocket.origin.iter().zip(pos.iter()) {
            assert!(
                (a - b).abs() < 0.05,
                "pocket {:?} origin should match centreline at {} m",
                pocket.name,
                pocket.distance_m
            );
        }
    }
}
