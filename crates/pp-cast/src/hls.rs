//! Shared capture and FFmpeg H.264 settings, plus the optional HLS writer.

use crate::tv::{CastQuality, CastVideoFrame, VideoPixelFormat};
use std::collections::VecDeque;
use std::fs;
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

static HLS_DIR_SEQ: AtomicU64 = AtomicU64::new(0);

const PLACEHOLDER_RGBA: [u8; 4] = [15, 23, 33, 255];
// Give the receiver a playable runway before LOAD, not a single keyframe
// interval at the live edge. Keep older segments for slow playlist reloads.
const START_SEGMENTS: usize = 5;

/// One cast's bounded handoff. Keep accepting the actual game mix and picture
/// while FFmpeg probes its inputs, including during a hardware fallback.
pub(crate) struct CastInput {
    pub quality: CastQuality,
    pub cancelled: AtomicBool,
    started_at: Instant,
    playing_until_ms: AtomicU64,
    pub mix_rate_hz: u32,
    latest_frame: Mutex<Option<(Instant, CastVideoFrame)>>,
    pub frame_ready: tokio::sync::Notify,
    audio: Mutex<VecDeque<[f32; 2]>>,
}

impl CastInput {
    pub fn new(quality: CastQuality, mix_rate_hz: u32) -> Self {
        Self {
            quality,
            cancelled: AtomicBool::new(false),
            started_at: Instant::now(),
            playing_until_ms: AtomicU64::new(0),
            mix_rate_hz,
            latest_frame: Mutex::new(None),
            frame_ready: tokio::sync::Notify::new(),
            audio: Mutex::new(VecDeque::with_capacity(mix_rate_hz as usize / 8)),
        }
    }

    // Keep the receiver heartbeat private to this stream. A late report from
    // a previous TV cannot enable grades for the next one.
    pub fn confirm_playback_for(&self, duration: Duration) {
        let until = self.started_at.elapsed() + duration;
        self.playing_until_ms
            .store(until.as_millis() as u64, Ordering::Relaxed);
    }

    pub fn is_playing(&self) -> bool {
        self.started_at.elapsed().as_millis()
            < u128::from(self.playing_until_ms.load(Ordering::Relaxed))
    }

    pub fn push_frame(&self, frame: CastVideoFrame) {
        if let Ok(mut slot) = self.latest_frame.try_lock() {
            *slot = Some((Instant::now(), frame));
            drop(slot);
            self.frame_ready.notify_one();
        }
    }

    pub fn take_frame(&self) -> Option<(Instant, CastVideoFrame)> {
        self.latest_frame.lock().expect("cast video").take()
    }

    pub fn push_audio(&self, frames: &[[f32; 2]]) {
        // At most 125 ms of stereo. After a stall prefer fresh samples to
        // playing the backlog further and further behind the picture.
        let limit = self.mix_rate_hz as usize / 8;
        if let Ok(mut audio) = self.audio.try_lock() {
            let frames = &frames[frames.len().saturating_sub(limit)..];
            let stale = (audio.len() + frames.len()).saturating_sub(limit);
            audio.drain(..stale);
            audio.extend(frames);
        }
    }

    pub fn read_audio(&self, frames: &mut [[f32; 2]]) {
        let mut audio = self.audio.lock().expect("cast audio");
        // After negotiation or a stall, keep just two periods of mixer jitter
        // beyond this packet instead of carrying the startup backlog forever.
        let stale = audio.len().saturating_sub(frames.len() * 3);
        audio.drain(..stale);
        let count = frames.len().min(audio.len());
        let (front, back) = audio.as_slices();
        let split = front.len().min(count);
        frames[..split].copy_from_slice(&front[..split]);
        frames[split..count].copy_from_slice(&back[..count - split]);
        audio.drain(..count);
        drop(audio);
        frames[count..].fill([0.0; 2]);
    }
}

pub(crate) struct HlsEncoder {
    dir: PathBuf,
    child: Child,
    input: Arc<CastInput>,
    start: Instant,
    stop: Arc<AtomicBool>,
    writers: Vec<JoinHandle<()>>,
}

