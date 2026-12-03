# Furby × Toontown Rewritten

A cross-platform bridge that turns a **Furby Connect** into a tiny, furry
Toontown Rewritten status display. It connects over Bluetooth LE, watches the
public Toontown Rewritten API, and makes the Furby react to population,
district, invasion, and Silly Meter changes.

It also checks the Furby's installed DLC and, when it finds **SWAPOFWA.DLC**,
unlocks a personality mode that changes the Furby's personality to match the
live population.

![The Furby × Toontown control panel](docs/screenshot.png)

## Features

- **One control panel, three platforms.** Python + bleak work on Windows, macOS,
  and Linux. The screen is a local web UI, so it looks the same everywhere.
- **Live Toontown Rewritten data.** Population by district, active invasions,
  and the Silly Meter, polled on a configurable interval.
- **Furby reactions.** The default reaction set uses tested Furby Connect action
  codes for population rises/falls, districts going offline/online, new Cog
  invasions, and Silly Meter state changes.
- **Local game link.** Reads the game's Companion App API (`/all.json`) to find
  your Toon, species, zone, health, Gags, rewards, Cog suits, and more. It reacts
  to health thresholds, Gag use, reward use, Cog suit level-ups, and Cog areas.
- **Species reactions.** Mouse, Cat, and other species each have a reaction;
  Mouse/Cat are the squeak/meow easter eggs.
- **Health reactions.** Sad/zero-laff sequence, low health, high health, full
  health, and large heals.
- **Optional antenna controller.** Emulates an Xbox 360 controller: the antenna
  joystick drives the left stick, and the mouth/tongue presses A.
- **Corporate Clash detection.** If Toontown: Corporate Clash is running, the
  Furby plays `55/2/1/0` once when it is detected.
- **Switch any reaction.** Every event has a dropdown of alternative voice lines
  and gestures. You can also enter a custom `input/index/subindex/specific`
  action code from the bluefluff action list.
- **DLC-aware personality mode.** Reads all 14 DLC slots with `0x72`/`0x73`,
  detects an installed `SWAPOFWA.DLC`, and only unlocks the toggle when it is
  present.
- **Two population-to-personality mappings.** Cycle (default: one personality
  step per 25 Toons, adjustable) or fixed population bands. Manual personality
  test buttons are included.
- **Safe demo mode.** `--demo` uses a simulated Furby, so you can explore the UI
  and API polling without any Bluetooth hardware.

## Quick start

### Option 1: download a built executable

