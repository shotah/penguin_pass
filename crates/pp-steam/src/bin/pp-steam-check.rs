//! Quick Steam sanity check: init, lobby, list, leave.

use std::env;
use std::process::ExitCode;
use std::thread;
use std::time::{Duration, Instant};

use pp_net::{Lobby, PROTOCOL_VERSION, RideFilter, Rules, Visibility};
use pp_steam::SteamLobby;

fn main() -> ExitCode {
    let app_id = env::var("PENGUIN_PASS_STEAM_APP_ID")
        .ok()
        .and_then(|text| text.parse().ok())
        .unwrap_or(480);

    let mut lobby = match SteamLobby::new(app_id, pp_net::DEFAULT_PORT) {
        Ok(lobby) => lobby,
        Err(err) => {
            println!("{err}");
            return ExitCode::from(1);
        }
    };

    println!(
        "Steam persona: {}, friends in list: {}",
        lobby.persona_name(),
        lobby.friend_count()
    );

    let deadline = Instant::now() + Duration::from_secs(10);
    let mut created = false;
    let mut listed = false;
    let mut left = false;

    lobby.host(&Rules::ride(), Visibility::Invite);

    while Instant::now() < deadline {
        for event in lobby.poll() {
            match event {
                pp_net::LobbyEvent::Joined if !created => {
                    created = true;
                    if let Some(id) = lobby.current_lobby_id() {
                        println!("Created invite-only lobby {id}.");
                    } else {
                        println!("Joined a lobby.");
                    }
                }
                pp_net::LobbyEvent::Listed(rows) => {
                    println!("Penguin Pass lobbies listed: {}", rows.len());
                    listed = true;
                }
                pp_net::LobbyEvent::Failed(msg) => {
                    println!("{msg}");
                }
                pp_net::LobbyEvent::Left => {
                    left = true;
                }
                _ => {}
            }
        }

        if created && !listed {
            lobby.list(&RideFilter {
                proto: PROTOCOL_VERSION,
                min_free_slots: 1,
            });
        }

        if listed && !left {
            lobby.leave();
        }

        if left {
            break;
        }

        thread::sleep(Duration::from_millis(50));
    }

    if !left {
        println!("The check timed out before leaving the lobby.");
        return ExitCode::from(1);
    }

    ExitCode::SUCCESS
}