impl HlsEncoder {
    fn start_with_mode(input: &Arc<CastInput>, vaapi: bool) -> Result<Self, String> {
        let seq = HLS_DIR_SEQ.fetch_add(1, Ordering::Relaxed);
        let dir = std::env::temp_dir().join(format!("pp-cast-hls-{}-{seq}", std::process::id()));
        let (reader, mut audio) = io::pipe().map_err(|err| format!("cast audio pipe: {err}"))?;
        fs::create_dir(&dir).map_err(|err| format!("create hls dir: {err}"))?;
        let child = spawn_ffmpeg(&dir, input, reader, vaapi).inspect_err(|_| {
            let _ = fs::remove_dir(&dir);
        })?;
        let mut encoder = Self {
            dir,
            child,
            input: Arc::clone(input),
            start: Instant::now(),
            stop: Arc::new(AtomicBool::new(false)),
            writers: Vec::new(),
        };
        let mut video = encoder.child.stdin.take().expect("piped video");
        let (w, h) = input.quality.dimensions();
        let mut rgba = vec![0; (w * h * 4) as usize];
        fill_solid_rgba(&mut rgba, w, h);
        let fps = u64::from(input.quality.fps());
        let rate = u64::from(input.mix_rate_hz);
        encoder.pace("pp-cast-video", move |input, _| {
            if let Some((_, frame)) = input.take_frame() {
                normalize_frame(&frame, w, h, &mut rgba);
            }
            video.write_all(&rgba)
        })?;

        // FFmpeg can read either input first. Independent writers prevent a
        // full video pipe from starving audio (or vice versa) during probing.
        let mut frames = Vec::new();
        let mut pcm = Vec::new();
        encoder.pace("pp-cast-audio", move |input, tick| {
            let count = (tick + 1) * rate / fps - tick * rate / fps;
            frames.resize(count as usize, [0.0; 2]);
            // Match the async GPU readback delay and absorb mixer block jitter.
            if tick >= 2 {
                input.read_audio(&mut frames);
            }
            pcm.clear();
            pcm.extend(
                frames
                    .iter()
                    .flatten()
                    .flat_map(|sample| sample.to_le_bytes()),
            );
            audio.write_all(&pcm)
        })?;
        Ok(encoder)
    }

    fn pace(
        &mut self,
        name: &str,
        mut write: impl FnMut(&CastInput, u64) -> io::Result<()> + Send + 'static,
    ) -> Result<(), String> {
        let stop = Arc::clone(&self.stop);
        let input = Arc::clone(&self.input);
        let start = self.start;
        let fps = input.quality.fps();
        let writer = thread::Builder::new()
            .name(name.to_owned())
            .spawn(move || {
                for tick in 0.. {
                    let due = Duration::from_secs_f64(tick as f64 / fps as f64);
                    thread::sleep(due.saturating_sub(start.elapsed()));
                    if stop.load(Ordering::Relaxed)
                        || input.cancelled.load(Ordering::Relaxed)
                        || write(&input, tick).is_err()
                    {
                        break;
                    }
                }
            })
            .map_err(|err| format!("spawn {name}: {err}"))?;
        self.writers.push(writer);
        Ok(())
    }

    pub(crate) fn start_ready(input: &Arc<CastInput>, timeout: Duration) -> Result<Self, String> {
        if Path::new("/dev/dri/renderD128").exists()
            && let Ok(mut enc) = Self::start_with_mode(input, true)
        {
            match enc.wait_ready(timeout) {
                Ok(()) => return Ok(enc),
                Err(_) if !input.cancelled.load(Ordering::Relaxed) => {}
                Err(msg) => return Err(msg),
            }
        }
        let mut enc = Self::start_with_mode(input, false)?;
        enc.wait_ready(timeout)?;
        Ok(enc)
    }

    pub(crate) fn dir(&self) -> &Path {
        &self.dir
    }

    /// The receiver can start far behind the newest segment. Seek inside
    /// the published window, never past a segment FFmpeg is still writing.
    pub(crate) fn live_seek_target(&self, current_s: f32) -> Option<f32> {
        let playlist = fs::read_to_string(self.dir.join("stream.m3u8")).ok()?;
        catch_up_position(&playlist, current_s)
    }

