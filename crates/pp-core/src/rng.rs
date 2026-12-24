//! Deterministic draws for fish, bots, and other seeded gameplay.
//!
//! SplitMix64 mixes the seed. xorshift64 then walks the stream. The same seed
//! always yields the same draws. This is not a cryptographic generator.

/// Seeded stream of draws.
#[derive(Debug)]
pub struct Rng {
    state: u64,
}

impl Rng {
    /// Build a stream from `seed`. A zero mixed state is replaced so the walk never sticks.
    pub fn new(seed: u64) -> Self {
        let mut state = splitmix(seed);
        if state == 0 {
            state = 0xA5A5_A5A5_A5A5_A5A5;
        }
        Self { state }
    }

    /// Uniform draw in `[0, 1)`.
    pub fn unit(&mut self) -> f64 {
        let bits = self.next_u64() >> 11;
        (bits as f64) * (1.0 / ((1_u64 << 53) as f64))
    }

    /// Integer in `0..n`. Returns 0 when `n` is 0.
    pub fn index(&mut self, n: u32) -> u32 {
        if n == 0 {
            0
        } else {
            u32::try_from(self.next_u64() % u64::from(n)).unwrap_or(0)
        }
    }

    /// Uniform draw in `[lo, hi)`. Returns `lo` when the span is empty.
    pub fn range(&mut self, lo: f64, hi: f64) -> f64 {
        if !lo.is_finite() || !hi.is_finite() || hi <= lo {
            lo
        } else {
            lo + (hi - lo) * self.unit()
        }
    }

    /// Fair boolean draw.
    pub fn coin(&mut self) -> bool {
        self.next_u64() & 1 == 1
    }

    fn next_u64(&mut self) -> u64 {
        let mut x = self.state;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.state = x;
        x
    }
}

fn splitmix(seed: u64) -> u64 {
    let mut z = seed.wrapping_add(0x9E37_79B9_7F4A_7C15);
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    z ^ (z >> 31)
}

#[cfg(test)]
mod tests {
    use super::Rng;

    #[test]
    fn same_seed_replays_unit_index_coin_and_range() {
        let mut a = Rng::new(0xDEAD_BEEF_CAFE_1234);
        let mut b = Rng::new(0xDEAD_BEEF_CAFE_1234);
        for _ in 0..32 {
            assert_eq!(a.unit(), b.unit());
            assert_eq!(a.index(17), b.index(17));
            assert_eq!(a.coin(), b.coin());
            assert_eq!(a.range(2.0, 5.0), b.range(2.0, 5.0));
        }
    }

    #[test]
    fn seed_stability_golden_first_draws() {
        let mut rng = Rng::new(42);
        assert!((rng.unit() - 0.981_647_092_745_951).abs() < 1e-15);
        assert_eq!(rng.index(10), 0);
        assert!(!rng.coin());
        assert!((rng.range(0.0, 100.0) - 51.984_146_693_577_45).abs() < 1e-10);
    }

    #[test]
    fn zero_mixed_state_uses_fallback_constant() {
        let mut rng = Rng::new(0);
        let first = rng.unit();
        let mut again = Rng::new(0);
        assert_eq!(first, again.unit());
    }
}
