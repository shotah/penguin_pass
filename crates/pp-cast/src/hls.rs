//! Live H.264 HLS segment writer backed by `ffmpeg`.

use crate::tv::{CastVideoFrame, VideoPixelFormat};
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

static HLS_DIR_SEQ: AtomicU64 = AtomicU64::new(0);

const PLACEHOLDER_RGBA: [u8; 4] = [15, 23, 33, 255];
const PACE_INTERVAL: Duration = Duration::from_millis(33);
const JOIN_BUDGET: Duration = Duration::from_secs(2);

pub(crate) struct HlsEncoder {
    dir: PathBuf,
    child: Mutex<Child>,
    latest_frame: Arc<Mutex<Option<CastVideoFrame>>>,
    stop: Arc<AtomicBool>,
    pacer: Option<JoinHandle<()>>,
}

impl HlsEncoder {
    #[expect(
        dead_code,
        reason = "direct start remains available beside start_ready"
    )]
    pub(crate) fn start(width: u32, height: u32) -> Result<Self, String> {
        let vaapi = Path::new("/dev/dri/renderD128").exists();
        Self::start_with_mode(width, height, vaapi)
    }

    pub(crate) fn start_with_mode(width: u32, height: u32, vaapi: bool) -> Result<Self, String> {
        let seq = HLS_DIR_SEQ.fetch_add(1, Ordering::Relaxed);
        let dir = std::env::temp_dir().join(format!("pp-cast-hls-{}-{seq}", std::process::id()));
        fs::create_dir_all(&dir).map_err(|err| format!("create hls dir: {err}"))?;

        let (child, stdin) = spawn_ffmpeg(&dir, width, height, "rgba", vaapi)?;

        let latest_frame = Arc::new(Mutex::new(None));
        let stop = Arc::new(AtomicBool::new(false));
        let latest_pacer = Arc::clone(&latest_frame);
        let stop_pacer = Arc::clone(&stop);
        let target_w = width;
        let target_h = height;
        let frame_bytes = usize::try_from(target_w)
            .and_then(|w| usize::try_from(target_h).map(|h| w * h * 4))
            .map_err(|_| "frame dimensions too large".to_owned())?;
        let mut rgba = vec![PLACEHOLDER_RGBA[0]; frame_bytes];
        fill_solid_rgba(&mut rgba, target_w, target_h);

        let pacer = thread::Builder::new()
            .name("pp-cast-hls".to_owned())
            .spawn(move || pacer_thread(stdin, latest_pacer, stop_pacer, target_w, target_h, rgba))
            .map_err(|err| format!("spawn hls pacer: {err}"))?;

        Ok(Self {
            dir,
            child: Mutex::new(child),
            latest_frame,
            stop,
            pacer: Some(pacer),
        })
    }

    pub(crate) fn start_ready(
        width: u32,
        height: u32,
        timeout: Duration,
        stop: &AtomicBool,
    ) -> Result<Self, String> {
        if Path::new("/dev/dri/renderD128").exists()
            && let Ok(enc) = Self::start_with_mode(width, height, true)
        {
            match enc.wait_ready(timeout, stop) {
                Ok(()) => return Ok(enc),
                Err(ref msg) if msg == "ffmpeg exited" => {}
                Err(msg) => return Err(msg),
            }
        }
        let enc = Self::start_with_mode(width, height, false)?;
        enc.wait_ready(timeout, stop)?;
        Ok(enc)
    }

    pub(crate) fn push_frame(&self, frame: CastVideoFrame) {
        if let Ok(mut slot) = self.latest_frame.lock() {
            *slot = Some(frame);
        }
    }

    pub(crate) fn dir(&self) -> &Path {
        &self.dir
    }

    pub(crate) fn wait_ready(&self, timeout: Duration, stop: &AtomicBool) -> Result<(), String> {
        let playlist = self.dir.join("stream.m3u8");
        let deadline = Instant::now() + timeout;
        loop {
            if stop.load(Ordering::Relaxed) {
                return Err("cast stopped".to_owned());
            }
            if let Ok(mut child) = self.child.lock()
                && child_try_wait(&mut child)
            {
                return Err("ffmpeg exited".to_owned());
            }
            if playlist.is_file()
                && let Ok(body) = fs::read_to_string(&playlist)
                && body.contains(".ts")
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

impl Drop for HlsEncoder {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Relaxed);
        if let Some(pacer) = self.pacer.take() {
            join_budget(pacer, JOIN_BUDGET);
        }
        if let Ok(mut child) = self.child.lock() {
            let _ = child.kill();
            let _ = child.wait();
        }
        let _ = fs::remove_dir_all(&self.dir);
    }
}