    fn wait_ready(&mut self, timeout: Duration) -> Result<(), String> {
        let playlist = self.dir.join("stream.m3u8");
        let deadline = Instant::now() + timeout;
        loop {
            if self.input.cancelled.load(Ordering::Relaxed) {
                return Err("cast stopped".to_owned());
            }
            if let Ok(Some(status)) = self.child.try_wait() {
                return Err(format!(
                    "FFmpeg exited ({status}); check H.264 and AAC support"
                ));
            }
            if playlist.is_file()
                && let Ok(body) = fs::read_to_string(&playlist)
                && body.lines().filter(|line| line.ends_with(".ts")).count() >= START_SEGMENTS
            {
                return Ok(());
            }
            if Instant::now() >= deadline {
                return Err("timed out waiting for hls".to_owned());
            }
            thread::sleep(Duration::from_millis(50));
        }
    }
}

// One closed GOP per second, numbered from zero. Use the playlist rather
// than wall time so encoder stalls cannot overshoot the edge. Cast reserves
// roughly three target durations; skip a seek if already near that point.
fn catch_up_position(playlist: &str, current_s: f32) -> Option<f32> {
    let last = playlist.lines().rev().find(|line| line.ends_with(".ts"))?;
    let number = last
        .strip_prefix("seg_")?
        .strip_suffix(".ts")?
        .parse::<u32>()
        .ok()?;
    let published_s = number as f32 + 1.0;
    (published_s - current_s > 5.0).then_some(published_s - 3.0)
}

impl Drop for HlsEncoder {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Relaxed);
        // Close both read ends before joining potentially blocked writers.
        let _ = self.child.kill();
        let _ = self.child.wait();
        for writer in self.writers.drain(..) {
            let _ = writer.join();
        }
        let _ = fs::remove_dir_all(&self.dir);
    }
}

fn spawn_ffmpeg(
    dir: &Path,
    input: &CastInput,
    audio: io::PipeReader,
    vaapi: bool,
) -> Result<Child, String> {
    let fps = input.quality.fps().to_string();
    let segment_pattern = dir.join("seg_%05d.ts");
    let playlist = dir.join("stream.m3u8");
    let segment_arg = segment_pattern.display().to_string();
    let playlist_arg = playlist.display().to_string();

    let mut cmd = video_input(input.quality, vaapi);
    cmd.args([
        "-f",
        "f32le",
        "-ar",
        &input.mix_rate_hz.to_string(),
        "-ac",
        "2",
        "-probesize",
        "32",
        "-i",
        "pipe:1",
        "-map",
        "0:v",
        "-map",
        "1:a",
    ]);
    h264_output(&mut cmd, input.quality, vaapi);
    cmd.args([
        "-g",
        &fps,
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-b:a",
        "128k",
        "-f",
        "hls",
        "-hls_time",
        "1",
        "-hls_list_size",
        "12",
        "-hls_delete_threshold",
        "4",
        "-hls_flags",
        "delete_segments+independent_segments+temp_file",
        "-hls_segment_filename",
        &segment_arg,
        &playlist_arg,
    ]);
    // Output is exclusively to files, so fd 1 is free for the second input.
    cmd.stdin(Stdio::piped())
        .stdout(audio)
        .spawn()
        .map_err(|err| format!("spawn ffmpeg: {err}"))
}

pub(crate) fn video_input(quality: CastQuality, vaapi: bool) -> Command {
    let (width, height) = quality.dimensions();
    let size = format!("{width}x{height}");
    let fps = quality.fps().to_string();
    let mut cmd = Command::new("ffmpeg");
    cmd.args(["-hide_banner", "-loglevel", "error", "-nostdin"]);
    if vaapi {
        cmd.args(["-vaapi_device", "/dev/dri/renderD128"]);
    }
    cmd.args([
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgba",
        "-s",
        &size,
        "-r",
        &fps,
        "-probesize",
        "32",
        "-i",
        "pipe:0",
    ]);
    cmd
}

