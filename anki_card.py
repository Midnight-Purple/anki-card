#!/usr/bin/env python3
"""anki-card — select text anywhere, press a hotkey, get an Anki card.

Reads the current text selection, translates it with Claude into your language,
lets you review it in a small window, and adds it to Anki (via AnkiConnect)
with a highlighted key expression, notes and text-to-speech audio.

Works with any language pair. Configuration: ~/.config/anki-card/config.json
"""
import base64
import hashlib
import json
import locale
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from html import escape

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

__version__ = "1.0.0"

ANKI_URL = "http://127.0.0.1:8765"
CONFIG_DIR = os.path.expanduser("~/.config/anki-card")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
CACHE_DIR = os.path.expanduser("~/.cache/anki-card")
DATA_DIR = os.path.expanduser("~/.local/share/anki-card")

# Hotkeys run without your shell's PATH, so look in the usual user bin dirs too.
HOME_BIN = os.path.expanduser("~/.local/bin")
os.environ["PATH"] = HOME_BIN + os.pathsep + os.environ.get("PATH", "")
EDGE_TTS_BIN = os.path.join(DATA_DIR, "venv", "bin", "edge-tts")

DEFAULT_CONFIG = {
    "source_language": "auto",            # e.g. "Spanish", "Japanese" or "auto"
    "target_language": "English",         # language of the translation and notes
    "deck": "Reading",
    # Translator: "auto" | "claude-cli" | "claude-api" | "gemini-api" | "antigravity"
    "backend": "auto",
    "claude_cli_model": "haiku",          # model alias for the Claude Code CLI
    "claude_api_model": "claude-haiku-5-5",  # model id for the Anthropic API
    "gemini_model": "gemini-3.5-flash-lite",  # model id for the Gemini API
    "antigravity_model": "",              # model for the Antigravity CLI; empty = its default
    # API keys. Hotkeys don't see variables exported in ~/.bashrc, so they can live here.
    "anthropic_api_key": "",
    "gemini_api_key": "",
    "audio": True,
    "voice": "",                          # edge-tts voice; empty = pick from source_language
    "note_type": "anki-card",
    "field_names": {"sentence": "Sentence", "focus": "Focus", "translation": "Translation",
                    "notes": "Notes", "source": "Source", "audio": "Audio"},
    "tags": ["anki-card"],
    "ui_language": "auto",                # "auto" | "en" | "pt"
}

# Default neural voice per source language (edge-tts). Anything else falls back
# to a multilingual voice that can read most languages.
VOICES = {
    "english": "en-US-AriaNeural", "spanish": "es-ES-AlvaroNeural",
    "portuguese": "pt-BR-FranciscaNeural", "brazilian portuguese": "pt-BR-FranciscaNeural",
    "european portuguese": "pt-PT-RaquelNeural", "french": "fr-FR-YvetteNeural",
    "german": "de-DE-TanjaNeural", "italian": "it-IT-IsabellaNeural",
    "dutch": "nl-NL-ColetteNeural", "japanese": "ja-JP-NanamiNeural",
    "korean": "ko-KR-SunHiNeural", "chinese": "zh-CN-XiaoxiaoNeural",
    "mandarin": "zh-CN-XiaoxiaoNeural", "russian": "ru-RU-SvetlanaNeural",
    "arabic": "ar-SA-ZariyahNeural", "turkish": "tr-TR-EmelNeural",
    "polish": "pl-PL-ZofiaNeural", "swedish": "sv-SE-SofieNeural",
    "hindi": "hi-IN-SwaraNeural", "ukrainian": "uk-UA-PolinaNeural",
    "greek": "el-GR-AthinaNeural", "hebrew": "he-IL-HilaNeural",
    # a few native names, so "Español" or "Français" also work
    "español": "es-ES-AlvaroNeural", "espanhol": "es-ES-AlvaroNeural",
    "français": "fr-FR-YvetteNeural", "francês": "fr-FR-YvetteNeural",
    "deutsch": "de-DE-TanjaNeural", "alemão": "de-DE-TanjaNeural",
    "italiano": "it-IT-IsabellaNeural", "inglês": "en-US-AriaNeural",
    "japonês": "ja-JP-NanamiNeural", "日本語": "ja-JP-NanamiNeural",
}
MULTILINGUAL_VOICE = "en-US-AvaMultilingualNeural"