fn pacer_thread(
    mut stdin: ChildStdin,
    latest_frame: Arc<Mutex<Option<CastVideoFrame>>>,
    stop: Arc<AtomicBool>,
    target_w: u32,
    target_h: u32,
    mut rgba: Vec<u8>,
) {
    let mut ticker = Instant::now();
    while !stop.load(Ordering::Relaxed) {
        if ticker.elapsed() >= PACE_INTERVAL {
            ticker = Instant::now();
            if let Ok(mut slot) = latest_frame.lock()
                && let Some(frame) = slot.take()
            {
                normalize_frame(&frame, target_w, target_h, &mut rgba);
            }
            if stdin.write_all(&rgba).is_err() {
                break;
            }
            let _ = stdin.flush();
        }
        thread::sleep(Duration::from_millis(4));
    }
}

fn spawn_ffmpeg(
    dir: &Path,
    width: u32,
    height: u32,
    pix_fmt: &str,
    vaapi: bool,
) -> Result<(Child, ChildStdin), String> {
    let size = format!("{width}x{height}");
    let segment_pattern = dir.join("seg_%05d.ts");
    let playlist = dir.join("stream.m3u8");
    let segment_arg = segment_pattern.display().to_string();
    let playlist_arg = playlist.display().to_string();

    let mut cmd = Command::new("ffmpeg");
    cmd.args(["-hide_banner", "-loglevel", "error"]);
    if vaapi {
        cmd.args([
            "-vaapi_device",
            "/dev/dri/renderD128",
            "-f",
            "rawvideo",
            "-pix_fmt",
            pix_fmt,
            "-s",
            &size,
            "-r",
            "30",
            "-i",
            "pipe:0",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-vf",
            "format=nv12,hwupload",
            "-c:v",
            "h264_vaapi",
            "-b:v",
            "6M",
            "-maxrate",
            "8M",
            "-bufsize",
            "12M",
            "-g",
            "30",
            "-bf",
            "0",
            "-c:a",
            "aac",
            "-b:a",
            "64k",
            "-f",
            "hls",
            "-hls_time",
            "1",
            "-hls_list_size",
            "4",
            "-hls_flags",
            "delete_segments+independent_segments+temp_file",
            "-hls_segment_filename",
            &segment_arg,
            &playlist_arg,
        ]);
    } else {
        cmd.args([
            "-f",
            "rawvideo",
            "-pix_fmt",
            pix_fmt,
            "-s",
            &size,
            "-r",
            "30",
            "-i",
            "pipe:0",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=48000",
            "-map",
            "0:v",
            "-map",
            "1:a",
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
            "-b:v",
            "5M",
            "-maxrate",
            "6M",
            "-bufsize",
            "10M",
            "-g",
            "30",
            "-keyint_min",
            "30",
            "-sc_threshold",
            "0",
            "-c:a",
            "aac",
            "-b:a",
            "64k",
            "-f",
            "hls",
            "-hls_time",
            "1",
            "-hls_list_size",
            "4",
            "-hls_flags",
            "delete_segments+independent_segments+temp_file",
            "-hls_segment_filename",
            &segment_arg,
            &playlist_arg,
        ]);
    }

    cmd.stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    let mut child = cmd.spawn().map_err(|err| format!("spawn ffmpeg: {err}"))?;
    let stdin = child
        .stdin
        .take()
        .ok_or_else(|| "ffmpeg stdin".to_owned())?;
    Ok((child, stdin))
}

fn child_try_wait(child: &mut Child) -> bool {
    matches!(child.try_wait(), Ok(Some(_)))
}

fn join_budget(handle: JoinHandle<()>, budget: Duration) {
    let (done_tx, done_rx) = std::sync::mpsc::channel();
    let waiter = thread::spawn(move || {
        let _ = handle.join();
        let _ = done_tx.send(());
    });
    if done_rx.recv_timeout(budget).is_err() {
        return;
    }
    let _ = waiter.join();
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

fn normalize_frame(frame: &CastVideoFrame, tw: u32, th: u32, out: &mut [u8]) {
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
