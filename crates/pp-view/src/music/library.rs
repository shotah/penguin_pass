//! Manifest parse, folder inspect, and display names.

use serde::Deserialize;

/// Ride music flavor. Filters bundled tracks when the rider has no custom folder.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum CourseMood {
    /// High-energy climbs and sprints.
    #[default]
    Energetic,
    /// Steady tempo and rolling roads.
    Cruising,
    /// Open roads and sparse arrangements.
    Solitary,
}

/// Song arrangement tag on a bundled track. Course mood picks a playlist subset.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum SongMood {
    /// Peaceful, yoga-studio calm.
    Still,
    /// Village squares and meadow strolls.
    Village,
    /// Sunny, open, inviting tempo.
    Bright,
    /// Bouncy, playful, sunny or odd.
    Whimsy,
    /// Synth groove, get the ride rolling.
    Cruise,
    /// Punchy momentum and forward drive.
    Drive,
    /// Epic climbs and fanfares.
    Heroic,
    /// Drums, scary, volcanic intensity.
    Chase,
    /// Outer space, quiet, eerie emptiness.
    Void,
}

impl SongMood {
    #[must_use]
    pub fn parse(s: &str) -> Option<Self> {
        match s.to_ascii_lowercase().as_str() {
            "still" => Some(Self::Still),
            "village" => Some(Self::Village),
            "bright" => Some(Self::Bright),
            "whimsy" => Some(Self::Whimsy),
            "cruise" => Some(Self::Cruise),
            "drive" => Some(Self::Drive),
            "heroic" => Some(Self::Heroic),
            "chase" => Some(Self::Chase),
            "void" => Some(Self::Void),
            _ => None,
        }
    }

    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Still => "still",
            Self::Village => "village",
            Self::Bright => "bright",
            Self::Whimsy => "whimsy",
            Self::Cruise => "cruise",
            Self::Drive => "drive",
            Self::Heroic => "heroic",
            Self::Chase => "chase",
            Self::Void => "void",
        }
    }
}

/// Listen-context tag on a bundled track. Playlist filtering stays mood-only.
#[must_use]
pub fn parse_listen_tag(s: &str) -> Option<&'static str> {
    match s.to_ascii_lowercase().as_str() {
        "peaceful" => Some("peaceful"),
        "zen" => Some("zen"),
        "quiet" => Some("quiet"),
        "eerie" => Some("eerie"),
        "expansive" => Some("expansive"),
        "epic" => Some("epic"),
        "building" => Some("building"),
        "ramping" => Some("ramping"),
        "synth" => Some("synth"),
        "upbeat" => Some("upbeat"),
        "cyberpunk" => Some("cyberpunk"),
        "fun" => Some("fun"),
        "joyful" => Some("joyful"),
        "sunny" => Some("sunny"),
        "bouncy" => Some("bouncy"),
        "whimsical" => Some("whimsical"),
        "playful" => Some("playful"),
        "jrpg" => Some("jrpg"),
        "orchestral" => Some("orchestral"),
        "grand" => Some("grand"),
        "battle" => Some("battle"),
        "crystal" => Some("crystal"),
        "silly" => Some("silly"),
        "comical" => Some("comical"),
        "lighthearted" => Some("lighthearted"),
        "fast" => Some("fast"),
        "repetitive" => Some("repetitive"),
        "driving" => Some("driving"),
        "eight-bit" => Some("eight-bit"),
        "mario" => Some("mario"),
        "mystical" => Some("mystical"),
        "enchanting" => Some("enchanting"),
        "piano" => Some("piano"),
        "dark" => Some("dark"),
        "moody" => Some("moody"),
        "background" => Some("background"),
        "echoes" => Some("echoes"),
        "jazz" => Some("jazz"),
        "longing" => Some("longing"),
        "chasing" => Some("chasing"),
        "scary" => Some("scary"),
        "drums" => Some("drums"),
        "volcano" => Some("volcano"),
        "space" => Some("space"),
        "addams" => Some("addams"),
        "harry-potter" => Some("harry-potter"),
        "final-fantasy" => Some("final-fantasy"),
        "town" => Some("town"),
        "slog" => Some("slog"),
        "straights" => Some("straights"),
        "ride" => Some("ride"),
        "energetic" => Some("energetic"),
        "cruising" => Some("cruising"),
        "moving" => Some("moving"),
        _ => None,
    }
}

