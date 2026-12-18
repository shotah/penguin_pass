//! Open Screen Cast Streaming: a shared media clock, no playlist or segment queue.

mod encoder;

use super::CastRun;
use crate::hls::CastInput;
use crate::tv::CastQuality;
use chromiacast::{
    APP_MIRRORING, AppAvailability, AudioCodec, AudioStreamConfig, CastConnection, ControlEvent,
    EncodedFrame, EnqueueError, FrameDependency, Framerate, Offer, Resolution, SenderEvent,
    SenderSession, StreamHandle, StreamStatistics, StreamType, UdpTransport, VideoCodec,
    VideoStreamConfig,
};
use std::net::{Ipv4Addr, SocketAddr};
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};
use tokio::time::{MissedTickBehavior, interval, sleep, timeout};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
const PLAYOUT: Duration = Duration::from_millis(150);
const AUDIO_PERIOD: Duration = Duration::from_millis(20);
const AUDIO_RATE: u32 = 48_000;
const AUDIO_BITRATE: u32 = 96_000;

fn offer(quality: CastQuality) -> Result<Offer> {
    let (width, height) = quality.dimensions();
    Ok(Offer::builder()
        .audio(AudioStreamConfig {
            codec: AudioCodec::Opus,
            sample_rate: AUDIO_RATE,
            channels: 2,
            bit_rate: AUDIO_BITRATE,
            target_delay: PLAYOUT,
        })
        .video(VideoStreamConfig {
            codec: VideoCodec::H264,
            max_bit_rate: match quality {
                CastQuality::FullHd1080 => 5_000_000,
                CastQuality::Hd720 => 3_000_000,
            },
            max_frame_rate: Framerate::new(quality.fps(), 1)?,
            resolutions: vec![Resolution::new(width, height)?],
            target_delay: PLAYOUT,
        })
        .build()?)
}

async fn cancelled(input: &CastInput) {
    while !input.cancelled.load(Ordering::Relaxed) {
        sleep(Duration::from_millis(40)).await;
    }
}

/// False means the receiver doesn't support mirroring. Don't retry a user
/// stop, an authentication failure or a lost live connection as a media LOAD.
pub(super) fn run(run: &CastRun) -> Result<bool> {
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()?;
    runtime.block_on(async {
        let addr = SocketAddr::new(run.device.host.parse()?, run.device.port);
        let connect = async {
            let connection = CastConnection::connect_address(addr).await?;
            if connection.get_app_availability(APP_MIRRORING).await? == AppAvailability::Unavailable {
                return Ok::<_, chromiacast::Error>(None);
            }
            let app = connection.launch(APP_MIRRORING).await?;
            Ok(Some((connection, app)))
        };
        let connected = tokio::select! {
            _ = cancelled(&run.input) => return Ok(true),
            result = timeout(Duration::from_secs(15), connect) => result??,
        };
        let Some((connection, app)) = connected else { return Ok(false) };
        let mut control = connection.subscribe();
        let stream = async {
            let offer = offer(run.input.quality)?;
            let answer = match connection.exchange_offer(&offer, &app).await {
                Ok(answer) => answer,
                Err(chromiacast::Error::NegotiationFailed(_)) => return Ok(false),
                Err(err) => return Err(err.into()),
            };
            let udp = UdpTransport::bind(SocketAddr::from((Ipv4Addr::UNSPECIFIED, 0))).await?;
            let (session, mut events) = SenderSession::start_address(&offer, &answer, addr, udp).await?;
            let (Some(video), Some(audio)) = (session.video(), session.audio()) else {
                session.shutdown().await?;
                return Ok(false);
            };
            eprintln!("PENGUIN_PASS_CAST mirroring H.264 + Opus target={PLAYOUT:?}");
            let origin = Instant::now();
            let key_needed = AtomicBool::new(false);
            let feedback = async {
                while let Some(event) = events.recv().await {
                    match event {
                        SenderEvent::FrameAcked { stream: StreamType::Video, .. } => {
                            run.input.confirm_playback_for(Duration::from_secs(1));
                        }
                        SenderEvent::NeedsKeyFrame { .. } | SenderEvent::PictureLoss { .. } => {
                            key_needed.store(true, Ordering::Relaxed);
                        }
                        SenderEvent::ReceiverTimedOut => return Err("TV stopped acknowledging frames".into()),
                        SenderEvent::FatalError(error) => return Err(error.into()),
                        _ => {}
                    }
                }
                Err("Cast sender stopped".into())
            };
            let result = tokio::select! {
                result = send_audio(&run.input, &session, &audio, origin) => result,
                result = send_video(run, &session, &video, origin, &key_needed) => result,
                result = feedback => result,
            };
            let _ = session.shutdown().await;
            result.map(|()| true)
        };
        let result = tokio::select! {
            _ = cancelled(&run.input) => Ok(true),
            result = stream => result,
            _ = async {
                while let Ok(event) = control.recv().await {
                    match event {
                        ControlEvent::ApplicationStopped(old) if old.session_id() == app.session_id() => break,
                        ControlEvent::Closed(_) => break,
                        _ => {}
                    }
                }
            } => Err("TV ended mirroring".into()),
        };
        // Stop only our own session. close() also stops other known apps,
        // including a replacement the rider just selected on the TV.
        let _ = timeout(Duration::from_secs(1), connection.stop(&app)).await;
        result
    })
}