Download the latest ready-to-run build from the
[**Releases page**](https://github.com/Meowmers45/Furby-Connect-Toontown-Rewritten/releases/latest).

| Platform | Download |
| --- | --- |
| Windows | `FurbyToontown-Windows.exe` |
| Linux | `FurbyToontown-Linux` |
| macOS (Apple Silicon) | `FurbyToontown-macOS-arm64` |

Run it from a terminal:

```bash
# macOS / Linux
chmod +x FurbyToontown-*
./FurbyToontown-macOS-arm64   # or FurbyToontown-Linux

# Windows
FurbyToontown-Windows.exe
```

macOS builds are unsigned, so use right-click → **Open** the first time.

The program opens `http://127.0.0.1:8764` in your browser. Keep the terminal
window open while it runs. Use `--no-browser` if you want to open the URL
yourself.

### Option 2: run from source

Requires **Python 3.11 or newer**.

```bash
python -m venv .venv

# macOS / Linux
source .venv/bin/activate

# Windows (PowerShell)
.venv\Scripts\Activate.ps1

pip install -e .
furby-toontown
```

Try the interface without a Furby:

```bash
furby-toontown --demo
```

### First connection

1. Wake the Furby by tilting it or petting its head. A sleeping Furby does not
   advertise over Bluetooth.
2. Make sure the official app, PyFluff, or another Bluetooth program is not
   already connected. A Furby accepts one BLE connection at a time.
3. Click **Scan**, choose your Furby, and click **Connect**.
4. On macOS the address is a CoreBluetooth UUID rather than a MAC address;
   use the value from the scan. You can also paste an address manually.

After connecting, the bridge reads the DLC slots, sends the `34/0/0/0`
"Connected!" action, and turns the antenna teal. If you do not want it to change
the antenna, disconnect before the first connection; the setting is a small
courtesy, not a requirement.

## The personality feature

`SWAPOFWA.DLC` is a community DLC, not something this project can legally
bundle. If it is installed on the Furby, the bridge can use the documented
personality packets:

| Packet `(73, 0, 0, value)` | Personality |
| --- | --- |
| `(73, 0, 0, 0)` | Base |
| `(73, 0, 0, 1)` | DJ |
| `(73, 0, 0, 2)` | Princess |
| `(73, 0, 0, 3)` | Ninja |
| `(73, 0, 0, 4)` | Pirate |
| `(73, 0, 0, 5)` | Cat |
| `(73, 0, 0, 6)` | Popstar |

The bridge sends these as `0x13 00 49 00 00 value` GeneralPlus action packets.

### How the DLC is detected

It sends `0x72` to ask which DLC slots are occupied and active, then sends
`0x73` for each occupied slot. Each reply contains the 8.3 DLC name, size, and
checksum. The bridge normalizes the name by removing underscore padding and the
implied `.DLC` extension, so a slot reported as `SWAPOFWA` matches
`SWAPOFWA.DLC`.

If the DLC is installed but inactive, the UI shows an **Activate** button next
to it. Activating a DLC changes what the Furby can play, so it is never done
automatically.

### Population mappings

The UI offers two ways to turn the total population into one of the seven
values:

- **Cycle** (default): `personality = (totalPopulation // N) % 7`, where **N**
  defaults to **25** and is editable under **Settings → Personality cycle**. The
  personality steps forward once for every N Toons added, then wraps from
  Popstar (6) back to Base (0).
- **Bands**:

  | Total population | Personality |
  | --- | --- |
  | 0–499 | Base |
  | 500–999 | DJ |
  | 1000–1499 | Princess |
  | 1500–1999 | Ninja |
  | 2000–2499 | Pirate |
  | 2500–2999 | Cat |
  | 3000+ | Popstar |

These bands are a bridge convention, not a value defined by the DLC. Use
**Cycle** if you want the personality to advance with the population count,
or **Bands** if you want it to climb through fixed population ranges. The UI
shows the current match and the exact packet it will send.

Species reactions still fire in every personality. In **Base** (0), Mouse and Cat
Toons use their special squeak/meow actions, and other species use the generic
reaction. In any other personality, Mouse and Cat are treated like any other
species and use the generic `39/3/10/0` reaction.

Manual personality buttons always work while `SWAPOFWA.DLC` is installed. If
**Follow population** is on, the next successful poll will re-apply the
population-derived personality.

## Reactions you can change

Every event below has its own reaction setting. Open **Reaction booth**, pick a
new preset, and click **Test** to send it immediately. Choices include the
default and several alternative actions from the bluefluff action list. The
**Custom…** option accepts any four-byte action code.

| Event | Default action | Default behavior |
| --- | --- | --- |
| Population rises | `32/0/0/0` | "Love it!" |
| Population falls | `37/1/0/0` | "But, noooooooo" |
| District goes offline | `20/0/0/0` | "Huh! What was that?" |
| District comes back | `34/0/0/0` | "Connected!" |
| New Cog invasion | `54/0/0/1` | "Challenge accepted" |
| Silly Meter rewards | `55/2/7/2` | "Success! Kah has it!" |
| Silly Meter starts | `37/0/2/0` | "Let us do this!" |
| Enter a Cog area | `21/0/0/0` | "Waugh!" (scared, once) |
| Leave a Cog area | `11/0/0/1` | A big sigh (relieved) |
| Toon is a mouse | `5/3/0/2` | "Squeak!" + giggle |
| Toon is a cat | `1/3/0/12` | "Meow, meow," + giggle |
| Toon is another species | `39/3/10/0` | Other-species reaction |
| Corporate Clash opened | `55/2/1/0` | Corporate Clash detected |
| Health reaches 0 or -1 | `43/0/10/0` | Scared reaction, then a 5s wait |
| Sad follow-up | `68/0/1/0` | Played 5 seconds after the sad action |
| Health below 25% | `21/0/0/1` | Placeholder — change this in the booth |
| Health above 75% | `34/0/0/3` | Cheer; `17/3/0/6` is an alternative |
| Health reaches 100% | `55/2/15/0` | Full-health celebration |
| Health increases by 30+ | `39/2/3/4` | Big-heal reaction |
| Reward used | `42/0/4/0` | Reward reaction |
| Gag used | Random | One of `39/0/0/2`, `39/0/0/1`, `39/2/4/2`, `39/2/5/4`, `39/4/1/0` |
| Cog suit level-up | `39/1/9/0` | Disguise level-up reaction |

> The low-health action was supplied as an empty `()`. The default is the
> placeholder `21/0/0/1` (“Unhappy crying”); choose a different action in the
> Reaction booth if you had another one in mind.

Reaction choices are saved in the same JSON config as the rest of the settings.
The **Reset defaults** button restores the table above.

### Reaction pacing

Population reactions only fire when the absolute change is at least
**React after N Toons**. A cooldown (default 30 seconds) prevents a burst of
actions when several endpoints update at once. Only one reaction is scheduled
per poll, and personality changes take priority over ordinary reactions.

## Local game sync (Companion App API)

Toontown Rewritten exposes a local API for Companion Apps on `localhost` ports
`1547` through `1552`. The bridge reads `GET /all.json` every few seconds when
the game is running, so it knows your current Toon, location, health, Gags,
rewards, and Cog suits without logging in to the game.

### Enable it in the game

1. In Toontown Rewritten, enable **Companion App Support** in the game options.
2. When the game asks for permission, allow **Furby × Toontown**. The permission
   is tied to a random authorization token generated each time the bridge starts,
   so the prompt normally appears once per app launch.
3. The **Local game** card links automatically. If it says **Permission needed**,
   check the in-game prompt.

Requests use the User-Agent **`Furby Connect Tooniverse Info Reciever`** and a
random `Authorization` token. All traffic stays on `localhost`; no game
credentials are read or stored. Turn off **Sync game** in the Local game card at
any time.

![The local game card](docs/local-game.png)

### Species reactions

When the local API reports a **Mouse** Toon, the Furby plays action
`5/3/0/2` ("Squeak!" + giggle). For a **Cat**, it plays `1/3/0/12`
("Meow, meow," + giggle). Any other species plays `39/3/10/0`.

These are built-in Furby vocalizations, not text-to-speech; the Furby cannot
synthesize arbitrary words. All three species reactions are selectable in the
Reaction booth.

A species reaction fires once per detected Toon/species while the local game
link is up. In the **Base** personality, Mouse and Cat use their special actions;
in every other personality they use the generic other-species action `39/3/10/0`.
If the Furby is not connected yet, the bridge remembers the reaction and applies
the current personality when it plays.

### Health, Gags, rewards, and Cog suits

The local API is polled for:

- **Current/maximum laff** — the bridge tracks transitions for low health, high
  health, full health, large heals, and the 0/-1 sad sequence.
- **Gag experience** — any track experience increase triggers the Gag reaction.
  The default randomly picks one of the five requested Gag actions.
- **Reward quantities** — a decrease in the reward total triggers the reward
  reaction.
- **Cog suit levels** — a level increase triggers the Cog-disguise reaction.

Health reactions use state transitions, so being low or full for several polls
only plays the corresponding reaction once per transition. The sad sequence
plays `43/0/10/0`, waits five seconds, then plays `68/0/1/0`.

The Gag and reward detection is necessarily heuristic: the local API exposes
Gag experience and reward totals rather than discrete “used” events.

### Antenna controller (optional)

The Furby Connect has an antenna joystick. Enable **Antenna controller** in the
local game card to emulate an Xbox 360 controller:

| Furby input | Xbox controller |
| --- | --- |
| Antenna forward/back | Left stick Y |
| Antenna left/right | Left stick X |
| Antenna diagonal | Left stick direction |
| Mouth / tongue press | A button |

In Toontown Rewritten, enable **Controller Support** and select the virtual Xbox
controller. The controller is active only while the local game is linked and the
Furby is connected. The setting is off by default.

#### Platform support

- **Windows:** uses `vgamepad` and `ViGEmBus`. Install the
  [ViGEmBus driver](https://github.com/nefarius/ViGEmBus/releases) once; the
  packaged app includes the Python backend but does not install drivers.
- **Linux:** uses `vgamepad` with `uinput`. Make sure `/dev/uinput` is accessible
  to your user; vgamepad's Linux support is experimental.
- **macOS:** macOS does not expose a public way to create a virtual Xbox pad
  without a driver extension. The app falls back to arrow keys and Control for
  jump, and the controller status shows **keyboard fallback**. For a real virtual
  pad, use a driver such as OpenJoystickDriver and configure it separately.

The fallback keyboard backend uses `pynput`; macOS may request Accessibility
permission. Gamepad input generally reaches the game while it is the active
window, so keep Toontown focused.

### Corporate Clash detection

The bridge also watches running processes for Toontown: Corporate Clash
(`corporateclash.exe`, the macOS **Corporate Clash** app, and command-line paths
containing `corporate-clash`). When Corporate Clash first appears, the Furby
plays `55/2/1/0` once. If the Furby is disconnected at that moment, the reaction
is queued until it reconnects. Closing Corporate Clash resets the detection so
opening it again plays the reaction again.

This is process detection, not a Corporate Clash API integration; no game data
is read from Corporate Clash.

### Cog areas: scared once, relieved on exit

If the local API reports a zone or neighborhood containing a Cog-related area,
the Furby plays the scared action `21/0/0/0` **once** on entry. It does not
repeat while you stay there. When the local API reports a safe area again, the
Furby plays the relieved action `11/0/0/1`.

Recognized Cog areas include Cog HQs (Sellbot, Lawbot, Cashbot, Bossbot), Cog
buildings, Field Offices, factories, mints, Cog golf courses, courtyards,
executive offices, and boss battles (CEO/CFO/CJ/VP). The detection is based on
the `zone` and `neighborhood` strings from the local API. Both actions are
editable in the Reaction booth.

When the local game link drops (game closed, or you log out), the area state is
reset. Reconnecting inside a Cog area counts as a new entry and can scare the
Furby once again.

## Settings

All settings are stored in a platform-appropriate JSON file:

| Platform | Default path |
| --- | --- |
| Windows | `%APPDATA%\FurbyToontown\config.json` |
| macOS | `~/Library/Application Support/FurbyToontown/config.json` |
| Linux | `$XDG_CONFIG_HOME/furby-toontown/config.json` (usually `~/.config/...`) |

Override it with `--config path/to/config.json` or
`FURBY_TOONTOWN_CONFIG=/path/to/config.json`. The **Sync game** switch and
`local_poll_interval` (default 4 seconds) control the local Companion App poll,
and **Antenna controller** enables optional arrow-key movement. **Personality
cycle** (default 25 Toons) controls the population personality step size.

Useful environment variables:

```bash
# Optional User-Agent override. Default: "Furby Connect Tooniverse Info Reciever".
TTR_USER_AGENT="Furby Connect Tooniverse Info Reciever"

# More detailed logging (stderr).
FURBY_TOONTOWN_LOG=INFO
```

## What it talks to

The bridge reads three unauthenticated public endpoints:

- `GET https://www.toontownrewritten.com/api/population`
- `GET https://www.toontownrewritten.com/api/invasions`
- `GET https://www.toontownrewritten.com/api/sillymeter`

When **Sync game** is on, it also reads the local Companion App endpoint:

- `GET http://localhost:1547`–`1552/all.json` (with a per-session
  `Authorization` token and User-Agent)

It does not log in, read accounts, or need a Toontown Rewritten password. The
local API data stays on your machine. The public poll interval is 60 seconds by
default, which is friendly to the API cache; the local game is checked every
4 seconds.

## Platform notes

### Windows

- Windows 10 version 19041 or newer is recommended for modern BLE support.
- A built-in or USB Bluetooth 4.0+ adapter is required.
- If the scan finds nothing, check **Settings → Bluetooth & devices** and make
  sure the Furby is awake.

### macOS

- The terminal or packaged app that launches the bridge needs Bluetooth
  permission. Approve it in **System Settings → Privacy & Security → Bluetooth**.
- Addresses are CoreBluetooth UUIDs, not hardware MAC addresses, and can differ
  between Macs.
- The build is unsigned; Gatekeeper may require right-click → **Open** the first
  time.

### Linux

- BlueZ must be running (`systemctl status bluetooth`).
- The user running the bridge needs permission to use Bluetooth. On many
  distributions, add the user to the `bluetooth` group and log back in.
- A Bluetooth 4.0+ adapter is required. Some VMs/containers cannot pass BLE
  through.

## Build a standalone executable

PyInstaller is included in the `dev` extra. Build on the same operating system
you want to run on; PyInstaller does not cross-compile.

```bash
pip install -e ".[dev]"
pyinstaller --clean --noconfirm furby-toontown.spec
```

The result is `dist/FurbyToontown` (or `dist/FurbyToontown.exe` on Windows).

The GitHub Actions workflow builds all three platforms on every pull request
and tag. Artifacts are named `FurbyToontown-Windows`,
`FurbyToontown-macOS`, and `FurbyToontown-Linux`.

## What has been tested

- **Automated:** 61 unit/API tests pass, covering protocol packets, slot parsing,
  population parsing, local API parsing, Cog-area transitions, settings,
  reaction routing, and the FastAPI endpoints.
- **Local Companion API:** connected to a real running game, read the current
  Toon (`Aaron`, a Mouse, 125 laff) and zone, and triggered the Mouse easter egg.
- **macOS arm64:** the PyInstaller build launches, serves its static UI, and
  polls the live Toontown Rewritten API.
- **Physical Furby Connect ("Furby Life"):** scan, connect, keepalive, DLC slot
  read, `SWAPOFWA.DLC` detection in slot 7, action `32/0/0/0`, and personality
  packets `73/0/0/0` / `73/0/0/1` were exercised. The toy answered "played" to
  the action and personality packets. A live new-invasion event also triggered
  `54/0/0/1`, which the Furby played. The new Mouse squeak `5/3/0/2`, Cat meow
  `1/3/0/12`, scared action `21/0/0/0`, and relieved action `11/0/0/1` all
  answered "played" as well.
- **Windows and Linux:** built and tested by the GitHub Actions matrix. No
  physical Furby was available on those operating systems in this environment.

## Development

```bash
pip install -e ".[dev]"
pytest -q
ruff check src tests
```

Useful source files:

| Path | Responsibility |
| --- | --- |
| `src/furby_toontown/protocol.py` | BLE UUIDs, action and DLC packet parsing |
| `src/furby_toontown/furby.py` | bleak transport, keepalive, DLC reads, actions |
| `src/furby_toontown/toontown.py` | public API client and snapshot parsing |
| `src/furby_toontown/reactions.py` | event definitions and selectable action presets |
| `src/furby_toontown/service.py` | polling, reaction decisions, personality application |
| `src/furby_toontown/app.py` | FastAPI JSON/SSE endpoints |
| `src/furby_toontown/static/` | the local control panel |

## Troubleshooting

**"No Furby found."** Wake the Furby, close other Bluetooth apps, and scan
again. A Furby in Furby-to-Furby mode may stop advertising; touch it to wake it,
or connect with a known address.

**The DLC list is empty after connecting.** Give the Furby a moment; the first
`0x73` replies can take up to a minute on real hardware. The UI shows a
**Reading slots…** message while it works. If it still fails, click **Refresh
DLC**, or disconnect and reconnect.

**"SWAPOFWA.DLC was not found."** The DLC is not installed, or it is stored
under a different 8.3 name. The bridge checks every occupied slot through
`0x72`/`0x73`, so this is not a filename-on-your-computer check.

**The personality toggle is locked.** Install and activate `SWAPOFWA.DLC`
first. The toggle is intentionally unavailable when the DLC is missing.

**The Local game card says "Permission needed" or "Waiting for game".** In
the game, enable **Companion App Support** and accept the **Furby × Toontown**
companion prompt. If you denied it, restart the game so the prompt can appear
again. The bridge retries on its own every few seconds.

**A reaction is silent.** A Furby that is still finishing a previous sequence
may play a new action without audio. The bridge waits and retries once when it
sees the busy `20:07` response, but a long sequence can still win. Pick a
different action in the Reaction booth, or lower the reaction frequency.

**The UI is open but the API says waiting.** Check your internet connection and
the Toontown Rewritten status page. The API can return HTTP 500 while the game
server is unavailable; the bridge keeps the last snapshot and retries.

## Limitations

- `SWAPOFWA.DLC` and all Furby DLC content are third-party/community material
  and are not included.
- Local game sync requires **Companion App Support** to be enabled in-game, and
  the first request must be approved at the in-game prompt.
- Cog-area detection is intentionally heuristic: it looks for Cog/HQ/boss
  keywords in the local API's `zone` and `neighborhood`. An unusually named Cog
  zone might not trigger; the reactions can be tested and edited in the Reaction
  booth.
- Virtual Xbox output uses `vgamepad`: Windows needs the ViGEmBus driver, and
  Linux needs `/dev/uinput` access. macOS has no supported user-space virtual
  Xbox backend, so it uses the arrow-key/Control fallback instead.
- Gag usage and reward usage are inferred from Gag experience and reward totals
  in the local API, not from discrete game events.
- The bridge only reads public game data. It cannot log in, chat, or control a
  Toon.
- The Furby Connect can only hold one BLE connection; disconnect other apps.
- Auto-reconnect is not enabled by default. Use **Connect** after the Furby
  sleeps or moves out of range.
- **Hardware note:** a physical Furby Connect was used for a smoke test of
  scanning, connecting, reading DLC slots, detecting an active `SWAPOFWA.DLC`,
  playing action `32/0/0/0`, and sending personality packets `73/0/0/0` and
  `73/0/0/1`. Firmware and DLC combinations can still vary; use `--demo` first
  if you want to check the interface without touching a toy.
- The local web server binds to `127.0.0.1` by default. If you use
  `--host 0.0.0.0`, anyone on your network can reach the control panel; only do
  that on a trusted network.

## Credits

This project stands on the Furby Connect reverse-engineering work of
[bluefluff](https://github.com/Jeija/bluefluff) and its Python port
[PyFluff](https://github.com/martinwoodward/PyFluff). The tested DLC slot
packet details were cross-checked against
[furby-mcp](https://github.com/benbalter/furby-mcp) and
[fluffkit](https://github.com/taituo/fluffkit). The public game data comes from
the [Toontown Rewritten API](https://www.toontownrewritten.com/api/docs).

Furby is a trademark of Hasbro. Toontown Rewritten is an independent fan
project. This bridge is unofficial and is not affiliated with or endorsed by
Hasbro, Disney, or the Toontown Rewritten team.

## License

MIT. See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
