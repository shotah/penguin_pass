use super::imports::*;

impl super::Game {
    pub(crate) fn start_music(&mut self, skip_title: bool) {
        let mut music = MusicPlayer::new_alloc();
        music.set_name("Music");
        self.base_mut().add_child(&music);
        let scene = if skip_title {
            MusicScene::Ride
        } else {
            MusicScene::Title
        };
        self.music_scene = scene;
        let settings = self.session().settings().clone();
        let mute = self.launch.as_ref().is_some_and(|launch| launch.no_music);
        {
            let mut player = music.bind_mut();
            // Volume first, so a silent launch never reads a track.
            player.set_volume_percent(if mute { 0 } else { settings.music_volume });
            player.set_scene(scene);
            let report = player.set_user_folder(settings.music_folder.as_deref());
            self.music_report = report.summary();
            player.set_mood(self.course_mood());
        }
        self.music = Some(music);
        self.push_music_report();
    }

    pub(crate) fn apply_music_settings(&mut self) {
        let settings = self.session().settings().clone();
        let folder = settings.music_folder.clone();
        let volume = settings.music_volume;
        if let Some(music) = &mut self.music {
            let mut player = music.bind_mut();
            player.set_volume_percent(volume);
            let report = player.set_user_folder(folder.as_deref());
            self.music_report = report.summary();
        }
        self.push_music_report();
        self.apply_sound_settings();
    }

    pub(crate) fn push_music_report(&mut self) {
        let report = self.music_report.clone();
        if let Some(menu) = self.menu.as_mut() {
            menu.set_music_report(&report);
        }
    }

    pub(crate) fn sync_music(&mut self) {
        let screen = self.shell.screen();
        let duck = matches!(
            screen,
            Screen::Pause | Screen::ConfirmEnd | Screen::ConfirmRestart | Screen::Settings
        );
        if screen != Screen::Settings {
            let scene = match screen {
                Screen::Riding | Screen::Pause | Screen::ConfirmEnd | Screen::ConfirmRestart => {
                    MusicScene::Ride
                }
                // Title, course, rider and bike, summary, and the other menus.
                // Settings keeps whichever scene was already playing.
                _ => MusicScene::Title,
            };
            if scene != self.music_scene {
                self.music_scene = scene;
                if let Some(music) = &mut self.music {
                    music.bind_mut().set_scene(scene);
                }
            }
        }
        if let Some(music) = &mut self.music {
            music.bind_mut().set_pause_ducked(duck);
        }
        self.sync_music_mood();
    }

    pub(crate) fn course_mood(&self) -> CourseMood {
        CourseMood::parse(self.session().active_mood_name()).unwrap_or_default()
    }

    pub(crate) fn sync_music_mood(&mut self) {
        let mood = self.course_mood();
        if let Some(music) = &mut self.music {
            music.bind_mut().set_mood(mood);
        }
    }

    pub(crate) fn skip_track(&mut self) {
        if let Some(music) = &mut self.music {
            music.bind_mut().next_track();
        }
        self.last_announced = None;
        self.announce_track();
    }

    pub(crate) fn announce_track(&mut self) {
        if self.launch.as_ref().is_some_and(|launch| launch.no_music) {
            return;
        }
        let title = self
            .music
            .as_ref()
            .and_then(|music| music.bind().now_playing());
        let Some(title) = title else {
            return;
        };
        if self.last_announced.as_deref() == Some(title.as_str()) {
            return;
        }
        self.last_announced = Some(title.clone());
        if let Some(screens) = self.screens.as_mut() {
            screens.toast(&format!("Now playing: {title}"), 3.0);
        }
    }

    pub(crate) fn attach_music_dialog(&mut self) {
        use godot::classes::file_dialog::{Access, FileMode};
        let mut dialog = godot::classes::FileDialog::new_alloc();
        dialog.set_name("MusicFolderDialog");
        dialog.set_file_mode(FileMode::OPEN_DIR);
        dialog.set_access(Access::FILESYSTEM);
        let server = godot::classes::DisplayServer::singleton();
        let headless = server.get_name() == "headless";
        dialog.set_use_native_dialog(!headless);
        dialog.set_title("Music folder");
        let callable = Callable::from_object_method(&self.to_gd(), "on_music_dir");
        dialog.connect(&StringName::from("dir_selected"), &callable);
        self.base_mut().add_child(&dialog);
        self.music_dialog = Some(dialog);
    }

    pub(crate) fn open_music_dialog(&mut self) {
        if self.music_dialog.is_none() {
            self.attach_music_dialog();
        }
        if let Some(dialog) = &mut self.music_dialog {
            dialog.set_size(Vector2i::new(720, 500));
            dialog.popup_centered();
        }
    }

    /// Stop the streams, free the player, then quit on a later frame.
    ///
    /// The audio server drops a playback on a later mix, not inside `free`.
    /// Quitting in the same call leaks the stream and the playback.
    pub(crate) fn request_quit(&mut self) {
        if self.quit_at_ms > 0 {
            return;
        }
        if let Some(job) = self.course_load.take() {
            job.cancel_and_cleanup();
        }
        self.release_music();
        self.quit_at_ms = Time::singleton().get_ticks_msec().saturating_add(400);
    }

    pub(crate) fn release_music(&mut self) {
        if let Some(music) = self.music.take()
            && music.is_instance_valid()
        {
            music.free();
        }
    }
}
