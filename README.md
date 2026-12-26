<div align="center">

# KAFLX MOSH

**Real-time datamosh & glitch effects for your OBS stream.**
Trigger them with hotkeys or a Stream Deck, let them pulse with your music, or let your Kick viewers crash the stream.

<img src="docs/gifs/hero.gif" width="480" alt="KAFLX MOSH demo: music-synced datamosh">

</div>

This is real datamoshing, not an overlay. Your scene is encoded to MPEG-4, and the program deliberately drops keyframes, repeats motion frames and flips bits in the compressed data. Then it decodes the broken stream and sends the result back to OBS. The corrupt data never reaches OBS itself, so OBS can't crash from it.

Made for the KAFLX stream, shared for friends. **Windows only.**

---

## Effects

| | |
|:---:|:---:|
| <img src="docs/gifs/mosh.gif" width="380"><br>**Mosh**: keyframes are dropped, so new motion smears over the old picture. Best at scene cuts. | <img src="docs/gifs/music.gif" width="380"><br>**Music mosh**: listens to your music and bursts on bass beats, then melts back to clean. Presets and sliders included. |
| <img src="docs/gifs/bloom.gif" width="380"><br>**Bloom** (hold): one motion frame is stamped over and over, so the image streams apart. | <img src="docs/gifs/corrupt.gif" width="380"><br>**Corrupt**: random bit errors in the compressed video. Real broken-file glitches. |
| <img src="docs/gifs/crash.gif" width="380"><br>**Fake crash**: blocks break up, the audio stutters, a loading spinner appears, then black. Press again and everything is instantly back. | <img src="docs/gifs/slit.gif" width="380"><br>**Slit-scan**: every line of the picture comes from a different moment. Top = past, bottom = now. |
| <img src="docs/gifs/ghost.gif" width="380"><br>**Ghost trail**: the last frames stay behind you as fading copies. | <img src="docs/gifs/color.gif" width="380"><br>**Color split**: the color layer lags behind and drifts off. |
| <img src="docs/gifs/stutter.gif" width="380"><br>**Stutter**: short pieces repeat like a scratched record. | <img src="docs/gifs/sync.gif" width="380"><br>**Beat stutter**: the stutter locks to your music's bass beats. |

You can combine effects. *The demo GIFs were rendered by the real effect engine on a generated test clip.*

---

## ⚠️ Read this before installing

- **It uses OBS's Virtual Camera.** KAFLX MOSH takes the picture from the Virtual Camera, so you **can't use the OBS Virtual Camera in Discord, Zoom etc.** at the same time. If you start the virtual camera somewhere else, the effects stop working.
- **Effects work on one scene: your "effect scene".** That is the scene the Virtual Camera sends out (Output Type = Scene). Put everything you want glitched into that scene, or nest your other scenes inside it.
- **While an effect is on, viewers see the processed picture.** It is 720p, 30 fps and about 0.15 s behind live. When all effects are off, the effect layer is hidden and your stream is untouched.
- **It needs CPU.** The video is encoded and decoded on the CPU while effects run. On a weak PC, test it before going live.
- **Flashing warning.** Several effects (Music mosh, Corrupt, Stutter) can create fast flashing images. Keep photosensitive viewers in mind.
- **Fake crash mutes your audio for a few seconds** to sell the crash, then unmutes the same sources. Don't use it in a way that worries sponsors or viewers for too long.
- **Beat detection listens to your default speakers/headphones.** Nothing is recorded or sent anywhere.
- **Windows will warn about the installer.** It isn't code-signed, so you may see *"Windows protected your PC"*: click **More info → Run anyway**. Some antivirus programs are suspicious of small Python programs too. The full source code is in this repo.
- **Needs internet while installing** (about 80 MB: a private copy of Python and its packages). Nothing is installed system-wide; everything lives in `%LOCALAPPDATA%\KAFLX-Mosh`. If your Windows user name has non-English letters, it goes to `C:\Users\Public\KAFLX-Mosh` instead, because OBS scripts can't use such paths.

---

## Requirements

