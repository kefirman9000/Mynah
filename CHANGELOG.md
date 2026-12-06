# Changelog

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
