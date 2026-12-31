use super::demo::ride;
use super::*;

fn alpine() -> RideInput {
    ride(0.0, Some(0.0), 0.0, 1, None, 0.0, 20.0, false)
}

fn settled(input: &RideInput, coasting: bool) -> Mix {
    let mut director = Director::new(1);
    director.test_set_coasting(coasting);
    let mut mix = director.step(input, 0.0);
    // One long step would clamp dt to 0.1. Walk the fade in.
    for _ in 0..30 {
        mix = director.step(input, 0.1);
    }
    mix
}

#[test]
fn coasting_has_hysteresis_and_the_ratchet_fades() {
    let mut director = Director::new(3);
    let mut rolling = alpine();
    rolling.speed_mps = 1.6;
    rolling.cadence_rpm = Some(0.0);
    rolling.power_w = 0.0;
    director.step(&rolling, 0.05);
    assert!(!director.coasting());
    rolling.speed_mps = 2.4;
    director.step(&rolling, 0.05);
    assert!(director.coasting());
    // Still rolling, cadence in the gap, power in the gap: stay on.
    rolling.speed_mps = 1.5;
    rolling.cadence_rpm = Some(12.0);
    rolling.power_w = 12.0;
    director.step(&rolling, 0.05);
    assert!(director.coasting());
    rolling.cadence_rpm = Some(30.0);
    rolling.power_w = 40.0;
    director.step(&rolling, 0.05);
    assert!(!director.coasting());
    // Power alone is enough to enter, once the speed is back up.
    rolling.speed_mps = 3.0;
    rolling.cadence_rpm = Some(70.0);
    rolling.power_w = 4.0;
    director.step(&rolling, 0.05);
    assert!(director.coasting());

    let mut director = Director::new(3);
    let mut coast = alpine();
    coast.speed_mps = 8.0;
    coast.cadence_rpm = Some(0.0);
    coast.power_w = 0.0;
    let mid = director.step(&coast, 0.1);
    let level = mid.layer(Layer::Ratchet).level;
    assert!(level > 0.35 && level < 0.62, "{level}");
    let full = director.step(&coast, 0.1);
    assert!((full.layer(Layer::Ratchet).level - 0.62).abs() < 0.02);
    coast.speed_mps = 0.2;
    let falling = director.step(&coast, 0.1);
    assert!(falling.layer(Layer::Ratchet).level > 0.05);
    assert!(falling.layer(Layer::Ratchet).level < 0.3);
}

#[test]
fn pitch_follows_speed_and_cadence_and_wind_waits_for_thirty() {
    let pedal = ride(6.0, Some(85.0), 180.0, 3, None, 2.0, 30.0, false);
    let mix = settled(&pedal, false);
    assert!(mix.layer(Layer::Tyre).level > 0.2);
    assert_eq!(mix.layer(Layer::WindRush).level, 0.0);
    assert!(mix.layer(Layer::Drivetrain).level > 0.2);
    assert!(mix.layer(Layer::Ratchet).level < 0.05);
    let fast = mix.layer(Layer::Drivetrain).pitch;
    let easy = settled(
        &ride(6.0, Some(50.0), 80.0, 2, None, 2.0, 30.0, false),
        false,
    );
    assert!(fast > easy.layer(Layer::Drivetrain).pitch);

    let descent = ride(14.0, Some(0.0), 0.0, 1, None, -8.0, 100.0, false);
    let mix = settled(&descent, true);
    assert!(mix.layer(Layer::WindRush).level > 0.7);
    assert!(mix.layer(Layer::Ratchet).pitch > 1.2);
    let flat = settled(
        &ride(14.0, Some(90.0), 200.0, 4, None, 1.0, 100.0, false),
        false,
    );
    assert!(mix.layer(Layer::WindRush).level > flat.layer(Layer::WindRush).level);
}