pub(crate) fn h264_output(cmd: &mut Command, quality: CastQuality, vaapi: bool) {
    if vaapi {
        cmd.args([
            "-vf",
            "format=nv12,hwupload",
            "-c:v",
            "h264_vaapi",
            "-bf",
            "0",
        ]);
    } else {
        cmd.args([
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-tune",
            "zerolatency",
            "-pix_fmt",
            "yuv420p",
            "-profile:v",
            "high",
            "-level",
            "4.1",
            "-sc_threshold",
            "0",
        ]);
    }
    let (bitrate, peak, buffer) = match quality {
        CastQuality::Hd720 => ("2500k", "3M", "5M"),
        CastQuality::FullHd1080 => ("4M", "5M", "8M"),
    };
    cmd.args(["-b:v", bitrate, "-maxrate", peak, "-bufsize", buffer]);
}

fn fill_solid_rgba(buf: &mut [u8], width: u32, height: u32) {
    let row = usize::try_from(width).unwrap_or(0) * 4;
    let rows = usize::try_from(height).unwrap_or(0);
    for y in 0..rows {
        let start = y * row;
        let end = start + row;
        let Some(row_slice) = buf.get_mut(start..end) else {
            break;
        };
        for px in row_slice.as_chunks_mut::<4>().0 {
            px.copy_from_slice(&PLACEHOLDER_RGBA);
        }
    }
}

