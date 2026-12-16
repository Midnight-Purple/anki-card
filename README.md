# anki-card

**Select text in any app, press `Super+A`, and get an Anki card: translation, highlighted key expression, notes and native-sounding audio.**

[🇧🇷 Leia em português](README.pt-BR.md)

Spaced repetition works, but copying sentences into Anki by hand kills the habit. anki-card turns it into one keystroke while you read: in the browser (ElevenReader, Kindle Cloud Reader, Google Play Books, any web page), a PDF viewer, an e-book app, anywhere you can select text.

Works with **any language pair**: Spanish → Portuguese, Japanese → English, German → French...

## What happens when you press the hotkey

1. anki-card grabs the text you selected (no `Ctrl+C` needed) and the title of the window, usually the book's name.
2. Claude translates it **in context**, picks the hardest or most useful expression, and explains it: idioms, grammar, false friends.
3. A small review window opens. Edit anything, listen to the audio, and press **Enter**.
4. The card goes into Anki with audio attached.

```
┌──────────────────────── New Anki card ────────────────────────┐
│ Text (Spanish)  Cuando llegué, ya se habían ido todos y me     │
│                 quedé con un palmo de narices.                 │
│ Focus           me quedé con un palmo de narices               │
│ Translation     When I arrived, everyone had already left      │
│                 and I was left empty-handed.                   │
│ Notes           Idiom: to end up disappointed, with nothing... │
│ Source          El Principito                                  │
│ Audio           [x] Include audio  [▶ Listen]  es-ES-Alvaro    │
│ Deck            Español::Lectura                          [v]  │
│                          [Retranslate] [Cancel] [Save to Anki] │
└────────────────────────────────────────────────────────────────┘
```

**Card front:** the sentence, with the focus expression highlighted, and its audio.
**Card back:** translation, focus, notes and source.

## Requirements

- **Linux** with X11 (XFCE, GNOME, KDE, Cinnamon, MATE…). Wayland works too, but without the book title.
- **Anki** with the **[AnkiConnect](https://ankiweb.net/shared/info/2055492159)** add-on. In Anki: *Tools → Add-ons → Get Add-ons…*, enter code `2055492159`, then restart Anki.
- **A translator**, either one of:
  - **[Claude Code](https://claude.com/claude-code)** (`claude` command), which uses your Claude subscription. No API key needed.
  - An **Anthropic API key** in `ANTHROPIC_API_KEY`.
- Python 3 with GTK 3 bindings, plus `xclip` and `xprop`. The installer tells you what's missing.

The audio is generated with [edge-tts](https://github.com/rany2/edge-tts) (Microsoft neural voices, free, no key). The text to be spoken is sent to Microsoft's speech service.

## Install

```bash
git clone https://github.com/Midnight-Purple/anki-card.git
cd anki-card
./install.sh
```

The installer:
- installs anki-card for your user only (no `sudo`) into `~/.local/share/anki-card`;
- creates a private Python environment with `edge-tts` and `anthropic`;
- asks which language you're learning, which language to translate into, and which deck to use;
- binds **Super+A** on XFCE and GNOME. On other desktops, add a shortcut that runs `~/.local/bin/anki-card`.

To remove it: `./uninstall.sh`. Your cards and your config stay.

## Shortcuts in the review window

| Key | Action |
|---|---|
| `Enter` | Save to Anki |
| `Shift+Enter` | New line |
| `Ctrl+R` | Translate again (after editing the text) |
| `Ctrl+O` | Listen to the audio |
| `Esc` | Cancel |

If Anki is closed, anki-card opens it. Duplicate cards are refused.

## Configuration

`~/.config/anki-card/config.json`. Every key is optional; see [`config.example.json`](config.example.json).

| Key | Default | What it does |
|---|---|---|
| `source_language` | `"auto"` | The language you're reading, e.g. `"Spanish"`. It also picks the voice. |
| `target_language` | `"English"` | The language of the translation and notes, e.g. `"Brazilian Portuguese"`. |
| `deck` | `"Reading"` | Default deck. Remembers the last one you used. |
| `backend` | `"auto"` | `"claude-cli"`, `"api"`, or `"auto"` (Claude Code if installed, else the API). |
| `claude_cli_model` | `"haiku"` | Model used through Claude Code. |
| `api_model` | `"claude-haiku-5-5"` | Model used through the API. |
| `audio` | `true` | Attach audio by default. |
| `voice` | `""` | An edge-tts voice, e.g. `"es-MX-DaliaNeural"`. Empty: picked from `source_language`. List them with `~/.local/share/anki-card/venv/bin/edge-tts --list-voices`. |
| `note_type` | `"anki-card"` | Anki note type. Created on first use. |
| `field_names` | English names | Rename the note fields, for example to use a note type you already have. |
| `tags` | `["anki-card"]` | Tags added to each note. |
| `ui_language` | `"auto"` | `"en"` or `"pt"`. `auto` follows your system language. |

Haiku is the default because it answers in a couple of seconds and costs a fraction of a cent per card. If you want richer notes, switch to a bigger model such as `"sonnet"` or `"claude-sonnet-5-5"`.

## Tips

- **Want audio on cards made some other way?** The [HyperTTS](https://ankiweb.net/shared/info/111623432) add-on can batch-generate it inside Anki.
- **Select a whole sentence**, not just a word. Claude uses the context, and you remember words better in context. Triple-click usually selects a paragraph.
- The cards use Anki's night mode automatically.

## How it works

One Python file, [`anki_card.py`](anki_card.py), with a GTK 3 window. It reads the X11/Wayland primary selection, calls Claude, either `claude -p` with no tools or the Anthropic SDK with structured JSON output, generates an MP3 with edge-tts, and talks to Anki through AnkiConnect on `127.0.0.1:8765`.

## License

[MIT](LICENSE)
