//! Types and pure helpers for Google Cast TV output.

use std::net::{IpAddr, UdpSocket};

/// Target resolution for mirroring and compatibility playback.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum CastQuality {
    Hd720,
    #[default]
    FullHd1080,
}

impl CastQuality {
    /// Width and height in pixels for this quality preset.
    pub fn dimensions(self) -> (u32, u32) {
        match self {
            Self::Hd720 => (1280, 720),
            Self::FullHd1080 => (1920, 1080),
        }
    }

    /// Nominal frame rate for the encoded stream.
    pub fn fps(self) -> u32 {
        30
    }

    /// Short label used in settings storage.
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Hd720 => "720p",
            Self::FullHd1080 => "1080p",
        }
    }

    /// Human-readable label for menus.
    pub fn label(self) -> &'static str {
        match self {
            Self::Hd720 => "720p (16:9)",
            Self::FullHd1080 => "1080p (16:9)",
        }
    }

    /// Parse a settings string; unknown values default to 1080p.
    pub fn parse(s: &str) -> Self {
        if s.eq_ignore_ascii_case("720p") {
            Self::Hd720
        } else {
            Self::FullHd1080
        }
    }
}

/// One Chromecast or Cast-capable TV discovered on the LAN.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CastDeviceInfo {
    /// Stable device id from mDNS TXT `id`, or the instance full name.
    pub id: String,
    /// Friendly name shown in the picker.
    pub name: String,
    /// Hardware model string from TXT `md`.
    pub model: String,
    /// IPv4 host string used for the Cast TLS socket.
    pub host: String,
    /// Cast control port (usually 8009).
    pub port: u16,
}

/// High-level Cast UI / session phase for the ride HUD.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub enum CastPhase {
    #[default]
    Idle,
    Scanning,
    Connecting {
        device_name: String,
    },
    Casting {
        device_name: String,
        width: u32,
        height: u32,
    },
    Error(String),
}

/// Raw pixel layout of a frame captured from the game viewport.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum VideoPixelFormat {
    Rgba8,
    Bgra8,
    Rgb8,
    Bgr8,
}

impl VideoPixelFormat {
    /// `ffmpeg` rawvideo `-pix_fmt` name.
    pub fn ffmpeg_pix_fmt(self) -> &'static str {
        match self {
            Self::Rgba8 => "rgba",
            Self::Bgra8 => "bgra",
            Self::Rgb8 => "rgb24",
            Self::Bgr8 => "bgr24",
        }
    }

    /// Bytes per pixel for this layout.
    pub fn bytes_per_pixel(self) -> usize {
        match self {
            Self::Rgba8 | Self::Bgra8 => 4,
            Self::Rgb8 | Self::Bgr8 => 3,
        }
    }
}

/// One video frame handed from Godot to the HLS encoder.
#[derive(Debug, Clone)]
pub struct CastVideoFrame {
    pub width: u32,
    pub height: u32,
    pub format: VideoPixelFormat,
    pub data: Vec<u8>,
}

/// Thread-safe snapshot of Cast discovery and playback for menus and HUD.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct CastSnapshot {
    pub phase: CastPhase,
    pub devices: Vec<CastDeviceInfo>,
    pub quality: CastQuality,
    /// Present only for HLS. Real-time mirroring has no HTTP stream.
    pub stream_url: Option<String>,
    pub error: Option<String>,
    /// Last TV that started a Cast session; kept when the scan list is cleared.
    pub last_device: Option<CastDeviceInfo>,
}

pub(crate) fn parse_cast_txt(
    fullname: &str,
    host: &str,
    port: u16,
    txt: &[(&str, &str)],
) -> Option<CastDeviceInfo> {
    let mut id: Option<String> = None;
    let mut friendly: Option<String> = None;
    let mut model: Option<String> = None;
    let mut ca: Option<String> = None;
    for &(key, value) in txt {
        match key {
            "id" => id = Some(String::from(value)),
            "fn" => friendly = Some(String::from(value)),
            "md" => model = Some(String::from(value)),
            "ca" => ca = Some(String::from(value)),
            _ => {}
        }
    }
    if let Some(ref ca_raw) = ca
        && let Ok(bits) = ca_raw.parse::<u32>()
        && bits & 0x01 == 0
    {
        return None;
    }
    Some(CastDeviceInfo {
        id: id.unwrap_or_else(|| fullname.to_owned()),
        name: friendly.unwrap_or_else(|| fullname.to_owned()),
        model: model.unwrap_or_else(|| "Chromecast".to_owned()),
        host: host.to_owned(),
        port,
    })
}

