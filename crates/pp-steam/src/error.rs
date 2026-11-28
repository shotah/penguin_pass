//! Player-safe errors when Steam is missing or init fails.

/// Steam did not start for this process.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum SteamError {
    /// The Steam client is not running or not reachable.
    #[error("Steam is not running.")]
    NotRunning,
    /// The installed Steam client is too old for this build.
    #[error("The Steam client is out of date.")]
    ClientOutOfDate,
    /// Any other init failure.
    #[error("Steam could not start for this game.")]
    InitFailed,
}

/// Turn a [`steamworks::SteamAPIInitError`] into one player sentence.
pub(crate) fn init_error(err: steamworks::SteamAPIInitError) -> SteamError {
    match err {
        steamworks::SteamAPIInitError::NoSteamClient(_) => SteamError::NotRunning,
        steamworks::SteamAPIInitError::VersionMismatch(_) => SteamError::ClientOutOfDate,
        steamworks::SteamAPIInitError::FailedGeneric(_) => SteamError::InitFailed,
    }
}