#[test]
fn ambience_follows_theme_audio() {
    let mut theme = pp_theme::Theme::builtin();
    assert_eq!(ambience_for_theme(&theme), Ambience::Alpine);

    theme.audio.ambience = "desert".to_string();
    assert_eq!(ambience_for_theme(&theme), Ambience::Desert);

    theme.name = "farmland".to_string();
    theme.audio.ambience = "alpine".to_string();
    assert_eq!(ambience_for_theme(&theme), Ambience::Alpine);

    theme.name = "desert".to_string();
    theme.audio.ambience.clear();
    assert_eq!(ambience_for_theme(&theme), Ambience::Alpine);

    theme.name = "jungle".to_string();
    theme.audio.ambience = "canopy".to_string();
    assert_eq!(ambience_for_theme(&theme), Ambience::Alpine);

    assert_eq!(ambience_from_audio("desert"), Ambience::Desert);
    assert_eq!(ambience_from_audio("alpine"), Ambience::Alpine);
    assert_eq!(ambience_from_audio(""), Ambience::Alpine);

    theme.audio.ambience = "desert".to_string();
    theme.audio.wind_loop = "desert-wind".to_string();
    theme.audio.extra_loop = "desert-insects".to_string();
    let desert_bed = bed_for_theme(&theme);
    assert_eq!(desert_bed.profile, BedProfile::Desert);
    assert_eq!(desert_bed.wind_loop_id, "desert-wind");
    assert_eq!(desert_bed.extra_loop_id, "desert-insects");

    theme.audio.ambience = "canopy".to_string();
    theme.audio.wind_loop = "jungle-hum".to_string();
    theme.audio.extra_loop = "jungle-birds".to_string();
    let canopy_bed = bed_for_theme(&theme);
    assert_eq!(canopy_bed.profile, BedProfile::Alpine);
    assert_eq!(canopy_bed.wind_loop_id, "jungle-hum");
    assert_eq!(canopy_bed.extra_loop_id, "jungle-birds");

    theme.audio.ambience = "tropical".to_string();
    theme.audio.wind_loop = "jungle-canopy".to_string();
    theme.audio.extra_loop = "jungle-wildlife".to_string();
    let tropical_bed = bed_for_theme(&theme);
    assert_eq!(tropical_bed.profile, BedProfile::Tropical);
    assert_eq!(ambience_for_theme(&theme), Ambience::Tropical);
    assert_eq!(tropical_bed.wind_loop_id, "jungle-canopy");
    assert_eq!(tropical_bed.extra_loop_id, "jungle-wildlife");
    assert_eq!(
        bed_profile_from_ambience_id("tropical"),
        BedProfile::Tropical
    );
    assert_eq!(ambience_from_audio("tropical"), Ambience::Tropical);

    let tropical_default = AmbienceBed::from_ambience(Ambience::Tropical);
    assert_eq!(tropical_default.profile, BedProfile::Tropical);
    assert_eq!(tropical_default.wind_loop_id, "jungle-canopy");
    assert_eq!(tropical_default.extra_loop_id, "jungle-wildlife");
}

#[test]
fn bed_loop_ids_reach_layer_out() {
    let mut theme = pp_theme::Theme::builtin();
    theme.audio.wind_loop = "alpine-breeze".to_string();
    theme.audio.extra_loop = "alpine-birds".to_string();
    let mut input = alpine();
    apply_theme_audio(&mut input, &theme);
    let mix = settled(&input, false);
    assert_eq!(
        mix.layer(Layer::Breeze).loop_clip_id.as_deref(),
        Some("alpine-breeze")
    );
    assert_eq!(
        mix.layer(Layer::Birds).loop_clip_id.as_deref(),
        Some("alpine-birds")
    );
}

#[test]
fn breeze_rises_with_height_and_the_desert_uses_its_own_bed() {
    let low = settled(&ride(0.0, Some(0.0), 0.0, 1, None, 0.0, 0.0, false), false);
    let high = settled(
        &ride(0.0, Some(0.0), 0.0, 1, None, 8.0, 200.0, false),
        false,
    );
    assert!(high.layer(Layer::Breeze).level > low.layer(Layer::Breeze).level + 0.2);
    assert!(low.layer(Layer::Birds).level > 0.3);
    assert_eq!(low.layer(Layer::Insects).level, 0.0);

    let mut desert = alpine();
    desert.theme = Ambience::Desert;
    desert.elevation_m = 40.0;
    let mix = settled(&desert, false);
    assert!(mix.layer(Layer::DesertWind).level > 0.2);
    assert!(mix.layer(Layer::Insects).level > 0.3);
    assert!(mix.layer(Layer::Birds).level < 0.05);
}

