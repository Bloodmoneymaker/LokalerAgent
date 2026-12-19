#!/usr/bin/env bash
# Setup für "Lokaler Agent" unter Arch Linux (und Ablegern wie EndeavourOS, Manjaro, CachyOS).
#   bash LokalerAgent-Setup-Arch.sh                  installieren oder aktualisieren
#   bash LokalerAgent-Setup-Arch.sh --ohne-pacman    fehlende Systempakete nur nennen, nicht installieren
#   bash LokalerAgent-Setup-Arch.sh --entfernen      Programm entfernen (Daten und Skills bleiben)
# Nicht mit sudo starten: Das Programm landet in deinem Benutzerordner, nur pacman fragt nach dem Passwort.
set -euo pipefail

ZIEL="$HOME/.local/lib/lokaler-agent"
DATEN="${XDG_DATA_HOME:-$HOME/.local/share}"
BEFEHL="$HOME/.local/bin/lokaler-agent"
MENUE="$DATEN/applications/lokaler-agent.desktop"
SYMBOL="$DATEN/icons/hicolor/256x256/apps/lokaler-agent.png"
PAKETE=(python tk portaudio libglvnd fontconfig libxkbcommon-x11 xcb-util-cursor xcb-util-wm xcb-util-keysyms xcb-util-image xcb-util-renderutil
        xdg-utils noto-fonts noto-fonts-emoji speech-dispatcher)

sag()  { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m==> %s\033[0m\n' "$*" >&2; }
ende() { printf '\033[1;31mFehler: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || ende "Bitte ohne sudo und nicht als root starten."

pacman_ok=1
for a in "$@"; do
  case "$a" in
    --ohne-pacman) pacman_ok=0 ;;
    --entfernen)
      [ -f "$ZIEL/main.py" ] || ende "Lokaler Agent ist nicht installiert."
      rm -rf "$ZIEL/.venv" "$ZIEL/lokaler_agent" "$ZIEL/assets"
      rm -f "$ZIEL/main.py" "$ZIEL/README.md" "$ZIEL/requirements.txt" "$BEFEHL" "$MENUE" "$SYMBOL"
      sag "Entfernt. Geblieben sind deine Skills ($ZIEL/skills) und deine Daten ($DATEN/LokalerAgent)."
      exit 0 ;;
    *) ende "Unbekannte Option: $a" ;;
  esac
done

[ "$(uname -m)" = x86_64 ] || ende "Nur für 64-Bit-PCs (x86_64)."
command -v pacman >/dev/null || ende "pacman nicht gefunden. Dieses Setup ist für Arch Linux."