impl CourseMood {
    #[must_use]
    pub fn parse(s: &str) -> Option<Self> {
        match s.to_ascii_lowercase().as_str() {
            "energetic" => Some(Self::Energetic),
            "cruising" => Some(Self::Cruising),
            "solitary" => Some(Self::Solitary),
            _ => None,
        }
    }

    /// True when a bundled track with this song mood may play on the ride.
    #[must_use]
    pub fn allows_song_mood(self, mood: SongMood) -> bool {
        match self {
            Self::Solitary => matches!(mood, SongMood::Still | SongMood::Void),
            Self::Cruising => {
                matches!(
                    mood,
                    SongMood::Village | SongMood::Bright | SongMood::Cruise
                )
            }
            Self::Energetic => {
                matches!(mood, SongMood::Drive | SongMood::Heroic | SongMood::Chase)
            }
        }
    }

    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Energetic => "energetic",
            Self::Cruising => "cruising",
            Self::Solitary => "solitary",
        }
    }

    #[must_use]
    pub const fn label(self) -> &'static str {
        match self {
            Self::Energetic => "Energetic",
            Self::Cruising => "Cruising",
            Self::Solitary => "Solitary",
        }
    }
}

/// Ride palette: granular moods, one bundled file, or silence for ambience.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum MusicPalette {
    /// Play bundled tracks matching any of these granular moods.
    Moods(Vec<SongMood>),
    /// Play one dedicated bundled track by bare file name (e.g. `"battle-theme-a.mp3"`).
    Track(String),
    /// Fade music out so ambient world sound owns this zone.
    Silent,
}

impl MusicPalette {
    #[must_use]
    pub fn from_course_mood(mood: CourseMood) -> Self {
        let mut moods = Vec::new();
        for candidate in [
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
            if mood.allows_song_mood(candidate) {
                moods.push(candidate);
            }
        }
        moods.sort();
        moods.dedup();
        Self::Moods(moods)
    }

    #[must_use]
    pub fn parse(spec: &str) -> Option<Self> {
        let trimmed = spec.trim();
        if trimmed.is_empty() {
            return None;
        }
        if trimmed.eq_ignore_ascii_case("silent") {
            return Some(Self::Silent);
        }
        if let Some(mood) = CourseMood::parse(trimmed) {
            return Some(Self::from_course_mood(mood));
        }
        const TRACK_PREFIX: &str = "track:";
        if trimmed.len() > TRACK_PREFIX.len()
            && trimmed
                .as_bytes()
                .get(..TRACK_PREFIX.len())
                .is_some_and(|prefix| prefix.eq_ignore_ascii_case(TRACK_PREFIX.as_bytes()))
            && !trimmed.contains(',')
        {
            let file = trimmed[TRACK_PREFIX.len()..].trim();
            if pp_theme::is_valid_music_spec(trimmed) {
                return Some(Self::Track(file.to_ascii_lowercase()));
            }
            return None;
        }
        let mut moods = Vec::new();
        for token in trimmed.split(',') {
            let parsed = SongMood::parse(token.trim())?;
            moods.push(parsed);
        }
        if moods.is_empty() {
            return None;
        }
        moods.sort();
        moods.dedup();
        Some(Self::Moods(moods))
    }

    #[must_use]
    pub fn allows(&self, track: &TrackInfo) -> bool {
        match self {
            Self::Silent => false,
            Self::Track(file) => track_matches_file(track, file),
            Self::Moods(moods) => {
                track.moods.is_empty() || track.moods.iter().any(|m| moods.contains(m))
            }
        }
    }
}

#[must_use]
pub(crate) fn track_matches_file(track: &TrackInfo, file: &str) -> bool {
    track
        .path
        .rsplit('/')
        .next()
        .is_some_and(|name| name.eq_ignore_ascii_case(file))
}

