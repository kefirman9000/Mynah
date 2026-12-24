# Changelog

## 1.18.3
- ⚡ **Quick switch** for the live voice (Mynah Live and Live mic): a grid of up to 8 voices you pick, under **Become**. Click one to switch while you talk, without stopping. In Mynah Live, press **1–8**, or **Ctrl+Alt+1–8** from another app if keyboard shortcuts are on.
  - The voices in the grid are got ready as soon as you go live, so switching to them takes effect within a moment (the time the voice is behind you). Other voices work too, but the first switch to one takes a little longer.
  - Add voices with **＋ Add a voice**; take one out with its **✕**. The grid is remembered.
- Picking another voice in **Become** while live now switches to it without restarting.
- 🗣 While the live voice is starting, reconnecting, or if it stops, your **normal voice** goes out now instead of silence, and it hands over to the new voice by itself once that's ready. To keep the old behaviour, set **While it's starting or if it stops** to **stay silent (my real voice stays private)**. Mute still silences everything.

## 1.18.2
- ⬇ **Updates inside Mynah Live**: it checks quietly when it opens and shows **Update now** when there's a new version, with **What's new**. The version and **Check for updates** are at the bottom. After updating, it restarts itself in the same window and goes live again. If Mynah's main window is open, Mynah asks to restart instead. If an update needs new packages, `Mynah Live.bat` installs them the next time it opens.
- 🎚 Live voice: **Threshold and fine-tuning** (in Mynah Live and Live mic, under the voice picker):
  - **Threshold**: sound quieter than this counts as silence, so room noise doesn't turn into mumbling. It still sets itself by default; untick that to set it yourself. A level meter shows where your voice is and where the threshold sits, and whether it's hearing you.
  - **Release** (how long it keeps listening after you stop), **Mic boost**, **Output** volume and **Reduce background noise**.
  - **Sound quality**: **Smoothness** (chunk size, against delay), **Detail**, **Likeness** and **Voice sample** length. The speed picker shows **Custom** once you change these.
  - Threshold, release, detail, likeness, boost and output change while you talk. Smoothness, voice sample and noise reduction restart the voice for a second. **Back to the defaults** undoes everything.

