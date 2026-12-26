//! Shipped `route.json` embeds and built-in [`Course`](crate::course::Course) constructors.

use std::sync::OnceLock;

use crate::course::Course;
use crate::parse::parse_course;

impl Course {
    /// The built-in Penguin Pass loop.
    ///
    /// The description is embedded in the binary and parsed once. A corrupt
    /// embed is a programming error and panics. [`FromStr`](std::str::FromStr)
    /// is the fallible entry point for any other text.
    #[must_use]
    pub fn penguin_pass() -> Self {
        static COURSE: OnceLock<Course> = OnceLock::new();
        COURSE
            .get_or_init(|| {
                parse_course(include_str!(
                    "../../../godot/routes/penguin_pass/route.json"
                ))
                .expect("built-in Penguin Pass course is valid")
            })
            .clone()
    }

    /// The built-in Lonely Road loop.
    #[must_use]
    pub fn lonely_road() -> Self {
        static COURSE: OnceLock<Course> = OnceLock::new();
        COURSE
            .get_or_init(|| {
                parse_course(include_str!("../../../godot/routes/lonely_road/route.json"))
                    .expect("built-in Lonely Road course is valid")
            })
            .clone()
    }

    /// The built-in Millbrook Crossing loop.
    #[must_use]
    pub fn millbrook_crossing() -> Self {
        static COURSE: OnceLock<Course> = OnceLock::new();
        COURSE
            .get_or_init(|| {
                parse_course(include_str!(
                    "../../../godot/routes/millbrook_crossing/route.json"
                ))
                .expect("built-in Millbrook Crossing course is valid")
            })
            .clone()
    }

    /// The built-in Redrock Caldera loop.
    #[must_use]
    pub fn redrock_caldera() -> Self {
        static COURSE: OnceLock<Course> = OnceLock::new();
        COURSE
            .get_or_init(|| {
                parse_course(include_str!(
                    "../../../godot/routes/redrock_caldera/route.json"
                ))
                .expect("built-in Redrock Caldera course is valid")
            })
            .clone()
    }

    /// The built-in Welcome to the Jungle loop.
    #[must_use]
    pub fn welcome_to_the_jungle() -> Self {
        static COURSE: OnceLock<Course> = OnceLock::new();
        COURSE
            .get_or_init(|| {
                parse_course(include_str!(
                    "../../../godot/routes/welcome_to_the_jungle/route.json"
                ))
                .expect("built-in Welcome to the Jungle course is valid")
            })
            .clone()
    }
}
