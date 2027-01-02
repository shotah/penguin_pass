use super::*;

fn names(tracks: &[&str]) -> Vec<String> {
    tracks.iter().map(|name| (*name).to_owned()).collect()
}

fn track(id: &str, display: &str) -> TrackInfo {
    TrackInfo {
        id: id.to_owned(),
        path: format!("res://assets/music/{id}"),
        display_name: display.to_owned(),
        moods: Vec::new(),
        tags: Vec::new(),
    }
}

fn tagged_track(id: &str, display: &str, moods: &[SongMood]) -> TrackInfo {
    TrackInfo {
        id: id.to_owned(),
        path: format!("res://assets/music/{id}"),
        display_name: display.to_owned(),
        moods: moods.to_vec(),
        tags: Vec::new(),
    }
}

fn sample() -> Library {
    Library {
        title: Some(track("title.ogg", "Morning")),
        rides: vec![
            track("a.mp3", "Alpha"),
            track("b.mp3", "Beta"),
            track("c.mp3", "Gamma"),
        ],
    }
}

fn play(decision: Decision) -> PlayRequest {
    match decision {
        Decision::Play(request) => request,
        other => panic!("expected play, got {other:?}"),
    }
}

#[test]
fn playable_names_are_sorted_and_unsupported_types_say_why() {
    let (playable, report) = inspect_names([
        "B.mp3",
        "notes.flac",
        "also.FLAC",
        "a.ogg",
        ".hidden.mp3",
        "voice.m4a",
        "readme",
        "c.wav",
        "cover.MP3",
    ]);
    assert_eq!(
        playable,
        vec![
            "a.ogg".to_owned(),
            "B.mp3".to_owned(),
            "c.wav".to_owned(),
            "cover.MP3".to_owned()
        ]
    );
    assert_eq!(report.found, 4);
    assert_eq!(
        report.summary(),
        "4 tracks found, 2 skipped (FLAC is not supported), 1 skipped (M4A is not supported), 1 skipped (file type is not supported)"
    );
    let (three, flac_only) = inspect_names([
        "ride.mp3",
        "menu.ogg",
        "extra.wav",
        "nope.flac",
        "also.flac",
    ]);
    assert_eq!(three, names(&["extra.wav", "menu.ogg", "ride.mp3"]));
    assert_eq!(
        flac_only.summary(),
        "3 tracks found, 2 skipped (FLAC is not supported)"
    );
}

#[test]
fn file_display_names_drop_the_extension_and_hyphens() {
    assert_eq!(display_name_from_file("night-life.mp3"), "night life");
    assert_eq!(display_name_from_file("/tmp/My_Track.OGG"), "My Track");
    assert_eq!(display_name_from_file("plain"), "plain");
}

#[test]
fn volume_is_silent_at_zero_unity_at_full_and_ducks() {
    assert_eq!(volume_db(0), None);
    assert_eq!(volume_db(100), Some(0.0));
    let at_60 = volume_db(DEFAULT_VOLUME_PERCENT).unwrap();
    assert!(at_60 < -5.0 && at_60 > -15.0, "{at_60}");
    let mut previous = f32::NEG_INFINITY;
    for percent in 1..=100 {
        let db = volume_db(percent).unwrap();
        assert!(db > previous);
        previous = db;
    }
    assert!((bus_db(60, true, false).unwrap() - (at_60 + DUCK_DB)).abs() < 0.001);
    assert!((bus_db(60, false, true).unwrap() - (at_60 + VOICE_DUCK_DB)).abs() < 0.001);
    let pause_and_voice = bus_db(60, true, true).unwrap();
    assert!((pause_and_voice - (at_60 + DUCK_DB)).abs() < 0.001);
    assert_eq!(bus_db(0, true, false), None);
    assert_eq!(volume_db(200), Some(0.0));
}

