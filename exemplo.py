"""Dados fictícios para testar o painel sem token.

Simula as respostas da API do Meta (mesmo formato real) e roda o coletor de verdade
em cima delas, para testar também a leitura e as contas do coletor.
"""
import json
import random
import urllib.parse
from datetime import datetime, timedelta

import coletor

random.seed(7)
HOJE = datetime.now(coletor.TZ_SP)

CONTAS = [
    # id, nome, status, motivo, moeda, gasto_total(centavos), a_pagar, limite, cartão, bm
    ("1001", "CA - TESTE A - 01", 1, 0, "BRL", 29260200, 0, 0, "Mastercard *1111", "BM Exemplo 05"),
    ("1002", "CA - TESTE A - 02", 1, 0, "USD", 270800, 0, 0, "Visa *2222", "BM Exemplo 01"),
    ("1003", "CA - TESTE B - 01", 3, 0, "BRL", 1077700, 21700, 0, "Mastercard *3333", "BM Exemplo 02"),
    ("1004", "CA - TESTE C - 01", 1, 0, "BRL", 872000, 0, 885700, "Mastercard *1111", "BM Exemplo 08"),
    ("1005", "CA - TESTE D - 01", 2, 3, "BRL", 5660000, 0, 0, "Visa *4444", "BM Exemplo 03"),
    ("1006", "CA - NOVA - 01", 1, 0, "USD", 0, 0, 0, "", "BM Exemplo 01"),
]


def _acoes(gasto):
    cliques = int(gasto / random.uniform(0.6, 1.4))
    lpv = int(cliques * random.uniform(0.65, 0.9))
    ic = int(lpv * random.uniform(0.03, 0.08))
    compras = int(ic * random.uniform(0.2, 0.5))
    return cliques, [
        {"action_type": "link_click", "value": str(cliques)},
        {"action_type": "landing_page_view", "value": str(lpv)},
        {"action_type": "omni_landing_page_view", "value": str(lpv)},
        {"action_type": "offsite_conversion.fb_pixel_initiate_checkout", "value": str(ic)},
        {"action_type": "initiate_checkout", "value": str(ic)},
        {"action_type": "offsite_conversion.fb_pixel_purchase", "value": str(compras)},
        {"action_type": "purchase", "value": str(compras)},
    ], [{"action_type": "offsite_conversion.fb_pixel_purchase", "value": "%.2f" % (compras * 97)}]


def _linha(gasto, **extra):
    cliques, acoes, valores = _acoes(gasto)
    imp = int(gasto * random.uniform(25, 45))
    v3 = int(imp * random.uniform(0.15, 0.4))
    acoes.append({"action_type": "video_view", "value": str(v3)})
    vid = lambda f: [{"action_type": "video_view", "value": str(int(v3 * f))}]
    return dict(extra, spend="%.2f" % gasto, impressions=str(imp), reach=str(int(imp * .7)),
                clicks=str(int(cliques * 1.6)), inline_link_clicks=str(cliques),
                outbound_clicks=[{"action_type": "outbound_click", "value": str(int(cliques * .9))}],
                actions=acoes, action_values=valores,
                video_thruplay_watched_actions=vid(random.uniform(.15, .3)), video_p25_watched_actions=vid(.5),
                video_p50_watched_actions=vid(.3), video_p75_watched_actions=vid(.2), video_p100_watched_actions=vid(.1))


DIAS = 3  # o exemplo começa 3 dias atrás


def _ads(conta):
    base = {"1001": 900, "1002": 120, "1003": 150, "1004": 200}.get(conta, 0)
    out = []
    for i in range(DIAS, -1, -1):
        d = (HOJE - timedelta(days=i)).strftime("%Y-%m-%d")
        for c in range(1, 3):
            for s in range(1, 4):
                g = base / 6 * random.uniform(0.3, 1.7) * (0.4 if i == 0 else 1)
                out.append(_linha(
                    g, date_start=d, date_stop=d,
                    campaign_id="%s%d" % (conta, c), campaign_name="[EX] CAMPANHA %d" % c,
                    adset_id="%s%d%d" % (conta, c, s), adset_name="EX-C%d-CJ%d" % (c, s),
                    ad_id="%s%d%d1" % (conta, c, s), ad_name="EX-C%d-CJ%d-AD1" % (c, s)))
    return out


def _atividades(conta):
    if conta in ("1006",):
        return []
    ev = []
    for i in range(6):
        t = (HOJE - timedelta(days=i % 3, hours=i)).strftime("%Y-%m-%dT%H:%M:%S+0000")
        ev.append({"event_type": "ad_account_billing_charge", "event_time": t,
                   "extra_data": json.dumps({"currency": "BRL", "new_value": random.randint(30000, 250000),
                                             "transaction_id": "x", "type": "payment_amount"})})
    if conta == "1003":
        ev.append({"event_type": "ad_account_billing_decline", "event_time": (HOJE - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S+0000"),
                   "extra_data": json.dumps({"currency": "BRL", "new_value": 21700})})
        ev.append({"event_type": "ad_account_update_status", "event_time": (HOJE - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%S+0000"),
                   "extra_data": json.dumps({"old_value": 1, "new_value": 3})})
    if conta == "1005":
        ev.append({"event_type": "ad_account_update_status", "event_time": (HOJE - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S+0000"),
                   "extra_data": json.dumps({"old_value": 1, "new_value": 2})})
    return ev


def _reprovados(conta):
    if conta != "1001":
        return []
    return [{"name": "EX-C2-CJ3-AD1", "effective_status": "DISAPPROVED",
             "ad_review_feedback": {"global": {"Afirmações de saúde": "O anúncio sugere resultado garantido."}},
             "campaign": {"name": "[EX] CAMPANHA 2"}, "adset": {"name": "EX-C2-CJ3"},
             "updated_time": HOJE.strftime("%Y-%m-%dT%H:%M:%S+0000")}]


def _responder(rel):
    caminho, _, qs = rel.partition("?")
    q = urllib.parse.parse_qs(qs)
    conta = caminho.split("/")[0].replace("act_", "")
    if caminho.endswith("/insights"):
        return _ads(conta)
    if caminho.endswith("/activities"):
        return _atividades(conta)
    if caminho.endswith("/ads"):
        return _reprovados(conta)
    return []


def _http_falso(url, data=None, tentativas=4):
    if "awesomeapi" in url:
        return {"USDBRL": {"bid": "5.42"}}
    if data:  # chamada em lote
        corpo = urllib.parse.parse_qs(data.decode())
        lote = json.loads(corpo["batch"][0])
        return [{"code": 200, "body": json.dumps({"data": _responder(p["relative_url"])})} for p in lote]
    if "me/adaccounts" in url:
        return {"data": [{
            "id": "act_" + c[0], "account_id": c[0], "name": c[1], "account_status": c[2],
            "disable_reason": c[3], "currency": c[4], "amount_spent": str(c[5]), "balance": str(c[6]),
            "spend_cap": str(c[7]), "is_prepay_account": False,
            "funding_source_details": {"display_string": c[8], "type": 1} if c[8] else None,
            "business": {"id": "9", "name": c[9]}, "timezone_name": "America/Sao_Paulo",
            "created_time": "2025-01-01T00:00:00-0300"} for c in CONTAS]}
    return {"data": []}


def dados_exemplo():
    coletor.http = _http_falso
    inicio = (HOJE - timedelta(days=DIAS)).strftime("%Y-%m-%d")
    return coletor.coletar({"META_TOKEN": "exemplo", "ALERTA_GASTO_SEM_VENDA": "300", "DATA_INICIO": inicio})