/// One file the player can start.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TrackInfo {
    /// Stable id. Bundled tracks use the `res://` path. The rider's files use
    /// the absolute path.
    pub id: String,
    /// Path passed to the loader.
    pub path: String,
    /// Line for "now playing".
    pub display_name: String,
    /// Bundled song moods. Empty means every course mood.
    pub moods: Vec<SongMood>,
    /// Listen-context tags from the manifest. Empty for rider-folder files.
    pub tags: Vec<String>,
}

/// Bundled library after the manifest has been read.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Library {
    /// Menu track. Absent when the manifest has none.
    pub title: Option<TrackInfo>,
    /// Ride rotation, in manifest order. The shuffle reorders playback.
    pub rides: Vec<TrackInfo>,
}

/// A file the folder scan did not take.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SkippedFile {
    /// File name, not the full path.
    pub name: String,
    /// Short reason, such as `FLAC is not supported`.
    pub reason: String,
}

/// Result of pointing the ride music at a folder.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct FolderReport {
    /// Playable files.
    pub found: usize,
    /// Files left out, with reasons. Hidden files are omitted, not listed.
    pub skipped: Vec<SkippedFile>,
    /// Set when the folder itself could not be read. `found` is then zero.
    pub error: Option<String>,
}

impl FolderReport {
    /// One line for the settings row.
    ///
    /// `3 tracks found, 2 skipped (FLAC is not supported)`.
    #[must_use]
    pub fn summary(&self) -> String {
        let count = self.found;
        let found = if count == 1 {
            "1 track found".to_owned()
        } else {
            format!("{count} tracks found")
        };
        if let Some(error) = &self.error {
            return format!("{found} ({error})");
        }
        if self.skipped.is_empty() {
            return found;
        }
        let mut groups: Vec<(&str, usize)> = Vec::new();
        for skip in &self.skipped {
            if let Some(group) = groups.iter_mut().find(|group| group.0 == skip.reason) {
                group.1 += 1;
            } else {
                groups.push((skip.reason.as_str(), 1));
            }
        }
        let mut text = found;
        for (reason, count) in groups {
            text.push_str(&format!(", {count} skipped ({reason})"));
        }
        text
    }
}

/// Split a directory listing into playable names and the rest.
///
/// Names are file names, not paths. Hidden names (a leading `.`) are dropped.
/// Playable names come back sorted by the lower-case name, then the original
/// spelling, so the order does not depend on the filesystem.
#[must_use]
pub fn inspect_names<I, S>(names: I) -> (Vec<String>, FolderReport)
where
    I: IntoIterator<Item = S>,
    S: AsRef<str>,
{
    let mut playable = Vec::new();
    let mut skipped = Vec::new();
    for name in names {
        let name = name.as_ref();
        if name.is_empty() || name.starts_with('.') {
            continue;
        }
        let file_name = name.rsplit(['/', '\\']).next().unwrap_or(name);
        if file_name.starts_with('.') {
            continue;
        }
        match playable_extension(file_name) {
            Ok(()) => playable.push(file_name.to_owned()),
            Err(reason) => skipped.push(SkippedFile {
                name: file_name.to_owned(),
                reason,
            }),
        }
    }
    playable.sort_by(|left, right| {
        left.to_ascii_lowercase()
            .cmp(&right.to_ascii_lowercase())
            .then_with(|| left.cmp(right))
    });
    let found = playable.len();
    (
        playable,
        FolderReport {
            found,
            skipped,
            error: None,
        },
    )
}

/// "now playing" text for a file that is not in the manifest.
///
/// The extension is removed. Hyphens and underscores become spaces.
#[must_use]
pub fn display_name_from_file(name: &str) -> String {
    let base = name.rsplit(['/', '\\']).next().unwrap_or(name);
    let stem = match base.rsplit_once('.') {
        Some((stem, _)) if !stem.is_empty() => stem,
        _ => base,
    };
    let pretty = stem
        .split(['-', '_'])
        .filter(|part| !part.is_empty())
        .collect::<Vec<_>>()
        .join(" ");
    if pretty.is_empty() {
        base.to_owned()
    } else {
        pretty
    }
}

