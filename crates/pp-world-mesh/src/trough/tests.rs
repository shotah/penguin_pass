use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU8};

use pp_course::Course;
use pp_theme::Theme;

use crate::bake::prepare_closed_world;
use crate::terrain::drawn_terrain_y;

#[test]
fn fjord_shelf_bakes_resident_trough_scenery() {
    let course: Course = include_str!("../../../../godot/routes/fjord_shelf/route.json")
        .parse()
        .expect("fjord shelf route");
    let theme =
        Theme::parse(include_str!("../../../../godot/themes/fjord.json")).expect("fjord theme");
    let world = prepare_closed_world(
        Arc::new(course),
        theme.clone(),
        true,
        &AtomicBool::new(false),
        &AtomicU8::new(0),
        |_, _, _| Vec::new(),
    )
    .expect("prepare fjord shelf");
    let trough = world.trough.as_ref().expect("trough scenery");
    assert!(world.horizon.is_none() && world.far.is_none() && world.rivers.is_empty());
    assert!(world.corridor_chunk_coords().is_empty());
    assert!(!trough.water.indices.is_empty());
    assert!(!trough.streams.indices.is_empty());
    assert!(!trough.spray.indices.is_empty());
    assert!(!trough.forest.is_empty() && !trough.roadside.is_empty());
    assert!(world.guard_rails.is_empty() && world.furniture.is_empty());

    // Every authored prop names a mesh the game can load.
    let manifest = include_str!("../../../../godot/assets/manifests/fjord.json");
    assert!(!trough.props.is_empty());
    for prop in &trough.props {
        assert!(
            manifest.contains(&format!("\"{}\"", prop.id)),
            "{} is not in the manifest",
            prop.id
        );
        assert!(prop.position.iter().all(|v| v.is_finite()));
    }
    for tile in &trough.tiles {
        let m = &tile.mesh;
        assert_eq!(m.positions.len(), m.colors.len());
        assert_eq!(m.positions.len(), m.uvs.len());
        assert!(m.positions.iter().all(|p| p.iter().all(|v| v.is_finite())));
        assert!(m.indices.iter().all(|&i| (i as usize) < m.positions.len()));
    }
    // Outside bridges and tunnels the ground stays under the road.
    let ground = world.field.trough().expect("trough ground");
    let mut d = 0.0;
    while d < world.course.length_m() {
        let p = world.course.position_at(d);
        if !ground.in_structure(p[0], p[2], 20.0) {
            let y = drawn_terrain_y(&world.field, &world.ground_plan, p[0], p[2], false);
            assert!(
                y < p[1] + 0.08 && y > p[1] - 1.5,
                "ground {y} under road {} at {d}",
                p[1]
            );
        }
        d += 37.0;
    }
}

#[test]
fn streams_run_downhill_and_under_every_bridge() {
    let course: Course = include_str!("../../../../godot/routes/fjord_shelf/route.json")
        .parse()
        .expect("fjord shelf route");
    let ground = pp_ground::TroughGround::new(&course).expect("trough ground");
    for stream in ground.streams() {
        for w in stream.points.windows(2) {
            assert!(
                w[1].water_y <= w[0].water_y + 1.0e-3,
                "{} runs uphill",
                stream.id
            );
        }
    }
    for c in course.crossings() {
        let p = course.position_at(c.start_m + c.length_m * 0.5);
        let edge = ground.stream_edge(p[0], p[2]).expect("stream under bridge");
        // A viaduct stream passes beside the central pier.
        let slack = if c.drop_m > 10.0 { 4.0 } else { 0.0 };
        assert!(edge < slack, "no water under the bridge at {}", c.start_m);
        let floor = ground.height(p[0], p[2], 0.0);
        assert!(
            floor < p[1] - 1.5,
            "ground {floor} fills the bridge at {}",
            c.start_m
        );
    }
}
