//! Shared list index steps for shell, settings, and ride-together screens.

/// How a list cursor moves at the first and last row.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ListIndexMoveMode {
    /// Stops at the ends (`saturating_sub` / `min`), as in the settings menu.
    Clamp,
    /// Fresh press wraps; hold stops at the end, as on title and pause lists.
    WrapIfFresh(bool),
}

/// Move a list selection index one row up or down.
pub fn move_list_index(index: &mut usize, len: usize, down: bool, mode: ListIndexMoveMode) {
    match mode {
        ListIndexMoveMode::Clamp => {
            if down {
                *index = (*index + 1).min(len.saturating_sub(1));
            } else {
                *index = index.saturating_sub(1);
            }
        }
        ListIndexMoveMode::WrapIfFresh(wrap_at_ends) => {
            if len == 0 {
                return;
            }
            if down {
                if *index + 1 >= len {
                    if wrap_at_ends {
                        *index = 0;
                    }
                } else {
                    *index += 1;
                }
            } else if *index == 0 {
                if wrap_at_ends {
                    *index = len - 1;
                }
            } else {
                *index -= 1;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn clamp_empty_list_and_out_of_range() {
        let mut index = 5;
        move_list_index(&mut index, 0, true, ListIndexMoveMode::Clamp);
        assert_eq!(index, 0);
        index = 5;
        move_list_index(&mut index, 0, false, ListIndexMoveMode::Clamp);
        assert_eq!(index, 4);

        index = 99;
        move_list_index(&mut index, 3, true, ListIndexMoveMode::Clamp);
        assert_eq!(index, 2);
        index = 99;
        move_list_index(&mut index, 3, false, ListIndexMoveMode::Clamp);
        assert_eq!(index, 98);
    }

    #[test]
    fn clamp_stops_at_ends() {
        let mut index = 0;
        move_list_index(&mut index, 4, false, ListIndexMoveMode::Clamp);
        assert_eq!(index, 0);
        move_list_index(&mut index, 4, true, ListIndexMoveMode::Clamp);
        assert_eq!(index, 1);
        index = 3;
        move_list_index(&mut index, 4, true, ListIndexMoveMode::Clamp);
        assert_eq!(index, 3);
    }

    #[test]
    fn wrap_on_fresh_and_hold_stops() {
        let mut index = 2;
        move_list_index(&mut index, 3, true, ListIndexMoveMode::WrapIfFresh(true));
        assert_eq!(index, 0);

        index = 2;
        move_list_index(&mut index, 3, true, ListIndexMoveMode::WrapIfFresh(false));
        assert_eq!(index, 2);

        index = 0;
        move_list_index(&mut index, 3, false, ListIndexMoveMode::WrapIfFresh(true));
        assert_eq!(index, 2);

        index = 0;
        move_list_index(&mut index, 3, false, ListIndexMoveMode::WrapIfFresh(false));
        assert_eq!(index, 0);
    }

    #[test]
    fn wrap_empty_list_is_a_no_op() {
        let mut index = 4;
        move_list_index(&mut index, 0, true, ListIndexMoveMode::WrapIfFresh(true));
        assert_eq!(index, 4);
    }
}
