use super::imports::*;
use super::{PendingScreenshot, ScreenshotLayout, spawn_png_write};

impl super::Game {
    pub(crate) fn show_events(&mut self) {
        let events = self.session_mut().drain_events();
        let mut triggered_pr = false;
        for event in events {
            self.note_sound_event(&event);
            self.note_voice_event(&event);
            let (text, seconds) = match event {
                pp_session::RideEvent::SettingsSaved => ("Settings saved".to_owned(), 3.0),
                pp_session::RideEvent::SettingsFileDamaged { .. } => (
                    "Settings file was damaged. Defaults are in use.".to_owned(),
                    6.0,
                ),
                pp_session::RideEvent::TrainerConnected { name } => {
                    (format!("{name} connected"), 3.0)
                }
                pp_session::RideEvent::TrainerLinkLost { name } => {
                    (format!("{name} disconnected. Reconnecting."), 6.0)
                }
                pp_session::RideEvent::TrainerReconnected { name } => {
                    (format!("{name} reconnected"), 3.0)
                }
                pp_session::RideEvent::ControlRefused { name } => {
                    (format!("{name} is read only"), 6.0)
                }
                pp_session::RideEvent::DashboardFailed { reason } => (reason, 6.0),
                pp_session::RideEvent::LapCompleted { lap, .. } => {
                    (format!("Lap {lap} complete"), 3.0)
                }
                pp_session::RideEvent::CourseSelected { name } => (format!("Course: {name}"), 3.0),
                pp_session::RideEvent::CourseUnavailable { detail } => (detail, 6.0),
                pp_session::RideEvent::HeartRateConnected { name } => {
                    (format!("{name} heart rate connected"), 3.0)
                }
                pp_session::RideEvent::HeartRateLost { name } => {
                    (format!("{name} heart rate lost"), 6.0)
                }
                pp_session::RideEvent::RideSaved { path } => {
                    let home = std::env::var_os("HOME").map(std::path::PathBuf::from);
                    self.ride_file = Some(pp_view::rides::saved_note(
                        &path,
                        home.as_deref(),
                        pp_view::rides::FOLDER_CHARS,
                    ));
                    if self.shell.screen() == Screen::Summary {
                        continue;
                    }
                    ("Ride saved".to_owned(), 4.0)
                }
                pp_session::RideEvent::RideNotSaved { reason } => {
                    self.ride_file = Some(pp_view::rides::unsaved_note(&reason));
                    if self.shell.screen() == Screen::Summary {
                        continue;
                    }
                    (reason, 6.0)
                }
                pp_session::RideEvent::SegmentEntered { name } => (name, 2.5),
                pp_session::RideEvent::SegmentFinished {
                    name,
                    time_s,
                    previous_best_s,
                    record,
                    capture,
                } => {
                    if capture {
                        self.save_segment_screenshot(&name);
                    }
                    let clock = pp_view::arcade::segment_clock(time_s);
                    let line = if record {
                        "New record".to_owned()
                    } else if let Some(best) = previous_best_s {
                        let (text, ahead) = pp_view::arcade::split_text(Some(best - time_s));
                        if ahead {
                            format!("{text}  ahead of your best")
                        } else {
                            format!("{text}  behind your best")
                        }
                    } else {
                        "First finish".to_owned()
                    };
                    if record && !triggered_pr && self.shell.screen() == Screen::Riding {
                        self.pr_celebration.trigger();
                        triggered_pr = true;
                    }
                    if let Some(mut hud) = self.hud.clone() {
                        hud.bind_mut()
                            .show_finish(&format!("{name}  {clock}"), &line);
                    }
                    continue;
                }
                pp_session::RideEvent::FishCollected { .. } => continue,
                pp_session::RideEvent::FishMissed => continue,
                pp_session::RideEvent::PowerupAwarded { kind } => (
                    format!(
                        "{} ready",
                        pp_view::arcade::powerup_name(&format!("{kind:?}"))
                    ),
                    2.0,
                ),
                pp_session::RideEvent::PowerupActivated { kind } => (
                    format!("{} on", pp_view::arcade::powerup_name(&format!("{kind:?}"))),
                    1.5,
                ),
                pp_session::RideEvent::PowerupExpired { kind } => (
                    format!(
                        "{} ended",
                        pp_view::arcade::powerup_name(&format!("{kind:?}"))
                    ),
                    1.5,
                ),
                pp_session::RideEvent::BadgeEarned { name, .. } => (format!("Badge: {name}"), 4.0),
                pp_session::RideEvent::GhostBeaten { .. } => {
                    ("You beat your ghost".to_owned(), 4.0)
                }
                pp_session::RideEvent::WorkoutStepStarted { label, target_w } => {
                    let target = pp_view::extras::workout_target(target_w);
                    (format!("{label}  {target}"), 2.5)
                }
                pp_session::RideEvent::WorkoutStepEndingSoon { seconds } => {
                    (format!("{seconds} s left in this step"), 2.0)
                }
                pp_session::RideEvent::WorkoutCue { text } => (text, 3.0),
                pp_session::RideEvent::WorkoutFinished { ramp_test_ftp_w } => {
                    if let Some(watts) = ramp_test_ftp_w {
                        (format!("Estimated FTP  {watts} W"), 6.0)
                    } else {
                        ("Workout complete".to_owned(), 4.0)
                    }
                }
                pp_session::RideEvent::StravaConnected { athlete } => {
                    (format!("Strava  {athlete}"), 4.0)
                }
                pp_session::RideEvent::StravaConnectFailed { reason } => (reason, 6.0),
                pp_session::RideEvent::StravaUploadStarted => {
                    ("Uploading to Strava".to_owned(), 3.0)
                }
                pp_session::RideEvent::StravaUploaded { .. } => {
                    ("Uploaded to Strava".to_owned(), 4.0)
                }
                pp_session::RideEvent::StravaUploadFailed { reason, duplicate } => {
                    if duplicate {
                        ("Already on Strava".to_owned(), 4.0)
                    } else {
                        (reason, 6.0)
                    }
                }
                pp_session::RideEvent::RiderJoined { name } => {
                    (net_toast(&name, &NetNotice::Joined), 3.0)
                }
                pp_session::RideEvent::RiderLeft { name } => {
                    (net_toast(&name, &NetNotice::Left), 3.0)
                }
                pp_session::RideEvent::RiderLost { name } => {
                    (net_toast(&name, &NetNotice::Lost), 4.0)
                }
                pp_session::RideEvent::RideCountdown { .. } => {
                    let seconds = self
                        .session()
                        .together()
                        .start_in_s
                        .and_then(|remaining| together::countdown_seconds(remaining as f32))
                        .unwrap_or(10);
                    (net_toast("", &NetNotice::Countdown { seconds }), 4.0)
                }
                pp_session::RideEvent::RidingSolo => (net_toast("", &NetNotice::RidingSolo), 4.0),
                pp_session::RideEvent::RoomRefused { reason } => {
                    (net_toast("", &NetNotice::Refused(reason)), 6.0)
                }
                pp_session::RideEvent::HostLost => (net_toast("", &NetNotice::HostLost), 4.0),
                pp_session::RideEvent::RoomJoined => (net_toast("", &NetNotice::JoinedRide), 3.0),
                pp_session::RideEvent::RoomCourseInstalled { name: _ } => {
                    self.rebuild_world_for_room();
                    continue;
                }
                pp_session::RideEvent::LobbyFailed { reason } => (reason, 6.0),
                pp_session::RideEvent::RaceFinished { elapsed_ms } => {
                    (together::race_finished_toast(elapsed_ms), 4.0)
                }
                pp_session::RideEvent::RiderFinished { name } => {
                    (net_toast(&name, &NetNotice::Finished), 3.0)
                }
            };
            if let Some(screens) = self.screens.as_mut() {
                screens.toast(&text, seconds);
            }
        }
    }

