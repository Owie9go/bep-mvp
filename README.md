# Bep MVP — Lokale Keyword-Reactie Assistent

Bep luistert op een beursvloer naar bezoekers, herkent gesproken trefwoorden en reageert
met een vooraf geschreven zin (gesproken + groot op scherm). Volledig lokaal, geen LLM.

## Pipeline

```
Mic → RNNoise → VAD → Whisper (chunk) → keyword matcher → TTS + UI
                                                ↑
                                       triggers.json (hot-reload)
```

Mic en speaker zijn nooit tegelijk aan: tijdens TTS wordt de mic gemute en pas weer
geopend nadat het uitspreken volledig klaar is. Zo voorkomen we feedback-loops op
een luide beursvloer.

## Installatie

```bash
# Systeem (Debian/Ubuntu)
sudo apt install portaudio19-dev python3-tk espeak-ng ffmpeg

# Python deps
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Voor Piper TTS (default, lokaal):

```bash
# Download een Nederlands stem-model, bv:
mkdir -p models
cd models
wget https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_NL/mls/medium/nl_NL-mls-medium.onnx
wget https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_NL/mls/medium/nl_NL-mls-medium.onnx.json
```

Pas in `triggers.json` aan onder `settings.tts`:
```json
"tts": {
  "engine": "piper",
  "piper_model": "models/nl_NL-mls-medium.onnx",
  "edge_voice": "nl-NL-ColetteNeural"
}
```

## Starten

```bash
python main.py
```

## Toetsen

- `Esc` — verlaat fullscreen
- `F11` — terug naar fullscreen
- `D` — toggle debug-mode
- `N` — toggle noise cancelling (debug)
- `M` — test microfoon (debug)
- `T` — test TTS (debug)
- `Q` — afsluiten

## Triggers bewerken

`triggers.json` wordt bij elke utterance opnieuw gelezen. Voeg simpelweg een entry
toe in de `triggers` array — geen restart nodig.

```json
{
  "keywords": ["prijs", "kost", "tarief"],
  "reaction": "Onze prijzen vind je op de flyer rechts naast je.",
  "reaction_short": "Prijzen → flyer"
}
```

## Settings

| Key | Betekenis |
|---|---|
| `keyword_match_mode` | `any` / `all` / `fuzzy` |
| `confidence_threshold` | min. Whisper avg log-prob (0–1 schaal) |
| `debounce_seconds` | minimum tijd tussen dezelfde trigger |
| `mic_device` | `null` = default, of index/naam |
| `mute_mic_during_tts` | altijd `true` op beurs |
| `whisper_model` | `tiny` / `base` / `small` |
| `language` | `nl` |
| `tts.engine` | `piper` (lokaal) of `edge` (internet) |
| `noise_cancel` | `true` / `false` |
| `vad_aggressiveness` | 0–3 (webrtcvad) |

## Troubleshooting

- **Geen mic gevonden** — check `python -m sounddevice` voor device-list.
- **Whisper traag** — gebruik `tiny` model op CPU.
- **Piper crasht** — controleer dat .onnx + .onnx.json beide bestaan.
- **Geen geluid** — test met `T` in debug-mode.
