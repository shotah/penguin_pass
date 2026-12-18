//! Encode exactly one access unit at a time. The game never waits on a codec.

use super::{AUDIO_BITRATE, AUDIO_RATE, FrameDependency, Result};
use crate::hls::{CastInput, h264_output, normalize_frame, video_input};
use crate::tv::{CastQuality, CastVideoFrame, VideoPixelFormat};
use rubato::{FastFixedOut, PolynomialDegree, Resampler};
use std::path::Path;
use std::process::Stdio;
use std::time::Duration;
use tokio::io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader};
use tokio::process::{Child, ChildStderr, Command};
use tokio::time::timeout;

pub(super) struct Audio {
    opus: opus::Encoder,
    resampler: Option<FastFixedOut<f32>>,
    frames: Vec<[f32; 2]>,
}

impl Audio {
    pub fn new(rate: u32) -> Result<Self> {
        let mut opus =
            opus::Encoder::new(AUDIO_RATE, opus::Channels::Stereo, opus::Application::Audio)?;
        opus.set_bitrate(opus::Bitrate::Bits(AUDIO_BITRATE as i32))?;
        let resampler = if rate != AUDIO_RATE {
            Some(FastFixedOut::new(
                f64::from(AUDIO_RATE) / f64::from(rate),
                1.0,
                PolynomialDegree::Cubic,
                960,
                2,
            )?)
        } else {
            None
        };
        Ok(Self {
            opus,
            resampler,
            frames: vec![[0.0; 2]; 960],
        })
    }

    pub fn packet(&mut self, input: &CastInput) -> Result<Vec<u8>> {
        if let Some(resampler) = &mut self.resampler {
            self.frames.resize(resampler.input_frames_next(), [0.0; 2]);
            input.read_audio(&mut self.frames);
            let channels: [Vec<_>; 2] =
                std::array::from_fn(|ch| self.frames.iter().map(|pair| pair[ch]).collect());
            let output = resampler.process(&channels, None)?;
            self.frames.clear();
            self.frames
                .extend(output[0].iter().zip(&output[1]).map(|(&l, &r)| [l, r]));
        } else {
            input.read_audio(&mut self.frames);
        }
        Ok(self
            .opus
            .encode_vec_float(self.frames.as_flattened(), 1275)?)
    }
}

pub(super) struct Video {
    child: Child,
    headers: BufReader<ChildStderr>,
    quality: CastQuality,
    vaapi: bool,
}

impl Video {
    pub fn new(quality: CastQuality) -> Result<Self> {
        Self::spawn(quality, Path::new("/dev/dri/renderD128").exists())
    }

    fn spawn(quality: CastQuality, vaapi: bool) -> Result<Self> {
        let mut command = video_input(quality, vaapi);
        command.args(["-map", "0:v"]);
        h264_output(&mut command, quality, vaapi);
        if vaapi {
            command.args(["-async_depth", "1"]);
        }
        // The tee's first output describes each packet before the second
        // writes it. This avoids waiting for the next frame's Annex B start
        // code, and keeps all slices of a picture in the same Cast frame.
        command.args([
            "-g",
            "15",
            "-f",
            "tee",
            "[f=framecrc:flush_packets=1]pipe:2|[f=h264:flush_packets=1]pipe:1",
        ]);
        let mut child = Command::from(command)
            .kill_on_drop(true)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()?;
        let headers = BufReader::new(child.stderr.take().expect("piped FFmpeg metadata"));
        Ok(Self {
            child,
            headers,
            quality,
            vaapi,
        })
    }

