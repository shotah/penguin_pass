use super::mix::{
    BedProfile, COAST_CADENCE_OFF, COAST_CADENCE_ON, COAST_POWER_OFF, COAST_POWER_ON,
    COAST_SPEED_OFF, COAST_SPEED_ON, Clip, Cue, FADE_SECS, LAYER_COUNT, Layer, LayerOut, Mix,
    RideInput, effective_bed, exposure, finite, place_gain, slew, targets,
};

/// Something that just happened.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SoundEvent {
    /// A fish was collected.
    Fish {
        /// Golden fish use a different clip.
        golden: bool,
        /// Combo length, including this fish.
        combo: u32,
    },
    /// The combo reset.
    ComboBroken,
    /// A powerup landed in the slot.
    PowerupAwarded,
    /// The rider started the held powerup.
    PowerupActivated,
    /// A powerup's time ran out.
    PowerupExpired,
    /// A segment start line.
    SegmentEntered,
    /// A segment finish. `record` picks the record clip.
    SegmentFinished {
        /// This finish beat the stored best.
        record: bool,
    },
    /// The first lap beat the ghost.
    GhostBeaten,
    /// A badge was earned.
    BadgeEarned,
    /// A lap was completed.
    LapCompleted,
    /// The ride file was written.
    RideSaved,
    /// The highlight moved.
    MenuMove,
    /// A row was confirmed.
    MenuSelect,
    /// The menu stepped back.
    MenuBack,
}

/// Maps the ride to a mix. The same seed schedules the same one-shots.
#[derive(Clone, Debug)]
pub struct Director {
    levels: [f32; LAYER_COUNT],
    pitches: [f32; LAYER_COUNT],
    coasting: bool,
    was_riding: bool,
    was_paused: bool,
    rng: u64,
    /// Alpine cowbell. Seconds until the next try.
    cowbell_wait: f32,
    /// Tropical jungle bird call. Seconds until the next try.
    jungle_bird_wait: f32,
    crowd_cheer_cooldown: f32,
    crowd_cheer_alt: u32,
    pending: [Option<Cue>; 8],
    pending_len: usize,
}

impl Director {
    /// Start silent. `seed` picks the ambience one-shots.
    #[must_use]
    pub fn new(seed: u64) -> Self {
        let mut rng = seed | 1;
        let cowbell_wait = interval(&mut rng, 12.0, 28.0);
        let jungle_bird_wait = interval(&mut rng, 8.0, 14.0);
        Self {
            levels: [0.0; LAYER_COUNT],
            pitches: [1.0; LAYER_COUNT],
            coasting: false,
            was_riding: false,
            was_paused: false,
            rng,
            cowbell_wait,
            jungle_bird_wait,
            crowd_cheer_cooldown: 0.0,
            crowd_cheer_alt: 0,
            pending: [None; 8],
            pending_len: 0,
        }
    }

    /// Queue a stinger. A full queue drops the oldest.
    pub fn push(&mut self, event: SoundEvent) {
        self.enqueue(cue_for(event));
        match event {
            SoundEvent::SegmentFinished { record: true } => {
                self.crowd_cheer_cooldown = 12.0;
                self.enqueue(Cue {
                    clip: Clip::PrFanfare,
                    gain: 0.64,
                    pitch: 1.0,
                });
                self.enqueue(Cue {
                    clip: Clip::PrApplause,
                    gain: 0.58,
                    pitch: 1.0,
                });
            }
            SoundEvent::SegmentFinished { record: false } | SoundEvent::LapCompleted
                if self.crowd_cheer_cooldown <= 6.0 =>
            {
                self.crowd_cheer_cooldown = 12.0;
                self.enqueue(Cue {
                    clip: Clip::CrowdCheer,
                    gain: 0.62,
                    pitch: 1.0,
                });
            }
            _ => {}
        }
    }

