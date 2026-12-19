# Reddit release post

Ready-to-paste copy for [r/IndoorCycling](https://www.reddit.com/r/IndoorCycling/).
Reddit text posts use Reddit Markdown. On desktop, open the composer and
switch to **Markdown Editor** before pasting. The title is plain text.

Do not paste GitHub HTML, local image paths, or a baked logo banner.
Upload media in the composer. Attach the official logo files separately.

## How to post

1. Create a text post on desktop.
2. Switch to **Markdown Editor**.
3. Paste the title and body below.
4. Upload `docs/img/trailer.mp4` if Reddit will take a native video.
   Otherwise keep the YouTube link in the body.
5. Attach these files as separate images:
   - `docs/img/logos/godot/logo_large_color_light.png`
   - `docs/img/logos/rust/rust-logo.png`
   - optional still: `docs/img/shots/showcase/millbrook-ride.png`
     or `docs/img/shots/showcase/penguin-pass-ride.png`
6. Post the first comment immediately after the post goes up.
7. Stay in the thread. If the post vanishes, that is usually the automod
   reputation filter; message the mods.

Leave Steam Deck, Steam Early Access, and a baked Godot/Rust banner out
of this post.

## Title

```text
I built a compiled indoor cycling game in Rust and Godot for Windows, macOS, and Linux
```

## Body

```markdown
Hi all. Most of the trainer games posted here run in a browser. I wanted a real desktop game: compiled builds, a game engine, and the trainer talking to the machine in front of you.

Penguin Pass is written in **Rust** and runs on **Godot Engine**. There are compiled builds for **Windows, macOS, and Linux**. Pair a smart trainer over Bluetooth, pick a course, and the trainer follows the grade. No account, no subscription. The code is MIT on GitHub.

Trailer: https://youtu.be/rLCZ-VO9ut0

What you can do today:

- Ride built-in roads, including a 16.5 km alpine pass, a 6 km village loop, a desert circuit, gravel, and an endless road
- Structured workouts, including `.zwo` import
- Cast the ride to a Chromecast or Google TV
- Save every ride as a FIT file
- Open a live dashboard on a phone or tablet on the same Wi-Fi

It talks FTMS, Tacx FE-C, older Wahoo control, and the Zwift trainer service. Zwift Click / Play / Ride work for steering and menus.

If you ride, train, or write code and want to help, the repo is open:

https://github.com/shotah/penguin_pass

Download: https://github.com/shotah/penguin_pass/releases/latest

Site: https://shotah.github.io/penguin_pass/
```

## First comment

```markdown
Latest release has:

- Windows: `penguin-pass-windows-x86_64.zip`
- macOS: `penguin-pass-macos-universal.zip`
- Linux: `penguin-pass-0.1.21-x86_64.flatpak`

```
flatpak install --user ./penguin-pass-0.1.21-x86_64.flatpak
flatpak run io.github.shotah.PenguinPass
```

Trailer: https://youtu.be/rLCZ-VO9ut0

No trainer? Up/Down on the keyboard steps simulated power.

Cast to TV is in **Settings → Cast to TV**. The computer and the Chromecast need to be on the same Wi-Fi.

Contributors welcome: https://github.com/shotah/penguin_pass
```

## Media

| File | Use |
| --- | --- |
| `docs/img/trailer.mp4` | Native Reddit video, preferred |
| https://youtu.be/rLCZ-VO9ut0 | Trailer link in the body and first comment |
| `docs/img/logos/godot/logo_large_color_light.png` | Official Godot logo, unmodified |
| `docs/img/logos/rust/rust-logo.png` | Official Rust logo, unmodified |
| `docs/img/shots/showcase/millbrook-ride.png` | Optional still with Mount Penguin |
| `docs/img/shots/showcase/penguin-pass-ride.png` | Optional still of the 16.5 km pass |
