# Mynah 🐦

Make any voice say anything. Give it a few audio clips of someone talking, type some text, press **SPEAK**. Runs entirely on your PC — no accounts, no internet needed after setup.

## Download

Click the green **Code** button on GitHub, then **Download ZIP**, and unzip it anywhere (e.g. your Documents folder).
(Or, with git: `git clone https://github.com/kefirman9000/mynah`)

## How to start

1. Install **Python 3.11** from https://www.python.org/downloads/ — on the first installer screen, tick **"Add python.exe to PATH"**.
2. Double-click **`Start Mynah.bat`**.
   - The first time, a black window sets everything up (5–10 minutes, only once).
   - Then the Mynah window opens. The very first start also downloads the voice engine (a few GB) — leave it open until it says **Ready**.

After that, just double-click `Start Mynah.bat` whenever you want to use it.

## How to use

1. **Choose a voice** (tip: just **drag audio or video files onto the window**)
   - **🎤 Record** — read the short text on screen into your mic (about 15 seconds), click **Listen** to check, then **Use this** and give it a name.
   - **📁 From files** — pick one or more audio **or video** files of ONE person talking (10–20 seconds total, no music or background noise). Videos (mp4, mov, mkv, webm, avi…) work too: Mynah takes the sound out of them for you.
   - **🎁 Sample voices** — eight ready-made, computer-made voices to try right away (American and British).
   - Click **▶ Hear it** to check a saved voice.
2. **Type what it should say** — any length, or drag a `.txt` file onto the window. Pick a speaking style if you like (Normal, Calm, Expressive, Very dramatic).
3. **Press SPEAK** — it plays automatically and is saved as **MP3** or **WAV** (pick next to *File type*). Use **💾 Save as…** to put a copy somewhere else, or **📂 Open folder** to see everything you've made.

### Sound (right side)
- **Effect**: Natural, Podcast, Radio, Phone, Megaphone, Deep voice, Big room, Robot.
- **Speed** and **Pitch** sliders.
- **✨ Enhance**: clearer, fuller sound. Mynah has a built-in version, and you can optionally double-click `install-enhance.bat` to add the AI enhancer (Resemble Enhance). Installing that one may not work on every PC; if it doesn't, Mynah keeps using the built-in one.
- **📺 YouTube loudness** (on by default): even volume at the level YouTube expects, never distorted.
- Changed your mind? Click **🔄 Apply to last result**. The sound updates without making the voice again.

### Fix a line
After SPEAK, every sentence shows up in **Fix a line**. Click one, then:
- **▶ Play line**: hear just that line (or double-click it).
- **↻ Redo line**: make it again. Every try sounds a little different.
- **✎ Change words**: reword it, or spell a tricky word the way it sounds, and redo it.

The saved file is updated automatically.

### Better voices
- Keep **🧹 Clean up background noise** ticked (it's on by default).
- Long files are OK: give it a whole video or podcast, and Mynah picks the clearest ~18 seconds, skipping silence and music-like parts. If more than one person talks in it, Mynah opens the merge screen so you can pick who. Click **▶ Hear it** to check what it picked.

### Engines
Pick one above the SPEAK button:
- **Chatterbox**: the original. Speaking styles (Expressive, Very dramatic) have the most effect here.
- **Chatterbox Turbo**: faster, and understands sound tags. Pick one from **😄 Add sound** or type them: `[laugh]` `[chuckle]` `[sigh]` `[gasp]` `[cough]` `[groan]` `[sniff]` `[shush]` `[clear throat]`. Other engines skip the tags.
- **Qwen3-TTS**: the newest and most natural. It needs a one-time extra install: double-click `install-qwen.bat` (about 3 GB), or pick it in the menu and Mynah offers to start the install. For the best match, click **📝** next to a voice and type what's said in its sample (optional).

All three are licensed for commercial use (Chatterbox: MIT, Qwen3-TTS: Apache 2.0).

### Voice changer
Click **🎭 Voice changer** (next to Merge) to make the speech in a video or audio clip sound like one of your voices:
1. Drop a clip on the screen (or click **📁 Browse**). Videos and audio files both work.
2. Pick the voice, and choose **Video (MP4)** or **Audio only** (MP3 or WAV).
3. Turn the **knobs** if you like: **Pitch**, **Tone** (deeper ↔ brighter), **Voice strength** (lower mixes some of the original voice back in), **Volume**, an **Effect** and **Enhance**. **▶ Try it** plays a few seconds so you can hear them.
4. Press **🎭 CONVERT**. Afterwards you can still turn the knobs and press **🔄 Apply knobs**: the saved file updates in about a second, without converting again.

The words, timing and feeling stay the same, so a video stays in sync. The result plays when it's done and is saved in your outputs folder.

Clear speech works best. Background music and sound effects don't carry over. Tick **🧹 Clean up background noise first** for noisy clips. **📏 Even loudness** sets a comfortable speaking level (untick it to keep the clip's own level), and **🔊 Volume** makes it louder or quieter. The first time, it downloads about 1 GB.

