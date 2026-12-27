//! Ride-together display name editor (D-pad, same caret row as the address line).

use pp_session::MAX_DISPLAY_NAME_CHARS;

/// Printable symbols for up/down cycling. Space and ASCII letters, digits, and a few punctuation marks.
const SYMBOLS: &[char] = &[
    ' ', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R',
    'S', 'T', 'U', 'V', 'W', 'X', 'Y', 'Z', 'a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i', 'j', 'k',
    'l', 'm', 'n', 'o', 'p', 'q', 'r', 's', 't', 'u', 'v', 'w', 'x', 'y', 'z', '0', '1', '2', '3',
    '4', '5', '6', '7', '8', '9', '-', '\'', '.',
];

const INSERT_CHAR: char = 'A';

/// Row value when not editing. Blank settings show the wire default label.
#[must_use]
pub(crate) fn display_name_glance(settings: &pp_session::Settings) -> String {
    let name = settings.display_name.trim();
    if name.is_empty() {
        "Rider".to_owned()
    } else {
        name.to_owned()
    }
}

/// Render the value column with a caret at `cursor`.
#[must_use]
pub fn name_row_label(text: &str, cursor: usize) -> String {
    let chars: Vec<char> = text.chars().collect();
    let pos = cursor.min(chars.len());
    let mut out = String::new();
    for (index, ch) in chars.iter().enumerate() {
        if index == pos {
            out.push('|');
        }
        out.push(*ch);
    }
    if pos == chars.len() {
        out.push('|');
    }
    out
}

pub(crate) fn char_count(text: &str) -> usize {
    text.chars().count()
}

pub(crate) fn pop_char(text: &mut String) {
    if let Some((index, _)) = text.char_indices().next_back() {
        text.truncate(index);
    }
}

pub(crate) fn replace_char(text: &str, index: usize, symbol: char) -> String {
    text.chars()
        .enumerate()
        .map(|(at, current)| if at == index { symbol } else { current })
        .collect()
}

pub(crate) fn cycle_symbol(current: char, next: bool) -> char {
    let position = SYMBOLS
        .iter()
        .position(|symbol| *symbol == current)
        .unwrap_or(0);
    let length = SYMBOLS.len();
    let index = if next {
        (position + 1) % length
    } else {
        (position + length - 1) % length
    };
    SYMBOLS[index]
}

/// Clean a draft before it is stored. Empty after trim stays empty.
#[must_use]
pub(crate) fn clean_display_name(raw: &str) -> String {
    let trimmed = raw.trim();
    let cleaned: String = trimmed.chars().filter(|ch| !ch.is_control()).collect();
    cleaned.chars().take(MAX_DISPLAY_NAME_CHARS).collect()
}

pub(crate) fn insert_default(text: &mut String) {
    if char_count(text) >= MAX_DISPLAY_NAME_CHARS {
        return;
    }
    text.push(INSERT_CHAR);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn glance_and_caret() {
        let mut settings = pp_session::Settings::default();
        assert_eq!(display_name_glance(&settings), "Rider");
        settings.display_name = "Ada".to_owned();
        assert_eq!(display_name_glance(&settings), "Ada");
        assert_eq!(name_row_label("Ada", 1), "A|da");
        assert_eq!(name_row_label("", 0), "|");
    }

    #[test]
    fn clean_drops_controls_and_clamps() {
        let raw = "  Anna\t\u{0007}  ";
        assert_eq!(clean_display_name(raw), "Anna");
        let long = "a".repeat(MAX_DISPLAY_NAME_CHARS + 4);
        assert_eq!(
            clean_display_name(&long).chars().count(),
            MAX_DISPLAY_NAME_CHARS
        );
        assert!(clean_display_name("   ").is_empty());
    }
}
