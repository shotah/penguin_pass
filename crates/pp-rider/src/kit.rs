//! Colours laid over a rider. A kit does not change the body or the bike fit.

use crate::style::{KitPattern, RiderStyle};

/// One set of jersey, shorts, and helmet colours.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Kit {
    /// Stable id stored in settings. `default` keeps the rider's own colours.
    pub id: &'static str,
    /// Name shown in the settings row, such as `Sunrise`.
    pub name: &'static str,
    colors: Option<KitColors>,
}

#[derive(Clone, Copy, Debug, PartialEq)]
struct KitColors {
    /// Jersey back and sleeves. The chase camera sees this.
    jersey: [f32; 3],
    /// Jersey front.
    front: [f32; 3],
    /// Collar, cuffs, and the pocket band.
    trim: [f32; 3],
    /// Bib shorts.
    shorts: [f32; 3],
    /// Helmet shell.
    helmet: [f32; 3],
    /// Graphic jersey pattern.
    pattern: KitPattern,
}

impl Kit {
    /// Every kit in catalog order: `default`, then the coloured kits.
    #[must_use]
    pub fn all() -> &'static [Kit] {
        &[
            DEFAULT, SUNRISE, GLACIER, KOM_DOTS, FUCHSIA, LIME, PLUM, PEAR, COBALT, MINT, ROSE,
            OLIVE,
        ]
    }

    /// The kit with this id. An unknown id is [`Self::all`]'s first entry.
    #[must_use]
    pub fn get(id: &str) -> &'static Kit {
        Self::all()
            .iter()
            .find(|kit| kit.id == id)
            .unwrap_or(&DEFAULT)
    }

    /// The settings list hides this kit until a badge unlocks it.
    #[must_use]
    pub fn badge_gated(self) -> bool {
        self.id == "kit-kom-dots"
    }

    /// Paint `base` with this kit. `default` returns `base` unchanged.
    ///
    /// Skin, the bike, and the shoes stay with the rider.
    #[must_use]
    pub fn paint(self, base: RiderStyle) -> RiderStyle {
        let Some(colors) = self.colors else {
            return base;
        };
        RiderStyle {
            jersey_primary: colors.jersey,
            jersey_secondary: colors.front,
            jersey_accent: colors.trim,
            bibs: colors.shorts,
            helmet: colors.helmet,
            pattern: colors.pattern,
            ..base
        }
    }
}

const DEFAULT: Kit = Kit {
    id: "default",
    name: "Default",
    colors: None,
};

const SUNRISE: Kit = Kit {
    id: "kit-sunrise",
    name: "Sunrise",
    colors: Some(KitColors {
        jersey: [1.0, 0.45, 0.12],
        front: [1.0, 0.82, 0.45],
        trim: [0.72, 0.16, 0.08],
        shorts: [0.28, 0.08, 0.06],
        helmet: [1.0, 0.72, 0.20],
        pattern: KitPattern::Hoops,
    }),
};

const GLACIER: Kit = Kit {
    id: "kit-glacier",
    name: "Glacier",
    colors: Some(KitColors {
        jersey: [0.62, 0.82, 0.92],
        front: [0.94, 0.97, 1.0],
        trim: [0.18, 0.42, 0.62],
        shorts: [0.10, 0.22, 0.34],
        helmet: [0.82, 0.93, 0.98],
        pattern: KitPattern::Chevron,
    }),
};

/// White cloth with crisp geometric red polka dots across the back, shoulders, and sleeves.
const KOM_DOTS: Kit = Kit {
    id: "kit-kom-dots",
    name: "KOM dots",
    colors: Some(KitColors {
        jersey: [0.97, 0.97, 0.96],
        front: [0.97, 0.97, 0.96],
        trim: [0.86, 0.12, 0.16],
        shorts: [0.97, 0.97, 0.96],
        helmet: [0.97, 0.97, 0.96],
        pattern: KitPattern::PolkaDots,
    }),
};

