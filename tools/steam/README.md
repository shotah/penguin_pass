# SteamPipe templates

These files are not an upload. They contain no Steam login and no password.
`YOUR_APP_ID`, `YOUR_LINUX_DEPOT_ID`, `YOUR_WINDOWS_DEPOT_ID`, and
`YOUR_MACOS_DEPOT_ID` are placeholders. Replace them before anyone runs
steamcmd. `build.sh` refuses to print the steamcmd line until those
placeholders are gone, and it still does not run steamcmd.

## `render-vdf.sh`

`render-vdf.sh` writes filled VDF files into a directory you choose. It copies
the depot templates from this folder and substitutes depot IDs, then writes a
matching `app_build.vdf` (optional `SetLive`, `ContentRoot`, `BuildOutput`,
`Preview`, and `Desc`). It refuses invalid branch names (including
`default`), bad numeric IDs, and values that would break VDF quoting.

Typical use:

```bash
tools/steam/render-vdf.sh \
  --out /tmp/steam-vdf \
  --app-id 1234567 \
  --linux-depot 1234568 \
  --windows-depot 1234569 \
  --macos-depot 1234570 \
  --branch beta \
  --preview 0
```

The committed `*.vdf` files in this directory stay as templates. CI and local
SteamPipe runs should render into a build directory instead of editing the
templates in git. `.github/workflows/steam.yml` uses `render-vdf.sh` to build
filled VDFs without modifying the committed template files.

The content root is `dist/`. Each depot takes one folder:
`penguin-pass-linux-x86_64`, `penguin-pass-windows-x86_64`, and
`penguin-pass-macos`. The steps around these files are in `docs/steam-release.md`.