pub(crate) fn normalize_frame(frame: &CastVideoFrame, tw: u32, th: u32, out: &mut [u8]) {
    let expected = usize::try_from(tw)
        .and_then(|w| usize::try_from(th).map(|h| w * h * 4))
        .unwrap_or(0);
    if out.len() != expected {
        return;
    }
    if frame.width == tw
        && frame.height == th
        && frame.format == VideoPixelFormat::Rgba8
        && frame.data.len() == expected
    {
        out.copy_from_slice(&frame.data);
        return;
    }
    if frame.width == tw
        && frame.height == th
        && frame.format == VideoPixelFormat::Bgra8
        && frame.data.len() == expected
    {
        for (src, dst) in frame
            .data
            .as_chunks::<4>()
            .0
            .iter()
            .zip(out.as_chunks_mut::<4>().0)
        {
            dst[0] = src[2];
            dst[1] = src[1];
            dst[2] = src[0];
            dst[3] = src[3];
        }
        return;
    }
    fill_solid_rgba(out, tw, th);
    if frame.width == 0 || frame.height == 0 {
        return;
    }
    let sw = frame.width;
    let sh = frame.height;
    let bpp = frame.format.bytes_per_pixel();
    let Ok(row_in) = usize::try_from(sw).map(|w| w * bpp) else {
        return;
    };
    let Ok(tw_usize) = usize::try_from(tw) else {
        return;
    };
    for y in 0..th {
        let sy = y * sh / th;
        for x in 0..tw {
            let sx = x * sw / tw;
            let Ok(src_off) = usize::try_from(sy)
                .and_then(|row_y| usize::try_from(sx).map(|col_x| row_y * row_in + col_x * bpp))
            else {
                continue;
            };
            let Ok(dst_off) = usize::try_from(y)
                .and_then(|row_y| usize::try_from(x).map(|col_x| (row_y * tw_usize + col_x) * 4))
            else {
                continue;
            };
            let src_px = frame.data.get(src_off..src_off + bpp);
            let dst_px = out.get_mut(dst_off..dst_off + 4);
            let (Some(src_px), Some(dst_px)) = (src_px, dst_px) else {
                continue;
            };
            match frame.format {
                VideoPixelFormat::Rgba8 => dst_px.copy_from_slice(src_px),
                VideoPixelFormat::Bgra8 => {
                    dst_px[0] = src_px[2];
                    dst_px[1] = src_px[1];
                    dst_px[2] = src_px[0];
                    dst_px[3] = src_px[3];
                }
                VideoPixelFormat::Rgb8 => {
                    dst_px[0] = src_px[0];
                    dst_px[1] = src_px[1];
                    dst_px[2] = src_px[2];
                    dst_px[3] = 255;
                }
                VideoPixelFormat::Bgr8 => {
                    dst_px[0] = src_px[2];
                    dst_px[1] = src_px[1];
                    dst_px[2] = src_px[0];
                    dst_px[3] = 255;
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn catch_up_uses_the_rolling_playlist_and_leaves_a_safety_margin() {
        let playlist = "#EXTM3U\n#EXTINF:1,\nseg_00112.ts\n#EXTINF:1,\nseg_00113.ts\n";
        assert_eq!(catch_up_position(playlist, 104.0), Some(111.0));
        assert_eq!(catch_up_position(playlist, 109.0), None);
        assert_eq!(catch_up_position(playlist, 114.0), None);
        assert_eq!(catch_up_position("#EXTM3U\n", 1.0), None);
    }

    #[test]
    fn mix_preserves_stereo_drops_stale_frames_and_pads_underruns() {
        let input = CastInput::new(CastQuality::Hd720, 32);
        let samples = [[0.1, -0.2], [0.3, -0.4], [0.5, -0.6], [0.7, -0.8]];
        input.push_audio(&samples[..3]);
        input.push_audio(&samples);
        let mut out = [[1.0; 2]; 5];
        input.read_audio(&mut out[..2]);
        assert_eq!(&out[..2], &samples[..2]);
        input.push_audio(&samples[..1]);
        input.read_audio(&mut out);
        assert_eq!(&out[..3], &[samples[2], samples[3], samples[0]]);
        assert_eq!(&out[3..], &[[0.0; 2]; 2]);
        input.push_audio(&[[1.0; 2]; 10]);
        assert_eq!(input.audio.lock().unwrap().len(), 4);
    }

    #[test]
    #[ignore = "requires FFmpeg with libx264, AAC and H.264 decoding"]
    fn live_segment_decodes_game_pixels_and_stereo_audio() {
        let input = Arc::new(CastInput::new(CastQuality::Hd720, 44_100));
        let (width, height) = input.quality.dimensions();
        input.push_frame(CastVideoFrame {
            width,
            height,
            format: VideoPixelFormat::Rgba8,
            data: [240, 20, 10, 255].repeat((width * height) as usize),
        });
        // A left-only 441 Hz tone, then no more audio. Silence must not
        // prevent the player from building its startup buffer.
        let tone: Vec<_> = (0..4410)
            .map(|i| [(i as f32 * std::f32::consts::TAU / 100.0).sin() * 0.4, 0.0])
            .collect();
        input.push_audio(&tone);
        let mut enc = HlsEncoder::start_with_mode(&input, false).unwrap();
        enc.wait_ready(Duration::from_secs(8)).unwrap();
        let playlist = fs::read_to_string(enc.dir().join("stream.m3u8")).unwrap();
        assert!(playlist.matches("#EXTINF:").count() >= START_SEGMENTS);
        assert!(!playlist.contains("#EXT-X-ENDLIST"));
        assert_eq!(enc.live_seek_target(4.0), None);
        let decode = |args: &[&str]| {
            let output = Command::new("ffmpeg")
                .args(["-v", "error", "-i"])
                .arg(enc.dir().join("seg_00000.ts"))
                .args(args)
                .arg("pipe:1")
                .output()
                .unwrap();
            assert!(output.status.success(), "{:?}", output.stderr);
            output.stdout
        };
        let pixels = decode(&["-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo"]);
        assert_eq!(pixels.len(), (width * height * 3) as usize);
        assert!(pixels[0] > 200 && pixels[1] < 50 && pixels[2] < 50);
        let pcm = decode(&["-map", "0:a", "-f", "f32le"]);
        let frames = pcm.as_chunks::<8>().0;
        assert!((45_000..=51_000).contains(&frames.len()));
        let peak = |offset| {
            frames
                .iter()
                .map(|s| f32::from_le_bytes(s[offset..offset + 4].try_into().unwrap()).abs())
                .fold(0.0, f32::max)
        };
        assert!(peak(0) > 0.2 && peak(4) < 0.01);
        let dir = enc.dir().to_owned();
        drop(enc);
        assert!(!dir.exists());
    }
}