#[test]
fn rotation_covers_every_track_before_repeating_and_is_deterministic() {
    let ids = names(&["a", "b", "c", "d"]);
    let run = |seed| {
        let mut rotation = Rotation::new(seed);
        let mut heard = Vec::new();
        for _ in 0..12 {
            heard.push(rotation.next(&ids).unwrap());
        }
        heard
    };
    assert_eq!(run(9), run(9));
    let heard = run(9);
    for cycle in 0..3 {
        let slice = &heard[cycle * 4..cycle * 4 + 4];
        let mut sorted = slice.to_vec();
        sorted.sort();
        assert_eq!(sorted, names(&["a", "b", "c", "d"]));
        if cycle > 0 {
            assert_ne!(slice[0], heard[cycle * 4 - 1]);
        }
    }
}

#[test]
fn rotation_handles_empty_singleton_and_a_changing_list() {
    let mut rotation = Rotation::new(1);
    assert_eq!(rotation.next(&[]), None);
    let only = names(&["solo"]);
    for _ in 0..4 {
        assert_eq!(rotation.next(&only).unwrap(), "solo");
    }
    let mut rotation = Rotation::new(3);
    let ids = names(&["a", "b", "c"]);
    let played = rotation.next(&ids).unwrap();
    // The queue still holds the other original ids. They are not in the new
    // list, so the cycle is dealt again and must not open on `played`.
    let fresh = rotation.next(&names(&["fresh", played.as_str()])).unwrap();
    assert_eq!(fresh, "fresh");
    let mut rotation = Rotation::new(5);
    let played = rotation.next(&ids).unwrap();
    assert_eq!(rotation.next(&[]), None);
    assert_ne!(rotation.next(&ids).unwrap(), played);
}

#[test]
fn director_holds_when_the_scene_is_set_twice_and_rotates_the_ride() {
    let mut director = Director::new(sample(), 11);
    let title = play(director.set_scene(MusicScene::Title));
    assert_eq!(title.track.display_name, "Morning");
    assert!(title.looping);
    assert_eq!(title.fade, FadeShape::instant());
    assert_eq!(director.set_scene(MusicScene::Title), Decision::Hold);
    assert_eq!(director.now_playing(), Some("Morning"));
    assert_eq!(director.next_track(), Decision::Hold);

    let first = play(director.set_scene(MusicScene::Ride));
    assert!(!first.looping);
    assert_eq!(first.fade, FadeShape::crossfade(SCENE_CROSSFADE_SECS));
    assert_eq!(director.set_scene(MusicScene::Ride), Decision::Hold);
    let mut heard = vec![first.track.display_name];
    for _ in 0..2 {
        heard.push(play(director.on_finished()).track.display_name);
    }
    let mut sorted = heard.clone();
    sorted.sort();
    assert_eq!(sorted, names(&["Alpha", "Beta", "Gamma"]));
    let next_cycle = play(director.on_finished());
    assert_ne!(next_cycle.track.display_name, *heard.last().unwrap());
    assert_eq!(next_cycle.fade, FadeShape::crossfade(TRACK_CROSSFADE_SECS));
}

#[test]
fn user_folder_replaces_rides_only_and_an_empty_folder_falls_back() {
    let mut director = Director::new(sample(), 4);
    let _title = director.set_scene(MusicScene::Title);
    let report_tracks = vec![track("/tmp/ride.mp3", "ride")];
    assert_eq!(
        director.set_user_tracks(report_tracks.clone()),
        Decision::Hold
    );
    assert_eq!(director.now_playing(), Some("Morning"));
    assert_eq!(director.track_count(), 1);
    let ride = play(director.set_scene(MusicScene::Ride));
    assert_eq!(ride.track.display_name, "ride");
    assert_eq!(director.set_user_tracks(report_tracks), Decision::Hold);
    let back = play(director.set_user_tracks(Vec::new()));
    assert!(["Alpha", "Beta", "Gamma"].contains(&back.track.display_name.as_str()));
    assert_eq!(director.track_count(), 3);
    let title = play(director.set_scene(MusicScene::Title));
    assert_eq!(title.track.display_name, "Morning");
}

