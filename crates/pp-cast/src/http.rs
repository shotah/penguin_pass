//! HTTP routes for the dashboard, the JSON API, and the telemetry stream.
//!
//! The three Barlow faces and their licence are compiled in from
//! `godot/assets/fonts/barlow-semi-condensed/`. They stay in that folder,
//! which the designer owns; the binary only embeds a copy at build time.

use crate::CourseProfile;
use crate::command::{ControlBody, RideCommand};
use crate::server::HlsSlot;
use crate::status::RideStatus;
use crate::tv::is_valid_hls_segment;
use crate::zones::{grade_bands, power_zones};
use axum::extract::{Path, State};
use axum::http::StatusCode;
use axum::http::header;
use axum::response::sse::{Event, KeepAlive, Sse};
use axum::response::{Html, IntoResponse};
use axum::routing::{get, post};
use axum::{Json, Router};
use futures_util::stream::{self, Stream};
use pp_core::Telemetry;
use serde::Serialize;
use std::convert::Infallible;
use std::time::Duration;
use tokio::sync::watch;

/// How often one browser is sent a new telemetry snapshot.
///
/// Four hertz matches the interface design (digits stay readable) and still
/// sits in the original 4–10 updates per second. Faster `publish` calls keep
/// only the latest value until the next tick.
const PUSH_INTERVAL: Duration = Duration::from_millis(250);

const DASHBOARD_HTML: &str = include_str!("dashboard.html");

const FONT_MEDIUM: &[u8] = include_bytes!(
    "../../../godot/assets/fonts/barlow-semi-condensed/BarlowSemiCondensed-Medium.ttf"
);
const FONT_SEMIBOLD: &[u8] = include_bytes!(
    "../../../godot/assets/fonts/barlow-semi-condensed/BarlowSemiCondensed-SemiBold.ttf"
);
const FONT_BOLD: &[u8] = include_bytes!(
    "../../../godot/assets/fonts/barlow-semi-condensed/BarlowSemiCondensed-Bold.ttf"
);
const FONT_LICENSE: &str =
    include_str!("../../../godot/assets/fonts/barlow-semi-condensed/OFL.txt");
const LOGO_SVG: &str = include_str!("../../../docs/img/logo.svg");

const FONT_CACHE: &str = "public, max-age=31536000";

#[derive(Clone)]
pub(crate) struct AppState {
    pub(crate) telemetry: watch::Sender<Telemetry>,
    pub(crate) status: watch::Sender<RideStatus>,
    pub(crate) course: watch::Sender<CourseProfile>,
    pub(crate) shutdown: watch::Sender<bool>,
    pub(crate) hls: HlsSlot,
    pub(crate) commands: crate::command::CommandInbox,
}

#[derive(Serialize)]
struct ZoneFile {
    power: &'static [crate::ZoneStep],
    gradient: &'static [crate::GradeBand],
}

pub(crate) fn router(state: AppState) -> Router {
    Router::new()
        .route("/", get(dashboard))
        .route("/api/telemetry", get(telemetry))
        .route("/api/course", get(course))
        .route("/api/status", get(status))
        .route("/api/control", post(control).get(control_disallowed))
        .route("/api/zones", get(zones))
        .route("/events", get(events))
        .route("/healthz", get(health))
        .route("/fonts/BarlowSemiCondensed-Medium.ttf", get(font_medium))
        .route(
            "/fonts/BarlowSemiCondensed-SemiBold.ttf",
            get(font_semibold),
        )
        .route("/fonts/BarlowSemiCondensed-Bold.ttf", get(font_bold))
        .route("/fonts/OFL.txt", get(license))
        .route("/logo.svg", get(logo))
        .route("/cast/stream.m3u8", get(cast_playlist))
        .route("/cast/{segment}", get(cast_segment))
        .with_state(state)
}

fn no_store(response: impl IntoResponse) -> impl IntoResponse {
    ([(header::CACHE_CONTROL, "no-store")], response)
}

fn cors_no_store(response: impl IntoResponse) -> impl IntoResponse {
    (
        [
            (header::CACHE_CONTROL, "no-store"),
            (header::ACCESS_CONTROL_ALLOW_ORIGIN, "*"),
        ],
        response,
    )
}

async fn cast_playlist(State(state): State<AppState>) -> impl IntoResponse {
    let Some(dir) = state.hls.get() else {
        return cors_no_store(StatusCode::NOT_FOUND).into_response();
    };
    let path = dir.join("stream.m3u8");
    match tokio::task::spawn_blocking(move || std::fs::read(path)).await {
        Ok(Ok(bytes)) => cors_no_store((
            [(header::CONTENT_TYPE, "application/vnd.apple.mpegurl")],
            bytes,
        ))
        .into_response(),
        _ => cors_no_store(StatusCode::NOT_FOUND).into_response(),
    }
}

async fn cast_segment(
    State(state): State<AppState>,
    Path(segment): Path<String>,
) -> impl IntoResponse {
    if !is_valid_hls_segment(&segment) {
        return cors_no_store(StatusCode::NOT_FOUND).into_response();
    }
    let Some(dir) = state.hls.get() else {
        return cors_no_store(StatusCode::NOT_FOUND).into_response();
    };
    let path = dir.join(&segment);
    let result = tokio::task::spawn_blocking(move || std::fs::read(path)).await;
    if std::env::var_os("PENGUIN_PASS_CAST_TRACE").is_some() {
        let bytes = result
            .as_ref()
            .ok()
            .and_then(|r| r.as_ref().ok())
            .map_or(0, Vec::len);
        eprintln!("PENGUIN_PASS_CAST segment={segment} bytes={bytes}");
    }
    match result {
        Ok(Ok(bytes)) => {
            cors_no_store(([(header::CONTENT_TYPE, "video/mp2t")], bytes)).into_response()
        }
        _ => cors_no_store(StatusCode::NOT_FOUND).into_response(),
    }
}