# ---- Systempakete
fehlen=()
for p in "${PAKETE[@]}"; do pacman -T "$p" >/dev/null 2>&1 || fehlen+=("$p"); done
if [ ${#fehlen[@]} -gt 0 ]; then
  if [ $pacman_ok = 1 ]; then
    sag "Systempakete fehlen: ${fehlen[*]}"
    sudo pacman -S --needed "${fehlen[@]}" || ende "pacman ist gescheitert. Oft hilft vorher: sudo pacman -Syu"
  else
    warn "Es fehlen: ${fehlen[*]}"
  fi
fi

# ---- Auspacken (erst prüfen, dann ersetzen)
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
zeile="$(grep -an -m1 '^__PAKET__$' "$0" | cut -d: -f1)"
tail -n +"$((zeile + 1))" "$0" > "$tmp/paket.tar.gz"
echo "@SUMME@  $tmp/paket.tar.gz" | sha256sum -c --quiet - || ende "Die Setup-Datei ist beschädigt. Bitte neu kopieren."
mkdir "$tmp/neu"; tar -xzf "$tmp/paket.tar.gz" -C "$tmp/neu" --no-same-owner

sag "Installiere nach $ZIEL"
mkdir -p "$ZIEL/skills" "$(dirname "$BEFEHL")" "$(dirname "$MENUE")" "$(dirname "$SYMBOL")"

# ---- Python-Umgebung
py=python3
if [ -x "$ZIEL/.venv/bin/python" ] && [ "$("$ZIEL/.venv/bin/python" -V 2>/dev/null)" != "$($py -V)" ]; then
  sag "Python wurde aktualisiert, richte die Umgebung neu ein"; rm -rf "$ZIEL/.venv"
fi
[ -x "$ZIEL/.venv/bin/python" ] || { rm -rf "$ZIEL/.venv"; "$py" -m venv "$ZIEL/.venv"; }
vpy="$ZIEL/.venv/bin/python"
sag "Lade Python-Pakete von pypi.org (beim ersten Mal einige hundert MB)"
grep -viE 'faster-whisper|sounddevice' "$tmp/neu/requirements.txt" > "$tmp/kern.txt"
grep -iE  'faster-whisper|sounddevice' "$tmp/neu/requirements.txt" > "$tmp/sprache.txt"
"$vpy" -m pip install --quiet --upgrade pip
"$vpy" -m pip install --quiet --upgrade -r "$tmp/kern.txt" || ende "Python-Pakete ließen sich nicht installieren."
"$vpy" -m pip install --quiet --upgrade --only-binary=:all: -r "$tmp/sprache.txt" \
  || warn "Die Spracheingabe gibt es für dein $($py -V) noch nicht. Alles andere funktioniert."

# ---- Programm: Code ersetzen, Skills nur ergänzen
rm -rf "$ZIEL/lokaler_agent" "$ZIEL/assets"
cp -r "$tmp/neu/lokaler_agent" "$tmp/neu/assets" "$tmp/neu/main.py" "$tmp/neu/README.md" "$tmp/neu/requirements.txt" "$ZIEL/"
(cd "$tmp/neu/skills" && find . -type f -print0) | while IFS= read -r -d '' f; do
  [ -e "$ZIEL/skills/$f" ] || { mkdir -p "$(dirname "$ZIEL/skills/$f")"; cp "$tmp/neu/skills/$f" "$ZIEL/skills/$f"; }
done

cat > "$BEFEHL" <<EOF
#!/bin/sh
exec "$ZIEL/.venv/bin/python" "$ZIEL/main.py" "\$@"
EOF
chmod +x "$BEFEHL"
cp "$ZIEL/assets/icon.png" "$SYMBOL"
cat > "$MENUE" <<EOF
[Desktop Entry]
Type=Application
Name=Lokaler Agent
Comment=KI-Agent mit lokalem Modell (Ollama)
Exec="$BEFEHL"
Icon=$SYMBOL
Terminal=false
Categories=Utility;Development;
StartupWMClass=lokaler-agent
EOF
command -v update-desktop-database >/dev/null && update-desktop-database "$(dirname "$MENUE")" >/dev/null 2>&1 || true

# ---- Selbsttest
if QT_QPA_PLATFORM=offscreen "$BEFEHL" --selbsttest "$tmp/test.txt"; then
  grep '^FEHLT' "$tmp/test.txt" || true
  sag "Fertig. Start: im Anwendungsmenü „Lokaler Agent“ oder mit: $BEFEHL"
else
  cat "$tmp/test.txt" 2>/dev/null || true; ende "Der Selbsttest ist gescheitert (siehe oben)."
fi

if ! command -v ollama >/dev/null; then
  gpu=ollama
  if command -v nvidia-smi >/dev/null; then gpu=ollama-cuda
  elif grep -qs 0x1002 /sys/class/drm/card*/device/vendor; then gpu=ollama-rocm; fi
  warn "Ollama fehlt noch (der Motor für die KI-Modelle). So installierst du es:"
  echo "    sudo pacman -S $gpu"
  echo "    sudo systemctl enable --now ollama"
  echo "    ollama pull gemma4:12b"
fi
exit 0
__PAKET__
