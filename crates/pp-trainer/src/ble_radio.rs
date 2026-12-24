//! Shared BlueZ thread helpers for trainer, heart-rate, and controller sessions.

use std::sync::mpsc;
use std::thread::JoinHandle;
use std::time::Duration;

use btleplug::api::{Manager as _, PeripheralProperties};
use btleplug::platform::{Adapter, Manager};

pub fn join_timeout(handle: JoinHandle<()>, timeout: Duration) {
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let _ = handle.join();
        let _ = tx.send(());
    });
    let _ = rx.recv_timeout(timeout);
}

pub async fn first_adapter(manager: &Manager) -> Result<Adapter, String> {
    let mut adapters = manager.adapters().await.map_err(|err| err.to_string())?;
    adapters
        .pop()
        .ok_or_else(|| "no bluetooth adapter".to_string())
}

pub fn device_name(props: &PeripheralProperties, id: &str) -> String {
    props
        .local_name
        .clone()
        .filter(|name| !name.is_empty())
        .or_else(|| {
            props
                .advertisement_name
                .clone()
                .filter(|name| !name.is_empty())
        })
        .unwrap_or_else(|| id.to_string())
}

/// Builds a Tokio runtime on the caller's thread and runs `work` inside `catch_unwind`.
pub fn run_bluetooth_worker(
    thread_name: &'static str,
    on_runtime_err: impl FnOnce(String),
    on_panic: impl FnOnce(),
    work: impl FnOnce(tokio::runtime::Runtime) + std::panic::UnwindSafe,
) {
    let runtime = match tokio::runtime::Builder::new_multi_thread()
        .worker_threads(2)
        .enable_all()
        .thread_name(thread_name)
        .build()
    {
        Ok(runtime) => runtime,
        Err(err) => {
            on_runtime_err(err.to_string());
            return;
        }
    };
    let panicked = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        work(runtime);
    }));
    if panicked.is_err() {
        on_panic();
    }
}