#[test]
fn a_missing_file_is_skipped_and_an_empty_ride_is_silent() {
    let mut director = Director::new(sample(), 8);
    let first = play(director.set_scene(MusicScene::Ride));
    let second = play(director.skip_failed(&first.track.id));
    assert_ne!(second.track.id, first.track.id);
    let mut guard = 0;
    let mut decision = director.skip_failed(&second.track.id);
    while matches!(decision, Decision::Play(_)) && guard < 6 {
        let request = play(decision);
        decision = director.skip_failed(&request.track.id);
        guard += 1;
    }
    assert_eq!(decision, Decision::Stop);
    assert_eq!(director.now_playing(), None);
    let mut silent = Director::new(Library::default(), 1);
    assert_eq!(silent.set_scene(MusicScene::Title), Decision::Stop);
    assert_eq!(silent.set_scene(MusicScene::Ride), Decision::Stop);
    silent.set_volume(0);
    silent.set_pause_ducked(true);
    assert!(!silent.audible());
    assert_eq!(silent.bus_db(), None);
    assert_eq!(silent.now_playing(), None);
}

#[test]
fn manifest_keeps_one_title_and_rejects_a_non_cc0_row() {
    let json = r#"{
            "tracks": [
                {"file":"menu.ogg","title":"Menu","artist":"A","role":"title","duration_secs":80.0,"source_page":"https://example.invalid/a","download_url":"https://example.invalid/a.ogg","licence":"CC0 1.0","retrieved":"2026-11-20","sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},
                {"file":"extra.ogg","title":"Extra","artist":"A","role":"title","duration_secs":70.0,"source_page":"https://example.invalid/e","download_url":"https://example.invalid/e.ogg","licence":"CC0 1.0","retrieved":"2026-11-20","sha256":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"},
                {"file":"ride.mp3","title":"Ride","artist":"B","role":"ride","duration_secs":120.0,"source_page":"https://example.invalid/b","download_url":"https://example.invalid/b.mp3","licence":"CC0 1.0","retrieved":"2026-11-20","sha256":"cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"}
            ]
        }"#;
    let library = library_from_manifest(json, "res://assets/music/").unwrap();
    assert_eq!(library.title.unwrap().display_name, "Menu");
    assert_eq!(library.rides.len(), 1);
    assert_eq!(library.rides[0].path, "res://assets/music/ride.mp3");
    let bad = json.replace("CC0 1.0", "CC-BY 4.0");
    assert!(library_from_manifest(&bad, "res://assets/music/").is_err());
}

#[test]
fn manifest_moods_filter_solitary_playlist() {
    let json = r#"{
            "tracks": [
                {"file":"zen-theme.ogg","title":"Zen","artist":"A","role":"title","duration_secs":80.0,"source_page":"https://example.invalid/a","download_url":"https://example.invalid/a.ogg","licence":"CC0 1.0","retrieved":"2026-11-20","sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","moods":["still"]},
                {"file":"bathing-in-the-sun.mp3","title":"Bath","artist":"B","role":"ride","duration_secs":120.0,"source_page":"https://example.invalid/b","download_url":"https://example.invalid/b.mp3","licence":"CC0 1.0","retrieved":"2026-11-20","sha256":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","moods":["bright"]},
                {"file":"forever.mp3","title":"Forever","artist":"B","role":"ride","duration_secs":110.0,"source_page":"https://example.invalid/c","download_url":"https://example.invalid/c.mp3","licence":"CC0 1.0","retrieved":"2026-11-20","sha256":"cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc","moods":["bright"]},
                {"file":"cyber-march.mp3","title":"Cyber","artist":"C","role":"ride","duration_secs":90.0,"source_page":"https://example.invalid/d","download_url":"https://example.invalid/d.mp3","licence":"CC0 1.0","retrieved":"2026-11-20","sha256":"dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd","moods":["cruise"]},
                {"file":"intense-fight.mp3","title":"Fight","artist":"C","role":"ride","duration_secs":100.0,"source_page":"https://example.invalid/e","download_url":"https://example.invalid/e.mp3","licence":"CC0 1.0","retrieved":"2026-11-20","sha256":"eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee","moods":["chase"]}
            ]
        }"#;
    let library = library_from_manifest(json, "res://assets/music/").unwrap();
    assert_eq!(library.title.as_ref().unwrap().display_name, "Zen");
    assert_eq!(library.rides.len(), 5);
    let mut director = Director::new(library, 3);
    director.set_mood(CourseMood::Solitary);
    assert_eq!(director.track_count(), 1);
    let first = play(director.set_scene(MusicScene::Ride));
    let id = first.track.id;
    assert!(id.ends_with("zen-theme.ogg"), "{id}");
    assert_eq!(director.set_mood(CourseMood::Solitary), Decision::Hold);
    assert!(
        library_from_manifest(
            &json.replace("\"still\"", "\"moody\""),
            "res://assets/music/"
        )
        .is_err()
    );
    assert!(
        library_from_manifest(
            &json.replace("\"chase\"", "\"energetic\""),
            "res://assets/music/"
        )
        .is_err()
    );
}

#[test]
fn set_mood_crossfades_or_holds_on_the_ride() {
    let library = Library {
        title: Some(track("title.ogg", "Morning")),
        rides: vec![
            tagged_track("warm.mp3", "Warm", &[SongMood::Still]),
            tagged_track("loud.mp3", "Loud", &[SongMood::Chase]),
        ],
    };
    let mut director = Director::new(library, 9);
    director.set_mood(CourseMood::Solitary);
    let first = play(director.set_scene(MusicScene::Ride));
    assert!(first.track.id.ends_with("warm.mp3"));
    assert_eq!(director.set_mood(CourseMood::Solitary), Decision::Hold);
    let crossfade = play(director.set_mood(CourseMood::Energetic));
    assert_ne!(crossfade.track.id, first.track.id);
    assert_eq!(crossfade.fade, FadeShape::crossfade(SCENE_CROSSFADE_SECS));
    assert!(crossfade.track.id.ends_with("loud.mp3"));
    assert_eq!(director.set_mood(CourseMood::Energetic), Decision::Hold);
}

#[test]
fn user_folder_ignores_mood_filtering() {
    let library = Library {
        title: None,
        rides: vec![
            tagged_track("a.mp3", "A", &[SongMood::Chase]),
            tagged_track("b.mp3", "B", &[SongMood::Still]),
        ],
    };
    let mut director = Director::new(library, 2);
    director.set_mood(CourseMood::Solitary);
    let user = vec![track("/tmp/custom.mp3", "custom")];
    director.set_user_tracks(user);
    assert_eq!(director.track_count(), 1);
    let ride = play(director.set_scene(MusicScene::Ride));
    assert_eq!(ride.track.display_name, "custom");
    assert_eq!(director.set_mood(CourseMood::Energetic), Decision::Hold);
}

#[test]
fn manifest_listen_tags_parse_and_unknown_tag_fails() {
    let json = r#"{
            "tracks": [
                {"file":"ride.mp3","title":"Ride","artist":"B","role":"ride","duration_secs":120.0,"source_page":"https://example.invalid/b","download_url":"https://example.invalid/b.mp3","licence":"CC0 1.0","retrieved":"2026-11-20","sha256":"cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc","moods":["cruise"],"tags":["jrpg","crystal"]}
            ]
        }"#;
    let library = library_from_manifest(json, "res://assets/music/").unwrap();
    assert_eq!(library.rides[0].tags, vec!["jrpg", "crystal"]);
    assert!(
        library_from_manifest(
            &json.replace("\"crystal\"", "\"not-a-tag\""),
            "res://assets/music/"
        )
        .is_err()
    );
    assert!(
        library_from_manifest(
            &json.replace("\"jrpg\"", "\"still\""),
            "res://assets/music/"
        )
        .is_err()
    );
}

