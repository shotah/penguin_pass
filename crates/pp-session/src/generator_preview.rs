//! Background generator preview for the course picker.

use std::sync::mpsc::{self, Receiver, RecvTimeoutError, TryRecvError};
use std::time::Duration;

use crate::course_sel::{self, CourseChoice, CourseOption, RouteEntry};

pub(crate) struct GeneratorPreview {
    previewed: Option<CourseOption>,
    active: Option<ActiveJob>,
}

struct ActiveJob {
    shape: CourseChoice,
    rx: Receiver<Result<CourseOption, String>>,
    pending: Option<CourseChoice>,
}

impl GeneratorPreview {
    pub(crate) fn new() -> Self {
        Self {
            previewed: None,
            active: None,
        }
    }

    pub(crate) fn open(&mut self, option: CourseOption) {
        self.close();
        self.previewed = Some(option);
    }

    pub(crate) fn previewed(&self) -> Option<&CourseOption> {
        self.previewed.as_ref()
    }

    pub(crate) fn request(&mut self, choice: CourseChoice, custom: &[RouteEntry]) {
        if let Some(job) = &mut self.active {
            if choice.same_generator_shape(&job.shape) {
                job.pending = None;
                return;
            }
            job.pending = Some(choice);
            return;
        }
        self.spawn(choice, custom);
    }

    pub(crate) fn poll(&mut self, custom: &[RouteEntry]) -> Option<Result<CourseChoice, String>> {
        loop {
            let Some(job) = &self.active else {
                return None;
            };
            match job.rx.try_recv() {
                Ok(result) => {
                    if let Some(outcome) = self.apply_finished(result, custom, false) {
                        return Some(outcome);
                    }
                    continue;
                }
                Err(TryRecvError::Empty) => return None,
                Err(TryRecvError::Disconnected) => {
                    if let Some(outcome) = self.on_disconnect(custom) {
                        return Some(outcome);
                    }
                    continue;
                }
            }
        }
    }

    pub(crate) fn wait(&mut self, custom: &[RouteEntry]) -> Option<Result<CourseChoice, String>> {
        loop {
            let Some(job) = &self.active else {
                return None;
            };
            match job.rx.recv_timeout(Duration::from_millis(50)) {
                Ok(result) => {
                    if let Some(outcome) = self.apply_finished(result, custom, true) {
                        return Some(outcome);
                    }
                }
                Err(RecvTimeoutError::Timeout) => {}
                Err(RecvTimeoutError::Disconnected) => {
                    if let Some(outcome) = self.on_disconnect(custom) {
                        return Some(outcome);
                    }
                }
            }
        }
    }

    pub(crate) fn close(&mut self) {
        self.active = None;
        self.previewed = None;
    }

    fn on_disconnect(&mut self, custom: &[RouteEntry]) -> Option<Result<CourseChoice, String>> {
        let pending = self.take_pending();
        self.active = None;
        if let Some(next) = pending {
            self.spawn(next, custom);
            return None;
        }
        Some(Err("generator preview disconnected".to_owned()))
    }

    fn take_pending(&mut self) -> Option<CourseChoice> {
        self.active.as_mut().and_then(|job| job.pending.take())
    }

    /// Apply a finished job. Returns `None` when a superseded result was dropped and a new job started.
    fn apply_finished(
        &mut self,
        result: Result<CourseOption, String>,
        custom: &[RouteEntry],
        block_on_supersede: bool,
    ) -> Option<Result<CourseChoice, String>> {
        let pending = self.active.take().and_then(|mut job| job.pending.take());
        if let Some(next) = pending {
            let _ = result;
            self.spawn(next, custom);
            if block_on_supersede {
                return self.wait(custom);
            }
            return None;
        }
        match result {
            Ok(option) => {
                let choice = option.choice.clone();
                self.previewed = Some(option);
                Some(Ok(choice))
            }
            Err(err) => Some(Err(err)),
        }
    }

    fn spawn(&mut self, choice: CourseChoice, custom: &[RouteEntry]) {
        let shape = choice.clone();
        let (tx, rx) = mpsc::channel();
        let custom = custom.to_vec();
        if let Ok(handle) = std::thread::Builder::new()
            .name("pp-session-gen-preview".to_owned())
            .spawn(move || {
                let result = course_sel::refresh_generator_option(choice, &custom);
                let _ = tx.send(result);
            })
        {
            drop(handle);
        }
        self.active = Some(ActiveJob {
            shape,
            rx,
            pending: None,
        });
    }
}