#[test]
fn breathing_follows_effort_and_can_be_switched_off() {
    let easy = settled(
        &ride(5.0, Some(70.0), 100.0, 1, None, 1.0, 10.0, false),
        false,
    );
    let hard = settled(
        &ride(5.0, Some(95.0), 400.0, 7, Some(175), 4.0, 10.0, false),
        false,
    );
    assert!(hard.layer(Layer::Breath).level > easy.layer(Layer::Breath).level + 0.15);
    let mut quiet = ride(5.0, Some(95.0), 400.0, 7, Some(175), 4.0, 10.0, false);
    quiet.breathing = false;
    let mix = settled(&quiet, false);
    assert!(mix.layer(Layer::Breath).level < 0.02);
    let paused = settled(
        &ride(5.0, Some(95.0), 400.0, 7, Some(175), 4.0, 10.0, true),
        false,
    );
    assert!(paused.layer(Layer::Breath).level < 0.02);
    assert!(paused.layer(Layer::Tyre).level < 0.05);
    assert!(paused.layer(Layer::Birds).level > 0.1);
}

#[test]
fn title_keeps_a_quiet_bed_and_drops_the_bike() {
    let mut title = alpine();
    title.riding = false;
    title.speed_mps = 8.0;
    title.power_w = 200.0;
    title.cadence_rpm = Some(90.0);
    let mix = settled(&title, false);
    assert!(mix.layer(Layer::Birds).level > 0.1);
    assert!(mix.layer(Layer::Birds).level < 0.4);
    assert!(mix.layer(Layer::Tyre).level < 0.05);
}

#[test]
fn events_pick_a_clip_and_the_fish_rises() {
    let one = cue_for(SoundEvent::Fish {
        golden: false,
        combo: 1,
    });
    let four = cue_for(SoundEvent::Fish {
        golden: false,
        combo: 4,
    });
    assert_eq!(one.clip, Clip::Fish);
    assert!(four.pitch > one.pitch);
    assert_eq!(
        cue_for(SoundEvent::Fish {
            golden: true,
            combo: 2,
        })
        .clip,
        Clip::FishGold
    );
    assert_eq!(
        cue_for(SoundEvent::SegmentFinished { record: true }).clip,
        Clip::Record
    );
    assert_eq!(
        cue_for(SoundEvent::SegmentFinished { record: false }).clip,
        Clip::SegmentFinish
    );
    assert_eq!(cue_for(SoundEvent::LapCompleted).clip, Clip::LapBell);
    assert_eq!(cue_for(SoundEvent::MenuBack).clip, Clip::UiBack);
    assert!(Clip::ALL.iter().any(|clip| clip.file() == "fish.ogg"));
    assert!(Clip::Stream.loops());
    assert_eq!(Layer::ALL.len(), 11);
}

#[test]
fn crowd_clips_are_loaded_with_expected_flags() {
    assert_eq!(Clip::ALL.len(), 33);
    assert!(Clip::ALL.contains(&Clip::JungleBird));
    assert_eq!(Clip::JungleBird.file(), "jungle-bird.ogg");
    assert!(!Clip::JungleBird.loops());
    assert!(Clip::JungleBird.ambient());
    assert!(Clip::ALL.contains(&Clip::CrowdAmbience));
    assert!(Clip::ALL.contains(&Clip::CrowdCheer));
    assert!(Clip::ALL.contains(&Clip::CrowdApplause));
    assert!(Clip::ALL.contains(&Clip::PrFanfare));
    assert!(Clip::ALL.contains(&Clip::PrApplause));

    assert_eq!(Clip::PrFanfare.file(), "pr-fanfare.ogg");
    assert_eq!(Clip::PrApplause.file(), "pr-applause.ogg");
    assert!(!Clip::PrFanfare.loops());
    assert!(!Clip::PrApplause.loops());
    assert!(!Clip::PrFanfare.ambient());
    assert!(!Clip::PrApplause.ambient());

    assert_eq!(Clip::CrowdAmbience.file(), "crowd-ambience.ogg");
    assert_eq!(Clip::CrowdCheer.file(), "crowd-cheer.ogg");
    assert_eq!(Clip::CrowdApplause.file(), "crowd-applause.ogg");

    assert!(Clip::CrowdAmbience.loops());
    assert!(!Clip::CrowdCheer.loops());
    assert!(!Clip::CrowdApplause.loops());

    for clip in [Clip::CrowdAmbience, Clip::CrowdCheer, Clip::CrowdApplause] {
        assert!(clip.ambient());
    }
    assert_eq!(Layer::Crowd.name(), "crowd");
    assert_eq!(Layer::Crowd.clip(), Some(Clip::CrowdAmbience));
}

