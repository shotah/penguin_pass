use std::fs;
use std::path::{Path, PathBuf};

use super::*;

struct TempDir(PathBuf);

impl TempDir {
    fn new() -> Self {
        let path = std::env::temp_dir().join(format!(
            "pp-session-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .expect("clock")
                .as_nanos()
        ));
        fs::create_dir_all(&path).expect("temp dir");
        Self(path)
    }

    fn path(&self) -> &Path {
        &self.0
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn write(dir: &TempDir, name: &str, text: &str) -> PathBuf {
    let path = dir.path().join(name);
    fs::write(&path, text).expect("write fixture");
    path
}

fn tmp_files(dir: &Path) -> Vec<String> {
    fs::read_dir(dir)
        .expect("read dir")
        .map(|entry| {
            entry
                .expect("dir entry")
                .file_name()
                .to_string_lossy()
                .into_owned()
        })
        .filter(|name| name.contains(".tmp"))
        .collect()
}

#[test]
fn defaults_match_a_typical_rider() {
    let settings = Settings::default();
    assert_eq!(settings.rider_mass_kg, 75.0);
    assert_eq!(settings.bike_mass_kg, 9.0);
    assert_eq!(
        settings.wheel_circumference_m,
        DEFAULT_WHEEL_CIRCUMFERENCE_M
    );
    assert_eq!(settings.ftp_w, 200);
    assert_eq!(settings.trainer_difficulty, 0.5);
    assert_eq!(settings.last_trainer_id, None);
    assert!(settings.dashboard_enabled);
    assert_eq!(settings.dashboard_port, 7878);
    assert!(settings.fullscreen);
    assert!(settings.control_trainer);
    assert_eq!(settings.music_volume, 60);
    assert_eq!(settings.view_distance_m, DEFAULT_VIEW_DISTANCE_M);
    assert_eq!(settings.music_folder, None);
    assert_eq!(settings.rider, "nils");
    assert!(!settings.zwift_controllers);
    assert!(!settings.openbikecontrol);
    assert_eq!(settings.heart_rate_id, None);
    assert_eq!(settings.heart_rate_name, None);
    assert_eq!(settings.rides_folder, None);
    assert!(settings.arcade);
    assert!(settings.ghost);
    assert!(settings.minimap);
    assert!(!settings.taa);
    assert_eq!(settings.msaa, DEFAULT_MSAA);
    assert_eq!(settings.scale_3d, "native");
    assert_eq!(settings.time_of_day, "auto");
    assert_eq!(settings.weather, "clear");
    assert_eq!(settings.bots_count, 8);
    assert_eq!(settings.bot_riders, "classic");
    assert_eq!(settings.bot_power_pct, DEFAULT_BOT_POWER_PCT);
    assert_eq!(settings.bike, "all-rounder");
    assert!(settings.strava_auto_upload);
    assert!(!settings.course_reversed);
    assert_eq!(settings.display_name, "");
    assert!(!settings.share_heart);
    assert_eq!(settings.cast_quality, "1080p");
    assert_eq!(settings.announcer, "male");
    assert_eq!(settings.announcer_volume, DEFAULT_ANNOUNCER_VOLUME);

    let profile = settings.rider_profile();
    let defaults = RiderProfile::default();
    assert_eq!(profile.rider_mass_kg, 75.0);
    assert_eq!(profile.bike_mass_kg, 9.0);
    assert_eq!(profile.ftp_w, 200);
    assert_eq!(profile.cda_m2, defaults.cda_m2);
    assert_eq!(profile.crr, defaults.crr);
}

#[test]
fn round_trip_through_a_temp_file() {
    let dir = TempDir::new();
    let path = dir.path().join("nested").join("penguin-pass.toml");
    let settings = Settings {
        rider_mass_kg: 82.5,
        bike_mass_kg: 8.0,
        wheel_circumference_m: 2.4,
        ftp_w: 275,
        trainer_difficulty: 0.8,
        last_trainer_id: Some("AA:BB:CC:DD:EE:FF".to_owned()),
        dashboard_enabled: false,
        dashboard_port: 9000,
        fullscreen: false,
        control_trainer: false,
        course: CourseChoice::generated_v1(pp_routegen::TerrainPreset::Desert, 10, 7),
        course_reversed: true,
        music_volume: 40,
        ambient_volume: 25,
        effects_volume: 80,
        announcer_volume: 90,
        rider_breathing: true,
        announcer: "female".to_owned(),
        music_folder: Some(PathBuf::from("/music/rides")),
        rider: "sigrid".to_owned(),
        zwift_controllers: true,
        openbikecontrol: true,
        heart_rate_id: Some("AA:BB:CC:DD:EE:FF".to_owned()),
        heart_rate_name: Some("HRM-Dual".to_owned()),
        rides_folder: Some(PathBuf::from("/tmp/penguin-rides")),
        arcade: false,
        ghost: false,
        minimap: false,
        taa: false,
        msaa: 4,
        scale_3d: "quality".to_owned(),
        kit: "kit-sunrise".to_owned(),
        time_of_day: "sunset".to_owned(),
        weather: "rain".to_owned(),
        bots_count: 3,
        bot_riders: "all".to_owned(),
        bot_power_pct: 80,
        bike: "aero".to_owned(),
        strava_auto_upload: false,
        display_name: String::new(),
        share_heart: false,
        resting_hr_bpm: None,
        max_hr_bpm: None,
        lthr_bpm: None,
        cast_quality: "720p".to_owned(),
        cast_delay_s: 3.5,
        view_distance_m: 1280,
    };

    settings.save(&path).expect("save");
    let text = fs::read_to_string(&path).expect("read back");
    assert!(text.starts_with('#'), "{text}");
    assert!(text.contains("what the legs feel"), "{text}");
    assert!(text.contains("trainer_difficulty"), "{text}");
    assert!(text.contains("terrain"), "{text}");
    assert!(text.contains("penguin_pass"), "{text}");
    assert!(text.contains("music_volume"), "{text}");
    assert!(text.contains("view_distance_m"), "{text}");
    assert!(text.contains("music_folder"), "{text}");
    assert!(text.contains("sigrid"), "{text}");
    assert!(text.contains("zwift_controllers"), "{text}");
    assert!(text.contains("openbikecontrol"), "{text}");
    assert!(text.contains("heart_rate_id"), "{text}");
    assert!(text.contains("arcade"), "{text}");
    assert!(text.contains("ghost"), "{text}");
    assert!(text.contains("minimap"), "{text}");
    assert!(text.contains("taa"), "{text}");
    assert!(text.contains("msaa"), "{text}");
    assert!(text.contains("scale_3d"), "{text}");
    assert!(text.contains("kit-sunrise"), "{text}");
    assert!(text.contains("sunset"), "{text}");
    assert!(text.contains("rain"), "{text}");
    assert!(text.contains("bots_count"), "{text}");
    assert!(text.contains("bot_riders"), "{text}");
    assert!(text.contains("bot_power_pct"), "{text}");
    assert!(text.contains("bike"), "{text}");
    assert!(text.contains("strava_auto_upload"), "{text}");
    assert!(text.contains("course_reversed = true"), "{text}");
    assert!(tmp_files(path.parent().expect("parent")).is_empty());

    let loaded = Settings::load(&path);
    assert_eq!(loaded.warning, None);
    assert_eq!(loaded.settings, settings.normalized());
}

#[test]
fn display_name_length_matches_the_wire() {
    assert_eq!(super::MAX_DISPLAY_NAME_CHARS, pp_net::MAX_NAME_CHARS);
}

#[test]
fn display_name_and_share_heart_default_blank_and_round_trip() {
    let dir = TempDir::new();
    let missing = Settings::load(dir.path().join("missing.toml"));
    assert_eq!(missing.warning, None);
    assert_eq!(missing.settings.display_name, "");
    assert!(!missing.settings.share_heart);

    let older = write(&dir, "older-name.toml", "rider = \"nils\"\n");
    let loaded = Settings::load(&older);
    assert_eq!(loaded.warning, None);
    assert_eq!(loaded.settings.display_name, "");
    assert!(!loaded.settings.share_heart);

    let blank = Settings {
        display_name: "   ".to_owned(),
        share_heart: true,
        ..Settings::default()
    };
    assert_eq!(blank.normalized().display_name, "");
    assert!(blank.normalized().share_heart);

    let settings = Settings {
        display_name: "Ada".to_owned(),
        share_heart: true,
        ..Settings::default()
    };
    let path = dir.path().join("name.toml");
    settings.save(&path).expect("save");
    let again = Settings::load(&path);
    assert_eq!(again.warning, None);
    assert_eq!(again.settings.display_name, "Ada");
    assert!(again.settings.share_heart);
}

#[test]
fn taa_and_msaa_default_missing_and_sanitize() {
    let settings = Settings::default();
    assert!(!settings.taa);
    assert_eq!(settings.msaa, DEFAULT_MSAA);

    let dir = TempDir::new();
    let older = write(&dir, "older.toml", "rider = \"nils\"\n");
    let loaded = Settings::load(&older);
    assert!(!loaded.settings.taa);
    assert_eq!(loaded.settings.msaa, DEFAULT_MSAA);
    assert_eq!(loaded.warning, None);

    let off = write(&dir, "off.toml", "taa = false\nmsaa = 0\n");
    let loaded = Settings::load(&off);
    assert!(!loaded.settings.taa);
    assert_eq!(loaded.settings.msaa, 0);
    assert_eq!(loaded.warning, None);

    let on = write(&dir, "on.toml", "taa = true\nmsaa = 2\n");
    let loaded = Settings::load(&on);
    assert!(loaded.settings.taa);
    assert_eq!(loaded.settings.msaa, 2);
    assert_eq!(loaded.warning, None);

    let saved = Settings {
        taa: false,
        msaa: 8,
        ..Settings::default()
    };
    let path = dir.path().join("aa.toml");
    saved.save(&path).expect("save");
    let again = Settings::load(&path);
    assert_eq!(again.warning, None);
    assert!(!again.settings.taa);
    assert_eq!(again.settings.msaa, 8);

    let saved_on = Settings {
        taa: true,
        ..Settings::default()
    };
    let path = dir.path().join("aa-on.toml");
    saved_on.save(&path).expect("save");
    let again = Settings::load(&path);
    assert_eq!(again.warning, None);
    assert!(again.settings.taa);

    let unknown = write(&dir, "unknown.toml", "msaa = 3\n");
    let loaded = Settings::load(&unknown);
    assert_eq!(loaded.settings.msaa, DEFAULT_MSAA);
    let warning = loaded.warning.expect("unknown msaa is reported");
    assert!(warning.contains("msaa"), "{warning}");

    let junk = Settings {
        msaa: 16,
        ..Settings::default()
    };
    assert_eq!(junk.normalized().msaa, DEFAULT_MSAA);
    let kept = Settings {
        msaa: 4,
        ..Settings::default()
    };
    assert_eq!(kept.normalized().msaa, 4);
}

#[test]
fn scale_3d_default_missing_and_sanitize() {
    let settings = Settings::default();
    assert_eq!(settings.scale_3d, "native");

    let dir = TempDir::new();
    let older = write(&dir, "older.toml", "rider = \"nils\"\n");
    let loaded = Settings::load(&older);
    assert_eq!(loaded.settings.scale_3d, "native");
    assert_eq!(loaded.warning, None);

    let native = write(&dir, "native.toml", "scale_3d = \"native\"\n");
    let loaded = Settings::load(&native);
    assert_eq!(loaded.settings.scale_3d, "native");
    assert_eq!(loaded.warning, None);

    let quality = write(&dir, "quality.toml", "scale_3d = \"quality\"\n");
    let loaded = Settings::load(&quality);
    assert_eq!(loaded.settings.scale_3d, "quality");
    assert_eq!(loaded.warning, None);

    let saved = Settings {
        scale_3d: "balanced".to_owned(),
        ..Settings::default()
    };
    let path = dir.path().join("scale.toml");
    saved.save(&path).expect("save");
    let again = Settings::load(&path);
    assert_eq!(again.warning, None);
    assert_eq!(again.settings.scale_3d, "balanced");

    let unknown = write(&dir, "unknown.toml", "scale_3d = \"fsr2\"\n");
    let loaded = Settings::load(&unknown);
    assert_eq!(loaded.settings.scale_3d, "native");
    let warning = loaded.warning.expect("unknown scale_3d is reported");
    assert!(warning.contains("scale_3d"), "{warning}");

    let junk = Settings {
        scale_3d: "  ULTRA_QUALITY  ".to_owned(),
        ..Settings::default()
    };
    assert_eq!(junk.normalized().scale_3d, "ultra_quality");
    let blank = Settings {
        scale_3d: "   ".to_owned(),
        ..Settings::default()
    };
    assert_eq!(blank.normalized().scale_3d, "native");
}

#[test]
fn minimap_defaults_on_and_explicit_off_round_trips() {
    let dir = TempDir::new();
    let older = write(&dir, "older.toml", "rider = \"nils\"\n");
    let loaded = Settings::load(&older);
    assert!(loaded.settings.minimap);

    let off = write(&dir, "off.toml", "minimap = false\n");
    let loaded = Settings::load(&off);
    assert!(!loaded.settings.minimap);

    let settings = Settings {
        minimap: false,
        ..Settings::default()
    };
    let path = dir.path().join("minimap.toml");
    settings.save(&path).expect("save");
    let again = Settings::load(&path);
    assert!(!again.settings.minimap);
}

#[test]
fn a_missing_kit_loads_as_default_and_a_chosen_kit_round_trips() {
    let dir = TempDir::new();
    let older = dir.path().join("older.toml");
    fs::write(&older, "rider = \"nils\"\n").expect("write");
    let loaded = Settings::load(&older);
    assert_eq!(loaded.settings.kit, "default");

    let settings = Settings {
        kit: "kit-glacier".to_owned(),
        ..Settings::default()
    };
    let path = dir.path().join("kit.toml");
    settings.save(&path).expect("save");
    let again = Settings::load(&path);
    assert_eq!(again.settings.kit, "kit-glacier");

    let blank = Settings {
        kit: "  ".to_owned(),
        ..Settings::default()
    };
    assert_eq!(blank.normalized().kit, "default");
}

#[test]
fn missing_file_yields_defaults() {
    let dir = TempDir::new();
    let loaded = Settings::load(dir.path().join("missing.toml"));
    assert_eq!(loaded.settings, Settings::default());
    assert_eq!(loaded.warning, None);
}

#[test]
fn malformed_file_yields_defaults_and_is_left_untouched() {
    let dir = TempDir::new();
    let syntax = write(&dir, "broken.toml", "rider_mass_kg = [\nthis is not toml\n");
    let before = fs::read_to_string(&syntax).expect("fixture");
    let loaded = Settings::load(&syntax);
    assert_eq!(loaded.settings, Settings::default());
    assert!(loaded.warning.is_some(), "expected a warning");
    assert_eq!(fs::read_to_string(&syntax).expect("still there"), before);

    let typed = write(&dir, "typed.toml", "fullscreen = \"yes\"\nftp_w = 240\n");
    let before = fs::read_to_string(&typed).expect("fixture");
    let loaded = Settings::load(&typed);
    assert_eq!(loaded.settings, Settings::default());
    assert!(
        loaded
            .warning
            .as_deref()
            .is_some_and(|warning| warning.contains("fullscreen")),
        "{:?}",
        loaded.warning
    );
    assert_eq!(fs::read_to_string(&typed).expect("still there"), before);
}

#[test]
fn unreadable_path_yields_defaults_and_a_warning() {
    let dir = TempDir::new();
    let loaded = Settings::load(dir.path());
    assert_eq!(loaded.settings, Settings::default());
    assert!(loaded.warning.is_some(), "reading a directory should warn");
}

#[test]
fn partial_file_uses_defaults_for_missing_keys() {
    let dir = TempDir::new();
    let path = write(
        &dir,
        "partial.toml",
        "# the word nan in a comment is not a value\nftp_w = 250\nunknown_hud = true\n",
    );
    let loaded = Settings::load(&path);
    assert_eq!(loaded.warning, None, "{:?}", loaded.warning);
    assert_eq!(loaded.settings.ftp_w, 250);
    assert_eq!(loaded.settings.rider_mass_kg, 75.0);
    assert_eq!(loaded.settings.bike_mass_kg, 9.0);
    assert_eq!(loaded.settings.trainer_difficulty, 0.5);
    assert!(loaded.settings.dashboard_enabled);
    assert_eq!(loaded.settings.dashboard_port, 7878);
    assert!(loaded.settings.fullscreen);
    assert!(loaded.settings.control_trainer);
    assert_eq!(loaded.settings.last_trainer_id, None);
    assert_eq!(loaded.settings.course.route_id(), Some("penguin_pass"));
    assert_eq!(loaded.settings.music_volume, DEFAULT_MUSIC_VOLUME);
    assert_eq!(loaded.settings.music_folder, None);
    assert_eq!(loaded.settings.rider, "nils");
    assert!(!loaded.settings.zwift_controllers);
    assert!(!loaded.settings.openbikecontrol);
    assert_eq!(loaded.settings.heart_rate_id, None);
    assert_eq!(loaded.settings.heart_rate_name, None);
    assert_eq!(loaded.settings.rides_folder, None);
    assert!(loaded.settings.arcade);
    assert!(loaded.settings.ghost);
    assert!(loaded.settings.minimap);
    assert!(!loaded.settings.taa);
    assert_eq!(loaded.settings.msaa, DEFAULT_MSAA);
    assert_eq!(loaded.settings.scale_3d, "native");
    assert_eq!(loaded.settings.time_of_day, "auto");
    assert_eq!(loaded.settings.weather, "clear");
    assert_eq!(loaded.settings.bots_count, 8);
    assert!(loaded.settings.strava_auto_upload);
    assert!(!loaded.settings.course_reversed);
    assert!(loaded.settings.missing_music_folder().is_none());
}

#[test]
fn bike_and_bot_riders_normalize_blanks() {
    let blank_bike = Settings {
        bike: "   ".to_owned(),
        ..Settings::default()
    };
    assert_eq!(blank_bike.normalized().bike, "all-rounder");

    let all_caps = Settings {
        bot_riders: "  ALL  ".to_owned(),
        ..Settings::default()
    };
    assert_eq!(all_caps.normalized().bot_riders, "all");

    let dir = TempDir::new();
    let path = write(
        &dir,
        "bike-bot.toml",
        "bike = \"\"\nbot_riders = \"classic\"\n",
    );
    let loaded = Settings::load(&path);
    assert_eq!(loaded.settings.bike, "all-rounder");
    assert_eq!(loaded.settings.bot_riders, "classic");
    assert!(loaded.warning.is_none());
}

#[test]
fn bot_power_scale_follows_ftp_mass_and_trim() {
    let base = Settings::default();
    assert!((base.bot_power_scale() - 0.5).abs() < 1.0e-5);

    let strong = Settings {
        ftp_w: 300,
        bot_power_pct: 100,
        ..Settings::default()
    };
    assert!((strong.bot_power_scale() - 1.5).abs() < 1.0e-5);

    let trimmed = Settings {
        bot_power_pct: 80,
        ..Settings::default()
    };
    assert!((trimmed.bot_power_scale() - 0.8).abs() < 1.0e-5);

    let extreme = Settings {
        ftp_w: 50,
        bot_power_pct: 1,
        ..Settings::default()
    };
    assert_eq!(extreme.bot_power_scale(), pp_bots::MIN_POWER_SCALE);
    let huge = Settings {
        ftp_w: 600,
        bot_power_pct: 100,
        ..Settings::default()
    };
    assert_eq!(huge.bot_power_scale(), pp_bots::MAX_POWER_SCALE);
}

#[test]
fn bot_power_pct_defaults_clamps_and_round_trips() {
    let dir = TempDir::new();
    let path = write(&dir, "trim.toml", "bot_power_pct = 40\n");
    let loaded = Settings::load(&path);
    assert_eq!(loaded.settings.bot_power_pct, 40);
    assert!(loaded.warning.is_none());

    let zero = Settings::load(write(&dir, "zero.toml", "bot_power_pct = 0\n"));
    assert_eq!(zero.settings.bot_power_pct, MIN_BOT_POWER_PCT);
    assert!(
        zero.warning
            .as_deref()
            .is_some_and(|warning| warning.contains("bot_power_pct")),
        "{:?}",
        zero.warning
    );

    let legacy_high = Settings::load(write(&dir, "high.toml", "bot_power_pct = 150\n"));
    assert_eq!(legacy_high.settings.bot_power_pct, MAX_BOT_POWER_PCT);
    assert!(
        legacy_high
            .warning
            .as_deref()
            .is_some_and(|warning| warning.contains("bot_power_pct")),
        "{:?}",
        legacy_high.warning
    );

    let missing = Settings::load(write(&dir, "legacy.toml", "bots_count = 4\n"));
    assert_eq!(missing.settings.bot_power_pct, DEFAULT_BOT_POWER_PCT);
}

#[test]
fn bots_count_clamps_at_24() {
    let dir = TempDir::new();
    let path = write(&dir, "bots.toml", "bots_count = 40\n");
    let loaded = Settings::load(&path);
    assert_eq!(loaded.settings.bots_count, 24);
    assert!(
        loaded
            .warning
            .as_deref()
            .is_some_and(|warning| warning.contains("bots_count")),
        "{:?}",
        loaded.warning
    );
}

#[test]
fn music_volume_clamps_and_a_missing_folder_is_kept() {
    let dir = TempDir::new();
    let path = write(
        &dir,
        "music.toml",
        "music_volume = 250\nmusic_folder = \"/no/such/penguin-pass-tunes\"\n",
    );
    let loaded = Settings::load(&path);
    assert_eq!(loaded.settings.music_volume, 100);
    assert_eq!(
        loaded.settings.music_folder.as_deref(),
        Some(Path::new("/no/such/penguin-pass-tunes"))
    );
    assert_eq!(
        loaded.settings.missing_music_folder(),
        Some(Path::new("/no/such/penguin-pass-tunes"))
    );
    let warning = loaded.warning.expect("volume was clamped");
    assert!(warning.contains("music_volume"), "{warning}");

    let present = dir.path().join("tunes");
    fs::create_dir(&present).expect("folder");
    let mut settings = loaded.settings;
    settings.music_folder = Some(present.clone());
    assert!(settings.missing_music_folder().is_none());
    settings.music_volume = 140;
    assert_eq!(settings.normalized().music_volume, 100);
    settings.music_folder = Some(PathBuf::from("   "));
    assert_eq!(settings.normalized().music_folder, None);
}

#[test]
fn view_distance_m_defaults_clamps_snaps_and_round_trips() {
    let settings = Settings::default();
    assert_eq!(settings.view_distance_m, DEFAULT_VIEW_DISTANCE_M);

    let mut high = settings.clone();
    high.view_distance_m = 5000;
    assert_eq!(high.normalized().view_distance_m, MAX_VIEW_DISTANCE_M);

    let mut low = settings.clone();
    low.view_distance_m = 100;
    assert_eq!(low.normalized().view_distance_m, MIN_VIEW_DISTANCE_M);

    let mut off_step = settings.clone();
    off_step.view_distance_m = 600;
    assert_eq!(off_step.normalized().view_distance_m, 640);

    let dir = TempDir::new();
    let older = write(&dir, "older.toml", "music_volume = 10\n");
    let loaded = Settings::load(&older);
    assert_eq!(loaded.settings.view_distance_m, DEFAULT_VIEW_DISTANCE_M);

    let path = dir.path().join("view.toml");
    let saved = Settings {
        view_distance_m: 1536,
        ..Settings::default()
    };
    saved.save(&path).expect("save");
    let again = Settings::load(&path);
    assert_eq!(again.warning, None);
    assert_eq!(again.settings.view_distance_m, 1536);

    let clamped = write(&dir, "clamp.toml", "view_distance_m = 100\n");
    let loaded = Settings::load(&clamped);
    assert_eq!(loaded.settings.view_distance_m, MIN_VIEW_DISTANCE_M);
    let warning = loaded.warning.expect("view distance was clamped");
    assert!(warning.contains("view_distance_m"), "{warning}");
}

#[test]
fn course_reversed_missing_is_false_and_a_bad_value_is_rejected() {
    let dir = TempDir::new();
    let missing = write(&dir, "older.toml", "ftp_w = 210\n");
    let loaded = Settings::load(&missing);
    assert!(!loaded.settings.course_reversed);
    assert_eq!(loaded.settings.ftp_w, 210);

    let path = dir.path().join("rev.toml");
    let settings = Settings {
        course_reversed: true,
        ..Settings::default()
    };
    settings.save(&path).expect("save");
    let again = Settings::load(&path);
    assert_eq!(again.warning, None);
    assert!(again.settings.course_reversed);

    let bad = write(
        &dir,
        "bad-rev.toml",
        "course_reversed = \"yes\"\nftp_w = 220\n",
    );
    let before = fs::read_to_string(&bad).expect("fixture");
    let loaded = Settings::load(&bad);
    assert_eq!(loaded.settings, Settings::default());
    assert!(
        loaded
            .warning
            .as_deref()
            .is_some_and(|warning| warning.contains("course_reversed")),
        "{:?}",
        loaded.warning
    );
    assert_eq!(fs::read_to_string(&bad).expect("still there"), before);
}

#[test]
fn unreadable_course_keeps_the_rest_of_the_file() {
    let dir = TempDir::new();
    let path = write(&dir, "course.toml", "ftp_w = 250\ncourse = 4\n");
    let loaded = Settings::load(&path);
    assert_eq!(loaded.settings.ftp_w, 250);
    assert_eq!(loaded.settings.course.route_id(), Some("penguin_pass"));
    let warning = loaded.warning.expect("course warning");
    assert!(warning.contains("course"), "{warning}");
}

#[test]
fn out_of_range_and_non_finite_values_are_clamped() {
    let dir = TempDir::new();
    let path = write(
        &dir,
        "wild.toml",
        "\
rider_mass_kg = 500
bike_mass_kg = -inf
ftp_w = nan
trainer_difficulty = inf
dashboard_port = 80
fullscreen = false
",
    );
    let original = fs::read_to_string(&path).expect("fixture");
    let loaded = Settings::load(&path);
    assert_eq!(fs::read_to_string(&path).expect("untouched"), original);
    assert_eq!(loaded.settings.rider_mass_kg, 200.0);
    assert_eq!(loaded.settings.bike_mass_kg, 4.0);
    assert_eq!(loaded.settings.ftp_w, 200);
    assert_eq!(loaded.settings.trainer_difficulty, 1.0);
    assert_eq!(loaded.settings.dashboard_port, 1024);
    assert!(!loaded.settings.fullscreen);
    let warning = loaded.warning.expect("corrections are reported");
    assert!(warning.contains("rider_mass_kg"), "{warning}");
    assert!(warning.contains("bike_mass_kg"), "{warning}");
    assert!(warning.contains("ftp_w"), "{warning}");
    assert!(warning.contains("trainer_difficulty"), "{warning}");
    assert!(warning.contains("dashboard_port"), "{warning}");

    let in_memory = Settings {
        rider_mass_kg: f32::NAN,
        bike_mass_kg: f32::NEG_INFINITY,
        trainer_difficulty: f32::INFINITY,
        ..Settings::default()
    };
    let normalized = in_memory.normalized();
    assert_eq!(normalized.rider_mass_kg, 75.0);
    assert_eq!(normalized.bike_mass_kg, 4.0);
    assert_eq!(normalized.trainer_difficulty, 1.0);

    let saved = dir.path().join("saved.toml");
    in_memory.save(&saved).expect("save clamps");
    let round = Settings::load(&saved);
    assert_eq!(round.warning, None, "{:?}", round.warning);
    assert_eq!(round.settings.rider_mass_kg, 75.0);
    assert_eq!(round.settings.bike_mass_kg, 4.0);
    assert_eq!(round.settings.trainer_difficulty, 1.0);
}

#[test]
fn save_is_atomic_and_creates_the_parent_directory() {
    let dir = TempDir::new();
    let path = dir.path().join("a").join("b").join("penguin-pass.toml");
    assert!(!path.parent().expect("parent").exists());
    Settings::default().save(&path).expect("save");
    assert!(path.is_file());
    assert!(tmp_files(path.parent().expect("parent")).is_empty());
    assert!(tmp_files(dir.path()).is_empty());
}

#[test]
fn audio_settings_round_trip_and_a_missing_key_uses_the_default() {
    let dir = TempDir::new();
    let path = dir.path().join("audio.toml");
    let settings = Settings {
        ambient_volume: 25,
        effects_volume: 80,
        announcer_volume: 85,
        rider_breathing: true,
        announcer: "male".to_owned(),
        ..Settings::default()
    };
    settings.save(&path).expect("save");
    let loaded = Settings::load(&path);
    assert_eq!(loaded.warning, None);
    assert_eq!(loaded.settings.ambient_volume, 25);
    assert_eq!(loaded.settings.effects_volume, 80);
    assert_eq!(loaded.settings.announcer_volume, 85);
    assert!(loaded.settings.rider_breathing);
    assert_eq!(loaded.settings.announcer, "male");

    let older = write(&dir, "older-audio.toml", "music_volume = 10\n");
    let loaded = Settings::load(&older);
    assert_eq!(loaded.settings.music_volume, 10);
    assert_eq!(loaded.settings.ambient_volume, DEFAULT_MUSIC_VOLUME);
    assert_eq!(loaded.settings.effects_volume, DEFAULT_MUSIC_VOLUME);
    assert_eq!(loaded.settings.announcer_volume, DEFAULT_ANNOUNCER_VOLUME);
    assert!(!loaded.settings.rider_breathing);
    assert_eq!(loaded.settings.announcer, "male");

    let reduced = write(
        &dir,
        "reduced-announcer.toml",
        "announcer = \"female_reduced\"\n",
    );
    let loaded = Settings::load(&reduced);
    assert_eq!(loaded.warning, None);
    assert_eq!(loaded.settings.announcer, "female_reduced");

    let junk = write(&dir, "junk-announcer.toml", "announcer = \"puck\"\n");
    let loaded = Settings::load(&junk);
    assert_eq!(loaded.settings.announcer, "male");
    let warning = loaded.warning.expect("unknown announcer");
    assert!(warning.contains("announcer"), "{warning}");

    let hot = write(
        &dir,
        "hot-audio.toml",
        "ambient_volume = 250\neffects_volume = 250\nannouncer_volume = 250\n",
    );
    let loaded = Settings::load(&hot);
    assert_eq!(loaded.settings.ambient_volume, 100);
    assert_eq!(loaded.settings.effects_volume, 100);
    assert_eq!(loaded.settings.announcer_volume, 100);
    let warning = loaded.warning.expect("out of range");
    assert!(warning.contains("ambient_volume"), "{warning}");
    assert!(warning.contains("effects_volume"), "{warning}");
    assert!(warning.contains("announcer_volume"), "{warning}");
}

#[test]
fn legacy_tv_dashboard_keys_load_without_warnings() {
    let dir = TempDir::new();
    let path = write(
        &dir,
        "legacy.toml",
        "tv_dashboard_enabled = false\ntv_dashboard_port = 9000\n",
    );
    let loaded = Settings::load(&path);
    assert_eq!(loaded.warning, None, "{:?}", loaded.warning);
    assert!(!loaded.settings.dashboard_enabled);
    assert_eq!(loaded.settings.dashboard_port, 9000);
}

#[test]
fn heart_profile_round_trip_omission_and_clamping() {
    let dir = TempDir::new();
    let path = dir.path().join("heart.toml");
    let settings = Settings {
        resting_hr_bpm: Some(55),
        max_hr_bpm: Some(185),
        lthr_bpm: Some(160),
        ..Settings::default()
    };
    settings.save(&path).expect("save");
    let text = fs::read_to_string(&path).expect("read");
    assert!(text.contains("resting_hr_bpm = 55"), "{text}");
    let loaded = Settings::load(&path);
    assert_eq!(loaded.warning, None);
    assert_eq!(loaded.settings.resting_hr_bpm, Some(55));
    assert_eq!(loaded.settings.max_hr_bpm, Some(185));
    assert_eq!(loaded.settings.lthr_bpm, Some(160));
    assert_eq!(
        loaded.settings.heart_profile(),
        HeartProfile {
            resting_bpm: Some(55),
            max_bpm: Some(185),
            lthr_bpm: Some(160),
        }
    );

    let older = write(&dir, "older-heart.toml", "ftp_w = 210\n");
    let legacy = Settings::load(&older);
    assert_eq!(legacy.settings.resting_hr_bpm, None);
    assert_eq!(legacy.settings.max_hr_bpm, None);
    assert_eq!(legacy.settings.lthr_bpm, None);

    let wild = write(
        &dir,
        "wild-heart.toml",
        "resting_hr_bpm = 10\nmax_hr_bpm = 300\nlthr_bpm = 50\n",
    );
    let clamped = Settings::load(&wild);
    assert_eq!(clamped.settings.resting_hr_bpm, Some(30));
    assert_eq!(clamped.settings.max_hr_bpm, Some(230));
    assert_eq!(clamped.settings.lthr_bpm, Some(100));
    let warning = clamped.warning.expect("clamp notes");
    assert!(warning.contains("resting_hr_bpm"), "{warning}");
    assert!(warning.contains("max_hr_bpm"), "{warning}");
    assert!(warning.contains("lthr_bpm"), "{warning}");
}

#[test]
fn cast_settings_default_round_trip_and_normalize() {
    let defaults = Settings::default();
    assert_eq!(defaults.cast_quality, "1080p");
    assert_eq!(defaults.cast_delay_s, 0.0);

    let dir = TempDir::new();
    let path = dir.path().join("cast.toml");
    let settings = Settings {
        cast_quality: "720p".to_owned(),
        cast_delay_s: 3.5,
        ..Settings::default()
    };
    settings.save(&path).expect("save");
    let loaded = Settings::load(&path);
    assert_eq!(loaded.warning, None);
    assert_eq!(loaded.settings.cast_quality, "720p");
    assert_eq!(loaded.settings.cast_delay_s, 3.5);
    for (raw, expected) in [("99", MAX_CAST_DELAY_S), ("-2", 0.0), ("nan", 0.0)] {
        let settings: Settings = toml::from_str(&format!("cast_delay_s = {raw}")).unwrap();
        assert_eq!(settings.cast_delay_s, expected);
    }

    let mixed = Settings {
        cast_quality: "720P".to_owned(),
        ..Settings::default()
    };
    assert_eq!(mixed.normalized().cast_quality, "720p");

    let junk = Settings {
        cast_quality: "  4k  ".to_owned(),
        ..Settings::default()
    };
    assert_eq!(junk.normalized().cast_quality, "1080p");

    let blank = Settings {
        cast_quality: "   ".to_owned(),
        ..Settings::default()
    };
    assert_eq!(blank.normalized().cast_quality, "1080p");
}

#[test]
fn wheel_circumference_m_loads_and_clamps() {
    let settings: Settings = toml::from_str("wheel_circumference_m = 2.4").unwrap();
    assert_eq!(settings.wheel_circumference_m, 2.4);

    let dir = TempDir::new();
    let path = write(&dir, "wheel.toml", "wheel_circumference_m = 9.0\n");
    let loaded = Settings::load(&path);
    assert_eq!(
        loaded.settings.wheel_circumference_m,
        MAX_WHEEL_CIRCUMFERENCE_M
    );
    let warning = loaded.warning.expect("wheel circumference was clamped");
    assert!(warning.contains("wheel_circumference_m"), "{warning}");
}

#[test]
fn failed_save_removes_the_temp_file() {
    let dir = TempDir::new();
    let path = dir.path().join("penguin-pass.toml");
    fs::create_dir(&path).expect("path is a directory");
    let error = Settings::default().save(&path);
    assert!(error.is_err(), "renaming onto a directory should fail");
    assert!(tmp_files(dir.path()).is_empty());
}
