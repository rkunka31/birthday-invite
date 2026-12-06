# Apple TV Remote for an Android tablet

A full-screen remote for the Apple TV, built for a tablet:

- Touchpad: swipe to move, tap to select, press and hold for menus. Or switch to a button D-pad.
- One-tap tiles for Netflix, Apple TV, Disney+, Fibe TV, Prime Video and TSN.
- Play/pause, skip ±10 s, volume, power, Control Center, recent apps.
- Now playing: title, artwork and progress.
- Type on the TV from the tablet keyboard. When the TV opens a search box, the keyboard pops up on its own.
- Voice: tap **Ask** and say what you want.

## How it works

Android can't talk to an Apple TV directly from a web page. A small Python server does that part, using [pyatv](https://pyatv.dev) (the same protocols the iPhone remote uses). The tablet app is a web page that the server hosts.

```
Tablet (Chrome)  ──►  remote server (Python + pyatv)  ──►  Apple TV
```

The server can run on the tablet itself (option A) or on any always-on computer at home (option B).

## Option A: run everything on the tablet (recommended)

Voice works out of the box here, because Chrome trusts `localhost`.

1. Install **Termux** and **Termux:Boot** from F-Droid (the Play Store version of Termux is outdated).
2. In Termux:
   ```
   pkg install -y git
   git clone https://github.com/rkunka31/birthday-invite.git remote
   cd remote
   bash scripts/termux-setup.sh
   bash scripts/start.sh
   ```
   The first setup compiles some libraries and can take 10–20 minutes.
   This repo is private, so `git clone` asks for your GitHub username and a [personal access token](https://github.com/settings/tokens) as the password.
3. Open Chrome and go to `http://localhost:8080`.
4. Chrome menu (⋮) › **Add to Home screen** › **Install**. The remote now opens full screen from its own icon.
5. Open Termux:Boot once so the server starts whenever the tablet restarts.
6. In Android Settings › Apps › Termux › Battery, choose **Unrestricted** so Android doesn't stop the server.

## Option B: run the server on a home computer

Use a Mac, PC or Raspberry Pi that stays on, on the same network as the Apple TV.

```
git clone https://github.com/rkunka31/birthday-invite.git remote
cd remote
python3 -m pip install -r requirements.txt
python3 -m remote --host 0.0.0.0
```

On the tablet, open `http://<computer's IP>:8080`.

Chrome only allows the microphone on secure pages, so voice needs one extra step here:
open `chrome://flags/#unsafely-treat-insecure-origin-as-secure` on the tablet, add `http://<computer's IP>:8080`, set it to **Enabled** and restart Chrome.
Without this, the **Ask** button still works: it opens a text box, and you can tap the mic on the Android keyboard to dictate.

## Pair with the Apple TV (one time)

1. Turn on the Apple TV and leave it on the Home screen.
2. On the Apple TV: Settings › AirPlay and HomeKit › Allow Access › **Anyone on the Same Network** (or **Everyone**).
3. In the remote, tap the gear › **Search**. Tap your Apple TV › **Pair**.
4. Type the 4-digit code shown on the TV. Newer Apple TVs ask for two codes in a row (one for remote control, one for app launching).

If search finds nothing, Android may be blocking network discovery. Type the Apple TV's IP address (Apple TV: Settings › Network) and search again. A fixed IP for the Apple TV in your router settings avoids problems later.

Pairing keys are saved in `~/.pyatv.conf`. The chosen Apple TV is saved in `~/.atv-remote.json`.

## Voice commands

Say it naturally. Examples:

| Say | Does |
| --- | --- |
| "Open Netflix", "Put on TSN", "Disney Plus" | Opens the app |
| "Open YouTube" | Opens any installed app by name |
| "Pause", "Play", "Stop", "Next episode" | Playback |
| "Skip ahead 30 seconds", "Go back 10 seconds", "Rewind 2 minutes" | Seek |
| "Start over" | Back to the beginning |
| "Volume up 3", "Louder", "Turn it down", "Mute" | Volume |
| "Up", "Down 3", "Move right twice", "Select", "Go back", "Home" | Navigate |
| "Search for Bluey on Netflix" | Opens Netflix and types "Bluey" into its search box |
| "Type Maple Leafs" | Types into the open text box |
| "What's playing?" | Reads the title |
| "Turn off the TV", "Turn on" | Sleep / wake |
| "Go home then open Prime Video" | Chains commands |

Notes:
- Typing only works when a search or text box is open on the TV. If an app opens to its home page, open its search screen and say "type …".
- Volume works if the Apple TV controls your TV's volume (Apple TV: Settings › Remotes and Devices › Volume Control).
- Voice recognition is Chrome's own (Google). It needs an internet connection.

## Change the service tiles

Edit `remote/services.py`. Each service lists app bundle IDs to try first and words to match against the names of installed apps. Fibe TV and TSN are found by name. Add a tile colour for a new service in `web/app.css` (`.svc-<id>`).

## Try it without an Apple TV

```
python3 -m remote --demo
```

Open `http://localhost:8080`. Commands are logged in the terminal instead of sent to a TV.

## Tests

```
python3 -m pip install pytest
python3 -m pytest
```

## Files

- `remote/commands.py`: turns phrases into actions.
- `remote/backend.py`: talks to the Apple TV (pyatv), plus the demo device.
- `remote/server.py`: web server and JSON API.
- `remote/services.py`: the six service tiles.
- `web/`: the tablet app (HTML, CSS, JS, install manifest).
- `scripts/`: Termux setup and start scripts.
