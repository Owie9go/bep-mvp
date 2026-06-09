# Bep MVP — Lokale Keyword-Reactie Assistent

Bep luistert op een beursvloer naar bezoekers (10-seconde cycles), herkent gesproken trefwoorden en reageert
met een vooraf geschreven zin (gesproken + groot op scherm). Volledig lokaal, geen LLM.

## Pipeline

```
Mic (10 sec) → RNNoise → Whisper (transcribe) → fuzzy matcher → TTS + UI
                                                        ↑
                                               triggers.json (hot-reload)
```

- **Opname**: Continu 10-seconde blokken (geen VAD-detectie nodig)
- **Verwerking**: Whisper transcribeert, matcher zoekt keywords met fuzzy matching
- **Synthese**: TTS spreekt reactie uit (mic gemute in de tussentijd)
- **Debounce**: Minimaal 5 seconden wachten voor dezelfde trigger opnieuw triggert

## Installatie

### macOS

```bash
# Met Homebrew
brew install portaudio python-tk@3.11 espeak-ng ffmpeg

# Python venv
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Download Nederlands Piper-stemmodel
mkdir -p models
cd models
# Vrouwenstem (Nathalie, Belgisch)
curl -L -o nl_BE-nathalie-medium.onnx \
  "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_BE/nathalie/medium/nl_BE-nathalie-medium.onnx?download=true"
curl -L -o nl_BE-nathalie-medium.onnx.json \
  "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_BE/nathalie/medium/nl_BE-nathalie-medium.onnx.json?download=true"
```

### Linux (Debian/Ubuntu)

```bash
# Systeemafhankelijkheden
sudo apt update
sudo apt install -y portaudio19-dev python3-tk python3-venv espeak-ng ffmpeg

# Python venv
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Download Nederlands Piper-stemmodel
mkdir -p models
cd models
wget https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_BE/nathalie/medium/nl_BE-nathalie-medium.onnx
wget https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_BE/nathalie/medium/nl_BE-nathalie-medium.onnx.json
```

### Windows

```powershell
# Installeer Python 3.11+ en zorg dat het in PATH staat

# Python venv
python -m venv .venv
.\.venv\Scripts\activate

# Dependencies
pip install -r requirements.txt

# Download Nederlands Piper-stemmodel
mkdir -p models
cd models

# In PowerShell:
$url1 = "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_BE/nathalie/medium/nl_BE-nathalie-medium.onnx?download=true"
$url2 = "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_BE/nathalie/medium/nl_BE-nathalie-medium.onnx.json?download=true"
Invoke-WebRequest -Uri $url1 -OutFile "nl_BE-nathalie-medium.onnx"
Invoke-WebRequest -Uri $url2 -OutFile "nl_BE-nathalie-medium.onnx.json"
```

> **Windows tip**: Installeer ffmpeg via chocolatey: `choco install ffmpeg` of handmatig van https://ffmpeg.org/download.html

## Configuratie

De `triggers.json` bevat triggers en instellingen. Triggers worden hot-geladen (geen restart nodig).

### Voorbeeld trigger toevoegen

```json
{
  "keywords": ["prijs", "kosten", "tarief"],
  "reaction": "Onze prijzen vind je op de flyer.",
  "reaction_short": "Prijzen → flyer"
}
```

### Instellingen uitleggen

| Setting | Standaard | Uitleg |
|---------|-----------|--------|
| `keyword_match_mode` | `any` | `any` = één keyword volstaat; `all` = alle nodig |
| `confidence_threshold` | `0.6` | Minimale Whisper-zekerheid (0–1) |
| `debounce_seconds` | `5` | Minimale tijd tussen dezelfde trigger |
| `mic_device` | `null` | `null` = standaard; anders: device-index of naam |
| `mute_mic_during_tts` | `true` | Microphone uitzetten tijdens spraaksynthese |
| `whisper_model` | `base` | `tiny` (snel) / `base` / `small` (accuraat) |
| `language` | `nl` | Taalcode voor STT/matching |
| `sample_rate` | `16000` | Opnamefrequentie (Hz) |
| `noise_cancel` | `true` | RNNoise toepassen op opname |
| `fuzzy_threshold` | `82` | Fuzzy match-drempel (0–100) |
| `speak_fallback` | `false` | Standaard-reactie ook uitspreken |
| `tts.engine` | `piper` | `piper` (lokaal) of `edge` (online) |
| `tts.piper_model` | `models/nl_BE-nathalie-medium.onnx` | Pad naar .onnx-model |
| `tts.edge_voice` | `nl-NL-ColetteNeural` | Edge TTS voice (indien engine=edge) |

## Starten

```bash
source .venv/bin/activate  # of: .\.venv\Scripts\activate op Windows
python main.py
```

## Keyboard Shortcuts

| Toets | Functie |
|-------|---------|
| `Q` | Afsluiten |
| `F11` | Fullscreen toggle |
| `D` | Debug-mode toggle |
| `N` | Noise cancelling toggle (debug) |
| `M` | Test microfoon (debug) |
| `T` | Test TTS (debug) |

## Troubleshooting

### Geen geluid van TTS
- Controleer dat speakers aan staan
- Test met `T` in debug-mode
- Zorg dat `mute_mic_during_tts: true` staat (om feedback te voorkomen)

### Whisper traag
- Gebruik `tiny` model voor real-time response: `"whisper_model": "tiny"`
- Op CPU kan dit 3–5 seconden per fragment duren
- Op GPU is het sneller

### Piper-stemmodel laadt niet
- Check dat beide `.onnx` en `.onnx.json` bestaan in `models/`
- Controleer pad in `tts.piper_model` setting
- Download opnieuw met curl/wget/PowerShell Invoke-WebRequest

### Mic wordt niet gevonden
```bash
python -m sounddevice
# Toont beschikbare audio-apparaten
# Stel device-index in als `mic_device: 2` (bijv.)
```

### Fuzzy matching werkt niet goed
- Verhoog `fuzzy_threshold` voor strikter matchen (bijv. 90)
- Verlaag voor meer permissief (bijv. 75)
- Keywords worden genormaliseerd (lowercase, interpunctie verwijderd)

### Fragment wordt niet verwerkt
- 10-seconde cycle is klaar, maar geen match: fallback-reactie verschijnt
- Check `confidence_threshold` — transcriptie moet zeker genoeg zijn
- Debug met `D` en kijk logs in terminal

### VAD-instellingen werken niet
- VAD is verwijderd! System werkt nu met vaste 10-seconde cycles
- `vad_aggressiveness`, `vad_silence_ms`, `vad_min_utterance_ms` worden genegeerd
- Vaste cycle-duur: hardcoded in `audio.py` (`SEGMENT_SECONDS = 10`)

## Technische Details

### Opname-cyclus
- Verzamel audio voor 10 seconden
- Pas ruis-reductie toe (indien `noise_cancel: true`)
- Stuur door naar Whisper STT
- Match op keywords met fuzzy-logica
- Spreek reactie uit, mic gemute
- Repeat

### Keyword-matching
- Exact match op hele zinnen
- Fuzzy match op individuele woorden
- **Kan ook matchen op losse woorden uit multi-word phrases**
  - Trigger: `"hoe gaat het met je"`
  - Input: `"hoe"` → Match! ✓

### Performance
- **CPU-mode**: ~3–5 sec per 10-sec fragment (met `base` Whisper)
- **GPU-mode**: ~1–2 sec (veel sneller)
- TTS: ~1–2 sec per zin (lokaal Piper)

## Licentie

FOSS (open source). Whisper: OpenAI. Piper: Rhasspy. RNNoise: Xiph.