#[test]
fn crowd_proximity_distance_curve() {
    assert_eq!(crowd_proximity(-5.0), 1.0);
    assert_eq!(crowd_proximity(0.0), 1.0);
    assert_eq!(crowd_proximity(16.0), 1.0);
    assert_eq!(crowd_proximity(54.0), 0.0);
    assert_eq!(crowd_proximity(120.0), 0.0);
    assert_eq!(crowd_proximity(f32::NAN), 0.0);
    assert_eq!(crowd_proximity(f32::INFINITY), 0.0);
    let mid = crowd_proximity(35.0);
    assert!((mid - 0.5).abs() < 0.01, "{mid}");
    assert!(crowd_proximity(20.0) > crowd_proximity(40.0));
}

#[test]
fn crowd_layer_follows_crowd_proximity() {
    let mut by_fans = alpine();
    by_fans.crowd_proximity = 1.0;
    let loud = settled(&by_fans, false);
    assert!((loud.layer(Layer::Crowd).level - 0.62).abs() < 0.02);

    let mut paused = by_fans;
    paused.paused = true;
    let ducked = settled(&paused, false);
    assert!(ducked.layer(Layer::Crowd).level < loud.layer(Layer::Crowd).level * 0.5);

    let mut alone = alpine();
    alone.crowd_proximity = 0.0;
    let quiet = settled(&alone, false);
    assert!(quiet.layer(Layer::Crowd).level < 0.05);
}

#[test]
fn entering_crowd_triggers_cheer_with_cooldown() {
    let mut director = Director::new(5);
    let mut input = alpine();
    input.crowd_proximity = 0.4;
    // Below threshold: no crowd cheer.
    for _ in 0..20 {
        let mix = director.step(&input, 0.1);
        assert!(
            !mix.cues()
                .iter()
                .flatten()
                .any(|cue| matches!(cue.clip, Clip::CrowdCheer | Clip::CrowdApplause))
        );
    }

    // Cross threshold: first cheer fires immediately.
    input.crowd_proximity = 0.8;
    let first_mix = director.step(&input, 0.1);
    let first_cue = first_mix
        .cues()
        .iter()
        .flatten()
        .find(|cue| matches!(cue.clip, Clip::CrowdCheer | Clip::CrowdApplause))
        .copied()
        .expect("first crowd cheer");
    assert_eq!(first_cue.clip, Clip::CrowdCheer);
    assert!(first_cue.gain >= 0.48 && first_cue.gain <= 0.85);
    assert!(first_cue.pitch >= 0.96 && first_cue.pitch <= 1.05);

    // During the 12s cooldown, no second crowd one-shot fires.
    for _ in 0..115 {
        let mix = director.step(&input, 0.1);
        assert!(
            !mix.cues()
                .iter()
                .flatten()
                .any(|cue| matches!(cue.clip, Clip::CrowdCheer | Clip::CrowdApplause))
        );
    }

    // Once cooldown elapses, the next one-shot alternates to CrowdApplause.
    let mut second_cue = None;
    for _ in 0..10 {
        let mix = director.step(&input, 0.1);
        if let Some(cue) = mix
            .cues()
            .iter()
            .flatten()
            .find(|cue| matches!(cue.clip, Clip::CrowdCheer | Clip::CrowdApplause))
            .copied()
        {
            second_cue = Some(cue);
            break;
        }
    }
    let second_cue = second_cue.expect("second crowd cue after cooldown");
    assert_eq!(second_cue.clip, Clip::CrowdApplause);

    // SegmentFinished & LapCompleted add a celebratory CrowdCheer when cooldown <= 6s.
    let mut finish_director = Director::new(7);
    finish_director.push(SoundEvent::SegmentFinished { record: false });
    let mix = finish_director.step(&alpine(), 0.1);
    let clips: Vec<Clip> = mix.cues().iter().flatten().map(|cue| cue.clip).collect();
    assert!(clips.contains(&Clip::SegmentFinish));
    assert!(clips.contains(&Clip::CrowdCheer));

    let mut record_director = Director::new(9);
    record_director.push(SoundEvent::SegmentFinished { record: true });
    let mix = record_director.step(&alpine(), 0.1);
    let clips: Vec<Clip> = mix.cues().iter().flatten().map(|cue| cue.clip).collect();
    assert!(clips.contains(&Clip::Record));
    assert!(clips.contains(&Clip::PrFanfare));
    assert!(clips.contains(&Clip::PrApplause));
    assert!(!clips.contains(&Clip::CrowdCheer));

    let mut lap_director = Director::new(8);
    lap_director.push(SoundEvent::LapCompleted);
    let mix = lap_director.step(&alpine(), 0.1);
    let clips: Vec<Clip> = mix.cues().iter().flatten().map(|cue| cue.clip).collect();
    assert!(clips.contains(&Clip::LapBell));
    assert!(clips.contains(&Clip::CrowdCheer));
}