    /// Advance one frame.
    pub fn step(&mut self, input: &RideInput, dt: f32) -> Mix {
        let dt = if dt.is_finite() {
            dt.clamp(0.0, 0.1)
        } else {
            0.0
        };
        self.update_coast(input);
        self.edges(input);
        self.schedule(input, dt);
        let targets = targets(input, self.coasting);
        for (index, target) in targets.iter().enumerate() {
            self.levels[index] = slew(self.levels[index], target.level, dt, FADE_SECS);
            self.pitches[index] = slew(self.pitches[index], target.pitch, dt, FADE_SECS);
        }
        let mut layers = std::array::from_fn(|index| LayerOut {
            layer: Layer::ALL[index],
            level: 0.0,
            pitch: 1.0,
            loop_clip_id: None,
        });
        for (index, layer) in Layer::ALL.iter().enumerate() {
            layers[index] = LayerOut {
                layer: *layer,
                level: self.levels[index],
                pitch: self.pitches[index],
                loop_clip_id: targets[index].loop_clip_id.clone(),
            };
        }
        let mut cues = [None; 4];
        let mut cue_count = 0;
        while cue_count < cues.len() {
            let Some(cue) = self.pop_cue() else {
                break;
            };
            cues[cue_count] = Some(cue);
            cue_count += 1;
        }
        Mix {
            layers,
            cues,
            cue_count,
            coasting: self.coasting,
        }
    }

    /// The gate, for tests and the log.
    #[must_use]
    pub fn coasting(&self) -> bool {
        self.coasting
    }

    #[cfg(test)]
    pub(crate) fn test_set_coasting(&mut self, coasting: bool) {
        self.coasting = coasting;
    }

    fn update_coast(&mut self, input: &RideInput) {
        let speed = finite(input.speed_mps).max(0.0);
        let power = finite(input.power_w).max(0.0);
        let cadence = input.cadence_rpm.filter(|rpm| rpm.is_finite());
        let rolling = if self.coasting {
            speed >= COAST_SPEED_OFF
        } else {
            speed > COAST_SPEED_ON
        };
        // Unknown cadence is not "near zero": only the watts decide then.
        let quiet = match cadence {
            Some(rpm) if self.coasting => rpm < COAST_CADENCE_OFF || power < COAST_POWER_OFF,
            Some(rpm) => rpm < COAST_CADENCE_ON || power < COAST_POWER_ON,
            None if self.coasting => power < COAST_POWER_OFF,
            None => power < COAST_POWER_ON,
        };
        // Leaving needs both the cranks and the power back, and the speed down
        // uses its own threshold. Entering needs either quiet legs or a soft
        // pedal, while already rolling.
        self.coasting = rolling && quiet;
    }

    fn edges(&mut self, input: &RideInput) {
        if input.riding && !self.was_riding {
            self.enqueue(Cue {
                clip: Clip::RideStart,
                gain: 0.7,
                pitch: 1.0,
            });
        }
        if input.paused && !self.was_paused && input.riding {
            self.enqueue(Cue {
                clip: Clip::Pause,
                gain: 0.55,
                pitch: 1.0,
            });
        }
        self.was_riding = input.riding;
        self.was_paused = input.paused;
    }

    fn schedule(&mut self, input: &RideInput, dt: f32) {
        let bed = effective_bed(input);
        self.cowbell_wait -= dt;
        if self.cowbell_wait <= 0.0 {
            self.cowbell_wait = interval(&mut self.rng, 22.0, 36.0);
            if bed.profile == BedProfile::Alpine {
                self.enqueue(Cue {
                    clip: Clip::Cowbell,
                    gain: 0.45,
                    pitch: 1.0,
                });
            }
        }
        if bed.profile == BedProfile::Tropical {
            self.jungle_bird_wait -= dt;
            if self.jungle_bird_wait <= 0.0 {
                self.jungle_bird_wait = interval(&mut self.rng, 14.0, 14.0);
                let place = place_gain(input);
                let open = exposure(input.elevation_m, input.grade_pct);
                let climb = (finite(input.grade_pct) / 8.0).clamp(0.0, 1.0);
                let jitter = interval(&mut self.rng, -0.04, 0.08);
                let base_gain =
                    (0.44 + 0.08 * (1.0 - open) + 0.06 * climb + jitter).clamp(0.36, 0.60);
                let pitch = interval(&mut self.rng, 0.93, 0.14);
                self.enqueue(Cue {
                    clip: Clip::JungleBird,
                    gain: base_gain * place,
                    pitch,
                });
            }
        }
        if input.riding && !input.paused {
            self.crowd_cheer_cooldown = (self.crowd_cheer_cooldown - dt).max(0.0);
            let crowd = finite(input.crowd_proximity).clamp(0.0, 1.0);
            if crowd >= 0.45 && self.crowd_cheer_cooldown <= 0.0 {
                let clip = if self.crowd_cheer_alt.is_multiple_of(2) {
                    Clip::CrowdCheer
                } else {
                    Clip::CrowdApplause
                };
                let pitch = 0.96 + (self.crowd_cheer_alt % 5) as f32 * 0.0225;
                self.crowd_cheer_alt = self.crowd_cheer_alt.wrapping_add(1);
                self.crowd_cheer_cooldown = 12.0;
                self.enqueue(Cue {
                    clip,
                    gain: (0.48 + 0.34 * crowd).min(0.85),
                    pitch,
                });
            }
        }
    }

