#!/bin/bash
# Chamado pelo agendador do Mac: pede ao GitHub para atualizar o painel publicado.
# (O agendamento do próprio GitHub não está disparando.)
echo "$(date '+%d/%m %H:%M') disparando atualização"
/Users/gabrielbernardi/.local/bin/gh workflow run painel.yml --repo gabrielbernardicopy-art/painel-trafego 2>&1