pub(crate) fn is_valid_hls_segment(name: &str) -> bool {
    if name.contains('/') || name.contains('\\') || name.contains("..") {
        return false;
    }
    if !name.starts_with("seg_") || !name.ends_with(".ts") {
        return false;
    }
    let digits = &name[4..name.len() - 3];
    if digits.is_empty() || digits.len() > 8 {
        return false;
    }
    digits.bytes().all(|byte| byte.is_ascii_digit())
}

/// Pick the local IPv4/IPv6 address used to reach `peer_host` without sending data.
pub(crate) fn pick_local_ip_for_peer(peer_host: &str, peer_port: u16) -> Option<IpAddr> {
    let socket = UdpSocket::bind("0.0.0.0:0").ok()?;
    if socket.connect((peer_host, peer_port)).is_err() {
        return None;
    }
    let local = socket.local_addr().ok()?;
    let ip = local.ip();
    match ip {
        IpAddr::V4(v4) if v4.is_unspecified() => None,
        IpAddr::V6(v6) if v6.is_unspecified() => None,
        _ => Some(ip),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cast_quality_parse_and_dimensions() {
        assert_eq!(CastQuality::parse("720p"), CastQuality::Hd720);
        assert_eq!(CastQuality::parse("720P"), CastQuality::Hd720);
        assert_eq!(CastQuality::parse("1080p"), CastQuality::FullHd1080);
        assert_eq!(CastQuality::parse("4k"), CastQuality::FullHd1080);
        assert_eq!(CastQuality::Hd720.dimensions(), (1280, 720));
        assert_eq!(CastQuality::FullHd1080.dimensions(), (1920, 1080));
        assert_eq!(CastQuality::default().label(), "1080p (16:9)");
        assert_eq!(CastQuality::Hd720.fps(), 30);
    }

    #[test]
    fn parse_cast_txt_tv_and_speaker() {
        let tv = parse_cast_txt(
            "Living Room._googlecast._tcp.local.",
            "192.168.1.10",
            8009,
            &[
                ("id", "abc"),
                ("fn", "Living Room TV"),
                ("md", "Chromecast"),
                ("ca", "4101"),
            ],
        )
        .expect("tv");
        assert_eq!(tv.name, "Living Room TV");
        assert_eq!(tv.id, "abc");

        assert!(
            parse_cast_txt(
                "Speaker._googlecast._tcp.local.",
                "192.168.1.11",
                8009,
                &[("ca", "4100"), ("fn", "Nest Audio")],
            )
            .is_none()
        );

        let no_ca = parse_cast_txt(
            "Unknown._googlecast._tcp.local.",
            "10.0.0.5",
            8009,
            &[("fn", "Office")],
        )
        .expect("no ca");
        assert_eq!(no_ca.model, "Chromecast");

        let fallbacks = parse_cast_txt("instance._googlecast._tcp.local.", "10.0.0.6", 8009, &[])
            .expect("fallbacks");
        assert_eq!(fallbacks.id, "instance._googlecast._tcp.local.");
        assert_eq!(fallbacks.name, "instance._googlecast._tcp.local.");
        assert_eq!(fallbacks.model, "Chromecast");
    }

    #[test]
    fn is_valid_hls_segment_rules() {
        assert!(is_valid_hls_segment("seg_00000.ts"));
        assert!(is_valid_hls_segment("seg_1.ts"));
        assert!(!is_valid_hls_segment("../secret"));
        assert!(!is_valid_hls_segment("stream.m3u8"));
        assert!(!is_valid_hls_segment("a/seg_00000.ts"));
        assert!(!is_valid_hls_segment("seg_00000.mp4"));
        assert!(!is_valid_hls_segment("seg_.ts"));
        assert!(!is_valid_hls_segment("seg_123456789.ts"));
    }

    #[test]
    fn pick_local_ip_for_peer_loopback() {
        let ip = pick_local_ip_for_peer("127.0.0.1", 9);
        assert!(ip.is_some());
        assert!(matches!(ip, Some(IpAddr::V4(_))));
    }
}
