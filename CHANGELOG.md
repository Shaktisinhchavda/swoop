# Changes

## 1.1.0 (2026-12-29)

For other PCs than the one it was made on.

- Swoop reads the graphics card and the memory, and suggests a model and a speech recogniser that fit.
- Choose any other model in the setup window or the settings: from a list, from those in Ollama already, or by name. It is downloaded there.
- A model Swoop doesn't know is tried out once, to learn how it works and to say so if it is too slow or gets things wrong.
- Choose your language, and one of seven speech recognisers. New: Parakeet v3 for 24 more European languages, Omnilingual for Indian languages and Arabic, and Whisper Turbo.
- The speech download can be interrupted: it goes on where it stopped. Whisper's shows how far it is.
- Models that run on Ollama's servers are refused. They would send the screen off this PC.

## 1.0.1 (2026-12-29)

Found while filming the demo on real sites.

- A spoken "Yes." answers a question. It was thrown away because of its full stop, and so were "Send it." and "Like it.".
- "Go to Wikipedia and search for black holes" searches there and not on Google. The same for Amazon, GitHub, Reddit, YouTube and others.
- "Open the first result" finds it on shops, code sites and other search pages. It used to pick a menu there.
- "Send it" means the button on the screen, and no longer something said earlier.
- "Buy it" only ever takes a plain Buy button, and asks. Without one it says so and tries nothing else.

## 1.0.0 (2026-12-29)

The first release.

- Hold a key and talk, or tap it and type. Everything runs on this PC: Parakeet for speech, Qwen3-VL for what needs thought.
- Volume, brightness, media and app shortcuts go straight to Windows and the app in front. Most commands need no model.
- Remembers the conversation, does chains of commands, and learns what worked.
- Checks its own work before it says that something is done.
- Asks before it sends, deletes, buys or closes what nobody named, and stops when you take over.
- A normal Windows app: one installer, no Python or terminal needed, an entry in Installed apps, and a first-start window that gets the model.
- It can start with Windows, and keeps a log of what was heard and done that never leaves the PC.
