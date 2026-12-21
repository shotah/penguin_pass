//! Elevation & grade profile builder for the 16.5 km Penguin Pass Grand Tour.
//!
//! Produces a smooth, closed-loop balanced grade profile:
//!   - Act 1: flat resort village launch (0%) + gentle meadow false flat (+1.8%)
//!   - Act 2: progressive pine gorge climb (+6.2% -> +9.1%) + 2.3% Viaduct 1 balcony breather
//!   - Act 3: stacked pass climb (+10.8%..+10.9%) with ~4 pp hairpin breathers through both
//!     signature compound hairpins, snowline avalanche gallery, +2.6% Viaduct 2 shelf,
//!     and a 10.9% summit kick cresting into the Pass Saddle
//!   - Act 4: >= 180 m flat Col du Pingouin saddle breather (0%) followed by rolling curved
//!     snow-ridge swells strictly within |grade| <= 3.5% (gently tapering ~24 m)
//!   - Act 5: multi-pitch canyon descent (-6.6%..-9.75%), easing before tight bends and
//!     flattening to -2.2% across Gorge Viaduct 3
//!   - Act 6: fast rolling meadow sweep easing smoothly onto the flat village finish straight

use std::f64::consts::TAU;

use serde_json::{Value, json};

use crate::Built;

#[derive(Clone, Copy)]
pub enum Span {
    Hold {
        length: f64,
        grade: f64,
    },
    Smooth {
        length: f64,
        to: f64,
    },
    #[allow(dead_code)]
    Wave {
        length: f64,
        amplitude: f64,
        cycles: u32,
    },
}

impl Span {
    pub fn length(&self) -> f64 {
        match *self {
            Self::Hold { length, .. } | Self::Smooth { length, .. } | Self::Wave { length, .. } => {
                length
            }
        }
    }

    pub fn json(&self) -> Value {
        match *self {
            Self::Hold { length, grade } => json!({
                "type": "hold",
                "length_m": length,
                "grade_pct": grade,
            }),
            Self::Smooth { length, to } => json!({
                "type": "smooth",
                "length_m": length,
                "to_grade_pct": to,
            }),
            Self::Wave {
                length,
                amplitude,
                cycles,
            } => json!({
                "type": "wave",
                "length_m": length,
                "amplitude_pct": amplitude,
                "cycles": cycles,
            }),
        }
    }
}

fn transition_len(delta: f64) -> f64 {
    // Keep grade slope near 0.22 percentage points per meter.
    (delta.abs() * 1.5 / 0.22).clamp(36.0, 90.0)
}

pub fn rise_of(spans: &[Span]) -> f64 {
    let mut grade = 0.0;
    let mut rise = 0.0;
    for span in spans {
        match *span {
            Span::Hold {
                length,
                grade: next,
            } => {
                rise += next / 100.0 * length;
                grade = next;
            }
            Span::Smooth { length, to } => {
                rise += length / 100.0 * (grade + to) / 2.0;
                grade = to;
            }
            Span::Wave { .. } => grade = 0.0,
        }
    }
    rise
}

fn push_grade(out: &mut Vec<Span>, prev: &mut f64, grade: f64, length: f64) {
    if length <= 0.5 {
        return;
    }
    let delta = grade - *prev;
    if delta.abs() < 0.05 {
        out.push(Span::Hold {
            length,
            grade: *prev,
        });
        return;
    }
    let trans = transition_len(delta).min(length * 0.45);
    if let Some(Span::Hold {
        length: previous, ..
    }) = out.last_mut()
        && *previous > trans + 55.0
    {
        *previous -= trans;
        out.push(Span::Smooth {
            length: trans,
            to: grade,
        });
        out.push(Span::Hold { length, grade });
    } else {
        let steal = trans.min(length * 0.45);
        out.push(Span::Smooth {
            length: steal,
            to: grade,
        });
        if length - steal > 0.5 {
            out.push(Span::Hold {
                length: length - steal,
                grade,
            });
        }
    }
    *prev = grade;
}

fn scale_grades(spans: &mut [Span], alpha: f64) {
    for span in spans {
        match span {
            Span::Hold { grade, .. } => *grade *= alpha,
            Span::Smooth { to, .. } => *to *= alpha,
            Span::Wave { amplitude, .. } => *amplitude *= alpha,
        }
    }
}

