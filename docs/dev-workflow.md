# Development workflow

Hooks and CI for Penguin Pass. Cargo on this machine runs through `./x`,
which uses the `penguin-pass-toolbox` image. Build that image once with
`./x toolbox` before a hook or a local cargo command.

## Enable the hooks

The directory has to be a git repository first. The owner runs `git init`.
Then, from the repo root:

```bash
lefthook install
```

Lefthook reads `lefthook.yml` and writes the hook scripts under `.git/hooks`.
Run `lefthook install` again after `lefthook.yml` changes. The config is
checked with `lefthook validate`.

## What pre-commit runs

`pre-commit` sets `piped: true`. Jobs with a `glob` are skipped when
no staged file matches, so a docs-only commit does not start the toolbox.
fmt and whitespace rewrite staged files, so they run first. clippy
compiles after that. workflows does not touch the tree and overlaps
clippy.

| Job | Runs when | Command |
| --- | --- | --- |
| fmt | A Rust or Cargo file is staged (`*.rs`, `Cargo.toml`, `Cargo.lock`, `rust-toolchain.toml`, rustfmt/clippy config, `.cargo/config`) | `python3 tools/fix-staged-fmt.py` |
| whitespace | Every commit | `python3 tools/fix-staged-whitespace.py` |
| clippy | The same Rust or Cargo files as fmt | `./x clippy` |
| workflows | A file under `.github/**/*.yml` or `.github/**/*.yaml` is staged | actionlint 1.7.12 via podman |

`./x fmt` is `cargo fmt --all --check`. `./x fmt fix` is `cargo fmt --all` and rewrites files. `./x clippy` is `cargo clippy --workspace --all-targets -- -D warnings`. `./x lint` still runs fmt check and clippy, one after the other, for a single local command. The workflow and whitespace jobs do not use `target/`.

The fmt job rewrites staged `.rs` files with rustfmt, updates the index, then runs `./x fmt`. A partial commit keeps unstaged hunks out of the index. The check still fails when a file that is not staged is unformatted.

The whitespace job rewrites staged text to drop trailing whitespace and an extra blank line at EOF, skips binary files such as glTF `.bin` mesh buffers, updates the index, then runs `git diff --cached --check` on the staged text paths only. That check still fails the commit when a conflict marker remains.

## What pre-push runs

`pre-push` runs typecheck, then test (`parallel: false`, `piped: true`).

| Job | Command | Cargo inside `./x` |
| --- | --- | --- |
| typecheck | `./x typecheck` | `cargo check --workspace --all-targets` |
| test | `./x test` | `cargo test --workspace` |

`typecheck` and `test` both compile into `target/` and take cargo's build lock. Running them together makes the second container wait on that lock. The hook runs typecheck first. With `piped: true`, a typecheck failure skips test.

## Skip a hook

Skip every Lefthook job for one command:

```bash
LEFTHOOK=0 git commit
LEFTHOOK=0 git push
```

`LEFTHOOK=false` is the same switch. Git also skips the hook scripts themselves:

```bash
git commit --no-verify
git push --no-verify
```

Skip a single job by its tag (`fmt`, `clippy`, `workflows`, `whitespace`, `typecheck`, `test`):

```bash
LEFTHOOK_EXCLUDE=clippy git commit
LEFTHOOK_EXCLUDE=test git push
```

## What CI runs

`.github/workflows/ci.yml` runs on a push to `main` and on every pull request. The workflow token can read the repository contents. Cargo cache save and restore use the runner's cache token, which is separate from that permission. A new run on the same ref cancels the older one.

Five jobs run in parallel on `ubuntu-latest`: `lint` (**Rust lint (fmt & clippy)**), `typecheck` (**Rust typecheck**), `unit-tests` (**Rust unit tests**), `integration-tests` (**Rust integration & doc tests**), and `smoke` (**Godot headless smoke test**). Each one calls `./x`. The workflow sets `PP_NATIVE=1`, so `./x` runs cargo on the runner instead of starting the toolbox image. The runner has a C toolchain. `actions/checkout@v7` checks out the repo. `actions-rust-lang/setup-rust-toolchain@v2` installs the channel and components from `rust-toolchain.toml` and caches cargo through Swatinem/rust-cache. The setup also installs `pkg-config` and `libdbus-1-dev` for the Bluetooth crate that will link libdbus.

The workflow sets `build-warnings` to an empty string. The action's default is `deny`, and `./x typecheck`, `./x test-unit`, and `./x test-integration` do not pass that flag. Clippy still runs with `-D warnings`. The action also sets `CARGO_INCREMENTAL=0` and `CARGO_PROFILE_DEV_DEBUG=0` so the cache stays small.