fn playable_extension(file_name: &str) -> Result<(), String> {
    let Some((stem, extension)) = file_name.rsplit_once('.') else {
        return Err("file type is not supported".to_owned());
    };
    if stem.is_empty() {
        return Err("file type is not supported".to_owned());
    }
    if extension.eq_ignore_ascii_case("mp3")
        || extension.eq_ignore_ascii_case("ogg")
        || extension.eq_ignore_ascii_case("wav")
    {
        Ok(())
    } else if extension.is_empty() {
        Err("file type is not supported".to_owned())
    } else {
        Err(format!(
            "{} is not supported",
            extension.to_ascii_uppercase()
        ))
    }
}

/// One row of `music.json`.
#[derive(Debug, Deserialize)]
struct ManifestTrack {
    file: String,
    title: String,
    artist: String,
    role: String,
    duration_secs: f64,
    source_page: String,
    download_url: String,
    licence: String,
    retrieved: String,
    sha256: String,
    #[serde(default)]
    moods: Vec<String>,
    #[serde(default)]
    tags: Vec<String>,
}

#[derive(Debug, Deserialize)]
struct ManifestFile {
    tracks: Vec<ManifestTrack>,
}

/// Build the bundled library from `music.json`.
///
/// `path_prefix` is prepended to each file name (`res://assets/music/`).
/// The first `title` row is the menu track. Later title rows are ignored so
/// they are not shuffled into the ride. A licence that does not say CC0 is
/// rejected: bundled music stays public domain.
///
/// # Errors
///
/// Returns an error when the JSON is unreadable, a row is missing a field,
/// a role is unknown, or a licence is not CC0.
pub fn library_from_manifest(json: &str, path_prefix: &str) -> Result<Library, String> {
    let file: ManifestFile = serde_json::from_str(json).map_err(|error| error.to_string())?;
    let mut library = Library::default();
    for track in file.tracks {
        if track.file.is_empty() || track.file.contains("..") || track.file.contains('/') {
            return Err(format!(
                "music file name '{}' is not a bare file",
                track.file
            ));
        }
        if !track.licence.to_ascii_uppercase().contains("CC0") {
            return Err(format!(
                "{} is not marked CC0 ({})",
                track.file, track.licence
            ));
        }
        // Fields the credits need. Reject a half-filled row at load time.
        if track.title.is_empty()
            || track.artist.is_empty()
            || track.source_page.is_empty()
            || track.download_url.is_empty()
            || track.retrieved.is_empty()
            || track.sha256.len() != 64
            || !track.duration_secs.is_finite()
            || track.duration_secs <= 0.0
        {
            return Err(format!("{} is missing credit fields", track.file));
        }
        let mut parsed_moods = Vec::new();
        for mood in &track.moods {
            let Some(parsed) = SongMood::parse(mood) else {
                return Err(format!("{} has unknown mood '{mood}'", track.file));
            };
            parsed_moods.push(parsed);
        }
        let mut parsed_tags = Vec::new();
        for tag in &track.tags {
            if SongMood::parse(tag).is_some() {
                return Err(format!("{} has mood in tags '{tag}'", track.file));
            }
            let Some(canonical) = parse_listen_tag(tag) else {
                return Err(format!("{} has unknown tag '{tag}'", track.file));
            };
            parsed_tags.push(canonical.to_owned());
        }
        let info = TrackInfo {
            id: format!("{path_prefix}{}", track.file),
            path: format!("{path_prefix}{}", track.file),
            display_name: track.title,
            moods: parsed_moods,
            tags: parsed_tags,
        };
        match track.role.to_ascii_lowercase().as_str() {
            "title" => {
                if library.title.is_none() {
                    library.title = Some(info.clone());
                }
                if !info.moods.is_empty() {
                    library.rides.push(info);
                }
            }
            "ride" => library.rides.push(info),
            other => return Err(format!("{} has unknown role '{other}'", track.file)),
        }
    }
    Ok(library)
}
