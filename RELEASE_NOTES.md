<!-- Player-facing bullets for the next numbered release (What's new only). Edit before ./x release. -->

- The game now runs on Godot 4.8. Computer builds (Steam, SteamOS, Linux, Windows, macOS) use the Forward+ renderer. Android and iOS keep Mobile.
- Settings → Display can turn TAA on, set MSAA to Off, 2x, 4x, or 8x, and set 3D scale. TAA stays off by default. 3D scale stays Native so the HUD and the road stay sharp. Other 3D scale presets undersample the 3D view; Forward+ uses FSR 2.2.
- Nearby trees, bushes, rocks, cactus, grass, flowers, and wheat cast shadows. Landmark buildings and the rider still cast. The road still receives those shadows.
- Aero and Burst leave a road wake behind the rear tyre. Feather keeps its body ribbons.
- Rivers, crowds, and cowbells play as 3D sound from the chase, handlebar, drone, or helicopter camera.
- Rain, snow, and desert dust run as GPU particles. Water reads wetter, with shoreline foam and waterfall spray.
- Distant trees and landmarks draw cheaper mesh LODs. Nearby silhouettes stay full.
- Endless Road no longer rebuilds the world every title frame, so the next course pick is much faster. The title Course row and loading footer match the road that just loaded.
- The course picker keeps full built-in names and wraps long course notes so the last sentence stays readable.
- **Trainer** and **Heart rate** sit on the title. If a remembered trainer does not appear, Start times out into pairing instead of waiting on the title.
- Settings can set the ride-together display name and CSC wheel circumference.
- A finished trainer ride summary shows **Energy** in kcal. With a strap it also shows average heart rate, max heart rate, and time in heart-rate zones. An unfinished ride says **Current lap** instead of counting a lap you did not finish.
- **Workout → FTP test** pairs the Ramp test with Tuning Loop. After a saved trainer ride the summary can offer the ramp FTP. An unsaved virtual ride does not.
- Ride control hints hide after the first minute.