#[test]
fn stream_water_proximity_uses_nearest_river_or_crossing() {
    assert_eq!(nearest_stream_distance_m(40.0, Some(6.0)), 6.0);
    assert_eq!(nearest_stream_distance_m(5.0, Some(80.0)), 5.0);
    assert!(stream_water_proximity(120.0, Some(4.0)) > 0.95);
    assert_eq!(stream_water_proximity(120.0, None), 0.0);
    assert_eq!(
        stream_water_proximity(f32::INFINITY, Some(4.0)),
        water_proximity(4.0)
    );
}

#[test]
fn water_proximity_fades_from_the_bridge() {
    assert_eq!(water_proximity(0.0), 1.0);
    assert_eq!(water_proximity(8.0), 1.0);
    assert_eq!(water_proximity(55.0), 0.0);
    assert_eq!(water_proximity(120.0), 0.0);
    assert_eq!(water_proximity(f32::NAN), 0.0);
    let mid = water_proximity(31.5);
    assert!((mid - 0.5).abs() < 0.02, "{mid}");
    assert!(water_proximity(20.0) > water_proximity(40.0));
}

#[test]
fn stream_layer_follows_water_proximity() {
    let mut on_bridge = alpine();
    on_bridge.water_proximity = 1.0;
    let loud = settled(&on_bridge, false);
    assert!(loud.layer(Layer::Stream).level > 0.65);

    let mut dry = alpine();
    dry.water_proximity = 0.0;
    let quiet = settled(&dry, false);
    assert!(quiet.layer(Layer::Stream).level < 0.05);
}

#[test]
fn one_shots_follow_the_theme_and_the_seed() {
    let run = |seed, theme| {
        let mut director = Director::new(seed);
        let mut input = alpine();
        input.theme = theme;
        let mut heard = Vec::new();
        // `step` clamps a frame to a tenth of a second, so this is
        // eighty seconds of ride time.
        let mut t = 0.0;
        while t < 80.0 {
            for cue in director.step(&input, 0.1).cues().iter().flatten() {
                if matches!(cue.clip, Clip::Cowbell | Clip::JungleBird) {
                    heard.push(cue.clip);
                }
            }
            t += 0.1;
        }
        heard
    };
    assert_eq!(run(9, Ambience::Alpine), run(9, Ambience::Alpine));
    assert_eq!(run(9, Ambience::Tropical), run(9, Ambience::Tropical));
    let alpine_heard = run(9, Ambience::Alpine);
    assert!(alpine_heard.contains(&Clip::Cowbell));
    assert!(!alpine_heard.contains(&Clip::JungleBird));
    assert!(!alpine_heard.contains(&Clip::Stream));
    let desert = run(9, Ambience::Desert);
    assert!(!desert.contains(&Clip::Cowbell));
    assert!(!desert.contains(&Clip::JungleBird));
    assert!(!desert.contains(&Clip::Stream));
    let tropical = run(9, Ambience::Tropical);
    assert!(tropical.contains(&Clip::JungleBird));
    assert!(!tropical.contains(&Clip::Cowbell));
}

