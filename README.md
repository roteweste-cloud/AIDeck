# AIDeck (v3.0.0)

Ultraschnelles KI-Gaming-Overlay für **SteamOS Game Mode** (Decky Loader 3.x) – ohne API-Key, optimiert für Handheld & Tastatur.

## Features
- **Kein API-Key (Gemini Web-Login):** Einmaliger Login über echtes `com.google.Chrome` Flatpak (CDP-Cookie-Übernahme), danach **0 MB Browser-RAM** im Hintergrund dank leichtgewichtigem HTTP/2-Client (`gemini-webapi`, Fast/Flash-Modell, Live-Streaming).
- **Automatisches Spiel-Gedächtnis:** Erkennt das laufende Spiel automatisch (`Router.MainRunningApp`), führt getrennte persistente SQLite-Threads pro Spiel inkl. Turn-Indikator und 1-Klick „Neuer Chat“.
- **Saubere Screenshots ohne Steam-Galerie-Müll:** Gamescope-PipeWire-Erfassung (plus `spectacle` + `ffmpeg -update 1` Fallback) direkt nach `/dev/shm`, skaliert auf max. 1280 px.
- **Handheld-First & Tastatur:** Frei belegbare globale Trigger (`evdev`), 1-Klick-Quick-Prompts, Screenshot-Toggle und **Push-to-Talk-Spracheingabe** (`pw-record` 16 kHz Mono direkt an Gemini).
- **Automatische Updates:** Fertige Release-ZIPs über GitHub Actions + eingebauter 1-Klick-Updater mit SHA-256-Prüfung.

## Installation auf dem Steam Deck
1. In **Decky Loader → Einstellungen → Entwickler** auf **„Plugin von URL installieren“** klicken.
2. URL einfügen:
   ```
   https://github.com/roteweste-cloud/AIDeck/releases/latest/download/AIDeck.zip
   ```
3. Im AIDeck-QAM-Menü einmalig **„1. Chrome für Gemini-Login starten“** → bei `gemini.google.com` anmelden → **„2. Session aus Chrome übernehmen“**.