#[test]
fn bundled_music_json_parses() {
    let json = include_str!("../../../../godot/assets/music/music.json");
    let library = library_from_manifest(json, "res://assets/music/").unwrap();
    assert!(library.title.is_some());
    assert_eq!(library.rides.len(), 30);
    let all_tracks = std::iter::once(library.title.as_ref().unwrap())
        .chain(library.rides.iter())
        .collect::<Vec<_>>();
    assert!(all_tracks.iter().all(|track| !track.tags.is_empty()));
    assert!(
        all_tracks
            .iter()
            .any(|track| track.tags.iter().any(|t| t == "jrpg"))
    );
    assert!(
        all_tracks
            .iter()
            .any(|track| track.tags.iter().any(|t| t == "crystal"))
    );
    let mut mood_counts = std::collections::BTreeMap::<SongMood, usize>::new();
    for ride in &library.rides {
        for mood in &ride.moods {
            *mood_counts.entry(*mood).or_default() += 1;
        }
    }
    for mood in [
        SongMood::Still,
        SongMood::Village,
        SongMood::Bright,
        SongMood::Whimsy,
        SongMood::Cruise,
        SongMood::Drive,
        SongMood::Heroic,
        SongMood::Chase,
        SongMood::Void,
    ] {
        let count = mood_counts.get(&mood).copied().unwrap_or(0);
        assert!(
            (3..=5).contains(&count),
            "{} has {count} tracks",
            mood.as_str()
        );
    }
    let mut director = Director::new(library.clone(), 1);
    director.set_mood(CourseMood::Solitary);
    assert_eq!(director.track_count(), 8);
    director.set_mood(CourseMood::Energetic);
    assert_eq!(director.track_count(), 10);
    director.set_mood(CourseMood::Cruising);
    assert_eq!(director.track_count(), 11);
}

