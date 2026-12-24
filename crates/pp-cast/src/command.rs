//! Ride-control commands queued from the companion dashboard HTTP API.

use serde::Deserialize;
use std::collections::VecDeque;
use std::sync::{Arc, Mutex};

/// One rider input posted from the companion dashboard.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RideCommand {
    /// Move one lane toward the left edge of the road.
    LaneLeft,
    /// Move one lane toward the right edge of the road.
    LaneRight,
    /// Activate the held powerup.
    UsePowerup,
}

impl RideCommand {
    /// Map a `POST /api/control` action string to a command.
    pub fn from_action(action: &str) -> Option<Self> {
        match action {
            "lane_left" => Some(Self::LaneLeft),
            "lane_right" => Some(Self::LaneRight),
            "use_powerup" => Some(Self::UsePowerup),
            _ => None,
        }
    }
}

/// Bounded, non-blocking queue shared by the HTTP thread and the game loop.
#[derive(Clone)]
pub(crate) struct CommandInbox {
    inner: Arc<Mutex<VecDeque<RideCommand>>>,
    capacity: usize,
}

impl CommandInbox {
    pub(crate) fn new(capacity: usize) -> Self {
        Self {
            inner: Arc::new(Mutex::new(VecDeque::new())),
            capacity: capacity.max(1),
        }
    }

    /// Store `cmd`, dropping the oldest entry when the queue is full.
    pub(crate) fn push(&self, cmd: RideCommand) {
        let Ok(mut queue) = self.inner.lock() else {
            return;
        };
        if queue.len() >= self.capacity {
            queue.pop_front();
        }
        queue.push_back(cmd);
    }

    /// Remove every waiting command. Safe to call every frame; never blocks.
    pub(crate) fn drain(&self) -> Vec<RideCommand> {
        let Ok(mut queue) = self.inner.lock() else {
            return Vec::new();
        };
        queue.drain(..).collect()
    }
}

/// JSON body for `POST /api/control`.
#[derive(Debug, Deserialize)]
pub(crate) struct ControlBody {
    pub(crate) action: Option<String>,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn actions_parse() {
        assert_eq!(
            RideCommand::from_action("lane_left"),
            Some(RideCommand::LaneLeft)
        );
        assert_eq!(
            RideCommand::from_action("lane_right"),
            Some(RideCommand::LaneRight)
        );
        assert_eq!(
            RideCommand::from_action("use_powerup"),
            Some(RideCommand::UsePowerup)
        );
        assert!(RideCommand::from_action("jump").is_none());
    }

    #[test]
    fn inbox_drops_oldest_when_full() {
        let inbox = CommandInbox::new(2);
        inbox.push(RideCommand::LaneLeft);
        inbox.push(RideCommand::LaneRight);
        inbox.push(RideCommand::UsePowerup);
        assert_eq!(
            inbox.drain(),
            vec![RideCommand::LaneRight, RideCommand::UsePowerup]
        );
    }
}