async fn send_audio(
    input: &CastInput,
    session: &SenderSession,
    audio: &StreamHandle,
    origin: Instant,
) -> Result<()> {
    let mut encoder = encoder::Audio::new(input.mix_rate_hz)?;
    let mut ticker = interval(AUDIO_PERIOD);
    ticker.set_missed_tick_behavior(MissedTickBehavior::Skip);
    loop {
        let at = ticker.tick().await.into_std();
        if session
            .statistics()
            .await?
            .audio
            .as_ref()
            .is_some_and(under_pressure)
        {
            continue;
        }
        let data = encoder.packet(input)?;
        let packet = EncodedFrame::new(FrameDependency::KeyFrame, data.into(), at - origin, at)
            .with_duration(AUDIO_PERIOD);
        match audio.send(packet).await {
            Ok(_) | Err(EnqueueError::ReachedIdSpanLimit) => {}
            Err(err) => return Err(err.into()),
        }
    }
}

fn under_pressure(stats: &StreamStatistics) -> bool {
    stats.in_flight_frames != 0
        && stats.in_flight_media_duration >= stats.max_acceptable_in_flight_duration
}

async fn send_video(
    run: &CastRun,
    session: &SenderSession,
    video: &StreamHandle,
    origin: Instant,
    key_needed: &AtomicBool,
) -> Result<()> {
    let input = &run.input;
    let period = Duration::from_secs_f64(1.0 / f64::from(input.quality.fps()));
    let trace = std::env::var_os("PENGUIN_PASS_CAST_TRACE").is_some();
    let mut report = Instant::now();
    let mut encoder = encoder::Video::new(input.quality)?;
    let mut playing = false;
    let mut skipped = 0;
    let mut sent = 0;
    let mut wait_for_idr = true;
    loop {
        // Godot already paces GPU capture. Wake for the latest readback
        // instead of polling at a second, slightly different 30 Hz clock.
        input.frame_ready.notified().await;
        let Some((at, frame)) = input.take_frame() else {
            continue;
        };
        if at < origin || at.elapsed() > period * 2 {
            skipped += 1;
            continue;
        }
        let stats = session.statistics().await?;
        let v = stats.video.as_ref().ok_or("missing video stream")?;
        let audio_acks = stats.audio.as_ref().map_or(0, |a| a.frames_acked);
        if !playing && v.frames_acked > 0 && audio_acks > 0 {
            run.mark_playing(None);
            playing = true;
        }
        if trace && report.elapsed() >= Duration::from_secs(2) {
            eprintln!(
                "PENGUIN_PASS_CAST mirror sent={sent} skipped={skipped} video_ack={} audio_ack={audio_acks} in_flight={:?} rtt={:?} playout={:?} nack={}",
                v.frames_acked,
                v.in_flight_media_duration,
                v.current_rtt,
                v.receiver_playout_delay,
                v.nack_count
            );
            report = Instant::now();
        }
        // Skip *before* encoding, so the next P frame still references the
        // last frame actually sent. During startup keep probing with IDRs.
        if under_pressure(v) && v.frames_acked != 0 {
            skipped += 1;
            continue;
        }
        let (data, dependency) = encoder.packet(frame).await?;
        wait_for_idr |= key_needed.swap(false, Ordering::Relaxed) || under_pressure(v);
        if at.elapsed() > PLAYOUT || (wait_for_idr && dependency == FrameDependency::Delta) {
            wait_for_idr = true;
            skipped += 1;
            continue;
        }
        let packet =
            EncodedFrame::new(dependency, data.into(), at - origin, at).with_duration(period);
        match video.send(packet).await {
            Ok(_) => {
                wait_for_idr = false;
                sent += 1;
            }
            Err(EnqueueError::ReachedIdSpanLimit) => wait_for_idr = true,
            Err(err) => return Err(err.into()),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{CastVideoFrame, VideoPixelFormat};

    #[test]
    fn both_tracks_negotiate_the_same_short_playout_window() {
        for quality in [CastQuality::Hd720, CastQuality::FullHd1080] {
            let wire = serde_json::to_value(offer(quality).unwrap()).unwrap();
            let streams = &wire["supportedStreams"];
            assert_eq!(streams[0]["channels"], 2);
            assert_eq!(streams[0]["timeBase"], "1/48000");
            assert_eq!(streams[0]["targetDelay"], 150);
            assert_eq!(streams[1]["targetDelay"], 150);
            assert_eq!(
                streams[1]["resolutions"][0]["width"],
                quality.dimensions().0
            );
        }
    }

    #[tokio::test]
    async fn skipping_under_pressure_keeps_only_the_freshest_picture() {
        let input = CastInput::new(CastQuality::Hd720, AUDIO_RATE);
        let mut stats = StreamStatistics::default();
        stats.max_acceptable_in_flight_duration = Duration::from_millis(66);
        stats.in_flight_frames = 2;
        stats.in_flight_media_duration = Duration::from_millis(67);
        assert!(under_pressure(&stats));
        for pixel in 0..20 {
            input.push_frame(CastVideoFrame {
                width: 1,
                height: 1,
                format: VideoPixelFormat::Rgba8,
                data: vec![pixel; 4],
            });
        }
        stats.in_flight_frames = 0;
        assert!(!under_pressure(&stats));
        input.frame_ready.notified().await;
        assert_eq!(input.take_frame().unwrap().1.data, vec![19; 4]);
        assert!(input.take_frame().is_none());
    }
}
