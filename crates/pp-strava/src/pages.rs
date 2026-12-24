//! The small pages the loopback listener shows in the browser.

use std::io::Read;

use tiny_http::{Header, Request, Response, StatusCode};

pub(crate) const FORM_PAGE: &str = include_str!("pages/form.html");
pub(crate) const FORM_AGAIN_PAGE: &str = include_str!("pages/form_again.html");
pub(crate) const CONNECTED_PAGE: &str = include_str!("pages/connected.html");
pub(crate) const DENIED_PAGE: &str = include_str!("pages/denied.html");
pub(crate) const MISMATCH_PAGE: &str = include_str!("pages/mismatch.html");
pub(crate) const FAILED_PAGE: &str = include_str!("pages/failed.html");

pub(crate) fn html(request: Request, status: u16, body: &'static str) {
    let response = Response::from_string(body)
        .with_status_code(StatusCode(status))
        .with_header(header(b"Content-Type", b"text/html; charset=utf-8"))
        .with_header(header(b"Cache-Control", b"no-store"));
    let _ = request.respond(response);
}

pub(crate) fn empty(request: Request, status: u16) {
    let response = Response::from_string(String::new()).with_status_code(StatusCode(status));
    let _ = request.respond(response);
}

pub(crate) fn redirect(request: Request, location: &str) {
    let response = Response::from_string("Go back to the game after Strava finishes.\n")
        .with_status_code(StatusCode(303))
        .with_header(header(b"Location", location.as_bytes()))
        .with_header(header(b"Cache-Control", b"no-store"));
    let _ = request.respond(response);
}

pub(crate) fn read_body(request: &mut Request, limit: u64) -> Vec<u8> {
    let mut buf = Vec::new();
    let _ = request.as_reader().take(limit).read_to_end(&mut buf);
    buf
}

fn header(name: &[u8], value: &[u8]) -> Header {
    Header::from_bytes(name, value)
        .unwrap_or_else(|_| Header::from_bytes(b"X-Ignored", b"bad-header").expect("static header"))
}
