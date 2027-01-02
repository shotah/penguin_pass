//! Relief parameters from the theme file (terrain rises away from the road).

/// How the ground grows into a range. Distances are metres.
#[derive(Clone, Debug)]
pub struct Relief {
    /// Height of the distant ridges, metres.
    pub amplitude_m: f32,
    /// Base wavelength of those ridges, metres.
    pub wavelength_m: f32,
    /// Octaves of the distant ridged noise. Few, so the forms stay broad.
    pub octaves: u32,
    /// Altitude above which the theme paints snow, metres.
    pub snow_line_m: f32,
    /// Snap the distant relief to flat steps. Desert mesas. Never alpine.
    pub terraced: bool,
    /// Step height when `terraced` is set, metres.
    pub terrace_m: f32,
    /// Kept so an older caller still compiles. The bank no longer waits for it.
    pub rise_near_m: f32,
    /// Distance where the distant ridges are at full strength, metres.
    pub rise_far_m: f32,
    /// Sidehill amplitude, metres. Tens of metres, wavelength of several hundred.
    pub side_m: f32,
    /// Optional alluvial valley floor clamp (metres). `None` keeps legacy relief.
    pub valley_floor_m: Option<f32>,
    /// Vertical span from valley floor to full mountain relief, metres.
    pub foothill_rise_m: f32,
}

impl Default for Relief {
    fn default() -> Self {
        Self {
            amplitude_m: 260.0,
            wavelength_m: 1_500.0,
            octaves: 3,
            snow_line_m: 150.0,
            terraced: false,
            terrace_m: 40.0,
            rise_near_m: 40.0,
            rise_far_m: 1_200.0,
            side_m: 32.0,
            valley_floor_m: None,
            foothill_rise_m: 140.0,
        }
    }
}