#[test]
fn music_palette_parse_and_allows() {
    assert_eq!(
        MusicPalette::parse("still"),
        Some(MusicPalette::Moods(vec![SongMood::Still]))
    );
    assert_eq!(
        MusicPalette::parse("still,village"),
        MusicPalette::parse("village,still")
    );
    assert_eq!(MusicPalette::parse("silent"), Some(MusicPalette::Silent));
    assert_eq!(
        MusicPalette::parse("track:town-theme-rpg.mp3"),
        Some(MusicPalette::Track("town-theme-rpg.mp3".to_owned()))
    );
    assert_eq!(
        MusicPalette::parse("cruising"),
        Some(MusicPalette::from_course_mood(CourseMood::Cruising))
    );
    assert_eq!(MusicPalette::parse(""), None);
    assert_eq!(MusicPalette::parse("unknown"), None);
    assert_eq!(MusicPalette::parse("still,unknown"), None);
    assert_eq!(MusicPalette::parse("track:a/b.mp3"), None);

    let village_track = tagged_track("town-theme-rpg.mp3", "Town", &[SongMood::Village]);
    assert!(MusicPalette::Moods(vec![SongMood::Village]).allows(&village_track));
    assert!(!MusicPalette::Silent.allows(&village_track));
    assert!(MusicPalette::Track("town-theme-rpg.mp3".to_owned()).allows(&village_track));
}

#[test]
fn heroic_segment_switches_off_chase_track() {
    let library = Library {
        title: None,
        rides: vec![
            tagged_track("loud.mp3", "Loud", &[SongMood::Chase]),
            tagged_track("battle-theme-a.mp3", "Battle", &[SongMood::Heroic]),
        ],
    };
    let mut director = Director::new(library, 0);
    director.set_scene(MusicScene::Ride);
    director.set_zone_palette(Some(MusicPalette::Moods(vec![SongMood::Chase])), false);
    let decision =
        director.set_zone_palette(Some(MusicPalette::Moods(vec![SongMood::Heroic])), true);
    let request = play(decision);
    assert_eq!(request.fade, FadeShape::crossfade(SEGMENT_CROSSFADE_SECS));
    assert!(request.track.id.ends_with("battle-theme-a.mp3"));
}