The **Godot headless smoke test** job (`smoke`) runs `./x build`, reads the engine pin from `tools/godot-version`, then downloads the official Godot Linux x86_64 binary for that version. It checks the zip against `SHA512-SUMS.txt` from that same release and keeps the download in the Actions cache (`actions/cache@v6`). It then runs `GODOT=<that binary> ./x smoke`, which looks for `PENGUIN_PASS_SMOKE_OK`. `godot/tests/smoke.gd` allows `20000 ms` for `Game::_ready`. Export workflows use the same pin for cache paths and run `./x fetch` via `.github/actions/godot-export`.

## How local and CI commands map

CI calls the same `./x` subcommands as a local checkout. `PP_NATIVE=1` is the only difference, and it changes where cargo runs, not which flags it gets.

| Local | CI job id | Actions display name |
| --- | --- | --- |
| `./x lint` | `lint` | Rust lint (fmt & clippy) |
| `./x typecheck` | `typecheck` | Rust typecheck |
| `./x test-unit` | `unit-tests` | Rust unit tests |
| `./x test-integration` plus `cargo test --workspace --doc` | `integration-tests` | Rust integration & doc tests |
| `GODOT=/path/to/godot ./x smoke` | `smoke` | Godot headless smoke test (after `./x build`) |

On this machine, leave `PP_NATIVE` unset. `./x` then uses the `penguin-pass-toolbox` image. A missing image fails with `error: toolbox image 'penguin-pass-toolbox' is not built. Run ./x toolbox`. The toolbox keeps crates.io downloads in the `penguin-pass-cargo` volume and git checkouts, including the gdext pin, in the `penguin-pass-git` volume.

## Visual verification screenshots

`./x shots` (optional output directory, default `target/shots/verify/`) builds four deterministic 1280×800 daytime PNGs through `godot/tests/shot.gd` with `--verify`: Millbrook Crossing, the rolling gravel trail (title and ride), and Redrock Caldera. Penguin Pass is left out of this set while that course is being rebuilt. Run it after visual, world, terrain, shader, or UI changes and inspect the files locally. The command runs in the background: `PENGUIN_PASS_BACKGROUND=1`, `--windowed`, Godot-side no-focus/minimize, and `tools/godot-background.sh` (host `xdotool` minimize loop) so automated Godot does not steal the desktop focus on XWayland. The same background launch path is used for `./x course-shots`, `godot/tests/*_shot.sh`, trailer clip capture, and rider-preview shot runs.

| File | What it checks |
| --- | --- |
| `millbrook-ride.png` | Millbrook Crossing at 700 m |
| `gravel-title.png` | Title screen after async load of Rolling gravel 10 km |
| `gravel-ride.png` | Same gravel course in ride at 200 m |
| `desert-ride.png` | Redrock Caldera at 2200 m |

`tools/perf-bench.sh` benchmarks course load and frame time at tour stops with vsync off; see [performance-decisions.md §9](performance-decisions.md#9-measuring-and-reviewing). Save its logs under `target/traces/perf/`.

The command fails if Godot does not print `PENGUIN_PASS_SET_DONE` or any PNG is missing or empty. Flatpak Godot may exit with status 139 during Vulkan shutdown after the set completes; `./x shots` treats that as success when the marker and files are present.

## Scratch under `target/`

`target/` is Cargo output and a fixed set of local review trees—not a place to park experiments. Keep the build trees (`target/debug/`, `target/release/` when present), `CACHEDIR.TAG`, `.rustc_info.json`, and the canonical review folders outside shots: `target/course-review/`, `target/traces/`, `target/trailer/`, `target/tts-audition/`, plus Blender `target/pp_*_stats.json` and `target/pp_desert_flora_manifest.json` from `tools/models/`.

Under `target/shots/`, only `verify/`, `menus/`, and `course-tour/` may remain when the job ends. Any other folder there is scratch—including same-day `before`/`after` trees such as `g6b-before`, `g9c-after`, and `g2a-rain`, dated compares, and `review-v3`—and must be deleted. Do not keep scratch shot folders because they are recent.

For new screenshots or comparisons, write into one of those three canonical shot paths or into a single scratch directory (for example `target/shots/_scratch/`) and delete that directory when the job ends. Remove scratch Godot or nested Cargo projects, logs, and throwaway scripts from `target/` before you stop; promote reusable scripts to `tools/`. Do not run `cargo clean` or delete `target/debug/` unless you intend to wipe the build cache. Leave trace folders alone when docs still cite them for analysis. The always-on agent rule is [`.cursor/rules/target-cleanup.mdc`](../.cursor/rules/target-cleanup.mdc).