fn build_climb_spans(built: &Built) -> Result<Vec<Span>, String> {
    let s_flat1 = built.mark("flat1_end")?;
    let s_climb = built.mark("climb_start")?;
    let s_p1 = built.mark("pitch1_end")?;
    let s_b0 = built.mark("breather_start")?;
    let s_b1 = built.mark("breather_end")?;
    let s_h1_0 = built.mark("hairpin1_start")?;
    let s_h1_1 = built.mark("hairpin1_end")?;
    let s_h2_0 = built.mark("hairpin2_start")?;
    let s_h2_1 = built.mark("hairpin2_end")?;
    let s_v2_0 = built.mark("viaduct2_start")?;
    let s_v2_1 = built.mark("viaduct2_end")?;
    let s_ridge = built.mark("ridge_start")?;

    let mut out = Vec::new();
    let mut prev = 0.0;

    // Act 1: flat resort village & creek bridge, then gentle meadow false flat (< 2.0%).
    out.push(Span::Hold {
        length: s_flat1,
        grade: 0.0,
    });
    push_grade(&mut out, &mut prev, 1.8, s_climb - s_flat1);

    // Act 2: winding pine forest gorge climb (6.2% -> 9.1% -> 2.3% Viaduct 1 balcony breather).
    // Four distinct pitch bands (~2.3%, ~6.2%, ~9.1%, ~10.9%) give authentic alpine staircase rhythm.
    push_grade(&mut out, &mut prev, 6.2, s_p1 - s_climb);
    push_grade(&mut out, &mut prev, 9.1, s_b0 - s_p1);

    let breather_len = s_b1 - s_b0;
    let b_in = transition_len(2.3 - prev).min(70.0);
    out.push(Span::Smooth {
        length: b_in,
        to: 2.3,
    });
    out.push(Span::Hold {
        length: breather_len - b_in,
        grade: 2.3,
    });
    prev = 2.3;

    // Act 3: stacked pass climb with 2 compound-eased signature hairpins (~4 pp breather at inner apex).
    push_grade(&mut out, &mut prev, 10.8, (s_h1_0 + 25.0) - s_b1);
    push_grade(&mut out, &mut prev, 6.4, s_h1_1 - (s_h1_0 + 25.0));
    push_grade(&mut out, &mut prev, 10.9, (s_h2_0 + 35.0) - s_h1_1);
    push_grade(&mut out, &mut prev, 6.4, s_h2_1 - (s_h2_0 + 35.0));
    push_grade(&mut out, &mut prev, 10.9, s_v2_0 - s_h2_1);

    // High Stone Viaduct 2 shelf: 2.6% (gentle deck <= 3.0%, keeps upper climb >= 2.5%).
    let v2_len = s_v2_1 - s_v2_0;
    let v2_in = transition_len(2.6 - prev).min(55.0);
    let v2_out = 52.0;
    let v2_hold = v2_len - v2_in - v2_out;
    if v2_hold < 100.0 {
        return Err(format!("viaduct 2 straight too short: hold {v2_hold:.1} m"));
    }
    out.push(Span::Smooth {
        length: v2_in,
        to: 2.6,
    });
    out.push(Span::Hold {
        length: v2_hold,
        grade: 2.6,
    });
    let kick_grade = 10.9;
    out.push(Span::Smooth {
        length: v2_out,
        to: kick_grade,
    });

    // Final Summit Kick cresting smoothly to 0.0% at the Pass Saddle.
    let kick_total = s_ridge - s_v2_1;
    let crest_ramp = 75.0;
    let kick_hold = kick_total - crest_ramp;
    if kick_hold < 420.0 {
        return Err(format!("summit kick too short: {kick_hold:.1} m"));
    }
    out.push(Span::Hold {
        length: kick_hold,
        grade: kick_grade,
    });
    out.push(Span::Smooth {
        length: crest_ramp,
        to: 0.0,
    });

    let sum: f64 = out.iter().map(Span::length).sum();
    if (sum - s_ridge).abs() > 1.0e-4 {
        return Err(format!("climb spans sum to {sum}, expected {s_ridge}"));
    }
    Ok(out)
}

/// Act 4 snowy summit saddle breather (>= 180 m at 0%) + rolling curved snow-ridge swells
/// strictly within `|grade| <= 3.5%` that also ease ~24 m off the crest before the canyon plunge.
fn build_ridge_spans(built: &Built) -> Result<Vec<Span>, String> {
    let s_ridge = built.mark("ridge_start")?;
    let s_descent = built.mark("descent_start")?;
    let total_ridge = s_descent - s_ridge;
    if total_ridge < 900.0 {
        return Err(format!("summit ridge too short: {total_ridge:.1} m"));
    }

    let saddle_flat = 180.0;
    let rem = total_ridge - saddle_flat;
    let seg1 = rem * 0.24; // gentle dip -3.4%
    let seg2 = rem * 0.20; // rolling rise +2.8% toward alpine refuge hut
    let seg3 = rem * 0.28; // second scenic swell -3.4%
    let seg4 = rem * 0.12; // brief overlook shelf +1.4%
    let seg5 = rem - (seg1 + seg2 + seg3 + seg4); // roll-off -3.4% into canyon descent

    let mut out = Vec::new();
    let mut prev = 0.0;
    out.push(Span::Hold {
        length: saddle_flat,
        grade: 0.0,
    });
    push_grade(&mut out, &mut prev, -3.4, seg1);
    push_grade(&mut out, &mut prev, 2.8, seg2);
    push_grade(&mut out, &mut prev, -3.4, seg3);
    push_grade(&mut out, &mut prev, 1.4, seg4);
    push_grade(&mut out, &mut prev, -3.4, seg5);

    let sum: f64 = out.iter().map(Span::length).sum();
    if (sum - total_ridge).abs() > 1.0e-4 {
        return Err(format!("ridge spans sum to {sum}, expected {total_ridge}"));
    }
    Ok(out)
}

