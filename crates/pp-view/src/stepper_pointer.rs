//! Pointer hit targets on `◀ value ▶` stepper labels.

/// Default horizontal pad around each arrow glyph, in pixels.
pub const ARROW_EDGE_PAD_PX: f32 = 4.0;

/// `true` when `text` is a stepper value column (`◀ … ▶`).
#[must_use]
pub fn is_stepper_display(text: &str) -> bool {
    let mut chars = text.chars();
    matches!((chars.next(), chars.next_back()), (Some('◀'), Some('▶'))) && !text.is_empty()
}

/// Measured widths for one stepper string.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct StepperMetrics {
    /// Full string width.
    pub full_width: f32,
    /// `◀` width.
    pub left_glyph_width: f32,
    /// `▶` width.
    pub right_glyph_width: f32,
}

/// Inputs for [`stepper_pointer_hit`], all in the value label's local space.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct StepperHitTest {
    pub label_width: f32,
    pub label_height: f32,
    /// Row band height used to widen arrow targets.
    pub row_height: f32,
    pub edge_pad: f32,
    pub metrics: StepperMetrics,
}

/// Which stepper affordance the pointer hit, if any.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum StepperPointerHit {
    /// Left arrow — step down.
    Left,
    /// Right arrow — step up.
    Right,
    /// Value text or elsewhere in the value column — treat as Accept.
    Other,
}

/// Map a click inside the value label to a stepper hit.
#[must_use]
pub fn stepper_pointer_hit(
    text: &str,
    click_x: f32,
    click_y: f32,
    test: &StepperHitTest,
) -> StepperPointerHit {
    if !is_stepper_display(text) || test.label_width <= 0.0 || test.label_height <= 0.0 {
        return StepperPointerHit::Other;
    }
    if click_y < 0.0 || click_y > test.label_height {
        return StepperPointerHit::Other;
    }
    if click_x < 0.0 || click_x > test.label_width {
        return StepperPointerHit::Other;
    }

    let text_left = test.label_width - test.metrics.full_width;
    if click_x < text_left || click_x > test.label_width {
        return StepperPointerHit::Other;
    }

    let mut left_w = (test.metrics.left_glyph_width + 2.0 * test.edge_pad).max(test.row_height);
    let mut right_w = (test.metrics.right_glyph_width + 2.0 * test.edge_pad).max(test.row_height);
    let max_combined = test.metrics.full_width;
    if left_w + right_w > max_combined {
        let scale = max_combined / (left_w + right_w);
        left_w *= scale;
        right_w *= scale;
    }

    let left_end = text_left + left_w;
    let right_start = test.label_width - right_w;

    if click_x < left_end {
        StepperPointerHit::Left
    } else if click_x >= right_start {
        StepperPointerHit::Right
    } else {
        StepperPointerHit::Other
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_test() -> StepperHitTest {
        StepperHitTest {
            label_width: 120.0,
            label_height: 44.0,
            row_height: 44.0,
            edge_pad: ARROW_EDGE_PAD_PX,
            metrics: StepperMetrics {
                full_width: 100.0,
                left_glyph_width: 10.0,
                right_glyph_width: 10.0,
            },
        }
    }

    #[test]
    fn non_stepper_is_ignored() {
        let test = sample_test();
        assert!(!is_stepper_display("On"));
        assert_eq!(
            stepper_pointer_hit("On", 5.0, 22.0, &test),
            StepperPointerHit::Other
        );
    }

    #[test]
    fn left_arrow_hit() {
        let test = sample_test();
        let text = "◀ 50% ▶";
        // text_left = 20; left zone width = max(10+8, 44) = 44 => x in [20, 64)
        assert_eq!(
            stepper_pointer_hit(text, 25.0, 22.0, &test),
            StepperPointerHit::Left
        );
    }

    #[test]
    fn right_arrow_hit() {
        let test = sample_test();
        let text = "◀ 50% ▶";
        // right zone width 44 => x in [76, 120)
        assert_eq!(
            stepper_pointer_hit(text, 100.0, 22.0, &test),
            StepperPointerHit::Right
        );
    }

    #[test]
    fn middle_value_is_not_an_arrow() {
        let test = sample_test();
        let text = "◀ 50% ▶";
        assert_eq!(
            stepper_pointer_hit(text, 70.0, 22.0, &test),
            StepperPointerHit::Other
        );
    }
}