#[test]
fn tropical_bed_and_jungle_bird_cadence() {
    assert_eq!(Clip::JungleBird.file(), "jungle-bird.ogg");
    assert!(!Clip::JungleBird.loops());
    assert!(Clip::JungleBird.ambient());

    let mut tropical = alpine();
    tropical.theme = Ambience::Tropical;
    tropical.elevation_m = 10.0;
    tropical.grade_pct = 0.0;

    let alpine_mix = settled(&alpine(), false);
    let tropical_mix = settled(&tropical, false);
    assert_eq!(
        tropical_mix.layer(Layer::Breeze).loop_clip_id.as_deref(),
        Some("jungle-canopy")
    );
    assert_eq!(
        tropical_mix.layer(Layer::Birds).loop_clip_id.as_deref(),
        Some("jungle-wildlife")
    );
    assert!(tropical_mix.layer(Layer::Birds).level > alpine_mix.layer(Layer::Birds).level);
    assert!(tropical_mix.layer(Layer::Breeze).level > alpine_mix.layer(Layer::Breeze).level);

    let mut paused = tropical.clone();
    paused.paused = true;
    let paused_mix = settled(&paused, false);
    assert!(paused_mix.layer(Layer::Birds).level < tropical_mix.layer(Layer::Birds).level * 0.5);

    let mut director = Director::new(17);
    let mut call_times = Vec::new();
    let mut pitches = Vec::new();
    let mut t = 0.0_f32;
    while t < 120.0 {
        for cue in director.step(&tropical, 0.1).cues().iter().flatten() {
            assert_ne!(cue.clip, Clip::Cowbell);
            if cue.clip == Clip::JungleBird {
                call_times.push(t);
                pitches.push(cue.pitch);
                assert!(cue.gain >= 0.36 && cue.gain <= 0.60, "gain={}", cue.gain);
                assert!(
                    cue.pitch >= 0.93 && cue.pitch <= 1.07,
                    "pitch={}",
                    cue.pitch
                );
            }
        }
        t += 0.1;
    }
    assert!(call_times.len() >= 3, "calls={call_times:?}");
    for window in call_times.windows(2) {
        let gap = window[1] - window[0];
        assert!((13.9..=28.2).contains(&gap), "gap={gap}");
    }
    assert!(
        pitches
            .windows(2)
            .any(|pair| (pair[0] - pair[1]).abs() > 0.001),
        "pitches={pitches:?}"
    );
}

#[test]
fn the_demo_coasts_sprints_and_collects_one_fish() {
    let mut demo = Demo::new();
    let mut director = Director::new(2);
    let mut saw_fish = false;
    let mut coast_ratchet: f32 = 0.0;
    let mut pedal_ratchet: f32 = 1.0;
    let mut sprint_wind: f32 = 0.0;
    while demo.t < DEMO_SECS {
        let (input, event) = demo.advance(0.05);
        if let Some(event) = event {
            assert!(matches!(
                event,
                SoundEvent::Fish {
                    golden: false,
                    combo: 3
                }
            ));
            director.push(event);
            saw_fish = true;
        }
        let mix = director.step(&input, 0.05);
        if (2.8..3.2).contains(&demo.t) {
            pedal_ratchet = pedal_ratchet.min(mix.layer(Layer::Ratchet).level);
            sprint_wind = sprint_wind.max(mix.layer(Layer::WindRush).level);
        }
        if (6.0..6.4).contains(&demo.t) {
            coast_ratchet = coast_ratchet.max(mix.layer(Layer::Ratchet).level);
        }
        if mix
            .cues()
            .iter()
            .flatten()
            .any(|cue| cue.clip == Clip::Fish)
        {
            saw_fish = true;
        }
    }
    assert!(saw_fish);
    assert!(pedal_ratchet < 0.08, "{pedal_ratchet}");
    assert!(coast_ratchet > 0.5, "{coast_ratchet}");
    assert!(sprint_wind > 0.2, "{sprint_wind}");
}