    fn enqueue(&mut self, cue: Cue) {
        if self.pending_len == self.pending.len() {
            self.pending.copy_within(1.., 0);
            self.pending_len -= 1;
        }
        self.pending[self.pending_len] = Some(cue);
        self.pending_len += 1;
    }

    fn pop_cue(&mut self) -> Option<Cue> {
        if self.pending_len == 0 {
            return None;
        }
        let cue = self.pending[0].take();
        self.pending.copy_within(1.., 0);
        self.pending_len -= 1;
        cue
    }
}

/// Clip, gain, and pitch for one event. Fish pitch rises with the combo.
#[must_use]
pub fn cue_for(event: SoundEvent) -> Cue {
    match event {
        SoundEvent::Fish { golden, combo } => {
            let steps = combo.min(8) as f32;
            if golden {
                Cue {
                    clip: Clip::FishGold,
                    gain: 0.7,
                    pitch: 1.0 + steps * 0.04,
                }
            } else {
                Cue {
                    clip: Clip::Fish,
                    gain: 0.62,
                    pitch: 1.0 + steps * 0.06,
                }
            }
        }
        SoundEvent::ComboBroken => Cue {
            clip: Clip::ComboBreak,
            gain: 0.5,
            pitch: 1.0,
        },
        SoundEvent::PowerupAwarded => Cue {
            clip: Clip::PowerupAward,
            gain: 0.6,
            pitch: 1.0,
        },
        SoundEvent::PowerupActivated => Cue {
            clip: Clip::PowerupOn,
            gain: 0.62,
            pitch: 1.0,
        },
        SoundEvent::PowerupExpired => Cue {
            clip: Clip::PowerupOff,
            gain: 0.45,
            pitch: 1.0,
        },
        SoundEvent::SegmentEntered => Cue {
            clip: Clip::SegmentEnter,
            gain: 0.55,
            pitch: 1.0,
        },
        SoundEvent::SegmentFinished { record: true } => Cue {
            clip: Clip::Record,
            gain: 0.7,
            pitch: 1.0,
        },
        SoundEvent::SegmentFinished { record: false } => Cue {
            clip: Clip::SegmentFinish,
            gain: 0.6,
            pitch: 1.0,
        },
        SoundEvent::GhostBeaten => Cue {
            clip: Clip::Ghost,
            gain: 0.65,
            pitch: 1.0,
        },
        SoundEvent::BadgeEarned => Cue {
            clip: Clip::Badge,
            gain: 0.65,
            pitch: 1.0,
        },
        SoundEvent::LapCompleted => Cue {
            clip: Clip::LapBell,
            gain: 0.7,
            pitch: 1.0,
        },
        SoundEvent::RideSaved => Cue {
            clip: Clip::RideSaved,
            gain: 0.55,
            pitch: 1.0,
        },
        SoundEvent::MenuMove => Cue {
            clip: Clip::UiMove,
            gain: 0.35,
            pitch: 1.0,
        },
        SoundEvent::MenuSelect => Cue {
            clip: Clip::UiSelect,
            gain: 0.5,
            pitch: 1.0,
        },
        SoundEvent::MenuBack => Cue {
            clip: Clip::UiBack,
            gain: 0.4,
            pitch: 0.96,
        },
    }
}

fn interval(rng: &mut u64, min: f32, span: f32) -> f32 {
    let unit = (xorshift(rng) % 10_000) as f32 / 10_000.0;
    min + unit * span
}

fn xorshift(state: &mut u64) -> u64 {
    let mut x = *state | 1;
    x ^= x << 13;
    x ^= x >> 7;
    x ^= x << 17;
    *state = x;
    x
}