fn build_descent_spans(built: &Built) -> Result<Vec<Span>, String> {
    let s_d0 = built.mark("descent_start")?;
    let s_c1 = built.mark("desc_chute1_end")?;
    let s_e0 = built.mark("desc_ease_start")?;
    let s_e1 = built.mark("desc_ease_end")?;
    let s_v3_0 = built.mark("viaduct3_start")?;
    let s_v3_1 = built.mark("viaduct3_end")?;
    let s_c2 = built.mark("desc_chute2_end")?;
    let s_flat2 = built.mark("flat2_start")?;

    let mut out = Vec::new();
    // Ridge ends at -3.2%; smoothly accelerate into upper canyon chute (-9.6%).
    let entry_ramp = 60.0;
    out.push(Span::Smooth {
        length: entry_ramp,
        to: -9.6,
    });
    out.push(Span::Hold {
        length: (s_c1 - s_d0) - entry_ramp,
        grade: -9.6,
    });
    let mut prev = -9.6;

    // Fast canyon S-bends and Rock Tunnel chute (-9.7%).
    push_grade(&mut out, &mut prev, -9.7, s_e0 - s_c1);

    // Sweeping canyon horseshoe eased >= 60 m before tight bends (-6.6%).
    push_grade(&mut out, &mut prev, -6.6, s_e1 - s_e0);

    // Gorge Stone Viaduct 3 straight: -2.2% deck shelf (|grade| <= 3.0%).
    let v3_len = s_v3_1 - s_v3_0;
    let v3_in = 45.0;
    let v3_hold = 150.0;
    let v3_out = 45.0;
    let v3_side = (v3_len - v3_in - v3_hold - v3_out) * 0.5;
    if v3_side < 20.0 {
        return Err(format!("viaduct 3 straight too short: side {v3_side:.1} m"));
    }
    push_grade(&mut out, &mut prev, -7.8, v3_side);
    out.push(Span::Smooth {
        length: v3_in,
        to: -2.2,
    });
    out.push(Span::Hold {
        length: v3_hold,
        grade: -2.2,
    });
    out.push(Span::Smooth {
        length: v3_out,
        to: -9.6,
    });
    out.push(Span::Hold {
        length: v3_side,
        grade: -9.6,
    });
    prev = -9.6;

    // Lower canyon sweepers (-9.6%).
    push_grade(&mut out, &mut prev, -9.6, s_c2 - s_v3_1);

    // Act 6 valley meadow return (-8.6%) easing smoothly to 0.0% onto the finish straight.
    let exit_len = s_flat2 - s_c2;
    let exit_ramp = 85.0;
    push_grade(&mut out, &mut prev, -8.6, exit_len - exit_ramp);
    out.push(Span::Smooth {
        length: exit_ramp,
        to: 0.0,
    });

    let sum: f64 = out.iter().map(Span::length).sum();
    let expected = s_flat2 - s_d0;
    if (sum - expected).abs() > 1.0e-4 {
        return Err(format!("descent spans sum to {sum}, expected {expected}"));
    }
    Ok(out)
}