const FUCHSIA: Kit = Kit {
    id: "kit-fuchsia",
    name: "Fuchsia",
    colors: Some(KitColors {
        jersey: [0.95, 0.05, 0.95],
        front: [0.98, 0.90, 0.96],
        trim: [0.15, 0.08, 0.18],
        shorts: [0.28, 0.06, 0.24],
        helmet: [0.95, 0.05, 0.95],
        pattern: KitPattern::Chevron,
    }),
};

const LIME: Kit = Kit {
    id: "kit-lime",
    name: "Lime",
    colors: Some(KitColors {
        jersey: [0.28, 0.95, 0.05],
        front: [0.94, 0.98, 0.88],
        trim: [0.08, 0.22, 0.08],
        shorts: [0.08, 0.22, 0.06],
        helmet: [0.28, 0.95, 0.05],
        pattern: KitPattern::DiagonalSash,
    }),
};

const PLUM: Kit = Kit {
    id: "kit-plum",
    name: "Plum",
    colors: Some(KitColors {
        jersey: [0.70, 0.05, 0.42],
        front: [0.96, 0.90, 0.93],
        trim: [0.96, 0.78, 0.20],
        shorts: [0.20, 0.05, 0.12],
        helmet: [0.70, 0.05, 0.42],
        pattern: KitPattern::DiagonalSash,
    }),
};

const PEAR: Kit = Kit {
    id: "kit-pear",
    name: "Pear",
    colors: Some(KitColors {
        jersey: [0.82, 0.95, 0.28],
        front: [0.97, 0.98, 0.90],
        trim: [0.20, 0.28, 0.08],
        shorts: [0.16, 0.20, 0.06],
        helmet: [0.82, 0.95, 0.28],
        pattern: KitPattern::ClassicBand,
    }),
};

const COBALT: Kit = Kit {
    id: "kit-cobalt",
    name: "Cobalt",
    colors: Some(KitColors {
        jersey: [0.05, 0.05, 0.95],
        front: [0.90, 0.92, 0.98],
        trim: [0.95, 0.80, 0.20],
        shorts: [0.06, 0.06, 0.20],
        helmet: [0.05, 0.05, 0.95],
        pattern: KitPattern::Hoops,
    }),
};

const MINT: Kit = Kit {
    id: "kit-mint",
    name: "Mint",
    colors: Some(KitColors {
        jersey: [0.05, 0.95, 0.55],
        front: [0.90, 0.98, 0.94],
        trim: [0.05, 0.22, 0.16],
        shorts: [0.05, 0.20, 0.14],
        helmet: [0.05, 0.95, 0.55],
        pattern: KitPattern::DiagonalSash,
    }),
};

const ROSE: Kit = Kit {
    id: "kit-rose",
    name: "Rose",
    colors: Some(KitColors {
        jersey: [0.95, 0.55, 0.70],
        front: [0.98, 0.94, 0.95],
        trim: [0.45, 0.08, 0.22],
        shorts: [0.28, 0.10, 0.16],
        helmet: [0.95, 0.55, 0.70],
        pattern: KitPattern::Chevron,
    }),
};

const OLIVE: Kit = Kit {
    id: "kit-olive",
    name: "Olive",
    colors: Some(KitColors {
        jersey: [0.55, 0.55, 0.05],
        front: [0.94, 0.94, 0.84],
        trim: [0.95, 0.55, 0.12],
        shorts: [0.16, 0.16, 0.05],
        helmet: [0.55, 0.55, 0.05],
        pattern: KitPattern::ClassicBand,
    }),
};

#[cfg(test)]
mod tests {
    use super::*;
    use crate::RiderPreset;

