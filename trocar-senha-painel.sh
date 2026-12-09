#!/bin/bash
# Troca a senha que libera as ações do Painel de Tráfego (pausar, ativar, orçamento).
cd "$(dirname "$0")/acoes" || exit 1
read -r -s -p "Nova senha do painel: " S1; echo
read -r -s -p "Repita a senha: " S2; echo
[ "$S1" = "$S2" ] && [ ${#S1} -ge 8 ] || { echo "As senhas não batem ou têm menos de 8 caracteres."; exit 1; }
printf '%s' "$S1" > ../.senha-painel && chmod 600 ../.senha-painel
printf '%s' "$S1" | shasum -a 256 | cut -d' ' -f1 | tr -d '\n' | npx -y wrangler secret put SENHA_HASH >/dev/null && echo "Senha trocada. Quem estava com as ações liberadas precisa entrar de novo."
