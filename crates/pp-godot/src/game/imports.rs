//! Shared `use` lines for `game` child modules (from the original single `game.rs`).

pub(crate) use std::collections::{HashMap, VecDeque};
pub(crate) use std::io::BufWriter;
pub(crate) use std::path::PathBuf;
pub(crate) use std::rc::Rc;
pub(crate) use std::sync::Arc;

pub(crate) use godot::classes::file_access::ModeFlags;
pub(crate) use godot::classes::image::Format as ImageFormat;
pub(crate) use godot::classes::input::MouseMode;
pub(crate) use godot::classes::node::PhysicsInterpolationMode;
pub(crate) use godot::classes::node::ProcessMode;
pub(crate) use godot::classes::rendering_device::DataFormat;
pub(crate) use godot::classes::rendering_device::TextureUsageBits;
pub(crate) use godot::classes::{
    FileAccess, INode3D, Input, InputEvent, InputEventJoypadButton, InputEventJoypadMotion,
    InputEventKey, InputEventMouseButton, InputEventMouseMotion, Node3D, RenderingServer, Time,
};
pub(crate) use godot::global::MouseButton;
pub(crate) use godot::obj::{Base, Gd, WithBaseField};
pub(crate) use godot::prelude::*;
pub(crate) use pp_core::{Telemetry, TrainerSample};
pub(crate) use pp_course::{Course, CrossingStyle, PathSample, ZoneEnclosure, is_route_id};
pub(crate) use pp_session::{RideCommand, Session, Settings};

pub(crate) use crate::camera::ChaseDynamics;
pub(crate) use crate::camera::{CameraRig, MenuFrame};
pub(crate) use crate::fake_trainer::FakeHub;
pub(crate) use crate::hud::Hud;
pub(crate) use crate::input_map;
pub(crate) use crate::launch::{self, Launch, TrainerMode};
pub(crate) use crate::menu::{self, Command, Effect, RideMenu};
pub(crate) use crate::music::{CourseMood, MusicPlayer, MusicScene};
pub(crate) use crate::rider::Rider;
pub(crate) use crate::screens::Screens;
pub(crate) use crate::sim::{self, SimRider};
pub(crate) use crate::world;
pub(crate) use pp_session::CourseChoice;
pub(crate) use pp_session::{JoinTarget, RideState, TogetherStatus, Visibility as NetVisibility};
pub(crate) use pp_view::camera::{
    self, CameraMode, ChaseContext, CrossingSpan, ExpFollow, ScenicSpot, TRAIL_CAMERA_YAW_TAU_S,
    TRAIL_TURN_TAU_S, YawFollow, road_corner_lean_rad,
};
pub(crate) use pp_view::shell::{
    CourseCard, CourseLoadStage, Screen, Shell, ShellEffect, course_loading_banner,
};
pub(crate) use pp_view::together::{
    self, NetNotice, NetTraceSnapshot, Page, Together, TogetherEffect, feed_from_status,
    net_status_line, net_trace_snapshot, rules_from_lobby, start_line_text, toast as net_toast,
};
