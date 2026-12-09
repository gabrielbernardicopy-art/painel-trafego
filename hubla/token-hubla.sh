#!/bin/bash
# Guarda o token do webhook da Hubla no receptor da Cloudflare. Não aparece na tela.
cd "$(dirname "$0")"
read -r -s -p "Cole o token do webhook da Hubla e aperte Enter (não aparece na tela): " T; echo
[ ${#T} -ge 8 ] || { echo "Token muito curto, tente de novo."; exit 1; }
printf '%s' "$T" | npx -y wrangler@latest secret put HUBLA_TOKEN 2>&1 | grep -E "Success|ERROR"
echo "Pronto. Agora, na Hubla, clique em testar/enviar evento de teste."