#[test]
fn director_set_zone_palette_transitions() {
    let library = Library {
        title: Some(track("title.ogg", "Morning")),
        rides: vec![
            tagged_track("warm.mp3", "Warm", &[SongMood::Still]),
            tagged_track("town.mp3", "Town", &[SongMood::Village]),
            tagged_track("loud.mp3", "Loud", &[SongMood::Chase]),
            tagged_track("battle-theme-a.mp3", "Battle", &[SongMood::Heroic]),
        ],
    };
    let mut director = Director::new(library, 1);
    director.set_mood(CourseMood::Solitary);
    let first = play(director.set_scene(MusicScene::Ride));
    assert!(first.track.id.ends_with("warm.mp3"));

    let village =
        play(director.set_zone_palette(Some(MusicPalette::Moods(vec![SongMood::Village])), false));
    assert!(village.track.id.ends_with("town.mp3"));
    let zone =
        play(director.set_zone_palette(Some(MusicPalette::Moods(vec![SongMood::Chase])), false));
    assert_ne!(zone.track.id, first.track.id);
    assert_eq!(zone.fade, FadeShape::zone_transition());

    let seg_decision =
        director.set_zone_palette(Some(MusicPalette::Moods(vec![SongMood::Heroic])), true);
    let seg = play(seg_decision);
    assert_eq!(seg.fade, FadeShape::crossfade(SEGMENT_CROSSFADE_SECS));
    assert!(seg.track.id.ends_with("battle-theme-a.mp3"));
    let playing =
        play(director.set_zone_palette(Some(MusicPalette::Moods(vec![SongMood::Chase])), false));
    assert!(playing.track.id.ends_with("loud.mp3"));
    assert_eq!(
        director.set_zone_palette(Some(MusicPalette::Moods(vec![SongMood::Chase])), false),
        Decision::Hold
    );

    assert!(matches!(
        director.set_zone_palette(Some(MusicPalette::Silent), false),
        Decision::FadeOut {
            fade_secs: SILENT_FADE_SECS
        }
    ));
    assert_eq!(director.now_playing(), None);

    let from_silent = play(director.set_zone_palette(None, false));
    assert_eq!(from_silent.fade, FadeShape::fade_in(SILENT_FADE_SECS));

    let mut dedicated = Director::new(
        Library {
            title: None,
            rides: vec![tagged_track(
                "battle-theme-a.mp3",
                "Battle",
                &[SongMood::Heroic],
            )],
        },
        2,
    );
    let opening = play(dedicated.set_scene(MusicScene::Ride));
    assert!(opening.track.id.ends_with("battle-theme-a.mp3"));
    assert_eq!(
        dedicated.set_zone_palette(
            Some(MusicPalette::Track("battle-theme-a.mp3".to_owned())),
            false,
        ),
        Decision::Hold
    );

    let mut fallback = Director::new(sample(), 3);
    let _ride = play(fallback.set_scene(MusicScene::Ride));
    match fallback.set_zone_palette(Some(MusicPalette::Track("missing.mp3".to_owned())), false) {
        Decision::Play(request) => assert!(!request.track.id.ends_with("missing.mp3")),
        Decision::Hold => {}
        other => panic!("expected play or hold, got {other:?}"),
    }

    let mut custom = Director::new(sample(), 4);
    custom.set_user_tracks(vec![track("/tmp/custom.mp3", "custom")]);
    custom.set_scene(MusicScene::Ride);
    assert_eq!(
        custom.set_zone_palette(Some(MusicPalette::Silent), false),
        Decision::Hold
    );
}