### Merge voices
Click **🧬 Merge** to open the merge screen (**← Back** or Esc goes back). It has two tabs:

- **Blend voices**: tick two or more voices and use the sliders to set how much of each you want (▶ next to a voice plays it). Options:
  - **Rhythm and texture come from**: the strongest voice, or any voice you pick.
  - **Blend the sound** (tone) and **Blend the way they talk** (accent, delivery): untick one to keep that part from the main voice only.
  - **Even out**, **🎲 Surprise me** and **Clear** for the sliders, and **Edit a merged voice** to load one you saved and change it.

  Click **▶ Preview**, adjust, then **💾 Save voice**. Similar voices blend best. Blending uses the Chatterbox engines. With Qwen3-TTS, a merged voice speaks as its main voice.
- **Combine clean parts**: make ONE voice from the best bits of several sources. Add videos or recordings (**📁 Add files**, or drag them onto the screen) or your saved voices, and use the sliders to set how much comes from each. Click **🔍 Find clean parts**: Mynah skips silence and music and ticks the cleanest parts. If more than one person talks in a source, pick who under it (**Use**: Person 1, Person 2… or Everyone, ▶ to hear them). If it guessed the number of people wrong, set **People** under the source. Click ▶ to hear a part, untick the ones you don't like and use ↑ ↓ to order them (the top ones count most). Then **▶ Preview** and **💾 Save voice**. Works with every engine.

### Pronunciations
Click **🗣 Pronunciations** and add words that come out wrong, spelled the way they sound (for example `GIF → jif`). They're used for every voice and engine. Use ▶ to test.

### Subtitles
Tick **📝 Subtitles** under SPEAK, and a matching `.srt` caption file is saved next to the audio. Drop both into your video editor.

### Conversations with several voices
Start a line with a saved voice's name in square brackets. The **👥 Add speaker** button types it for you (pick the voice in step 1, then click it).

```
[Mike] Hey Sarah, did you see the new video?
[Sarah] I did! The voices sounded so real.
[Mike] That's because they're ours.
```

Lines without a name are read by the previous speaker (or by the voice picked in step 1 if no name has come up yet). Names don't care about upper/lower case.

## Use your voices in other apps
While Mynah is open, other apps on this PC can speak with your saved voices. The **Local AI Coding Manager** uses this to read its chat replies aloud: pick a 🐦 voice in its Chat page.

Don't want the Mynah window open? Double-click **`Mynah voice server.bat`** to start just the voice engine in the background (the Local AI Coding Manager can also start it for you). If you open Mynah later, it takes over from the background one.

It only listens on this computer (127.0.0.1, port 47830); websites and other computers can't use it.

Other apps can also use Mynah to **turn speech into text** (for talking to the Local AI Coding Manager), save
replies as **MP3**, and ask Mynah to **free its graphics memory** when a big AI model needs room. The Local AI
Coding Manager, Stick Explainer, 3D Explainer and Shelf Reader all list your Mynah voices.

Other apps use the **engine you picked last** in Mynah (Turbo sound tags like `[laugh]` work there too), and merged voices and your pronunciation list apply to them as well.

## Look

Switch between **Light**, **Dark** or **System** theme at the top right. If the modern window ever fails to start on your PC, Mynah automatically opens the classic window instead.

## Updating