SYSTEM_PROMPT = """You help someone learn {source} by reading books.
You receive a short passage (a word, an expression or a sentence) and sometimes the title of the book or page.
Reply ONLY with a valid JSON object, no markdown:
{{"translation": "...", "focus": "...", "notes": "..."}}
- translation: a natural (not word-for-word) translation into {target}, faithful to the context.
- focus: the single most difficult or most useful word or expression in the passage, copied exactly as it appears in the passage. If the passage is one word, use that word.
- notes: 1 to 3 short sentences written in {target} explaining the focus: idiom, phrasal verb, grammar, register, regional usage. If it is a false friend for a {target} speaker, say so first. No filler."""

JSON_SCHEMA = {
    "type": "object",
    "properties": {"translation": {"type": "string"}, "focus": {"type": "string"},
                   "notes": {"type": "string"}},
    "required": ["translation", "focus", "notes"],
    "additionalProperties": False,
}

CSS = """
.card { font-family: Georgia, serif; font-size: 22px; text-align: center;
        color: #222; background: #fafafa; line-height: 1.5; }
.card.nightMode { color: #eee; background: #1e1e1e; }
.sentence b { color: #c0392b; }
.nightMode .sentence b { color: #ff7b6b; }
.focus { font-size: 18px; margin-top: 8px; }
.translation { font-size: 20px; }
.notes { font-family: sans-serif; font-size: 15px; color: #666; margin-top: 14px;
         text-align: left; max-width: 640px; margin-left: auto; margin-right: auto; }
.source { font-family: sans-serif; font-size: 12px; color: #999; margin-top: 18px; }
"""

UI = {
    "en": {
        "title": "New Anki card", "sentence": "Text", "focus": "Focus",
        "focus_ph": "word/expression highlighted on the card", "translation": "Translation",
        "notes": "Notes", "source": "Source", "audio": "Audio", "deck": "Deck",
        "include_audio": "Include audio", "listen": "▶ Listen", "retranslate": "Retranslate",
        "cancel": "Cancel", "save": "Save to Anki",
        "hint": "Enter saves · Shift+Enter new line · Ctrl+R retranslate · Ctrl+O listen · Esc cancel",
        "nothing": "Nothing selected. Paste the text above and press Ctrl+R.",
        "translating": "Translating with Claude…", "ready": "Done. Review and press Enter.",
        "tr_error": "⚠ Translation failed: {}", "missing": "The text or the translation is empty.",
        "saving": "Saving to Anki…", "not_saved": "⚠ Not saved: {}",
        "duplicate": "this card already exists in Anki.",
        "no_anki": "Anki did not answer. Open Anki (with AnkiConnect) and try again.",
        "no_anki_status": "⚠ Can't reach Anki. Is it open with AnkiConnect installed?",
        "audio_busy": "generating audio…", "audio_ready": "ready · voice {}",
        "audio_fail": "⚠ audio failed: {}", "voice": "voice {}",
        "created": "✅ Card added to “{}”",
        "no_backend": "no translator found: install Claude Code, or put a Gemini or Anthropic API key in ~/.config/anki-card/config.json.",
    },
    "pt": {
        "title": "Novo card do Anki", "sentence": "Texto", "focus": "Foco",
        "focus_ph": "palavra/expressão destacada no card", "translation": "Tradução",
        "notes": "Notas", "source": "Fonte", "audio": "Áudio", "deck": "Baralho",
        "include_audio": "Incluir áudio", "listen": "▶ Ouvir", "retranslate": "Retraduzir",
        "cancel": "Cancelar", "save": "Salvar no Anki",
        "hint": "Enter salva · Shift+Enter quebra linha · Ctrl+R retraduz · Ctrl+O ouve · Esc cancela",
        "nothing": "Nada selecionado. Cole o trecho acima e aperte Ctrl+R.",
        "translating": "Traduzindo com o Claude…", "ready": "Pronto. Revise e aperte Enter.",
        "tr_error": "⚠ Erro na tradução: {}", "missing": "Falta o texto ou a tradução.",
        "saving": "Salvando no Anki…", "not_saved": "⚠ Não salvou: {}",
        "duplicate": "esse card já existe no Anki.",
        "no_anki": "o Anki não respondeu. Abra o Anki (com o AnkiConnect) e tente de novo.",
        "no_anki_status": "⚠ Não consegui falar com o Anki (o AnkiConnect está instalado?)",
        "audio_busy": "gerando áudio…", "audio_ready": "pronto · voz {}",
        "audio_fail": "⚠ áudio falhou: {}", "voice": "voz {}",
        "created": "✅ Card criado em “{}”",
        "no_backend": "nenhum tradutor encontrado: instale o Claude Code ou coloque uma chave da API do Gemini ou da Anthropic em ~/.config/anki-card/config.json.",
    },
}


