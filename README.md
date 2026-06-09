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
```

**Download Nederlands Piper-stemmodel:**

```bash
# Zorg dat je in de project-root bent
mkdir -p models

# Optie 1: Nathalie (vrouwenstem, Belgisch) — AANBEVOLEN
curl -L -o models/nl_BE-nathalie-medium.onnx \
  "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_BE/nathalie/medium/nl_BE-nathalie-medium.onnx?download=true"
curl -L -o models/nl_BE-nathalie-medium.onnx.json \
  "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_BE/nathalie/medium/nl_BE-nathalie-medium.onnx.json?download=true"

# Optie 2: Alex (vrouwenstem, Nederlands)
# curl -L -o models/nl_NL-alex-medium.onnx \
#   "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_NL/alex/medium/nl_NL-alex-medium.onnx?download=true"
# curl -L -o models/nl_NL-alex-medium.onnx.json \
#   "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_NL/alex/medium/nl_NL-alex-medium.onnx.json?download=true"
```

Controleer dat beide bestanden zijn gedownload:
```bash
ls -lh models/
# Zou moeten tonen: nl_BE-nathalie-medium.onnx en nl_BE-nathalie-medium.onnx.json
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
```

**Download Nederlands Piper-stemmodel:**

```bash
# Zorg dat je in de project-root bent
mkdir -p models

# Optie 1: Nathalie (vrouwenstem, Belgisch) — AANBEVOLEN
wget -O models/nl_BE-nathalie-medium.onnx \
  "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_BE/nathalie/medium/nl_BE-nathalie-medium.onnx?download=true"
wget -O models/nl_BE-nathalie-medium.onnx.json \
  "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_BE/nathalie/medium/nl_BE-nathalie-medium.onnx.json?download=true"

# Optie 2: Alex (vrouwenstem, Nederlands)
# wget -O models/nl_NL-alex-medium.onnx \
#   "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_NL/alex/medium/nl_NL-alex-medium.onnx?download=true"
# wget -O models/nl_NL-alex-medium.onnx.json \
#   "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_NL/alex/medium/nl_NL-alex-medium.onnx.json?download=true"
```

Controleer dat beide bestanden zijn gedownload:
```bash
ls -lh models/
# Zou moeten tonen: nl_BE-nathalie-medium.onnx en nl_BE-nathalie-medium.onnx.json
```


### Windows

```powershell
# Installeer Python 3.11+ en zorg dat het in PATH staat

# Python venv
python -m venv .venv
.\.venv\Scripts\activate

# Dependencies
pip install -r requirements.txt
```

**Download Nederlands Piper-stemmodel:**

Eerst zorg je dat de `models/` folder bestaat:
```powershell
if (-not (Test-Path models)) { mkdir models }
```

Dan download je het stemmodel. Kies één optie:

**Optie 1: Nathalie (vrouwenstem, Belgisch) — AANBEVOLEN**
```powershell
$urls = @{
  "models/nl_BE-nathalie-medium.onnx" = "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_BE/nathalie/medium/nl_BE-nathalie-medium.onnx?download=true"
  "models/nl_BE-nathalie-medium.onnx.json" = "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_BE/nathalie/medium/nl_BE-nathalie-medium.onnx.json?download=true"
}

foreach ($path in $urls.Keys) {
  Write-Host "Download $path..."
  Invoke-WebRequest -Uri $urls[$path] -OutFile $path
}
```

**Optie 2: Alex (vrouwenstem, Nederlands)**
```powershell
$urls = @{
  "models/nl_NL-alex-medium.onnx" = "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_NL/alex/medium/nl_NL-alex-medium.onnx?download=true"
  "models/nl_NL-alex-medium.onnx.json" = "https://huggingface.co/rhasspy/piper-voices/resolve/main/nl/nl_NL/alex/medium/nl_NL-alex-medium.onnx.json?download=true"
}

foreach ($path in $urls.Keys) {
  Write-Host "Download $path..."
  Invoke-WebRequest -Uri $urls[$path] -OutFile $path
}
```

Controleer dat beide bestanden zijn gedownload:
```powershell
Get-ChildItem models/ -Filter "*.onnx"
# Zou moeten tonen: nl_BE-nathalie-medium.onnx en nl_BE-nathalie-medium.onnx.json
```

## Configuratie

De `triggers.json` bevat triggers en instellingen. Triggers worden hot-geladen (geen restart nodig).

### Model-configuratie controleren

Na het downloaden van het Piper-stemmodel, controleer de `settings.tts` in `triggers.json`:

```json
"tts": {
  "engine": "piper",
  "piper_model": "models/nl_BE-nathalie-medium.onnx",
  "edge_voice": "nl-NL-ColetteNeural"
}
```

> **Belangrijk**: Het pad in `piper_model` moet exact matchen met wat je hebt gedownload!
> - Nathalie: `models/nl_BE-nathalie-medium.onnx`
> - Alex: `models/nl_NL-alex-medium.onnx`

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
- Check dat beide `.onnx` en `.onnx.json` bestanden in `models/` aanwezig zijn
- Controleer pad in `triggers.json` onder `tts.piper_model`
- De bestandsnamen en het pad moeten exact matchen!
- Download opnieuw met curl/wget/PowerShell Invoke-WebRequest
- Zorg dat de download compleet was (controleer bestandsgrootte, ~30–100 MB)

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