- Windows 10 or 11 (64-bit)
- [OBS Studio](https://obsproject.com/) 30 or newer
- The **Downstream Keyer** plugin by Exeldro (the installer checks for it and helps you install it)

---

## Install

1. **Download** this repo: green **Code** button → **Download ZIP**, then extract it anywhere.
2. **Close OBS.**
3. Double-click **`install.bat`**. It downloads everything it needs and tells you what it is doing.
   If Downstream Keyer is missing, its installer opens: click **Next** until it is done.
4. **Open OBS → Tools → Scripts → `+`.** The installer has already copied the script's path to your clipboard. Paste it into the **File name** box and press **Enter**:
   ```
   %LOCALAPPDATA%\KAFLX-Mosh\kaflx_mosh.lua
   ```
   (The installer shows the exact path at the end.)
5. In the script window, choose your **Effect scene** and press **Set up / repair**.
   This creates the "MOSH ..." trigger sources, the `MOSH LAYER` scene and the media source, and starts the Virtual Camera.
6. **Virtual Camera settings:** in the **Controls** dock, click the gear icon next to **Start Virtual Camera**. Set **Output Type → Scene**, pick the **same effect scene** and click **OK**.
7. Press **↻ Refresh status** in the script window. Every line should show a green ✔.

**If "Engine connected to OBS" shows ✘:** OBS's WebSocket server is off. Press **Enable WebSocket server** and restart OBS, or turn it on yourself in **Tools → WebSocket Server Settings → Enable WebSocket server**. A WebSocket password is fine: KAFLX MOSH reads it from OBS's settings automatically.

---

## Using the effects

**Keyboard:** go to **Settings → Hotkeys**, type `KAFLX` in the filter box and give each effect a key. No keys are set by default, so nothing clashes with your setup.

**Stream Deck:** in the OBS Studio plugin, use the action that toggles a source's visibility. Pick your **effect scene** and one of these sources:

| Source | Effect |
|---|---|
| `MOSH TOGGLE` | Mosh |
| `MOSH BLOOM` | Bloom (on while visible) |
| `MOSH MUSIC` | Music mosh |
| `MOSH SYNC` | Beat stutter |
| `MOSH STUTTER` | Stutter |
| `MOSH SLIT` | Slit-scan |
| `MOSH GHOST` | Ghost trail |
| `MOSH COLOR` | Color split |
| `MOSH CORRUPT` | Corrupt |
| `MOSH CRASH` | Fake crash (press again to recover) |

**Trying things out:** the script window has an on/off button for every effect.

### Music mosh presets

Music mosh bursts on bass beats, flows for a moment, then fades back to a clean picture. The next beat hits a fresh image instead of an endless smear. All settings apply live while it runs.

| Preset | Feel |
|---|---|
| **Subtle** | Light touch, mostly clean, small zoom punches |
| **Balanced** *(default)* | Clear bursts with soft recovery. A big beat every 8 beats |
| **Hard** | Strong, harsh melts that still clean up every 4 beats |
| **Dream** | Rare, long, slow melts with the live picture showing through |
| **Classic** | Non-stop mosh with hard refreshes, the raw datamosh look |

Useful sliders: **Mosh mix** (how much of the live picture shows through), **Fade back to clean**, **Big beat every N beats**, **Strength threshold** (weak beats only zoom) and **Bass sensitivity** (lower it if beats are missed, raise it if everything triggers).

### Kick channel-point reward (optional)

Viewers can crash your stream with channel points:
1. In your Kick creator dashboard, create a channel-point reward, for example **Crash the stream**.
2. In the script window under *Kick channel-point reward*, type your **channel name** and the **exact reward title**, and choose how long the crash lasts.
3. If the status shows *chatroom id not found*, open `https://kick.com/api/v2/channels/YOURNAME` in your browser, find `"chatroom":{"id": ...`, and type that number into **Chatroom ID**.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| Nothing happens when I trigger an effect | Press **↻ Refresh status** and fix the first red ✘ from the top. |
| The effect shows the wrong scene, or the picture repeats inside itself | Virtual Camera **Output Type** must be **Scene** with your effect scene (Install step 6). |
| The effect layer is frozen or black | Turn all effects off, then press **Start effect engine**. |
| Effects stopped after I used the virtual camera in Discord/Zoom | Close it there, then press **Start Virtual Camera** in the script window. |
| Music mosh misses beats | Play the music on your default output device. Lower **Bass sensitivity**. |
| Still stuck | Press **Open log file** and read the last lines, or send them to whoever gave you this. |

The log is at `%LOCALAPPDATA%\KAFLX-Mosh\kaflx_mosh_log.txt`.

---

## Update / uninstall

- **Update:** download the new version and run `install.bat` again. Your settings stay in OBS.
- **Uninstall:** run `uninstall.bat`, then in OBS go to **Tools → Scripts**, select `kaflx_mosh.lua` and click **`-`**. You can also delete the `MOSH ...` sources, the `MOSH LAYER` scene and the `KAFLX MOSH` Downstream Keyer tab.

---

## How it works

```
effect scene ──► OBS Virtual Camera ──► kaflx_mosh.py (effect engine)
                                          · encodes MPEG-4, drops / repeats / corrupts packets
                                          · decodes the broken stream itself
                                          · listens to your speakers for bass beats
                                          ▼
OBS "MOSH" media source ◄── clean video over tcp://127.0.0.1:47103
        │
        └── "MOSH LAYER" scene ──► Downstream Keyer (on top of the stream while an effect is on)

kaflx_mosh.lua (OBS script): setup, hotkeys, status checklist, settings → settings.json (read live)
triggers: hidden "MOSH ..." sources; the engine watches them through OBS WebSocket
```

Files: `app/kaflx_mosh.py` (engine), `app/kaflx_mosh.lua` (OBS script), `installer/` (install and uninstall scripts).
Some code comments are in Turkish, because this started as a tool for a Turkish stream.

---

## Credits & license

- Code: MIT License (see `LICENSE`).
- Uses [PyAV](https://github.com/PyAV-Org/PyAV) / FFmpeg, NumPy, [SoundCard](https://github.com/bastibe/SoundCard) and websocket-client. They are installed by the installer, not included in this repo.
- [Downstream Keyer](https://github.com/exeldro/obs-downstream-keyer) by Exeldro. It is installed separately and keeps its own license.
- The cat in the demo GIFs is the "Chelsea" sample image from [scikit-image](https://scikit-image.org/) (CC0).
