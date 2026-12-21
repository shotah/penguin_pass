use pp_world::PlacedLandmark;

pub(crate) fn site_seed(site: &PlacedLandmark) -> u64 {
    let mut hash: u64 = 0x517C_C1B7_2722_0A95;
    for value in [
        u64::from(site.x.to_bits()),
        u64::from(site.z.to_bits()),
        site.distance_m.to_bits(),
    ] {
        hash = hash.wrapping_mul(0x9E37_79B9_7F4A_7C15) ^ value;
    }
    for byte in site.id.as_bytes() {
        hash = hash.wrapping_mul(0x9E37_79B9_7F4A_7C15) ^ u64::from(*byte);
    }
    hash
}
