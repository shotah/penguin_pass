//! Last-state edge tracking for OpenBikeControl button reports.
//!
//! A notification is a snapshot of the controls that changed, not an edge
//! list. BLE and mDNS both turn that snapshot into [`OpenBikeEvent`]s with
//! the same last-state map.

use std::collections::HashMap;

use crate::obc_protocol::{ButtonPair, STATE_PRESSED, STATE_RELEASED, decode_button_state};
use crate::obc_sim::OpenBikeEvent;

/// Last button state per ID on one device. A notification is a snapshot of
/// the controls that changed, not an edge list.
pub(crate) struct ButtonTracker {
    last: HashMap<u8, u8>,
}

impl ButtonTracker {
    pub(crate) fn new() -> Self {
        Self {
            last: HashMap::new(),
        }
    }

    pub(crate) fn apply(&mut self, device_id: &str, raw: &[u8]) -> Vec<OpenBikeEvent> {
        let Some(pairs) = decode_button_state(raw) else {
            return Vec::new();
        };
        edges_from_pairs(&mut self.last, device_id, &pairs)
    }
}

fn edges_from_pairs(
    last: &mut HashMap<u8, u8>,
    device_id: &str,
    pairs: &[ButtonPair],
) -> Vec<OpenBikeEvent> {
    let mut events = Vec::new();
    for pair in pairs {
        let prev = last.get(&pair.id).copied().unwrap_or(STATE_RELEASED);
        last.insert(pair.id, pair.state);
        if pair.state >= 0x02 {
            events.push(OpenBikeEvent::Press {
                id: device_id.to_string(),
                button_id: pair.id,
                state: pair.state,
            });
        } else if pair.state == STATE_PRESSED && prev != STATE_PRESSED {
            events.push(OpenBikeEvent::Press {
                id: device_id.to_string(),
                button_id: pair.id,
                state: STATE_PRESSED,
            });
        } else if pair.state == STATE_RELEASED && prev != STATE_RELEASED {
            events.push(OpenBikeEvent::Release {
                id: device_id.to_string(),
                button_id: pair.id,
            });
        }
    }
    events
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{ID_BRAKE, ID_SELECT, ID_SHIFT_DOWN, ID_SHIFT_UP, ID_UP};

    #[test]
    fn digital_press_and_release_are_edges() {
        let mut tracker = ButtonTracker::new();
        let press = tracker.apply("AA", &[0x01, ID_SHIFT_UP, STATE_PRESSED]);
        assert_eq!(
            press,
            vec![OpenBikeEvent::Press {
                id: "AA".into(),
                button_id: ID_SHIFT_UP,
                state: STATE_PRESSED,
            }]
        );
        assert!(
            tracker
                .apply("AA", &[0x01, ID_SHIFT_UP, STATE_PRESSED])
                .is_empty()
        );
        let release = tracker.apply("AA", &[0x01, ID_SHIFT_UP, STATE_RELEASED]);
        assert_eq!(
            release,
            vec![OpenBikeEvent::Release {
                id: "AA".into(),
                button_id: ID_SHIFT_UP,
            }]
        );
        assert!(
            tracker
                .apply("AA", &[0x01, ID_SHIFT_UP, STATE_RELEASED])
                .is_empty()
        );
    }

    #[test]
    fn analog_samples_emit_press_including_repeats() {
        let mut tracker = ButtonTracker::new();
        let first = tracker.apply("AA", &[0x01, ID_BRAKE, 0x33]);
        assert_eq!(
            first,
            vec![OpenBikeEvent::Press {
                id: "AA".into(),
                button_id: ID_BRAKE,
                state: 0x33,
            }]
        );
        let repeat = tracker.apply("AA", &[0x01, ID_BRAKE, 0x33]);
        assert_eq!(repeat, first);
        let moved = tracker.apply("AA", &[0x01, ID_BRAKE, 0x65]);
        assert_eq!(
            moved,
            vec![OpenBikeEvent::Press {
                id: "AA".into(),
                button_id: ID_BRAKE,
                state: 0x65,
            }]
        );
        let release = tracker.apply("AA", &[0x01, ID_BRAKE, STATE_RELEASED]);
        assert_eq!(
            release,
            vec![OpenBikeEvent::Release {
                id: "AA".into(),
                button_id: ID_BRAKE,
            }]
        );
    }

    #[test]
    fn analog_up_sample_from_the_spec() {
        let mut tracker = ButtonTracker::new();
        let events = tracker.apply("AA", &[0x01, ID_UP, 0x80]);
        assert_eq!(
            events,
            vec![OpenBikeEvent::Press {
                id: "AA".into(),
                button_id: ID_UP,
                state: 0x80,
            }]
        );
    }

    #[test]
    fn multi_id_press_emits_every_pair() {
        let mut tracker = ButtonTracker::new();
        let events = tracker.apply(
            "AA",
            &[
                0x01,
                ID_SHIFT_UP,
                STATE_PRESSED,
                ID_SHIFT_DOWN,
                STATE_RELEASED,
                ID_SELECT,
                STATE_PRESSED,
            ],
        );
        assert_eq!(
            events,
            vec![
                OpenBikeEvent::Press {
                    id: "AA".into(),
                    button_id: ID_SHIFT_UP,
                    state: STATE_PRESSED,
                },
                OpenBikeEvent::Press {
                    id: "AA".into(),
                    button_id: ID_SELECT,
                    state: STATE_PRESSED,
                },
            ]
        );
    }

    #[test]
    fn bad_notification_emits_nothing() {
        let mut tracker = ButtonTracker::new();
        assert!(tracker.apply("AA", &[]).is_empty());
        assert!(tracker.apply("AA", &[0x01, ID_SHIFT_UP]).is_empty());
        assert!(
            tracker
                .apply("AA", &[0x02, ID_SHIFT_UP, STATE_PRESSED])
                .is_empty()
        );
    }

    #[test]
    fn last_state_is_per_button_id() {
        let mut tracker = ButtonTracker::new();
        tracker.apply("AA", &[0x01, ID_SHIFT_UP, STATE_PRESSED]);
        let other = tracker.apply("AA", &[0x01, ID_SHIFT_DOWN, STATE_PRESSED]);
        assert_eq!(
            other,
            vec![OpenBikeEvent::Press {
                id: "AA".into(),
                button_id: ID_SHIFT_DOWN,
                state: STATE_PRESSED,
            }]
        );
    }
}