# ------------------------------------------------------------------ config
def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        with open(CONFIG_FILE) as f:
            user = json.load(f)
    except (OSError, ValueError):
        user = {}
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg


def save_config(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    fd = os.open(CONFIG_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # may hold API keys
    with os.fdopen(fd, "w") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def ui_strings(cfg):
    lang = cfg.get("ui_language", "auto")
    if lang == "auto":
        sys_lang = (os.environ.get("LANG") or locale.getlocale()[0] or "en").lower()
        lang = "pt" if sys_lang.startswith("pt") else "en"
    return UI.get(lang, UI["en"])


def pick_voice(cfg):
    if cfg.get("voice"):
        return cfg["voice"]
    return VOICES.get(str(cfg.get("source_language", "")).strip().lower(), MULTILINGUAL_VOICE)


# --------------------------------------------------------------- desktop
def get_selection():
    """Selected text (X11/Wayland primary selection), falling back to the clipboard."""
    if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-paste"):
        cmds = [["wl-paste", "--primary", "--no-newline"], ["wl-paste", "--no-newline"]]
    else:
        cmds = [["xclip", "-o", "-selection", "primary"], ["xclip", "-o", "-selection", "clipboard"]]
    for cmd in cmds:
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=2).stdout
        except (OSError, subprocess.TimeoutExpired):
            out = ""
        out = re.sub(r"\s+", " ", out).strip()
        if out:
            return out
    return ""


def get_window_title():
    """Title of the focused window (X11), e.g. the browser tab with the book's name."""
    try:
        active = subprocess.run(["xprop", "-root", "_NET_ACTIVE_WINDOW"], capture_output=True,
                                text=True, timeout=2).stdout
        wid = active.split("#")[1].split(",")[0].strip()
        out = subprocess.run(["xprop", "-id", wid, "_NET_WM_NAME"], capture_output=True,
                             text=True, timeout=2).stdout
        m = re.search(r'= "(.*)"', out)
        title = m.group(1) if m else ""
    except (OSError, IndexError, subprocess.TimeoutExpired):
        return ""
    title = re.sub(r"\s+[—–-]\s+(Mozilla Firefox|Google Chrome|Chromium|Brave|Vivaldi|Opera|"
                   r"Microsoft Edge|LibreWolf|Floorp|Zen Browser).*$", "", title)
    # Drop reader-app suffixes such as "Book | ElevenReader" or "Book - Kindle".
    title = re.sub(r"\s*[|·]\s*(Eleven ?Reader|Kindle|Google Play Books|Kobo).*$", "", title, flags=re.I)
    return title.strip(" ★☆\t")


def notify(msg):
    if shutil.which("notify-send"):
        subprocess.Popen(["notify-send", "-i", "anki", "Anki", msg])


# ------------------------------------------------------------------- audio
def make_audio(text, voice):
    """Synthesize text with edge-tts (cached by text+voice). Returns the MP3 path."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    key = hashlib.sha1(f"{voice}|{text}".encode()).hexdigest()[:16]
    path = os.path.join(CACHE_DIR, f"anki-card-{key}.mp3")
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    exe = EDGE_TTS_BIN if os.path.exists(EDGE_TTS_BIN) else (shutil.which("edge-tts") or "edge-tts")
    r = subprocess.run([exe, "--voice", voice, "--text", text, "--write-media", path],
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0 or not os.path.exists(path):
        raise RuntimeError((r.stderr or "edge-tts failed").strip()[-300:])
    return path


def play(path):
    for cmd in (["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path],
                ["mpv", "--no-video", "--really-quiet", path], ["paplay", path]):
        if shutil.which(cmd[0]):
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
            return


# -------------------------------------------------------------------- Anki
def anki(action, **params):
    body = json.dumps({"action": action, "version": 6, "params": params}).encode()
    req = urllib.request.Request(ANKI_URL, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        resp = json.load(r)
    if resp.get("error"):
        raise RuntimeError(resp["error"])
    return resp.get("result")


def anki_ready():
    try:
        anki("version")
        return True
    except Exception:  # noqa: BLE001
        return False


def launch_anki():
    if shutil.which("anki"):
        cmd = ["anki"]
    elif shutil.which("flatpak") and subprocess.run(
            ["flatpak", "info", "net.ankiweb.Anki"], capture_output=True).returncode == 0:
        cmd = ["flatpak", "run", "net.ankiweb.Anki"]
    else:
        return False
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    return True


def ensure_anki_running(timeout=40):
    if anki_ready():
        return True
    if not launch_anki():
        return False
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(1)
        if anki_ready():
            return True
    return False


def templates(fn):
    front = f'<div class="sentence">{{{{{fn["sentence"]}}}}}</div>{{{{{fn["audio"]}}}}}'
    back = (
        '{{FrontSide}}<hr id="answer">'
        f'<div class="translation">{{{{{fn["translation"]}}}}}</div>'
        f'{{{{#{fn["focus"]}}}}}<div class="focus">🔎 <b>{{{{{fn["focus"]}}}}}</b></div>{{{{/{fn["focus"]}}}}}'
        f'{{{{#{fn["notes"]}}}}}<div class="notes">{{{{{fn["notes"]}}}}}</div>{{{{/{fn["notes"]}}}}}'
        f'{{{{#{fn["source"]}}}}}<div class="source">{{{{{fn["source"]}}}}}</div>{{{{/{fn["source"]}}}}}'
    )
    return front, back


def ensure_note_type(cfg):
    name, fn = cfg["note_type"], cfg["field_names"]
    order = [fn[k] for k in ("sentence", "focus", "translation", "notes", "source", "audio")]
    if name not in anki("modelNames"):
        front, back = templates(fn)
        anki("createModel", modelName=name, inOrderFields=order, css=CSS, isCloze=False,
             cardTemplates=[{"Name": "Card 1", "Front": front, "Back": back}])
        return
    have = anki("modelFieldNames", modelName=name)
    for f in order:
        if f not in have:  # older note type: add the missing field (e.g. audio)
            anki("modelFieldAdd", modelName=name, fieldName=f)


# -------------------------------------------------------------- translation
def _parse(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        raise RuntimeError((text or "empty answer").strip()[:300])
    data = json.loads(m.group(0))
    return {k: str(data.get(k, "")).strip() for k in ("translation", "focus", "notes")}


def _user_prompt(text, source):
    return text if not source else f"Book/page: {source}\n\nPassage:\n{text}"


def translate_cli(text, source, cfg, system):
    exe = shutil.which("claude")
    cmd = [exe, "-p", "--model", cfg["claude_cli_model"], "--tools", "", "--strict-mcp-config",
           "--disable-slash-commands", "--no-session-persistence", "--setting-sources", "",
           "--system-prompt", system]
    r = subprocess.run(cmd, input=_user_prompt(text, source), capture_output=True, text=True,
                       timeout=120, cwd=os.path.expanduser("~"))
    if r.returncode != 0 and not r.stdout.strip():
        raise RuntimeError((r.stderr or "claude exited with an error").strip()[:300])
    return _parse(r.stdout)


def translate_api(text, source, cfg, system):
    import anthropic  # installed in the app's venv by install.sh

    try:
        key = cfg.get("anthropic_api_key") or None
        client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
    except TypeError:  # no credentials found
        raise RuntimeError("no Anthropic credentials: set ANTHROPIC_API_KEY (or run `ant auth login`)")
    try:
        resp = client.messages.create(
            model=cfg["claude_api_model"],
            max_tokens=2048,
            system=system,
            messages=[{"role": "user", "content": _user_prompt(text, source)}],
            output_config={"format": {"type": "json_schema", "schema": JSON_SCHEMA}},
        )
    except anthropic.AuthenticationError:
        raise RuntimeError("invalid Anthropic API key")
    except anthropic.RateLimitError:
        raise RuntimeError("rate limited by the Anthropic API, try again in a moment")
    except anthropic.APIStatusError as e:
        raise RuntimeError(f"Anthropic API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        raise RuntimeError("could not reach the Anthropic API (network?)")
    except TypeError:  # no credentials found when sending
        raise RuntimeError("no Anthropic credentials: put \"anthropic_api_key\" in ~/.config/anki-card/config.json")
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined to translate this passage")
    return _parse(next((b.text for b in resp.content if b.type == "text"), ""))


def translate_gemini(text, source, cfg, system):
    from google import genai  # installed in the app's venv by install.sh
    from google.genai import errors

    key = cfg.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not key:
        raise RuntimeError("no Gemini API key: get a free one at https://aistudio.google.com/apikey "
                           "and put it in \"gemini_api_key\" in ~/.config/anki-card/config.json")
    client = genai.Client(api_key=key)
    try:
        interaction = client.interactions.create(
            model=cfg["gemini_model"],
            system_instruction=system,
            input=_user_prompt(text, source),
            response_format={"type": "text", "mime_type": "application/json", "schema": JSON_SCHEMA},
            store=False,
        )
    except (errors.APIError, Exception) as e:  # noqa: BLE001
        msg = str(e)
        if "API key not valid" in msg or "API_KEY_INVALID" in msg:
            msg = "invalid Gemini API key"
        raise RuntimeError(f"Gemini: {msg[:200]}")
    return _parse(interaction.output_text)


def translate_antigravity(text, source, cfg, system):
    """Experimental: Google's Antigravity CLI (`agy`) in print mode, using its own login."""
    exe = shutil.which("agy")
    cmd = [exe, "--sandbox", "--disable-slash-commands", "--output-format", "json",
           "--json-schema", json.dumps(JSON_SCHEMA), "--print-timeout", "90s"]
    if cfg.get("antigravity_model"):
        cmd += ["--model", cfg["antigravity_model"]]
    cmd += ["-p", f"{system}\n\n{_user_prompt(text, source)}"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL,
                       cwd=CACHE_DIR if os.path.isdir(CACHE_DIR) else os.path.expanduser("~"))
    try:
        out = json.loads(r.stdout)
    except ValueError:
        raise RuntimeError((r.stderr or r.stdout or "agy returned nothing").strip()[:300])
    if out.get("status") != "SUCCESS":
        raise RuntimeError(f"agy: {out.get('status')} {out.get('error', '')}"[:300])
    data = out.get("structured_output")
    if isinstance(data, dict):
        return {k: str(data.get(k, "")).strip() for k in ("translation", "focus", "notes")}
    return _parse(out.get("response", ""))


BACKENDS = {"claude-cli": translate_cli, "claude-api": translate_api, "api": translate_api,
            "gemini-api": translate_gemini, "antigravity": translate_antigravity}


def pick_backend(cfg):
    """auto: Claude Code if installed, else whichever API key is configured.
    Antigravity is never picked automatically (see the README)."""
    backend = cfg.get("backend", "auto")
    if backend != "auto":
        return backend
    if shutil.which("claude"):
        return "claude-cli"
    if cfg.get("anthropic_api_key") or os.environ.get("ANTHROPIC_API_KEY"):
        return "claude-api"
    if cfg.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return "gemini-api"
    return ""


def translate(text, source, cfg, ui):
    system = SYSTEM_PROMPT.format(
        source="a foreign language" if cfg["source_language"] == "auto" else cfg["source_language"],
        target=cfg["target_language"])
    fn = BACKENDS.get(pick_backend(cfg))
    if not fn:
        raise RuntimeError(ui["no_backend"])
    return fn(text, source, cfg, system)


def highlight(sentence, focus):
    html = escape(sentence)
    if focus:
        pat = re.compile(re.escape(escape(focus)), re.I)
        html = pat.sub(lambda m: f"<b>{m.group(0)}</b>", html, count=1)
    return html


def nl2br(text):
    return escape(text).replace("\n", "<br>")


# ------------------------------------------------------------------ window
class CardWindow(Gtk.Window):
    def __init__(self, text, source, cfg):
        self.cfg, self.ui = cfg, ui_strings(cfg)
        self.voice = pick_voice(cfg)
        super().__init__(title=self.ui["title"])
        self.saving = False
        self.audio_path = self.audio_text = None
        self.set_default_size(620, -1)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_keep_above(True)
        self.set_icon_name("anki")
        self.set_border_width(14)
        self.connect("key-press-event", self.on_key)
        self.connect("destroy", Gtk.main_quit)
        ui = self.ui

        grid = Gtk.Grid(row_spacing=8, column_spacing=10)
        self.add(grid)

        self.sentence = self._textview(text, height=70)
        self.focus = Gtk.Entry(placeholder_text=ui["focus_ph"])
        self.translation = self._textview("", height=60)
        self.notes = self._textview("", height=70)
        self.source = Gtk.Entry(text=source)
        self.deck = Gtk.ComboBoxText.new_with_entry()
        self.deck.get_child().set_text(cfg["deck"])

        audio_box = Gtk.Box(spacing=8)
        self.audio_chk = Gtk.CheckButton(label=ui["include_audio"], active=cfg["audio"])
        self.play_btn = Gtk.Button(label=ui["listen"], tooltip_text="Ctrl+O", sensitive=False)
        self.play_btn.connect("clicked", lambda *_: self.play_audio())
        self.audio_lbl = Gtk.Label(label=ui["voice"].format(self.voice), xalign=0)
        self.audio_lbl.get_style_context().add_class("dim-label")
        for w in (self.audio_chk, self.play_btn, self.audio_lbl):
            audio_box.pack_start(w, False, False, 0)

        src = cfg["source_language"]
        rows = [(ui["sentence"] + ("" if src == "auto" else f" ({src})"), self.sentence),
                (ui["focus"], self.focus), (ui["translation"], self.translation),
                (ui["notes"], self.notes), (ui["source"], self.source),
                (ui["audio"], audio_box), (ui["deck"], self.deck)]
        for i, (label, widget) in enumerate(rows):
            lab = Gtk.Label(label=label, xalign=1, yalign=0)
            lab.get_style_context().add_class("dim-label")
            grid.attach(lab, 0, i, 1, 1)
            widget.set_hexpand(True)
            grid.attach(widget, 1, i, 1, 1)

        bottom = Gtk.Box(spacing=8)
        self.spinner = Gtk.Spinner()
        self.status = Gtk.Label(xalign=0, wrap=True, max_width_chars=50)
        self.status.set_hexpand(True)
        retry = Gtk.Button(label=ui["retranslate"], tooltip_text="Ctrl+R")
        retry.connect("clicked", lambda *_: self.start_translate())
        cancel = Gtk.Button(label=ui["cancel"], tooltip_text="Esc")
        cancel.connect("clicked", lambda *_: self.destroy())
        self.save_btn = Gtk.Button(label=ui["save"], tooltip_text="Enter")
        self.save_btn.get_style_context().add_class("suggested-action")
        self.save_btn.connect("clicked", lambda *_: self.save())
        bottom.pack_start(self.spinner, False, True, 0)
        bottom.pack_start(self.status, False, True, 0)
        for w in (self.save_btn, cancel, retry):
            bottom.pack_end(w, False, False, 0)
        grid.attach(bottom, 0, len(rows), 2, 1)

        hint = Gtk.Label(xalign=0)
        hint.set_markup(f"<small>{escape(ui['hint'])}</small>")
        hint.get_style_context().add_class("dim-label")
        grid.attach(hint, 0, len(rows) + 1, 2, 1)

        self.show_all()
        self.present()
        threading.Thread(target=self._prepare_anki, daemon=True).start()
        self.start_translate()

    # -- helpers
    @staticmethod
    def _textview(text, height):
        tv = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=6, right_margin=6,
                          top_margin=4, bottom_margin=4)
        tv.get_buffer().set_text(text)
        sw = Gtk.ScrolledWindow(min_content_height=height)
        sw.set_shadow_type(Gtk.ShadowType.IN)
        sw.add(tv)
        sw.tv = tv
        return sw

    @staticmethod
    def _get(sw):
        b = sw.tv.get_buffer()
        return b.get_text(b.get_start_iter(), b.get_end_iter(), False).strip()

    @staticmethod
    def _set(sw, text):
        sw.tv.get_buffer().set_text(text)

    def set_status(self, msg, busy=False):
        self.status.set_text(msg)
        (self.spinner.start if busy else self.spinner.stop)()

    # -- keyboard
    def on_key(self, _w, ev):
        ctrl = ev.state & Gdk.ModifierType.CONTROL_MASK
        shift = ev.state & Gdk.ModifierType.SHIFT_MASK
        if ev.keyval == Gdk.KEY_Escape:
            self.destroy()
        elif ev.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not shift:
            self.save()
        elif ctrl and ev.keyval in (Gdk.KEY_r, Gdk.KEY_R):
            self.start_translate()
        elif ctrl and ev.keyval in (Gdk.KEY_o, Gdk.KEY_O):
            self.play_audio()
        else:
            return False
        return True

    # -- Anki (background)
    def _prepare_anki(self):
        ok, decks = ensure_anki_running(), []
        if ok:
            try:
                decks = sorted(anki("deckNames"))
            except Exception:  # noqa: BLE001
                pass
        GLib.idle_add(self._anki_prepared, ok, decks)

    def _anki_prepared(self, ok, decks):
        current = self.deck.get_child().get_text()
        for d in decks:
            self.deck.append_text(d)
        self.deck.get_child().set_text(current)
        if not ok:
            self.set_status(self.ui["no_anki_status"])

    # -- audio
    def start_audio(self, text):
        self.play_btn.set_sensitive(False)
        self.audio_lbl.set_text(self.ui["audio_busy"])
        threading.Thread(target=self._audio_worker, args=(text,), daemon=True).start()

    def _audio_worker(self, text):
        try:
            path, err = make_audio(text, self.voice), None
        except Exception as e:  # noqa: BLE001
            path, err = None, str(e)
        GLib.idle_add(self._audio_ready, text, path, err)

    def _audio_ready(self, text, path, err):
        if err:
            self.audio_lbl.set_text(self.ui["audio_fail"].format(err[:80]))
            return
        self.audio_path, self.audio_text = path, text
        self.play_btn.set_sensitive(True)
        self.audio_lbl.set_text(self.ui["audio_ready"].format(self.voice))

    def play_audio(self):
        if self.audio_path and self.audio_text == self._get(self.sentence):
            play(self.audio_path)
        else:
            self.start_audio(self._get(self.sentence))

    # -- translation
    def start_translate(self):
        text = self._get(self.sentence)
        if not text:
            self.set_status(self.ui["nothing"])
            return
        self.set_status(self.ui["translating"], busy=True)
        if self.cfg["audio"] and text != self.audio_text:
            self.start_audio(text)
        threading.Thread(target=self._translate_worker, args=(text, self.source.get_text()),
                         daemon=True).start()

    def _translate_worker(self, text, src):
        try:
            res, err = translate(text, src, self.cfg, self.ui), None
        except Exception as e:  # noqa: BLE001
            res, err = None, str(e)
        GLib.idle_add(self._translated, res, err)

    def _translated(self, res, err):
        if err:
            self.set_status(self.ui["tr_error"].format(err))
            return
        self._set(self.translation, res["translation"])
        self.focus.set_text(res["focus"])
        self._set(self.notes, res["notes"])
        self.set_status(self.ui["ready"])
        self.translation.tv.grab_focus()

    # -- save
    def save(self):
        if self.saving:
            return
        sentence, translation = self._get(self.sentence), self._get(self.translation)
        if not sentence or not translation:
            self.set_status(self.ui["missing"])
            return
        self.saving = True
        self.save_btn.set_sensitive(False)
        self.set_status(self.ui["saving"], busy=True)
        fn, focus = self.cfg["field_names"], self.focus.get_text().strip()
        fields = {
            fn["sentence"]: highlight(sentence, focus),
            fn["focus"]: escape(focus),
            fn["translation"]: nl2br(translation),
            fn["notes"]: nl2br(self._get(self.notes)),
            fn["source"]: escape(self.source.get_text().strip()),
        }
        deck = self.deck.get_child().get_text().strip() or DEFAULT_CONFIG["deck"]
        audio_text = sentence if self.audio_chk.get_active() else None
        threading.Thread(target=self._save_worker, args=(deck, fields, audio_text),
                         daemon=True).start()

    def _save_worker(self, deck, fields, audio_text):
        try:
            if not ensure_anki_running():
                raise RuntimeError(self.ui["no_anki"])
            ensure_note_type(self.cfg)
            anki("createDeck", deck=deck)
            note = {"deckName": deck, "modelName": self.cfg["note_type"], "fields": fields,
                    "tags": self.cfg["tags"], "options": {"allowDuplicate": False}}
            if audio_text:
                # Send the MP3 inline: sandboxed Anki builds (Flatpak) can't read ~/.cache.
                path = make_audio(audio_text, self.voice)
                with open(path, "rb") as f:
                    data = base64.b64encode(f.read()).decode()
                note["audio"] = [{"data": data, "filename": os.path.basename(path),
                                  "fields": [self.cfg["field_names"]["audio"]]}]
            anki("addNote", note=note)
            err = None
        except Exception as e:  # noqa: BLE001
            err = self.ui["duplicate"] if "duplicate" in str(e).lower() else str(e)
        GLib.idle_add(self._saved, deck, err)

    def _saved(self, deck, err):
        self.saving = False
        self.save_btn.set_sensitive(True)
        if err:
            self.set_status(self.ui["not_saved"].format(err))
            return
        self.cfg["deck"] = deck
        self.cfg["audio"] = self.audio_chk.get_active()
        save_config(self.cfg)
        notify(self.ui["created"].format(deck))
        self.destroy()


def main():
    text = get_selection()
    source = get_window_title() if not os.environ.get("WAYLAND_DISPLAY") else ""
    CardWindow(text, source, load_config())
    Gtk.main()


if __name__ == "__main__":
    main()