## 1.18.1
- 🎙 **Mynah Live**, a small app with just the live voice: double-click **`Mynah Live.bat`**. It goes live by itself with your last voice and settings (untick **Go live by itself when this app opens** if you'd rather press the button). It doesn't load the big speech model, so it opens faster and leaves more graphics memory, and it closes completely with its window. It shares voices and settings with Mynah.
- 🎁 **Sample voices**: eight ready-made voices to try, American and British, women and men, from soft to deep. Press **🎁 Sample voices** in step 1, or **Add sample voices** in Live mic. New installs get them automatically. They're computer-made (with Kokoro, Apache 2.0), not real people. They work everywhere: SPEAK, the voice changer, merging and live.
- Fix: on some graphics cards the live voice could stay silent without an error, because fast (half-precision) math failed while preparing the voice. It now switches to full precision by itself.

## 1.18.0
- 🎙 Live mic: **🎭 Another voice, live**. Talk, and you come out as one of your Mynah voices while you're still talking. It goes straight from speech to speech: nothing is written down and read out again, so your words, timing and feeling stay. Pick **⚡ Quickest**, **Balanced** or **✨ Best sound**; the panel shows how far behind you it is. Needs an Nvidia graphics card and the Seed-VC add-on (the same one-time install as the voice changer; the first time, it downloads about 1.5 GB more).
  - Silent until it's ready, and silent if something goes wrong: your own voice is never sent by accident.
  - Effects still work on top, and so do mute, hold music and pads.
- 🎙 Live mic: the panel is now three steps: **1 Your real microphone**, **2 How you sound**, **3 Who hears it** (just me, or a call or another app).
  - **Fake microphone** for Google Voice, Discord, Zoom, OBS and games: Mynah finds VB-CABLE, tells you the exact name to pick in the other app, and walks you through Google Voice.
  - **Test the fake mic** checks that sound really comes out of the other end.
  - Warnings for the usual mix-ups: the fake mic picked as your own mic, or Windows playing all its sound into it.
  - Pick which headphones you hear yourself in.
- The old "Accent" option is now **🗣 Re-spoken**: slower, but it can change your accent.
- Fix: the Live mic settings (microphone, output, accent voice) were forgotten after closing the window.
- Fix: ending hold music while using Accent let your own voice through.

## 1.17.2
- 🎭 Voice changer knobs no longer hurt the sound:
  - **🧼 Pure (knobs off)** button: hear the voice changer's result exactly as it came out, then add knobs one at a time.
  - **✨ Clarity** no longer wobbles (it changed brightness every 70 ms, which sounded robotic); it now follows whole phrases, gently. Off by default.
  - **🎯 Voice likeness** can't make the voice muffled any more: a dull target recording (phone, cheap mic) used to cut the highs by up to 9 dB; now at most 2 dB. Gentler overall, default 30%.
  - **Match pitch** keeps the voice's level steadily (it could jump up to 4× before).
  - **🌬 Breath & hiss** default lowered to 30%.

## 1.17.1
- 🎭 Voice changer: fixed a muffled, robotic sound caused by **🌬 Breath & hiss** in 1.17.0. It ran a noise reducer over the words themselves, which smeared the voice. Now it never touches the words: it finds breaths, hiss and silence between words (quiet *and* noise-like), keeps the start and end of every word whole, and turns only those gaps down.
- The click remover is gentler, so it no longer flattens the peaks of deep voices.

## 1.17.0
- 🎭 Voice changer: fixes for a crushed, "clipping" sound and breathy noise:
  - **Safe loudness:** bringing the new voice up to level could push its peaks far into the limiter, which sounds crushed, like clipping. Now Mynah stops short of the loudness target instead of crushing the peaks (at most 4 dB of limiting), and automatic boosts are capped.
  - **Click removal:** isolated clicks and pops from the voice changer are softened before anything else.
  - **🌬 Breath & hiss** (new knob, default 50%): less hiss in the new voice, and the quiet moments between words, where breaths and hiss live, are turned down smoothly.
  - **✨ Clarity** no longer brightens noise: it only brings back brightness where the original had real sound in that range, not hiss, and its boost is smaller (default 50%).
  - **🔪 Crisp consonants** is now off by default, and when on, it only adds the original's top end on consonants, not breaths or hiss.

## 1.16.0
- 🎭 Voice changer: **🗣 Only where someone talks** (on by default, remembered). Mynah finds the moments where someone is actually talking and changes only those. Music, background noise and sound effects without talking stay exactly as they were, instead of going through the voice changer, which was slower and could turn music into garbled "voice". The status line says how much was changed, e.g. "changed the 3:12 where someone talks, of 10:00". It works best together with 🎵 Keep the background (the talking is found in the voice alone). Untick it to change the whole clip like before. Needs a new CONVERT.

## 1.15.0
- 🎭 Voice changer, faster:
  - **⚡ Speed: Draft (fast) / Final (best)**. Draft uses fewer model steps (Chatterbox 5 instead of 10, Seed-VC at most 10) and one pass, about 2× faster, for trying things out. **▶ Try it** is always quick, and uses your last Final conversion when there is one.
  - **Half-precision** on Nvidia graphics cards (on by default): faster and lighter on graphics memory. If it ever goes wrong, that part is redone at full precision. (Seed-VC already used it.)
  - **🔄 Apply knobs is much quicker** on long clips: the new voice's pitch is worked out once per conversion, not again on every Apply.
  - The voice changer model **loads as soon as you open the 🎭 screen**, so the first CONVERT doesn't wait for it.
  - **Keeping the background** is remembered on disk for your last 10 clips, so converting the same clip again (even another day) skips the separation.
  - **Time left** is shown while converting (after the first few parts).
  - A warning if Mynah is running on the **processor instead of a graphics card**, which is often 10–20× slower.

## 1.14.0
- 🎭 Voice changer: **🎵 Keep the background**. Mynah separates the voice from the music and sound effects (with Demucs), changes only the voice, then puts the music and sounds back at the same balance as before. **🎵 Background level** turns them up or down. The first time, Mynah installs the separator by itself (a minute or two) and downloads its model (about 80 MB). Needs a new CONVERT.
- 🎭 Voice changer: a second model, **🧠 Seed-VC**. It often sounds closer to the new voice, and with **🎤 Singing** on it keeps a song's melody. **⚙ Quality steps** trades speed for quality (30 is a good start). It's a one-time install (double-click **install-seedvc.bat**, or press CONVERT with Seed-VC picked and say yes), about 3 GB, in its own folder so it can't affect the rest of Mynah. The first conversion downloads its models (about 1.5 GB). All the knobs (likeness, clarity, body, pitch matching…) work with both models, and so do picking people and keeping the background.

## 1.13.0
- 🎭 Voice changer: more like the new voice, and clearer:
  - **🎯 Voice likeness** (default 70%): Mynah measures the new voice's own tone colour (from its recording) and reshapes the result to match it. This is often why a conversion still sounded like the original speaker. With several people re-voiced, each gets their own voice's colour.
  - **🔁 Extra pass** (an option, remembered): runs the voice changer twice, so the voice moves further toward the new one. Takes twice as long; needs a new CONVERT.
  - **✨ Clarity** (default 60%): where the new voice went dull or muffled but the original was clear, its brightness is brought back, following the original moment to moment (an "s" is bright, an "m" isn't) but in the new voice's colour, so it doesn't pull back toward the original.
  - **🔪 Crisp consonants** (default 15%): a little of the original's very top end (s, t, f, k) for crispness. Keep it low if the result still sounds like the original.
  - All of these work with 🔄 Apply knobs and ▶ Try it (no new CONVERT), except the extra pass.

## 1.12.1
- 🎭 Voice changer: fixes for a "mousey" (small, cartoonish) voice:
  - The pitch is measured much more carefully. Real speech often fooled the old measurement into reading a voice an octave too low, which made Match the natural pitch push it up to 12 semitones too high.
  - **🎯 Match amount** (default 75%): how far the voice is moved toward the new voice's natural pitch. Most of the way usually sounds most natural, and the jump is capped at 9 semitones.
  - **🫁 Body** knob: makes the new voice bigger (+) or smaller (−) without changing its pitch. Turn it up if a voice sounds mousey or thin.
  - The **Pitch** knob now changes only the pitch and keeps the voice's tone (no chipmunk at +, no monster at −).

## 1.12.0
- 🎭 Voice changer: **👥 Voices in this clip**. Press **🔍 Find voices** and Mynah lists each person talking (how long they talk, with a ▶ to hear them). For each person, pick **→ the new voice**, **Keep as is**, or any of your voices, so you can change one person in an interview and leave the other alone, or give everyone their own voice. **People** (Auto, 1–5) fixes the count if Mynah guesses wrong. Untouched people keep their original sound, and the changed parts are matched to the clip's loudness and blended in smoothly. Without Find voices, everyone is changed as before. Batch convert changes everyone.
- Fix: **🎯 Match the natural pitch** garbled the voice and added noise, because the clip was pitch-shifted *before* the voice changer with a shifter that also moved the voice's tone. Now the clip goes in untouched, and the *new* voice is moved afterwards with a pitch shifter that keeps its tone (pitch-synchronous). Only the pitch that's still missing is moved, since the voice changer often gets part of the way. Intonation matching works the same way.
- Matching the pitch and intonation no longer needs a new CONVERT: turn them on or off and press 🔄 Apply knobs or ▶ Try it.

## 1.11.1
- **■ Stop sound** in the Voice changer and Merge screens (top right), and **■ Stop** next to ▶ Play in the voice changer's results. You no longer have to go back to the main screen to stop the sound that plays after a conversion.

## 1.11.0
- 🎭 Voice changer:
  - **🗣 Match the voice's intonation** (an on/off option, remembered): makes the pitch move as much as the new voice's does, livelier or flatter, so a monotone speaker re-voiced as an animated voice sounds animated too. It works with 🎯 Match the natural pitch.
  - **🔁 Before / after**: after CONVERT, plays the first seconds of the original, then the same seconds in the new voice, at the same loudness.
  - **📚 Batch convert…**: pick many clips and they're all re-voiced with the same voice and knobs, one after another, into your outputs folder (✖ Stop batch stops after the current clip).
- 🔍 **Voice quality check**: when you make a voice, Mynah rates the clip (★ to ★★★★★: how much talking, background noise, music behind the voice, distortion, muffled sound) and gives tips if it could be better. There's an on/off option under "Choose a voice", and a 🔍 button to check any voice.
- Sound board: **⌨ Hotkeys in other apps** (Ctrl+Alt+1–0 plays pads, R random pad, S auto-play, L live, M mute, H hold music; on/off switch) and **🔇 Mute** for the live mic.

## 1.10.2
- 🎭 Voice changer: **🎯 Match the voice's natural pitch** (on by default). Mynah measures the speaker's usual pitch in your clip and the new voice's usual pitch (from its reference clip), then moves the speech to that pitch *before* changing the voice. A man's clip re-voiced as a woman's voice (or the other way round) now sounds like that person, not like them speaking at someone else's pitch. The **Pitch** knob still fine-tunes on top. After converting, the status line shows what it did, e.g. "pitch matched: 110 Hz → 205 Hz (+10.9 semitones)". Turning it on or off needs a new CONVERT. Your choice is remembered.

## 1.10.1
- Live mic: effect buttons right in the live panel (Robot, Demon, Monster, Orc, Goblin, Giant, Chipmunk, Alien, Ghost, Cyborg, Walkie-talkie, Radio, Phone, Megaphone, Cave, Retro). If the live voice has no effect, the panel says so (you sounded just like yourself).
- **🎧 Hear what they hear**: records 4 seconds of exactly what goes out and plays it back. While you talk your own head carries your real voice, which hides the effect, so this is the way to check.
- Live voices sound more like the presets: **Growl** (an octave below) now works live, and **Body** (bigger or smaller) is imitated live.

## 1.10.0
- New top bar: **🔊 Speak**, **🧬 Merge voices**, **🎭 Voice changer**, **🎛 Sound board** and **🎙 Live mic** are big buttons along the top, always one click away. The one you're on is highlighted. (Merge and Voice changer moved there from the voice row.)
- 🎛 **Sound board** (opens in its own window): grunts, laughs, yells, screams, moans and 36 sounds in all, with your Mynah voices or a built-in synth voice. It's the same Sound board as the AI Coding Manager's:
  - Two voice decks with ▶ auto-play and random effects, Layer A + B, characters, emotions and age.
  - A real voice changer (pitch, body size, speed, whisper, growl, rasp, bend, shake) and effects (35 presets: orc, ghost, robot, walkie-talkie, cave…).
  - Enhance (clean up, de-ess, EQ, warmth, punch, even loudness, match a reference), Re-voice with your voices, your own recordings and recorded sessions.
  - Save takes as WAV, or whole sound packs, in **outputs\Sound board**.
- 🎙 **Live mic**: talk through the effects live. Use it as a microphone in other apps (with the free VB-CABLE), with hold music, pads into the mic, and accents (re-speak yourself in another voice).
- The voice server serves the Sound board page (`/board/`) and saves its sounds (`/api/sfx/save`, `/api/sfx/open`).

## 1.9.1
- The voice changer is now available to other apps through the voice server (`/api/convert`). The AI Coding Manager's Sound board uses it to turn recorded or synthesized grunts, laughs, yells and lines into your cloned voices. Short sounds only (up to 30 seconds).

## 1.9.0
- 👥 Pick the person in a conversation. Mynah now works out who is talking when (using Chatterbox's speaker model), so a podcast, interview or video with several people no longer gets boiled down to whoever has the best mic.
  - **Combine clean parts**: under each source with more than one person there's a **Use** menu (Person 1, Person 2, … or Everyone, with how long each one talks) and a ▶ to hear a sample. Changing it re-picks the parts instantly. Each part in the list says which person it's from.
  - **People** menu (Auto, 1–5) under each source, in case Mynah guesses the number of people wrong.
  - Dropping (or browsing) a single file with more than one person talking in the main window now opens this screen, so you can pick who the voice should be.
- Fix: in Combine clean parts, a person with a quieter or lower-quality mic was skipped as "someone else". The "Skip parts that sound like someone else" option is replaced by the person picker.

## 1.8.0
- 🎛 Knobs on the voice changer, to play with how it comes out:
  - **Pitch** (−12 to +12), **Tone** (deeper ↔ brighter), **Voice strength** (lower mixes some of the original voice back in) and **Volume**.
  - **Effect** (Podcast, Radio, Phone, Megaphone, Deep voice, Big room, Robot) and **Enhance**.
  - **↺ Reset knobs**.
- **▶ Try it** plays a few seconds with the current knobs. Only the first try waits for the voice changer; after that each try is quick.
- **🔄 Apply knobs**: after CONVERT, turn the knobs and apply them to the saved file in about a second, without converting again. It replaces the file instead of making new copies.

## 1.7.1
- Fix: the voice changer came out too loud and crackly on loud bits. It used to push everything to YouTube level and squash peaks by bending the waveform, which distorts. Now it:
  - aims for a comfortable speaking level (-16 LUFS) with "Even loudness" on, or matches the clip's own level with it off,
  - uses a smooth limiter that turns the volume down a few milliseconds before a peak instead of clipping it,
  - keeps peaks 2 dB under full scale so MP3 and video sound can't clip on playback.
- New 🔊 Volume slider on the voice changer (-12 to +6 dB).
- Speech made with SPEAK and for other apps uses the same smooth limiter, so loud words don't crackle there either.

## 1.7.0
- 🎭 Voice changer: take a video or audio clip and make the speech in it sound like one of your voices (merged voices too). The words, timing and feeling stay the same, so videos stay in sync. Save the result as a video (MP4 with the new voice) or as audio only (MP3 or WAV). Open it from the 🎭 Voice changer button next to Merge, then drop a clip or click Browse. Works whichever engine is picked. The first time, it downloads about 1 GB.
- Long clips are cut at pauses into short pieces, so they fit in memory. You can stop partway.
- Options: clean up background noise first, and even (YouTube) loudness.

## 1.6.0
- 🧬 Merge is now a screen inside Mynah instead of a separate window (← Back or Esc returns). It has two tabs:
  - **Blend voices**: sliders per voice with a ▶ to hear each one, plus new options: pick which voice sets the rhythm and texture, and choose whether to blend the sound (tone), the way they talk (accent, delivery), or both. Also Even out, Surprise me, Clear, a style for the preview, ↻ Play again, and "Edit a merged voice" to load and change one you saved.
  - **Combine clean parts** (new): add videos, recordings or saved voices, set how much comes from each, and Mynah finds the cleanest bits of each (skipping other speakers, music and silence) and joins them into ONE voice. Listen to each part, untick or reorder them (the top ones count most), preview, then save. Dropping files on this screen adds them as sources.
- 🎬 Make a voice from a video: drop or pick an mp4, mov, mkv, webm, avi, wmv, flv, m4v, mpg, ts or 3gp file and Mynah takes the sound out of it. Only the sound is kept in the voice's folder, not a copy of the video. Very long videos: the first 30 minutes are used to find the clearest part.
- Audio files that wouldn't open on some PCs (m4a, aac, wma) now open too.
- Mynah installs its own copy of ffmpeg for this (it sets this up automatically the next time you start it).

## 1.5.5
- More natural reading through the voice server (AI Coding Manager, Stick Explainer, 3D Explainer, Shelf Reader):
  - Numbers, money, percentages, times, dates, years, fractions and units are read the way people say them. For example, "$3.50" is read as "three dollars and fifty cents", "10:30 pm" as "ten thirty PM", "the 1990s" as "the nineteen nineties" and "9/10" as "nine out of ten".
  - Abbreviations like e.g., i.e., Dr. and vs. are read in full, and emojis and stray symbols are skipped.
  - The uneven silence the voice model leaves around each sentence is trimmed. Pauses now follow the punctuation: short after a comma, longer after a full stop or question, longest after "…".
  - Every clip is set to the same loudness, so one sentence isn't quieter than the next.

## 1.5.4
- Fix: Chatterbox Turbo sometimes repeated a line ("restarted" it) a few times. Turbo now gets one sentence (or a short group) at a time, and Mynah checks each result: if it's much longer than the words could take, Turbo looped, so it tries again more strictly; if it still runs long, the repeat is cut off with a short fade.

## 1.5.3
- Fix: Mynah couldn't start with the Chatterbox Turbo engine (a line of code that newer Python accepts, but the Python 3.11 Mynah uses doesn't). Every file is now checked against Python 3.11.

## 1.5.2
- The background voice server (used by other apps) now answers straight away while it loads, and says what it's doing ("Downloading Chatterbox Turbo (first time only, about 2 GB)…"). Before, apps could only wait.
- If the chosen engine can't load, the server reports why and falls back to Chatterbox, so your voices keep working (it used to just close). Details stay in log-server.txt.
- Chatterbox Turbo is downloaded by Mynah itself (no Hugging Face account needed), with a fallback for networks that block Hugging Face's newer download method.

## 1.5.1
- Other apps can now see and switch Mynah's voice engine (the Local AI Coding Manager has it in Settings → Voice). Your choice is remembered in the window too.
- With Chatterbox Turbo, written actions from other apps like *laughs*, (sighs) or *clears throat* become real sounds.
- The voice server reports which sound tags work, so apps only use them with Turbo.

## 1.5.0
- ⚙️ Engine picker: Chatterbox, Chatterbox Turbo (faster) and Qwen3-TTS (newest; one-time extra install with install-qwen.bat).
- 😄 Sound tags with Chatterbox Turbo: [laugh] [chuckle] [sigh] [gasp] [cough] [groan] [sniff] [shush] [clear throat]. Use the "Add sound" menu. Other engines skip them.
- 🧬 Merge voices: blend 2+ voices with sliders, preview, save as a new voice (Chatterbox engines).
- 🗣 Pronunciations: fix words that come out wrong; applied to every voice and engine.
- 📝 Subtitles: tick "Subtitles" to save a matching .srt file next to the audio.
- 📝 Optional voice transcripts make Qwen3-TTS sound more like the person.
- Mynah remembers your engine, theme and subtitle choice. The background voice server uses the engine you picked last.

## 1.4.0
- 🎤 Other apps can now **listen** too: speech-to-text on this PC (Whisper), used by the Local AI Coding Manager's voice chat. The speech model downloads once, the first time it's used (about 1.6 GB on a graphics card, much smaller on the processor).
- Faster first words: apps can get a voice ready ahead of time.
- MP3 output for other apps (smaller files when saving chat replies).
- Memory controls for other apps: free Mynah's graphics memory when a big AI model needs it (it loads again when next needed), or run Mynah on the processor instead.
- If the graphics card is full when Mynah loads, it now falls back to the processor instead of failing.
- "Mynah voice server.bat" can be started with --cpu.

## 1.3.0
- 🔌 Other apps can now speak with your voices. While Mynah is open, apps on this PC (like the Local AI Coding Manager, which can read its chat replies aloud) can use your saved voices. Nothing is reachable from the internet or from websites.
- New "Mynah voice server.bat" starts just the voice engine with no window. Opening Mynah takes over from it, so the engine is only loaded once.
- The window and other apps take turns on the voice engine, so they never get in each other's way.

## 1.2.0
- 🎨 New modern window: rounded cards, cleaner layout, Light / Dark / System theme.
- 📥 Drag and drop: drop audio files anywhere on the window to make a voice, or a .txt / .srt file to load text.
- ✎ Every line now has its own ▶ ↻ ✎ buttons in "Fix a line".
- Speed and pitch show their values; style and file type are one-click buttons.
- Safety net: if the new window can't start on your PC, Mynah opens the classic window instead.

## 1.1.1
- Fix: the window didn't open in 1.1.0 (a button setting crashed on startup).
- If Mynah ever fails to start, it now shows the error instead of closing silently, and writes the details to log.txt.
- New "Mynah (show errors).bat" starts Mynah with a window that shows any errors.
- Fix: install the exact Chatterbox version (0.1.7) with its matching libraries.

## 1.1.0
- 🧹 Clean up background noise in new voices (on by default).
- 🎯 Long recordings (videos, podcasts) are fine: Mynah picks the clearest 18 seconds of the main speaker.
- ✨ Enhance: clearer, fuller sound (uses the AI enhancer if you ran install-enhance.bat).
- 📺 YouTube loudness: every file comes out at an even, YouTube-ready volume without distortion.
- 🎛 Sound effects: Podcast, Radio, Phone, Megaphone, Deep voice, Big room, Robot.
- Speed and pitch sliders.
- ✎ Fix a line: replay, redo or reword a single line without redoing the whole thing.
- "Apply to last result" changes the sound without making the voice again.

## 1.0.0
- First release: clone a voice from audio files or your mic, type text, press SPEAK.
- Speaking styles (Normal, Calm, Expressive, Very dramatic).
- Conversations with several voices using [Name] tags.
- Save as MP3 or WAV.
- Built-in updates from GitHub.