#[test]
fn zone_music_tracker_behaviour() {
    use pp_theme::MusicAltitudeBand;

    let route_bands = [
        MusicAltitudeBand {
            min_m: None,
            max_m: Some(540.0),
            music: "still".to_owned(),
        },
        MusicAltitudeBand {
            min_m: Some(540.0),
            max_m: None,
            music: "drive".to_owned(),
        },
    ];
    let theme_bands = [MusicAltitudeBand {
        min_m: None,
        max_m: None,
        music: "void".to_owned(),
    }];

    let base = || ZoneMusicInput {
        course_mood: CourseMood::Cruising,
        segment_music: None,
        zone_music: None,
        is_village_lane: false,
        elevation_m: 100.0,
        route_altitude: &route_bands,
        theme_altitude: &theme_bands,
    };

    let mut tracker = ZoneMusicTracker::default();
    let mut village_start = base();
    village_start.is_village_lane = true;
    let first = tracker.update(&village_start, 0.0).unwrap();
    assert_eq!(
        first.palette,
        Some(MusicPalette::Moods(vec![SongMood::Village]))
    );
    assert!(first.prompt);

    let mut lane_only = ZoneMusicTracker::default();
    let mut lane_start = base();
    lane_start.is_village_lane = true;
    let mut blip = base();
    blip.elevation_m = 100.0;
    assert!(lane_only.update(&lane_start, 0.0).is_some());
    assert!(lane_only.update(&blip, 0.5).is_none());
    assert!(lane_only.update(&blip, 1.5).is_none());
    let committed = lane_only.update(&blip, 1.0).unwrap();
    assert!(!committed.prompt);
    assert_eq!(
        committed.palette,
        Some(MusicPalette::Moods(vec![SongMood::Still]))
    );

    let mut cooldown = ZoneMusicTracker::default();
    let low = base();
    let mut high = base();
    high.elevation_m = 600.0;
    cooldown.update(&low, 0.0);
    assert!(cooldown.update(&high, 0.0).is_none());
    cooldown.update(&high, 2.5).unwrap();
    assert!(cooldown.update(&low, 4.0).is_none());
    let after_cooldown = cooldown.update(&low, 10.0).unwrap();
    assert_eq!(
        after_cooldown.palette,
        Some(MusicPalette::Moods(vec![SongMood::Still]))
    );

    let mut segment = ZoneMusicTracker::default();
    segment.update(&base(), 0.0);
    let mut sprint = base();
    sprint.segment_music = Some("chase");
    let seg_change = segment.update(&sprint, 0.1).unwrap();
    assert!(seg_change.prompt);
    assert_eq!(
        seg_change.palette,
        Some(MusicPalette::Moods(vec![SongMood::Chase]))
    );

    let mut hysteresis = ZoneMusicTracker::default();
    let mut near_band = base();
    near_band.elevation_m = 535.0;
    hysteresis.update(&near_band, 0.0);
    for _ in 0..5 {
        near_band.elevation_m = 545.0;
        assert!(hysteresis.update(&near_band, 0.2).is_none());
        near_band.elevation_m = 535.0;
        assert!(hysteresis.update(&near_band, 0.2).is_none());
    }
    near_band.elevation_m = 556.0;
    assert!(hysteresis.update(&near_band, 0.0).is_none());
    let switched = hysteresis.update(&near_band, 2.5).unwrap();
    assert_eq!(
        switched.palette,
        Some(MusicPalette::Moods(vec![SongMood::Drive]))
    );

    let mut priority = ZoneMusicTracker::default();
    let mut village_lane = base();
    village_lane.is_village_lane = true;
    priority.update(&village_lane, 0.0);
    let mut zoned = base();
    zoned.zone_music = Some("bright");
    assert!(priority.update(&zoned, 0.0).is_none());
    let zone = priority.update(&zoned, 2.5).unwrap();
    assert_eq!(
        zone.palette,
        Some(MusicPalette::Moods(vec![SongMood::Bright]))
    );

    let mut solitary = ZoneMusicTracker::default();
    let mut solo_input = base();
    solo_input.course_mood = CourseMood::Solitary;
    solo_input.is_village_lane = true;
    solo_input.elevation_m = 100.0;
    let solo_first = solitary.update(&solo_input, 0.0).unwrap();
    assert_eq!(
        solo_first.palette,
        Some(MusicPalette::Moods(vec![SongMood::Still]))
    );
}
