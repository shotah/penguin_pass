pub(crate) use super::{ADDRESS_ERROR, DEFAULT_ADDRESS, MAX_ADDRESS_CHARS, SYMBOLS};

/// Whether a finished address line is accepted for join (editor Accept and
/// `--net-join`). Same rule as [`pp_session::parse_address`].
#[must_use]
pub(crate) fn valid_address(text: &str) -> bool {
    pp_session::parse_address(text).is_some()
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

/// Render the address row with a caret at `cursor`.
#[must_use]
pub fn address_row_label(address: &str, cursor: usize) -> String {
    let chars: Vec<char> = address.chars().collect();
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

#[cfg(test)]
mod tests {
    use super::*;
    use pp_session::parse_address;

    #[test]
    fn address_agreement_with_join() {
        let lines = [
            "",
            "   ",
            "127.0.0.1",
            "0.0.0.0",
            "255.255.255.255",
            "192.168.1.10:9000",
            "10.0.0.2:65535",
            "10.0.0.2:65536",
            "10.0.0.2:1",
            "10.0.0.2:0",
            "10.0.0.2:",
            "127.0.0.1:0",
            "027.0.0.1",
            "127.0.0.1 ",
            " 127.0.0.1",
            "::1",
            "localhost",
            "127.0.0.1abc",
            "1.2.3.4.5",
            "999.1.1.1",
            "256.0.0.1",
        ];
        for text in lines {
            assert_eq!(
                valid_address(text),
                parse_address(text).is_some(),
                "agree on {text:?}"
            );
        }
    }
}
