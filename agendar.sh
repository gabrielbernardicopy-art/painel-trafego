#!/bin/bash
# Roda o coletor sozinho a cada 30 minutos (enquanto o Mac estiver ligado).
# Uso: bash agendar.sh        (liga)
#      bash agendar.sh parar  (desliga)
set -e
PASTA="$(cd "$(dirname "$0")" && pwd)"
PLIST="$HOME/Library/LaunchAgents/com.gabriel.painel-trafego.plist"
if [ "$1" = "parar" ]; then
  launchctl unload "$PLIST" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Agendamento desligado."
  exit 0
fi
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.gabriel.painel-trafego</string>
  <key>ProgramArguments</key><array><string>/usr/bin/python3</string><string>$PASTA/coletor.py</string></array>
  <key>WorkingDirectory</key><string>$PASTA</string>
  <key>StartInterval</key><integer>1800</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$PASTA/coletor.log</string>
  <key>StandardErrorPath</key><string>$PASTA/coletor.log</string>
</dict></plist>
PL
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "Agendado: o painel atualiza a cada 30 minutos. Log em $PASTA/coletor.log"