pub fn balance(built: &Built) -> Result<Vec<Span>, String> {
    let s_flat2 = built.mark("flat2_start")?;

    let climb = build_climb_spans(built)?;
    let ridge = build_ridge_spans(built)?;
    let mut descent = build_descent_spans(built)?;

    let net_before_descent = rise_of(&climb) + rise_of(&ridge);
    // Account for the first Smooth span of descent starting from ridge's ending grade (-3.4%).
    let descent_drop = -rise_of_from(&descent, -3.4);
    if descent_drop < 1.0 || net_before_descent < 1.0 {
        return Err(format!(
            "grade areas are not a climb and a descent ({net_before_descent} / {descent_drop})"
        ));
    }

    let first_smooth_len = match descent.first() {
        Some(Span::Smooth { length, .. }) => *length,
        _ => 0.0,
    };
    let fixed_start_contrib = -3.4 / 200.0 * first_smooth_len;
    let scalable_drop = -(rise_of_from(&descent, -3.4) - fixed_start_contrib);
    let target_scalable_drop = net_before_descent + fixed_start_contrib;
    let alpha = target_scalable_drop / scalable_drop;
    scale_grades(&mut descent, alpha);

    let steepest = descent.iter().fold(0.0_f64, |steep, span| {
        let grade = match *span {
            Span::Hold { grade, .. } => grade,
            Span::Smooth { to, .. } => to,
            Span::Wave { amplitude, .. } => -amplitude.abs(),
        };
        steep.min(grade)
    });
    if steepest < -10.5 {
        return Err(format!(
            "balanced descent reaches {steepest:.2}%, steeper than -10.5% (scale {alpha:.3}, climb_rise={:.1}m, ridge_rise={:.1}m, ridge_start={:.0}m, descent_start={:.0}m, flat2={:.0}m, total_h={:.0}m)",
            rise_of(&climb),
            rise_of(&ridge),
            built.mark("ridge_start").unwrap_or(0.0),
            built.mark("descent_start").unwrap_or(0.0),
            s_flat2,
            built.total_h,
        ));
    }

    let mut spans = Vec::new();
    spans.extend(climb);
    spans.extend(ridge);
    spans.extend(descent);
    spans.push(Span::Hold {
        length: built.total_h - s_flat2,
        grade: 0.0,
    });

    let sum: f64 = spans.iter().map(Span::length).sum();
    if (sum - built.total_h).abs() > 1.0e-4 {
        return Err(format!("grade profile covers {sum} m of {}", built.total_h));
    }
    if rise_of(&spans).abs() > 1.0e-6 {
        return Err(format!("net elevation {} m", rise_of(&spans)));
    }
    Ok(spans)
}

fn rise_of_from(spans: &[Span], initial_grade: f64) -> f64 {
    let mut grade = initial_grade;
    let mut rise = 0.0;
    for span in spans {
        match *span {
            Span::Hold {
                length,
                grade: next,
            } => {
                rise += next / 100.0 * length;
                grade = next;
            }
            Span::Smooth { length, to } => {
                rise += length / 100.0 * (grade + to) / 2.0;
                grade = to;
            }
            Span::Wave { .. } => grade = 0.0,
        }
    }
    rise
}

pub fn span_grade_at(spans: &[Span], target_h: f64) -> f64 {
    let mut cursor = 0.0;
    let mut prev = 0.0;
    for span in spans {
        let len = span.length();
        let next_cursor = cursor + len;
        if target_h <= next_cursor || len <= 0.0 {
            let local = (target_h - cursor).clamp(0.0, len);
            let t = if len > 0.0 { local / len } else { 0.0 };
            return match *span {
                Span::Hold { grade, .. } => grade,
                Span::Smooth { to, .. } => {
                    let s = t * t * (3.0 - 2.0 * t);
                    prev + (to - prev) * s
                }
                Span::Wave {
                    amplitude, cycles, ..
                } => amplitude * (TAU * f64::from(cycles) * t).sin(),
            };
        }
        prev = match *span {
            Span::Hold { grade, .. } => grade,
            Span::Smooth { to, .. } => to,
            Span::Wave { .. } => 0.0,
        };
        cursor = next_cursor;
    }
    prev
}

/// Convert a horizontal distance `s_h` along `spans` to exact 3D centerline metres.
pub fn h_to_3d(spans: &[Span], total_3d: f64, s_h: f64) -> f64 {
    if s_h <= 0.0 {
        return 0.0;
    }
    let step = 1.0_f64;
    let mut h = 0.0;
    let mut s3d = 0.0;
    while h < s_h {
        let dh = (s_h - h).min(step);
        let mid_g = span_grade_at(spans, h + dh * 0.5) / 100.0;
        s3d += dh * (1.0 + mid_g * mid_g).sqrt();
        h += dh;
    }
    s3d.min(total_3d)
}

pub fn print_spans(spans: &[Span]) {
    println!("horizontal_m length_m kind grade_pct");
    let mut cursor = 0.0;
    for span in spans {
        let (kind, grade) = match *span {
            Span::Hold { grade, .. } => ("hold", grade),
            Span::Smooth { to, .. } => ("smooth_to", to),
            Span::Wave {
                amplitude, cycles, ..
            } => {
                println!(
                    "{cursor:>12.1} {length:>8.1} wave ±{amplitude:.2} x{cycles}",
                    length = span.length()
                );
                cursor += span.length();
                continue;
            }
        };
        println!(
            "{cursor:>12.1} {length:>8.1} {kind:<10} {grade:>7.2}",
            length = span.length()
        );
        cursor += span.length();
    }
}