Mynah checks for updates when it starts. If there's a new version, a yellow bar appears at the top. Click **⬇ Update now**, then restart. Your voices and saved audio are kept. If new packages are needed, they install automatically the next time you start it.

You can also click **Check for updates** (top right), or double-click `update.bat` if the app won't start.

## If something goes wrong
- **It says "running on the CPU"** — update your NVIDIA driver, then double-click `setup.bat` and start again.
- **"Setup isn't finished"** — double-click `setup.bat`, wait for "Setup finished", start again.
- **The voice doesn't sound like the person** — use cleaner clips (just talking, no music/echo), about 10–20 seconds total.
- **A word is skipped or weird** — click that line under *Fix a line* and press **↻ Redo line** or **✎ Change words**.
- **Record button says it can't use the mic** — Windows Settings > Privacy & security > Microphone > allow desktop apps; also check the right mic is the default.
- **"aren't saved voices"** — a [Name] in your text doesn't match a saved voice. Check the spelling.
- **Nothing happens when you start it** — double-click `Mynah (show errors).bat` to see what's wrong. Error details are also written to `log.txt` in this folder.

## Notes
- Engine: [Chatterbox TTS](https://github.com/resemble-ai/chatterbox) by Resemble AI, MIT license — fine for monetized videos. It adds an inaudible watermark to what it makes.
- Your voices are kept in `voices/`, your results in `outputs/`.
- Only clone voices you own or have permission to use.

## Sound board

The 🎛 Sound board and 🎙 Live mic buttons open the Sound board in its own window: game voice sounds (grunts, laughs, yells…) with your voices or a built-in synth, effects, enhance, sound packs, and a live mic you can use in other apps. The page lives in `board/`; `sfx.js` and `sfx-live.js` are shared with the AI Coding Manager (copy them from its `ui/` folder when they change).

## Live mic: talk in another voice, also in Google Voice

Click **🎙 Live mic** and go down the three steps:

1. **Your real microphone**: the one you talk into.
2. **How you sound**: **🎭 Another voice, live** turns your speech into one of your Mynah voices while you talk (about half a second behind on a good graphics card). It needs an Nvidia graphics card and a one-time install (the panel has a button for it). Merged voices use their main voice. You can also keep your own voice and add effects, or pick **🗣 Re-spoken** to change your accent (slower).
3. **Who hears it**: start with **🎧 Just me** and headphones. For calls, pick **📞 A call or another app**. This needs the free [VB-CABLE](https://vb-audio.com/Cable/): unzip it, right-click the setup, **Run as administrator**, then restart the PC. Press **Test the fake mic** to check it.

**In Google Voice:** press **🎙 Go live** and keep that window open. On voice.google.com, click the headset icon at the top right, then pick **CABLE Output** as the microphone and your **headphones** as the speakers. Discord, Zoom, OBS and games work the same way.

**Just want the live voice?** Double-click **`Mynah Live.bat`**: a small app with only this page. It updates itself too: when there's a new version, press **Update now** at the top. It goes live by itself when it opens, with the voice and settings you used last. Untick **Go live by itself when this app opens** to start it yourself. It doesn't load the big speech model (only if you use a Mynah voice with 🗣 Re-spoken), and closing the window stops everything.

**Quick switch**: add up to 8 voices to the grid under **Become**, then click one, or press 1–8 in Mynah Live, to change voice while you talk. They're got ready when you go live, so switching is quick.

While the new voice is starting, or if it stops, your normal voice goes out instead. Set **While it's starting or if it stops** to **stay silent** if you'd rather nothing goes out then.

**Threshold and fine-tuning** (under the voice picker): if room noise or breathing comes out as mumbling, raise the **Threshold**; if the start or end of your words gets cut, lower it or raise **Release**. **Mic boost** helps a quiet microphone.

If it can't keep up, pick **⚡ Quickest** and close games or AI models that use the graphics card. Details are in `seedvc-live-log.txt`. Only use voices you have permission to use.

## Seed-VC (optional second voice changer model)

Double-click `install-seedvc.bat` once (about 3 GB). It installs into `.venv-seedvc` with the Seed-VC code in `seed-vc/` (pinned version), and Mynah talks to it through `seedvc_worker.py`. Then pick **Seed-VC** as the model in the voice changer. Its log is `seedvc-log.txt`.