    /// Segment-finish PNG of the current viewport. GPU readback and encoding stay off-thread.
    pub(crate) fn save_segment_screenshot(&mut self, segment: &str) {
        let Some(path) = self.session().screenshot_path(segment) else {
            return;
        };
        let Some(viewport) = self.base().get_viewport() else {
            return;
        };

        let rs = RenderingServer::singleton();
        if let Some(mut rd) = rs.get_rendering_device() {
            let vp_tex = rs.viewport_get_texture(viewport.get_viewport_rid());
            let rd_tex = rs.texture_get_rd_texture(vp_tex);
            if rd_tex.is_valid()
                && let Some(fmt) = rd.texture_get_format(rd_tex)
            {
                let width = fmt.get_width();
                let height = fmt.get_height();
                let copy_from = TextureUsageBits::CAN_COPY_FROM_BIT.ord();
                if width > 0 && height > 0 && (fmt.get_usage_bits().ord() & copy_from) != 0 {
                    let layout = match fmt.get_format() {
                        DataFormat::R8G8B8A8_UNORM | DataFormat::R8G8B8A8_SRGB => {
                            Some(ScreenshotLayout::Rgba8)
                        }
                        DataFormat::B8G8R8A8_UNORM | DataFormat::B8G8R8A8_SRGB => {
                            Some(ScreenshotLayout::Bgra8)
                        }
                        DataFormat::R8G8B8_UNORM | DataFormat::R8G8B8_SRGB => {
                            Some(ScreenshotLayout::Rgb8)
                        }
                        DataFormat::B8G8R8_UNORM | DataFormat::B8G8R8_SRGB => {
                            Some(ScreenshotLayout::Bgr8)
                        }
                        _ => None,
                    };
                    if let Some(layout) = layout {
                        let cb = Callable::from_object_method(&self.to_gd(), "on_screenshot_data");
                        if rd.texture_get_data_async(rd_tex, 0, &cb) == godot::global::Error::OK {
                            self.pending_screenshots.push_back(PendingScreenshot {
                                path,
                                width,
                                height,
                                layout,
                            });
                            return;
                        }
                    }
                }
            }
        }

        let Some(texture) = viewport.get_texture() else {
            return;
        };
        let Some(mut image) = texture.get_image() else {
            return;
        };
        if image.is_empty() || image.get_width() <= 0 || image.get_height() <= 0 {
            return;
        }
        let layout = match image.get_format() {
            ImageFormat::RGB8 => ScreenshotLayout::Rgb8,
            ImageFormat::RGBA8 => ScreenshotLayout::Rgba8,
            _ => {
                image.convert(ImageFormat::RGB8);
                ScreenshotLayout::Rgb8
            }
        };
        let width = image.get_width() as u32;
        let height = image.get_height() as u32;
        let raw = image.get_data().to_vec();
        spawn_png_write(path, width, height, layout, raw);
        if let Some(screens) = self.screens.as_mut() {
            screens.toast("Screenshot saved", 2.5);
        }
    }
}
