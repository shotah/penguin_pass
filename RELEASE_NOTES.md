<!-- Player-facing bullets for the next numbered release (What's new only). Edit before ./x release. -->

- Standing starts take off sooner. The low-speed floor is 0.5 m/s, and on a Tacx trainer cadence from FE-C fills in while Cycling Power cadence is still warming up. Confirmed on a Neo 2T after Tuning Loop rides.
- When Cycling Power and Tacx FE-C page 25 are both live, power follows the newer sample. Cadence from page 25 fills only while CPS cadence is missing or 0, and page 25 values above 180 rpm are ignored.
- Changing rider or bike weight now updates a connected trainer without dropping the Bluetooth link.
- After a workout, releasing ERG returns the trainer to grade even when the grade number did not change. Returning to the title, restarting, or opening a room also clears workout ERG so the trainer is not left holding target watts.
- Title **Start** and **Ride again** wait for a remembered real trainer to connect, so a ride does not start on keyboard watts by accident. Choosing the simulated rider still starts immediately.
- A saved ride has to be a real ride. Keyboard, fake-trainer, `--no-bluetooth`, mixed keyboard-then-trainer, or a mid-ride disconnect back to the keyboard does not write FIT, records, or arcade progress, and does not upload to Strava. The summary says `Not saved: virtual trainer`. A trainer radio drop that reconnects is still a real ride.
- Summary average speed uses moving time, matching the FIT file.
- Leaving ride together, including **Leave**, **Leave group**, and **End ride**, restores the guest's own course, sky, and world. Endless Road cannot host or join a together ride.
- Bluetooth discovery uses one scanner for the trainer, heart-rate strap, and controllers, so pairing one device no longer knocks the others off.
- **Cast to TV** is on the title screen for quick access. Settings still has the same Cast page.
- After a Strava upload, the next ride's summary shows **Upload to Strava** again. Auto-upload and that summary action still skip virtual rides, and the same FIT is not sent twice.
