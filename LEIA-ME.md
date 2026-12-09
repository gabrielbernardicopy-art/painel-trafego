# Painel de Tráfego · Meta Ads (fase 1)

Painel que junta todas as contas de anúncio num lugar só. **Só lê** o Meta, não altera nada.

**O que mostra**
- **Contas**: status (ativa, desativada, saldo devedor…) e motivo do bloqueio.
  - Cartão (final), gasto de hoje, 7 e 30 dias, valor a pagar, quanto já foi pago no cartão e a última cobrança.
  - Gasto total, limite de gasto da conta e quanto dele já foi usado.
- **Desempenho**: hoje ou 7 dias, por conta, campanha, conjunto ou anúncio.
  - Gasto, CPM, cliques, CTR, CPC e visitas de página.
  - Connect rate, IC, custo por IC, compras, CPA, receita e ROAS do pixel.
- **Cobranças**: cada cobrança no cartão, com data e valor, e as cobranças recusadas.
- **Reprovados**: anúncios reprovados ou com problema, com o motivo do Meta.
- **Status das contas**: quando cada conta caiu ou voltou.
- **Alertas no topo**:
  - conta fora do ar;
  - saldo a pagar;
  - mais de 90% do limite de gasto usado;
  - cartão recusado;
  - gasto alto no dia sem compra;
  - anúncio reprovado.

Valores em reais. As contas em dólar são convertidas pela cotação do dia (AwesomeAPI).

## Como ligar (uma vez)

### 1. Token (quem cola é você)
1. Abra o [Explorador da Graph API](https://developers.facebook.com/tools/explorer/).
2. Em **Permissões**, deixe **ads_read** e **business_management**. Clique em **Generate Access Token** e copie o token.
3. Abra o [Depurador de token](https://developers.facebook.com/tools/debug/accesstoken/), cole o token, clique em **Depurar** e depois em **Estender token de acesso**. Esse token vale cerca de **60 dias**.
4. Nesta pasta, copie `.env.exemplo` para `.env` e cole o token em `META_TOKEN=`.

> **Token que não vence:** dá para criar um "usuário do sistema" em cada BM. Mas ele só enxerga as contas atribuídas a ele, e as contas estão espalhadas em vários BMs. Por isso, o token de 60 dias é o caminho mais simples para começar.

### 2. Rodar
```bash
python3 coletor.py
```
Depois, abra `painel.html` no navegador. Cada execução atualiza o painel.

### 3. Atualizar sozinho a cada 30 minutos
```bash
bash agendar.sh
```
Para desligar: `bash agendar.sh parar`. Só roda com o Mac ligado.
Deixe esta pasta fora de Documentos, Mesa e Downloads (por exemplo, `~/Projetos/painel-trafego`). Nessas pastas o macOS bloqueia programas agendados.

### Testar sem token
```bash
python3 coletor.py --exemplo
```
Gera o painel com contas fictícias.

## Limites
- **Tempo:** a 1ª coleta leva ~8 minutos, porque puxa 90 dias de cobranças. As seguintes levam ~1 minuto, porque só buscam o que mudou (guardado em `cache_atividades.json`; apagar esse arquivo força a busca completa).
- **Atraso:** o Meta atrasa os números em 15 a 30 minutos e recalcula os últimos dias.
- **Pixel ≠ venda real:** compras, receita e ROAS daqui vêm do pixel. A venda real (Hubla/UTMify) entra na fase 2.
- **Anúncios:** o detalhe por anúncio só aparece para contas que gastaram nos últimos 7 dias. Isso economiza chamadas à API.
- **Cobranças recusadas:** a API mostra a cobrança recusada como evento. Ainda não vi um caso real; confirmo quando aparecer.
- **IOF do cartão:** não vem do Meta. Ele fica na conciliação do FINANCEIRO PJ.

## Próximas fases
2. Vendas da Hubla ligadas a cada anúncio pela UTM (`utm_content = nome|id do anúncio`), com lucro e ROAS real.
3. Alertas no WhatsApp ou Telegram.
