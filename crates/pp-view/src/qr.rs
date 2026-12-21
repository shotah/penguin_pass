//! QR module grids for URLs the settings overlay can paint later.

/// Dark module in a row-major QR bitmap (`true` is dark).
pub type QrModule = bool;

/// Square module grid including a quiet zone around the encoded symbol.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct QrModuleGrid {
    /// Module count along each edge, quiet zone included.
    pub modules_per_side: u32,
    /// Row-major buffer: `true` is a dark module, `false` is light.
    pub modules: Vec<QrModule>,
}

/// Four-module quiet zone on every side of the symbol, per ISO/IEC 18004.
pub const QUIET_ZONE_MODULES: u32 = 4;

/// Encode `url` as a QR bitmap with [`QUIET_ZONE_MODULES`] padding, or `None` when encoding fails.
#[must_use]
pub fn encode_url(url: &str) -> Option<QrModuleGrid> {
    if url.is_empty() {
        return None;
    }
    let code = qrcode::QrCode::new(url.as_bytes()).ok()?;
    let symbol = code.width() as u32;
    let total = symbol.saturating_add(QUIET_ZONE_MODULES * 2);
    let mut modules = vec![false; (total * total) as usize];
    for y in 0..symbol {
        for x in 0..symbol {
            let dark = code[(x as usize, y as usize)] == qrcode::Color::Dark;
            let ix = ((y + QUIET_ZONE_MODULES) * total + (x + QUIET_ZONE_MODULES)) as usize;
            modules[ix] = dark;
        }
    }
    Some(QrModuleGrid {
        modules_per_side: total,
        modules,
    })
}

/// Finder patterns are 7×7 dark frames in three corners of the symbol (before quiet zone).
#[must_use]
pub fn symbol_has_finder_corners(grid: &QrModuleGrid) -> bool {
    let quiet = QUIET_ZONE_MODULES;
    let symbol = grid.modules_per_side.saturating_sub(quiet * 2);
    if symbol < 21 {
        return false;
    }
    let corners = [
        (quiet, quiet),
        (quiet + symbol - 7, quiet),
        (quiet, quiet + symbol - 7),
    ];
    corners.iter().all(|&(ox, oy)| finder_at(grid, ox, oy))
}

fn module(grid: &QrModuleGrid, x: u32, y: u32) -> bool {
    let side = grid.modules_per_side as usize;
    let index = y as usize * side + x as usize;
    grid.modules.get(index).copied().unwrap_or(false)
}

fn finder_at(grid: &QrModuleGrid, ox: u32, oy: u32) -> bool {
    for y in 0..7 {
        for x in 0..7 {
            let border = x == 0 || x == 6 || y == 0 || y == 6;
            let inner = (2..=4).contains(&x) && (2..=4).contains(&y);
            let expect = border || inner;
            if module(grid, ox + x, oy + y) != expect {
                return false;
            }
        }
    }
    true
}

#[cfg(test)]
mod tests {
    use super::*;

    const SAMPLE_URL: &str = "http://192.168.1.20:7878/";

    #[test]
    fn typical_dashboard_url_is_a_square_with_finder_corners() {
        let grid = encode_url(SAMPLE_URL).expect("encode sample URL");
        assert!(grid.modules_per_side > 21);
        assert_eq!(
            grid.modules.len(),
            (grid.modules_per_side * grid.modules_per_side) as usize
        );
        assert!(symbol_has_finder_corners(&grid));
    }

    #[test]
    fn empty_url_does_not_encode() {
        assert!(encode_url("").is_none());
    }
}