    pub async fn packet(&mut self, frame: CastVideoFrame) -> Result<(Vec<u8>, FrameDependency)> {
        let (width, height) = self.quality.dimensions();
        let size = (width * height * 4) as usize;
        let pixels = if frame.format == VideoPixelFormat::Rgba8
            && frame.width == width
            && frame.height == height
            && frame.data.len() == size
        {
            frame.data
        } else {
            let mut pixels = vec![0; size];
            normalize_frame(&frame, width, height, &mut pixels);
            pixels
        };
        let limit = Duration::from_secs(2);
        match timeout(limit, self.encode(&pixels)).await {
            Ok(Ok(packet)) => Ok(packet),
            _ if self.vaapi => {
                eprintln!("PENGUIN_PASS_CAST switching from VA-API to libx264");
                *self = Self::spawn(self.quality, false)?;
                timeout(limit, self.encode(&pixels)).await?
            }
            Ok(Err(err)) => Err(err),
            Err(_) => Err("FFmpeg did not produce a frame".into()),
        }
    }

    async fn encode(&mut self, pixels: &[u8]) -> Result<(Vec<u8>, FrameDependency)> {
        self.child
            .stdin
            .as_mut()
            .expect("piped video")
            .write_all(pixels)
            .await?;
        let mut line = String::new();
        loop {
            line.clear();
            if self.headers.read_line(&mut line).await? == 0 {
                return Err("FFmpeg stopped producing H.264".into());
            }
            if line.starts_with('#') {
                continue;
            }
            let len = line
                .split(',')
                .nth(4)
                .and_then(|s| s.trim().parse::<usize>().ok())
                .filter(|size| (1..=8_388_608).contains(size))
                .ok_or_else(|| format!("FFmpeg: {}", line.trim()))?;
            let mut data = vec![0; len];
            self.child
                .stdout
                .as_mut()
                .expect("piped H.264")
                .read_exact(&mut data)
                .await?;
            // framecrc omits F when the only packet flag is AV_PKT_FLAG_KEY.
            let dependency = if line.contains("F=0x0") {
                FrameDependency::Delta
            } else {
                FrameDependency::KeyFrame
            };
            return Ok((data, dependency));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn opus_preserves_stereo_and_twenty_ms_at_both_mix_rates() {
        for rate in [44_100, 48_000] {
            let input = CastInput::new(CastQuality::Hd720, rate);
            let mut encoder = Audio::new(rate).unwrap();
            let mut decoder = opus::Decoder::new(AUDIO_RATE, opus::Channels::Stereo).unwrap();
            let mut pcm = [0.0; 1920];
            for tick in 0..6 {
                let tone: Vec<_> = (0..rate / 50)
                    .map(|i| [((tick * rate / 50 + i) as f32 * 0.06).sin() * 0.4, 0.0])
                    .collect();
                input.push_audio(&tone);
                let data = encoder.packet(&input).unwrap();
                assert_eq!(decoder.decode_float(&data, &mut pcm, false).unwrap(), 960);
            }
            let peak = |ch: usize| {
                pcm.as_chunks::<2>()
                    .0
                    .iter()
                    .map(|pair| pair[ch].abs())
                    .fold(0.0, f32::max)
            };
            assert!(peak(0) > 0.2 && peak(1) < 0.03);
        }
    }

    #[tokio::test]
    #[ignore = "requires FFmpeg with libx264"]
    async fn one_input_produces_one_annex_b_frame_without_lookahead() {
        let quality = CastQuality::Hd720;
        let mut encoder = Video::spawn(quality, false).unwrap();
        let (width, height) = quality.dimensions();
        let frame = CastVideoFrame {
            width,
            height,
            format: VideoPixelFormat::Rgba8,
            data: [240, 20, 10, 255].repeat((width * height) as usize),
        };
        for i in 0..16 {
            let (data, dependency) = encoder.packet(frame.clone()).await.unwrap();
            let has_type = |kind| {
                data.windows(4)
                    .any(|p| p[..3] == [0, 0, 1] && p[3] & 31 == kind)
            };
            if i % 15 == 0 {
                assert_eq!(dependency, FrameDependency::KeyFrame);
                assert!(has_type(7) && has_type(8) && has_type(5));
            } else {
                assert_eq!(dependency, FrameDependency::Delta);
                assert!(has_type(1) && !has_type(5));
            }
        }
        encoder.child.kill().await.unwrap();
    }
}
