//! Bake a stored `[x, y, z]` centreline into route JSON and drop `grade`.

use crate::centerline::{CENTERLINE_SAMPLE_STEP_M, CENTERLINE_SIMPLIFY_M, simplify_centerline};
use crate::course::Course;

/// Sample `course`, thin the samples, store `centerline`, and remove `grade`.
pub fn bake_centerline_into_route(
    course: &Course,
    value: &mut serde_json::Value,
) -> Result<(), String> {
    bake_centerline_into_route_with(
        course,
        value,
        CENTERLINE_SAMPLE_STEP_M,
        CENTERLINE_SIMPLIFY_M,
        0.001,
    )
}

/// Sample `course` every `sample_step_m`, thin at `simplify_m`, round each
/// coordinate to `round_m`, store `centerline`, and remove `grade`.
pub fn bake_centerline_into_route_with(
    course: &Course,
    value: &mut serde_json::Value,
    sample_step_m: f64,
    simplify_m: f64,
    round_m: f64,
) -> Result<(), String> {
    if !sample_step_m.is_finite() || sample_step_m <= 0.1 {
        return Err("centerline sample step must be greater than 0.1 m".to_owned());
    }
    if !simplify_m.is_finite() || simplify_m <= 0.0 {
        return Err("centerline simplify tolerance must be positive".to_owned());
    }
    if !round_m.is_finite() || round_m <= 0.0 {
        return Err("centerline rounding step must be positive".to_owned());
    }
    let dense: Vec<[f64; 3]> = course
        .sample_centerline_xyz(sample_step_m)
        .into_iter()
        .map(|[x, y, z]| {
            [
                round_to(x, round_m),
                round_to(y, round_m),
                round_to(z, round_m),
            ]
        })
        .collect();
    let points: Vec<[f64; 3]> = simplify_centerline(&dense, course.is_closed(), simplify_m)
        .into_iter()
        .map(|[x, y, z]| {
            [
                round_to(x, round_m),
                round_to(y, round_m),
                round_to(z, round_m),
            ]
        })
        .collect();
    let Some(obj) = value.as_object_mut() else {
        return Err("route JSON root must be an object".to_owned());
    };
    obj.insert("centerline".to_owned(), serde_json::json!(points));
    obj.remove("grade");
    Ok(())
}

/// Pretty-print route JSON, keeping bulky arrays on one line.
pub fn route_json_text(value: &serde_json::Value) -> Result<String, String> {
    let mut text = serde_json::to_string_pretty(value).map_err(|err| err.to_string())?;
    if value.get("centerline").is_some() {
        text = replace_array_with_compact(
            &text,
            "centerline",
            &compact_centerline(&value["centerline"])?,
        )?;
    }
    if value.get("segments").is_some() {
        let compact = serde_json::to_string(&value["segments"]).map_err(|err| err.to_string())?;
        text = replace_array_with_compact(&text, "segments", &compact)?;
    }
    if value.get("surfaces").is_some() {
        let compact = serde_json::to_string(&value["surfaces"]).map_err(|err| err.to_string())?;
        text = replace_array_with_compact(&text, "surfaces", &compact)?;
    }
    if !text.ends_with('\n') {
        text.push('\n');
    }
    Ok(text)
}

fn replace_array_with_compact(pretty: &str, key: &str, compact: &str) -> Result<String, String> {
    let needle = format!("\"{key}\":");
    let Some(start) = pretty.find(&needle) else {
        return Ok(pretty.to_owned());
    };
    let after_key = start + needle.len();
    let rest = pretty[after_key..].trim_start();
    let Some(array_start) = rest.find('[') else {
        return Err(format!("{key} is not an array"));
    };
    let array_abs = after_key + (pretty[after_key..].len() - rest.len()) + array_start;
    let mut depth = 0_i32;
    let mut array_end = None;
    for (offset, ch) in pretty[array_abs..].char_indices() {
        match ch {
            '[' => depth += 1,
            ']' => {
                depth -= 1;
                if depth == 0 {
                    array_end = Some(array_abs + offset + 1);
                    break;
                }
            }
            _ => {}
        }
    }
    let Some(array_end) = array_end else {
        return Err(format!("{key} array is not closed"));
    };
    let mut out = String::new();
    out.push_str(&pretty[..array_abs]);
    out.push_str(compact);
    out.push_str(&pretty[array_end..]);
    Ok(out)
}

fn compact_centerline(value: &serde_json::Value) -> Result<String, String> {
    let points = value
        .as_array()
        .ok_or_else(|| "centerline is not an array".to_owned())?;
    let mut out = String::from("[");
    for (index, point) in points.iter().enumerate() {
        let coords = point
            .as_array()
            .ok_or_else(|| "centerline point is not an array".to_owned())?;
        if coords.len() != 3 {
            return Err("centerline point needs three coordinates".to_owned());
        }
        if index > 0 {
            out.push(',');
        }
        out.push('[');
        for (axis, coord) in coords.iter().enumerate() {
            let Some(number) = coord.as_f64() else {
                return Err("centerline coordinate is not a number".to_owned());
            };
            if axis > 0 {
                out.push(',');
            }
            out.push_str(&format_mm(number));
        }
        out.push(']');
    }
    out.push(']');
    Ok(out)
}

fn format_mm(value: f64) -> String {
    let rounded = (value * 1000.0).round() / 1000.0;
    let mut text = format!("{rounded:.3}");
    while text.contains('.') && text.ends_with('0') {
        text.pop();
    }
    if text.ends_with('.') {
        text.push('0');
    }
    text
}

fn round_to(value: f64, step_m: f64) -> f64 {
    (value / step_m).round() * step_m
}