fn font_bytes(bytes: &'static [u8]) -> impl IntoResponse {
    (
        [
            (header::CONTENT_TYPE, "font/ttf"),
            (header::CACHE_CONTROL, FONT_CACHE),
        ],
        bytes,
    )
}

async fn font_medium() -> impl IntoResponse {
    font_bytes(FONT_MEDIUM)
}

async fn font_semibold() -> impl IntoResponse {
    font_bytes(FONT_SEMIBOLD)
}

async fn font_bold() -> impl IntoResponse {
    font_bytes(FONT_BOLD)
}

async fn license() -> impl IntoResponse {
    (
        [
            (header::CONTENT_TYPE, "text/plain; charset=utf-8"),
            (header::CACHE_CONTROL, FONT_CACHE),
        ],
        FONT_LICENSE,
    )
}

async fn logo() -> impl IntoResponse {
    (
        [
            (header::CONTENT_TYPE, "image/svg+xml"),
            (header::CACHE_CONTROL, FONT_CACHE),
        ],
        LOGO_SVG,
    )
}

async fn dashboard() -> impl IntoResponse {
    no_store(Html(DASHBOARD_HTML))
}

async fn health() -> impl IntoResponse {
    (axum::http::StatusCode::OK, "ok")
}

async fn telemetry(State(state): State<AppState>) -> impl IntoResponse {
    let snapshot = *state.telemetry.borrow();
    no_store(Json(snapshot))
}

async fn course(State(state): State<AppState>) -> impl IntoResponse {
    no_store(Json(state.course.borrow().clone()))
}

async fn status(State(state): State<AppState>) -> impl IntoResponse {
    no_store(Json(state.status.borrow().clone()))
}

async fn control(
    State(state): State<AppState>,
    Json(body): Json<ControlBody>,
) -> impl IntoResponse {
    let Some(action) = body.action.as_deref() else {
        return no_store(StatusCode::BAD_REQUEST).into_response();
    };
    let Some(cmd) = RideCommand::from_action(action) else {
        return no_store(StatusCode::BAD_REQUEST).into_response();
    };
    state.commands.push(cmd);
    no_store(StatusCode::NO_CONTENT).into_response()
}

async fn control_disallowed() -> impl IntoResponse {
    no_store(StatusCode::METHOD_NOT_ALLOWED)
}

async fn zones() -> impl IntoResponse {
    no_store(Json(ZoneFile {
        power: power_zones(),
        gradient: grade_bands(),
    }))
}

async fn events(State(state): State<AppState>) -> impl IntoResponse {
    let stream = live_stream(
        state.telemetry.subscribe(),
        state.status.subscribe(),
        state.shutdown.subscribe(),
    );
    let body = Sse::new(stream).keep_alive(
        KeepAlive::new()
            .interval(Duration::from_secs(15))
            .text("keep-alive"),
    );
    no_store(body)
}

fn live_stream(
    telemetry: watch::Receiver<Telemetry>,
    status: watch::Receiver<RideStatus>,
    shutdown: watch::Receiver<bool>,
) -> impl Stream<Item = Result<Event, Infallible>> + Send {
    let mut ticker = tokio::time::interval(PUSH_INTERVAL);
    ticker.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Skip);
    stream::unfold(
        (
            telemetry,
            status,
            shutdown,
            ticker,
            None::<Telemetry>,
            true,
            true,
        ),
        |(
            telemetry,
            mut status,
            mut shutdown,
            mut ticker,
            mut last,
            mut send_status,
            mut send_telemetry,
        )| async move {
            loop {
                if send_status {
                    send_status = false;
                    let snapshot = status.borrow().clone();
                    if let Ok(event) = Event::default().event("status").json_data(&snapshot) {
                        return Some((
                            Ok(event),
                            (
                                telemetry,
                                status,
                                shutdown,
                                ticker,
                                last,
                                send_status,
                                send_telemetry,
                            ),
                        ));
                    }
                }
                if send_telemetry {
                    send_telemetry = false;
                    let current = *telemetry.borrow();
                    last = Some(current);
                    if let Ok(event) = Event::default().json_data(current) {
                        return Some((
                            Ok(event),
                            (
                                telemetry,
                                status,
                                shutdown,
                                ticker,
                                last,
                                send_status,
                                send_telemetry,
                            ),
                        ));
                    }
                }
                tokio::select! {
                    changed = shutdown.changed() => {
                        if changed.is_err() || *shutdown.borrow() {
                            return None;
                        }
                    }
                    changed = status.changed() => {
                        if changed.is_ok() {
                            send_status = true;
                        }
                    }
                    _ = ticker.tick() => {
                        let current = *telemetry.borrow();
                        if last == Some(current) {
                            continue;
                        }
                        last = Some(current);
                        let Ok(event) = Event::default().json_data(current) else {
                            continue;
                        };
                        return Some((
                            Ok(event),
                            (telemetry, status, shutdown, ticker, last, send_status, send_telemetry),
                        ));
                    }
                }
            }
        },
    )
}