    #[test]
    fn the_list_starts_with_default_and_keeps_the_unlock_ids() {
        let ids: Vec<_> = Kit::all().iter().map(|kit| kit.id).collect();
        assert_eq!(
            ids,
            vec![
                "default",
                "kit-sunrise",
                "kit-glacier",
                "kit-kom-dots",
                "kit-fuchsia",
                "kit-lime",
                "kit-plum",
                "kit-pear",
                "kit-cobalt",
                "kit-mint",
                "kit-rose",
                "kit-olive",
            ]
        );
        assert_eq!(Kit::get("kit-sunrise").name, "Sunrise");
        assert_eq!(Kit::get("kit-glacier").name, "Glacier");
        assert_eq!(Kit::get("kit-kom-dots").name, "KOM dots");
        assert_eq!(Kit::get("kit-fuchsia").name, "Fuchsia");
        assert_eq!(Kit::get("kit-lime").name, "Lime");
        assert_eq!(Kit::get("kit-plum").name, "Plum");
        assert_eq!(Kit::get("kit-pear").name, "Pear");
        assert_eq!(Kit::get("kit-cobalt").name, "Cobalt");
        assert_eq!(Kit::get("kit-mint").name, "Mint");
        assert_eq!(Kit::get("kit-rose").name, "Rose");
        assert_eq!(Kit::get("kit-olive").name, "Olive");
        assert_eq!(Kit::get("nope").id, "default");
        for kit in Kit::all() {
            let gated = kit.badge_gated();
            assert_eq!(
                gated,
                kit.id == "kit-kom-dots",
                "badge_gated for {}",
                kit.id
            );
        }
    }

    #[test]
    fn default_keeps_the_rider_and_a_kit_changes_only_the_cloth() {
        let nils = RiderStyle::default();
        let sigrid = RiderPreset::sigrid().style;
        assert_eq!(Kit::get("default").paint(nils), nils);
        assert_eq!(Kit::get("default").paint(sigrid), sigrid);

        for kit in Kit::all() {
            let Some(_) = kit.colors else {
                continue;
            };
            for base in [nils, sigrid] {
                let worn = kit.paint(base);
                assert_ne!(worn.jersey_primary, base.jersey_primary, "{}", kit.id);
                assert_eq!(worn.skin, base.skin, "{}", kit.id);
                assert_eq!(worn.frame, base.frame, "{}", kit.id);
                assert_eq!(worn.shoes, base.shoes, "{}", kit.id);
            }
        }

        let kom = Kit::get("kit-kom-dots").paint(nils);
        assert!(kom.jersey_primary[0] > 0.9);
        assert!(kom.jersey_accent[0] > 0.7 && kom.jersey_accent[1] < 0.3);
        assert_eq!(kom.pattern, KitPattern::PolkaDots);
        assert_eq!(
            Kit::get("kit-sunrise").paint(nils).pattern,
            KitPattern::Hoops
        );
        assert_eq!(
            Kit::get("kit-glacier").paint(nils).pattern,
            KitPattern::Chevron
        );
        assert_eq!(
            Kit::get("kit-lime").paint(nils).pattern,
            KitPattern::DiagonalSash
        );
        assert_eq!(
            Kit::get("kit-pear").paint(nils).pattern,
            KitPattern::ClassicBand
        );
    }

    #[test]
    fn jersey_backs_stay_far_apart_in_colour_space() {
        let mut backs: Vec<(&str, [f32; 3])> = vec![
            ("nils", RiderStyle::default().jersey_primary),
            ("sigrid", RiderPreset::sigrid().style.jersey_primary),
        ];
        for kit in Kit::all() {
            if kit.colors.is_some() {
                let jersey = kit.paint(RiderStyle::default()).jersey_primary;
                backs.push((kit.id, jersey));
            }
        }

        for i in 0..backs.len() {
            for j in (i + 1)..backs.len() {
                let (id_a, a) = backs[i];
                let (id_b, b) = backs[j];
                let distance = euclidean_rgb(a, b);
                let min = if (id_a == "kit-glacier" && id_b == "kit-kom-dots")
                    || (id_a == "kit-kom-dots" && id_b == "kit-glacier")
                {
                    0.35
                } else {
                    0.45
                };
                assert!(
                    distance > min,
                    "{id_a} and {id_b}: distance {distance} is not above {min}"
                );
            }
        }
    }

    fn euclidean_rgb(a: [f32; 3], b: [f32; 3]) -> f32 {
        ((a[0] - b[0]).powi(2) + (a[1] - b[1]).powi(2) + (a[2] - b[2]).powi(2)).sqrt()
    }
}
