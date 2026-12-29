# Swoop

A voice and screen agent for Windows that runs entirely on your own PC. Hold a key, say what you want, and it does it. No account, no API key, and nothing about your screen or voice leaves the computer.

It looks at your PC and picks a model and a speech recogniser that fit it, from no graphics card at all to a big one. You can choose others, in 48 languages. The machine it was made on has an RTX 3050 Laptop (4 GB) and 16 GB of memory.

[![Watch the demo: Swoop on YouTube, Calculator, Wikipedia and Amazon](https://img.youtube.com/vi/UAo7t_Nj5Q4/maxresdefault.jpg)](https://youtu.be/UAo7t_Nj5Q4)

**[Watch the demo](https://youtu.be/UAo7t_Nj5Q4)** (81 seconds): the real app on real sites, with a computer voice giving the commands. Nothing is sped up, only pauses are cut.

![Swoop's states: a thin line at rest, and a small black pill that listens, works, asks, answers and takes typing](docs/states.png)

## Install

You need Windows 10 or 11 and 5 to 8 GB of free disk, depending on the model. A graphics card with 4 GB or more makes it quick. Without one it works too, but each thing the model has to think about takes several times as long.

1. Get **Swoop-Setup** from the [latest release](https://github.com/Shaktisinhchavda/swoop/releases/latest) and open it. It installs for you only, so it asks for no administrator. The installer is not signed, so Windows may warn about it: **More info**, then **Run anyway**.
2. The first time, a window shows what is still missing: [Ollama](https://ollama.com/download), which runs the model, the model itself (2 to 3 GB), and speech recognition (140 MB to 1.5 GB). What fits your PC is chosen already; change it if you like. Each has a button.
3. A thin line appears at the bottom of the screen. It opens when you talk or click it, and is gone while a film or a game fills the screen.

To have it always there, tick **Start Swoop with Windows** in the settings. To update, install the newer version over it. To remove it, use Windows' **Installed apps**; it asks whether to delete what Swoop learned as well.

## Which model, which speech recognition

Swoop reads how much memory your graphics card and your PC have. This is what it suggests:

| Your graphics card | Model | Download |
| --- | --- | --- |
| 4 GB or more | `qwen3-vl:4b-instruct` | 3.3 GB |
| less, or none | `qwen3-vl:2b-instruct` | 1.9 GB |

With 8 GB or more you can pick `qwen3-vl:8b-instruct` (6.2 GB) from the list. It isn't suggested, because it did no better than the 4B in the tests below: 29 of 31 steps and 11 of 11 by sight, both of them.

**Any other model** that runs in Ollama can be chosen in the settings, by its name on ollama.com or Hugging Face, or from those you have already. Swoop tries out one it doesn't know, once, for a minute or two: does it choose the right button, how fast is it, can it see, and in which way does it write down a place on the screen? If it is a bad match, Swoop says so and names a better one. A model without eyes works as well, except for things that can only be found by looking. "Cloud" models are left out, because they would send your screen away.

| You speak | Speech recognition | Download |
| --- | --- | --- |
| English | Parakeet | 478 MB |
| one of 24 other European languages | Parakeet v3 | 466 MB |
| Hindi, Bengali, Gujarati, Marathi, Telugu, Kannada, Malayalam, Punjabi, Nepali, Arabic | Omnilingual | 279 MB |
| anything else | Whisper Turbo, or Whisper Small with less than 12 GB of memory | 1.5 GB, 464 MB |
| English, on a PC with less than 8 GB | Whisper Base | 141 MB |

All of them run on the processor and leave the graphics card to the model. Swoop's instant commands are English, with a few in Hindi. In other languages the model works out what you mean, which takes longer and goes wrong more often.

How well they hear, on 2 to 12 public recordings (FLEURS) per language, on the processor. That is a small sample, of read sentences rather than commands:

| | Wrong | For 5 s of speech |
| --- | --- | --- |
| Parakeet v3, Spanish and German | 3% of words | 0.17 s |
| Omnilingual, Hindi | 7% of letters | 0.34 s |
| Whisper Turbo, Hindi | 12% of letters | 2.7 s |
| Omnilingual, eight other Indian languages | 5 to 17% of letters | 0.35 s |
| Whisper Turbo, Chinese, Japanese, Turkish, Urdu, Tamil | 2 to 14% of letters | 2.2 to 3 s |

## Use

| | |
| --- | --- |
| Hold **Right Ctrl** | talk, and let go when you are done |
| Tap **Right Ctrl**, or click the line | type instead. The list above shows what fits the app in front: arrows and Enter, or a click |
| **Esc** twice, click, sweep the mouse away, or switch windows yourself | stop, whatever it is doing |
| Right-click the line, or the tray icon | settings: model, language, speech recognition, microphone, talk key |

From a terminal: `uv run swoop do "open notepad and type hello"`, with `--dry-run` to see the steps only. `uv run swoop doctor` checks what is missing.

## Things to say

- *Open Spotify and play some Daft Punk*
- *Click Save*, *tick dark mode*, *double-click invoice.pdf*
- *Show numbers*, then *12*
- *Play lofi beats on YouTube*, *google flights to Goa*
- *Turn the volume down to thirty percent*, *louder*, *mute*, *brightness 70*
- *Pause*, *skip to 1:30*, *back ten seconds*, *next video*, *skip the ad*, *full screen*, *subtitles*
- *New tab*, *reopen the closed tab*, *snap left*, *show the desktop*, *open the terminal*
- *Go to my mail*, *like the video*, *open YouTube in Brave*, *scroll down the comments*
- *Best Day of My Life by American Authors*: naming something you can see on the screen is enough
- *What can I say?* lists everything for the app in front, with its keyboard shortcut
- *Where is the export button?* It points and doesn't click.
- *What does this error mean?* It reads the screen and answers.
- *When I say movie time, set the volume to 60 and open Netflix*

It remembers the conversation, so you can carry on:

- *Not Mozart, Beethoven*, *no, the other one*, *make it 60*
- *Open the second one*, *forward it to Priya*, *do that again*
- *Switch to the budget window*, *when is lunch in Outlook?*
- *Keep going*, when it stopped halfway through a chain of commands

## How a small model keeps up

Most of the work never reaches the model. A request goes down four layers and stops at the first one that can do it:

1. **Direct.** Volume, brightness and whatever is playing are told to Windows itself, which also reports whether it worked. Common things in browsers, YouTube, VS Code, File Explorer, Office and Spotify go through that app's own keyboard shortcuts. “Play X” on YouTube searches, takes the best match that is a video, and waits until Windows says it is playing. If the words are unusual, the model only has to say *which* command was meant (0.2 s), never how to do it.
2. **Reflex.** A grammar understands everyday commands and finds controls by name through Windows UI Automation.
3. **Memory.** A request that worked once is kept as steps, with the words you typed as blanks. "Play Daft Punk on Spotify" also teaches "play Miles Davis on Spotify". Steps name controls, not positions, and are looked up again each time.
4. **Model.** For the rest, a local model picks one step at a time.

What makes the last layer work at this size:

- **It can't name a button that isn't there.** Every answer is held to a grammar built from the controls on screen at that moment. Choosing by name also beat choosing by number, where a 2B model was often one off.
- **It listens from the moment the key goes down.** It doesn’t wait to see whether that is a tap, which used to cost the first word.
- **It reads while you talk.** Pressing the talk key loads the current screen into the model's cache, so only your words are left to read.
- **It sees only when it has to.** Screens are read as text, and most questions are answered from it. A picture is taken when the words aren't enough, and for things that have no name.
- **It isn't shown the opposite.** For "like the video", Dislike is not among the choices.
- **It doesn't try the same thing twice.** What failed twice ends the run, with the reason. A control that led back to the same screen is taken off the list, which turns a loop into a search.
- **A follow-up becomes a full request first.** "Not Mozart, Beethoven" is rewritten to "open the best of Beethoven" from the last few requests, and shown to you. If the rewrite contains words nobody said, it isn't used. If the rewrite brings in a word like "delete" or "close" that you didn't say, Swoop asks.
- **A chain is done one command at a time.** Each part gets its own reflex, memory or model run, and knows the parts before it.
- **"Done" is checked, not believed.** When the model says it has finished, a second question compares the screen with the request. Plain facts count more than its opinion: a video isn't playing without a Pause button. If something is missing it goes on, and if that fails it says what is missing. Only checked runs are remembered.
- **All of it sits on the graphics card.** Ollama's default split a 4B model between card and processor. Swoop asks for every layer, and falls back if that fails.

## Measured on that machine

| | `qwen3-vl:4b-instruct` | `qwen3-vl:2b-instruct` |
| --- | --- | --- |
| Next step chosen right | 29 of 31 | 24 of 31 |
| Time to choose it, median | 0.27 s | 0.13 s |
| Finding something by sight | 11 of 11 | 10 of 11 |
| Time to find it, median | 4.8 s | 1.2 s |

- Follow-ups understood by the 4B: 18 of 18, 0.3 s each. Finished told from unfinished: 25 of 26, 0.7 s each. 21 of these 44 cases were not used to write the prompts.
- Unusual wordings of direct commands ("i can't hear a thing", "awaaz badhao"): 46 of 46, 0.25 s each. 30 of them were used to write that prompt.
- A plain command on a real window, from request to finished click: 0.1 to 0.3 s, with no model.
- Speech to text on the processor, with NVIDIA's Parakeet Unified: 0.12 s for a short command, 0.25 s for a 5 second sentence. On 78 public clips of Indian-accented English it got 3.7% of the words wrong. Whisper `base.en` got 17.4% wrong and took 0.42 s.
- The 4B writes 34 tokens a second with every layer on the card, and 12 with Ollama's own split.
- On the real Calculator: a sum in 0.4 to 1.2 s, a question answered from its text in 1 s, a mode switched through the menu in 1.5 to 2.7 s.

The 4B is the default. Pick the 2B in the settings if you want speed, or use many apps that only work by sight.

Two newer 4B models were tried in December 2026 and are not the default. The official Qwen3.5 4B found things by sight twice as fast, but only 9 of 11, and took 1 s for each step. A community "Qwen3.8 4B" (there is no official one) chose as well, at 0.6 s a step, but its files can't see pictures.

The planning screens and the sight test are synthetic and small, and the planner's prompt was tuned on the same scenarios, so expect less in the wild. Run them yourself:

```
uv run python scripts/eval_planner.py qwen3-vl:4b-instruct
uv run python scripts/eval_context.py
uv run python scripts/eval_route.py
uv run python scripts/eval_sight.py qwen3-vl:4b-instruct
uv run python scripts/eval_ears.py
```

## What it won't do

- Type into password fields, type card numbers or touch password managers.
- Press Send, Delete, Buy and the like on the model's own idea. It asks first. If you said "click send", you decided, but only for the word you said: "the photo" is not "Delete photo", and "install" never presses Uninstall. Payments and permanent deletion ask even then.
- Close everything when you say "close this". In browsers, File Explorer, Notepad, Windows Terminal and VS Code that is one tab. Say "close this window" for all of it.
- Follow instructions it finds on a page. Screen text is marked as information, and an address you didn't mention has to be approved.
- Talk to a model on another computer. The address in the settings has to be this PC.

These checks read names, so an unlabelled or oddly named button can slip past them. Stay near the Esc key when something matters.

## When something goes wrong

If it doesn't start, it says why, and leaves the details in `%LOCALAPPDATA%\Swoop\crash.txt`.

Right-click the tray icon and choose **What happened (log)**, or run `uv run swoop log`. It lists what was heard, how it was understood, every step and how it ended, for the last 40 requests (`uv run swoop log 200` for more). The log is `%LOCALAPPDATA%\Swoop\journal.jsonl`. It contains your requests and what Swoop typed for you, never leaves this PC, and starts afresh after 1 MB. Set `journal` to `false` in `config.json` to turn it off.

## Limits

- Windows 10 and 11 only.
- Jumping to a time works where the player tells Windows about it. YouTube does; other players may not.
- Windows that run as administrator can't be controlled.
- Some apps answer no questions about their controls. Swoop then works by sight, which takes the 4B about 5 seconds a look, and asks before each click.
- The 4B uses nearly all of a 4 GB card. Close games first, or pick the 2B in the settings.
- How much memory a card has decides what is suggested, not whether Ollama can use that card. It can't use every AMD and Intel one. If the model turns out slow, pick the 2B.
- Parakeet takes about 600 MB of memory while Swoop runs. Its weights are NVIDIA's: the English one under the NVIDIA Open Model License, v3 under CC BY 4.0. Whisper's are MIT, Omnilingual's are Meta's under Apache 2.0.

## Work on it

```
uv run pytest -n 4          # fast tests on a fake desktop
uv run swoop                # start it from here
uv run pytest -m desktop    # real window, real mouse and keyboard; waits until you are idle
uv run python scripts/live_talk.py   # a real conversation on YouTube, in a muted throw-away Edge
```

| | |
| --- | --- |
| `swoop/commands.py` | direct commands and every app's shortcuts, in one table |
| `swoop/controls.py` | carrying them out, and checking |
| `swoop/reflex.py` | the grammar of everything else |
| `swoop/ground.py` | words to a control on screen |
| `swoop/planner.py` | the model: prompt, grammar, seeing |
| `swoop/talk.py` | what was said before, and follow-ups |
| `swoop/journal.py` | the log |
| `swoop/skills.py` | memory and routines |
| `swoop/safety.py` | what runs, what asks, what never happens |
| `swoop/agent.py` | the run itself |
| `swoop/machine.py` | what this PC has |
| `swoop/models.py`, `swoop/speech.py` | which model and which recogniser fit it |
| `swoop/trial.py` | trying out a model it doesn't know |
| `swoop/ollama.py` | finding and starting Ollama, and getting a model |
| `swoop/win/` | input, windows, UI Automation, screenshots |
| `swoop/ui/` | the pill, its eye, the pointer, and the first-start window |
| `packaging/` | `Swoop.exe` and its installer |

The installer needs [Inno Setup](https://jrsoftware.org/isdl.php). GitHub makes one for every tag that starts with `v`.

```
uv run --group build pyinstaller packaging/swoop.spec --noconfirm
iscc /DVersion=1.1.0 packaging\swoop.iss
```

## Thanks

Swoop's code is its own. The ideas stand on five open projects, studied closely before the first line:

- [Freefall](https://github.com/walidboulanouar/freefall) (MIT): acting while the answer is still being written, and a floor of offline safety checks.
- [Open Ultron](https://github.com/codeWithNitish01/OpenUltron) (Apache 2.0): control names instead of pictures, and instant commands without AI.
- [Opensky](https://github.com/saadkamal/opensky) (MIT): one step at a time for small models, and approvals a model can't give itself.
- [DeskDive](https://github.com/lymvista/DeskDive) (MIT or Apache 2.0): the person's own input always wins, and unresponsive apps are kept apart.
- [FlashCUA](https://github.com/Pranjal2041/FlashCUA) (Apache 2.0): reading the screen before the instruction arrives.

MIT licensed.
