#!/usr/bin/env python3
"""Coletor do Painel de Tráfego (Meta Ads). Só leitura.

Puxa da API do Meta, só a partir de DATA_INICIO:
- contas: status, cartão, saldo a pagar, limite, cobranças e mudanças de status;
- métricas por dia e por anúncio (gasto, cliques, CPC, CPM, IC, compras, vídeo para hook rate...);
- anúncios reprovados.
Gera data.json e painel.html (sem senha) na mesma pasta. O publicar.js cria a versão com senha.

Uso:  python3 coletor.py            (lê o .env ou as variáveis de ambiente)
      python3 coletor.py --exemplo  (dados fictícios, sem API)
"""
import json
import re
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

PASTA = os.path.dirname(os.path.abspath(__file__))
API = "https://graph.facebook.com/v25.0"
TZ_SP = timezone(timedelta(hours=-3))

STATUS = {
    1: "Ativa", 2: "Desativada", 3: "Saldo devedor", 7: "Em análise de risco",
    8: "Pagamento pendente", 9: "Período de carência", 100: "Encerrando",
    101: "Encerrada", 201: "Ativa", 202: "Encerrada",
}
MOTIVO = {
    0: "", 1: "Integridade de anúncios", 2: "Revisão de IP", 3: "Risco de pagamento",
    4: "Conta cinza desativada", 5: "Revisão de anúncios (AFC)", 6: "Integridade do negócio",
    7: "Encerrada permanentemente", 8: "Conta de revendedor não usada",
    9: "Conta não usada", 10: "Integridade da conta", 11: "Política de negócio",
}

ACC_FIELDS = ",".join([
    "id", "account_id", "name", "account_status", "disable_reason", "currency",
    "amount_spent", "balance", "spend_cap", "is_prepay_account",
    "funding_source_details", "business{id,name}", "timezone_name",
])
AD_FIELDS = ",".join([
    "campaign_id", "campaign_name", "objective", "adset_id", "adset_name", "ad_id", "ad_name",
    "spend", "impressions", "reach", "clicks", "inline_link_clicks", "outbound_clicks",
    "actions", "action_values", "video_thruplay_watched_actions",
    "video_p25_watched_actions", "video_p50_watched_actions",
    "video_p75_watched_actions", "video_p100_watched_actions",
])
CHAVES_ENV = ("META_TOKEN", "USD_BRL", "CONTAS", "ALERTA_GASTO_SEM_VENDA", "DATA_INICIO", "VTURB_TOKEN", "VTURB_PLAYER")

# Eventos de dinheiro que entrou no Meta (cobrança no cartão ou crédito pré-pago/Pix)
PAGAMENTO = ("ad_account_billing_charge", "funding_event_successful")
TIPOS_GUARDADOS = ("billing", "funding", "ad_account_update_status")

COMPRA = ("offsite_conversion.fb_pixel_purchase", "purchase", "omni_purchase")
IC = ("offsite_conversion.fb_pixel_initiate_checkout", "initiate_checkout", "omni_initiated_checkout")
LPV = ("landing_page_view", "omni_landing_page_view")
LEAD = ("offsite_conversion.fb_pixel_lead", "lead", "onsite_conversion.lead_grouped")
VIDEO3S = ("video_view",)


def ler_white():
    try:
        with open(os.path.join(PASTA, "white.json"), encoding="utf-8") as f:
            w = json.load(f)
        return {"anuncios": set(w.get("anuncios", [])), "imagens": list(w.get("imagens", [])),
                "hooks": {k: set(v) for k, v in (w.get("hooks_por_conta") or {}).items()},
                "hashes": set(w.get("hashes", [])), "posts": set(w.get("posts", []))}
    except (OSError, ValueError):
        return {"anuncios": set(), "imagens": [], "hooks": {}, "hashes": set(), "posts": set()}


def eh_white(conta_id, nome, img, hash_img=None, post=None):
    if post and post in WHITE["posts"]:
        return True
    if hash_img and hash_img in WHITE["hashes"]:
        return True
    if img and any(x.lower() in img.lower() for x in WHITE["imagens"]):
        return True
    if conta_id == "789503322573609" and nome in WHITE["anuncios"]:
        return True
    m = re.search(r"-HK(\d+)-", nome or "")
    return bool(m) and int(m.group(1)) in WHITE["hooks"].get(conta_id, set())


WHITE = ler_white()


# ---------------------------------------------------------------- utilidades
HIST_ARQ = os.path.join(PASTA, "historico_reprovados.json")
try:
    with open(HIST_ARQ, encoding="utf-8") as _f:
        HIST_REPROV = json.load(_f)
except (OSError, ValueError):
    HIST_REPROV = {}


def salvar_hist():
    with open(HIST_ARQ, "w", encoding="utf-8") as f:
        json.dump(HIST_REPROV, f, ensure_ascii=False, indent=1, sort_keys=True)


def ler_avisos():
    try:
        with open(os.path.join(PASTA, "avisos.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def ler_env():
    cfg = {}
    caminho = os.path.join(PASTA, ".env")
    if os.path.exists(caminho):
        with open(caminho, encoding="utf-8") as f:
            for linha in f:
                linha = linha.strip()
                if linha and not linha.startswith("#") and "=" in linha:
                    k, v = linha.split("=", 1)
                    cfg[k.strip()] = v.strip().strip('"').strip("'")
    for k in CHAVES_ENV:
        if os.environ.get(k):
            cfg[k] = os.environ[k]
    return cfg


def http(url, data=None, tentativas=4):
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, data=data)
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            corpo = e.read().decode("utf-8", "replace")
            try:
                err = json.loads(corpo).get("error", {})
            except ValueError:
                err = {"message": corpo[:300]}
            codigo = err.get("code")
            if codigo in (4, 17, 32, 613, 80000, 80004) and i < tentativas - 1:
                time.sleep(30 * (i + 1))  # limite de chamadas: espera e tenta de novo
                continue
            raise RuntimeError("Erro da API %s: %s" % (codigo, err.get("message", "")))
        except urllib.error.URLError:
            if i < tentativas - 1:
                time.sleep(5 * (i + 1))
                continue
            raise
    return {}


class Meta:
    def __init__(self, token):
        self.token = token
        self.chamadas = 0

    def get(self, caminho, **params):
        params["access_token"] = self.token
        self.chamadas += 1
        return http("%s/%s?%s" % (API, caminho, urllib.parse.urlencode(params)))

    def todas_paginas(self, caminho, **params):
        out, resp = [], self.get(caminho, **params)
        while True:
            out.extend(resp.get("data", []))
            prox = resp.get("paging", {}).get("next")
            if not prox:
                return out
            self.chamadas += 1
            resp = http(prox)

    def lote(self, pedidos):
        """pedidos: [(chave, caminho_relativo)] -> {chave: lista de dados | {"erro": msg}}.
        API em lote (até 50 por chamada), seguindo a paginação de cada resposta."""
        res = {}
        for i in range(0, len(pedidos), 50):
            parte = pedidos[i:i + 50]
            corpo = urllib.parse.urlencode({
                "access_token": self.token, "include_headers": "false",
                "batch": json.dumps([{"method": "GET", "relative_url": p[1]} for p in parte]),
            }).encode()
            self.chamadas += 1
            for (chave, _), r in zip(parte, http(API + "/", data=corpo)):
                if not r:
                    res[chave] = {"erro": "sem resposta (tempo esgotado no lote)"}
                    continue
                try:
                    body = json.loads(r.get("body") or "{}")
                except ValueError:
                    body = {}
                if r.get("code") != 200:
                    res[chave] = {"erro": body.get("error", {}).get("message", "erro %s" % r.get("code"))}
                    continue
                dados, prox = body.get("data", []), body.get("paging", {}).get("next")
                while prox:
                    self.chamadas += 1
                    pag = http(prox)
                    dados.extend(pag.get("data", []))
                    prox = pag.get("paging", {}).get("next")
                res[chave] = dados
        return res


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def acao(lista, *tipos):
    """Primeiro tipo de ação encontrado (evita somar pixel e omni em dobro)."""
    if not lista:
        return 0.0
    d = {a.get("action_type"): num(a.get("value")) for a in lista}
    for t in tipos:
        if t in d:
            return d[t]
    return 0.0


def soma_acoes(lista):
    return sum(num(a.get("value")) for a in (lista or []))


def metricas(l):
    return {
        "gasto": num(l.get("spend")),
        "impressoes": num(l.get("impressions")),
        "alcance": num(l.get("reach")),
        "cliques": num(l.get("clicks")),
        "cliques_link": num(l.get("inline_link_clicks")),
        "cliques_saida": soma_acoes(l.get("outbound_clicks")),
        "lpv": acao(l.get("actions"), *LPV),
        "ic": acao(l.get("actions"), *IC),
        "leads": acao(l.get("actions"), *LEAD),
        "interacoes": acao(l.get("actions"), "post_engagement"),
        "compras": acao(l.get("actions"), *COMPRA),
        "receita": acao(l.get("action_values"), *COMPRA),
        "video_3s": acao(l.get("actions"), *VIDEO3S),
        "thruplay": soma_acoes(l.get("video_thruplay_watched_actions")),
        "p25": soma_acoes(l.get("video_p25_watched_actions")),
        "p50": soma_acoes(l.get("video_p50_watched_actions")),
        "p75": soma_acoes(l.get("video_p75_watched_actions")),
        "p100": soma_acoes(l.get("video_p100_watched_actions")),
    }


def conferir(meta_total, linhas_conta):
    """Compara a soma das linhas por anúncio com o total que o Meta calcula para a conta."""
    if isinstance(meta_total, dict):
        return {"status": "sem_dados", "diferencas": [meta_total.get("erro", "")]}
    m = metricas((meta_total or [{}])[0] if meta_total else {})
    soma = {}
    for x in linhas_conta:
        for k in m:
            soma[k] = soma.get(k, 0.0) + (x.get(k) or 0.0)
    nomes = {"gasto": "gasto", "impressoes": "impressões", "cliques": "cliques", "cliques_link": "cliques no link",
             "lpv": "vis. página", "ic": "IC", "compras": "compras", "video_3s": "vis. 3s"}
    dif = []
    for k, n in nomes.items():
        a, b = soma.get(k, 0.0), m.get(k, 0.0)
        if abs(a - b) > max(0.011, abs(b) * 0.002):
            dif.append("%s: painel %.2f, Meta %.2f" % (n, a, b))
    return {"status": "diferente" if dif else "ok", "diferencas": dif,
            "meta": {k: m.get(k, 0.0) for k in nomes}}


def vturb(cfg, inicio, hoje, erros):
    """Plays, chegada ao pitch e conversões por dia, do player da VSL (API de Analytics do VTurb)."""
    tok = cfg.get("VTURB_TOKEN")
    if not tok:
        return None
    cab = {"X-Api-Token": tok, "X-Api-Version": "v1", "Content-Type": "application/json"}

    def chama(caminho, corpo=None, params=None):
        url = "https://analytics.vturb.net" + caminho + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, data=json.dumps(corpo).encode() if corpo is not None else None, headers=cab)
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    try:
        players = chama("/players/list", params={"start_date": "2025-01-01 00:00:00", "end_date": hoje + " 23:59:59", "timezone": "America/Sao_Paulo"})
        alvo = (cfg.get("VTURB_PLAYER") or "").strip().lower()
        p = next((x for x in players if alvo and (x.get("id", "").lower() == alvo or alvo in x.get("name", "").lower())), None)
        if not p:
            erros.append({"conta": "VTurb", "onde": "player", "erro": "defina VTURB_PLAYER (id ou parte do nome). Players: "
                          + "; ".join(x.get("name", "") for x in players[:15])})
            return {"players": [{"id": x.get("id"), "nome": x.get("name")} for x in players]}
        dias = chama("/sessions/stats_by_day", {"player_id": p["id"], "start_date": inicio + " 00:00:00", "end_date": hoje + " 23:59:59",
                                                 "timezone": "America/Sao_Paulo", "pitch_time": p.get("pitch_time"), "video_duration": p.get("duration")})
        return {"player": p.get("name"), "pitch_seg": p.get("pitch_time"), "duracao": p.get("duration"), "dias": [{
            "data": str(d.get("date_key", ""))[:10],
            "views": num(d.get("total_viewed_session_uniq") or d.get("total_viewed")),
            "plays": num(d.get("total_started_session_uniq") or d.get("total_started")),
            "pitch": num(d.get("total_over_pitch")),
            "cliques": num(d.get("total_clicked_session_uniq") or d.get("total_clicked")),
            "conversoes": num(d.get("total_conversions")),
        } for d in dias]}
    except Exception as e:  # noqa: BLE001
        erros.append({"conta": "VTurb", "onde": "VTurb", "erro": str(e)[:300]})
        return None


def cotacao(cfg):
    try:
        r = http("https://economia.awesomeapi.com.br/json/last/USD-BRL", tentativas=2)
        return float(r["USDBRL"]["bid"]), "AwesomeAPI"
    except Exception:  # noqa: BLE001 - tenta a segunda fonte
        pass
    try:
        r = http("https://open.er-api.com/v6/latest/USD", tentativas=2)
        return float(r["rates"]["BRL"]), "ExchangeRate-API"
    except Exception:  # noqa: BLE001 - qualquer falha cai no valor fixo
        return float(cfg.get("USD_BRL", "5.40")), "valor fixo"


# ---------------------------------------------------------------- coleta
def ler_campanhas():
    """Contas compartilhadas com outros produtos: só as campanhas listadas em campanhas.json."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "campanhas.json"), encoding="utf-8") as f:
            return {k: [str(x) for x in v] for k, v in json.load(f).items() if not k.startswith("_")}
    except (OSError, ValueError):
        return {}


SO_CAMP = ler_campanhas()


def filtro_camp(c, extra=None):
    """Parâmetro &filtering= que restringe às campanhas da lista (vazio se a conta entra inteira)."""
    ids = SO_CAMP.get(c.get("account_id"))
    regras = list(extra or [])
    if ids:
        regras.append({"field": "campaign.id", "operator": "IN", "value": ids})
    return "&filtering=" + urllib.parse.quote(json.dumps(regras)) if regras else ""


def coletar(cfg):
    meta = Meta(cfg["META_TOKEN"])
    agora = datetime.now(TZ_SP)
    hoje = agora.strftime("%Y-%m-%d")
    inicio = cfg.get("DATA_INICIO") or hoje
    erros = []

    contas = meta.todas_paginas("me/adaccounts", fields=ACC_FIELDS, limit=200)
    filtro = [c.strip().replace("act_", "") for c in cfg.get("CONTAS", "").split(",") if c.strip()]
    if filtro:
        contas = [c for c in contas if c.get("account_id") in filtro]
        faltando = set(filtro) - {c.get("account_id") for c in contas}
        for f in sorted(faltando):
            erros.append({"conta": f, "onde": "contas", "erro": "o token não enxerga esta conta"})

    faixa = urllib.parse.quote(json.dumps({"since": inicio, "until": hoje}))
    # métricas por anúncio e por dia, desde o início
    por_ad = meta.lote([(c["id"], "%s/insights?level=ad&time_increment=1&time_range=%s&fields=%s&limit=500%s"
                         % (c["id"], faixa, AD_FIELDS, filtro_camp(c))) for c in contas])
    # totais calculados pelo próprio Meta, por conta, para conferir a soma do painel
    totais_meta = meta.lote([(c["id"], "%s/insights?time_range=%s&fields=spend,impressions,clicks,inline_link_clicks,actions%s"
                              % (c["id"], faixa, filtro_camp(c))) for c in contas])
    # cobranças, cartão e status, desde o início
    ativ = meta.lote([(c["id"], "%s/activities?fields=event_type,event_time,extra_data&since=%s&limit=500"
                       % (c["id"], inicio)) for c in contas])
    # todos os anúncios (status, revisão, orçamento e horário de início)
    todos_ads = meta.lote([(c["id"], "%s/ads?fields=name,effective_status,configured_status,ad_review_feedback,"
                            "created_time,updated_time,creative{image_hash,effective_object_story_id,object_story_spec{link_data{image_hash}}},campaign{name,objective,status,effective_status,start_time,stop_time,"
                            "daily_budget,lifetime_budget,bid_strategy},adset{name,status,effective_status,start_time,"
                            "end_time,daily_budget,lifetime_budget,bid_amount,optimization_goal}&limit=200%s"
                            % (c["id"], filtro_camp(c, [{"field": "created_time", "operator": "GREATER_THAN",
                                "value": int(datetime.strptime(inicio, "%Y-%m-%d").replace(tzinfo=TZ_SP).timestamp()) - 86400}])))
                           for c in contas])

    # impressões e gasto de HOJE por anúncio (dia no fuso da conta)
    hoje_ads = meta.lote([(c["id"], "%s/insights?date_preset=today&level=ad&fields=ad_id,impressions,spend&limit=500%s"
                           % (c["id"], filtro_camp(c))) for c in contas])
    hoje_por_ad = {}
    for v in hoje_ads.values():
        for l in (v if isinstance(v, list) else []):
            hoje_por_ad[l.get("ad_id")] = (num(l.get("impressions")), num(l.get("spend")))
    saida_contas, linhas, cobrancas, status_hist, reprovados, anuncios = [], [], [], [], [], []
    for c in contas:
        cid, moeda = c["id"], c.get("currency", "BRL")
        fonte = c.get("funding_source_details") or {}

        dados = por_ad.get(cid)
        if isinstance(dados, dict):
            erros.append({"conta": c.get("name"), "onde": "métricas", "erro": dados["erro"]})
            dados = []
        for l in dados or []:
            linhas.append({
                "data": l.get("date_start"), "conta_id": c.get("account_id"), "conta": c.get("name"),
                "moeda": moeda,
                "campanha": l.get("campaign_name"), "campanha_id": l.get("campaign_id"),
                "objetivo": l.get("objective", ""),
                "conjunto": l.get("adset_name"), "conjunto_id": l.get("adset_id"),
                "anuncio": l.get("ad_name"), "anuncio_id": l.get("ad_id"),
                **metricas(l),
            })

        conferencia = conferir(totais_meta.get(cid), [x for x in linhas if x["conta_id"] == c.get("account_id")])
        if conferencia["status"] == "diferente":
            erros.append({"conta": c.get("name"), "onde": "conferência com o Meta",
                          "erro": "; ".join(conferencia["diferencas"])})

        pagos, ultima, falhas, estornos = 0.0, None, 0, 0.0
        evs = ativ.get(cid)
        if isinstance(evs, dict):
            erros.append({"conta": c.get("name"), "onde": "cobranças", "erro": evs["erro"]})
            evs = []
        for ev in evs or []:
            tipo = ev.get("event_type", "")
            if not any(t in tipo for t in TIPOS_GUARDADOS):
                continue
            try:
                extra = json.loads(ev.get("extra_data") or "{}")
            except ValueError:
                extra = {}
            if tipo == "ad_account_update_status":
                status_hist.append({
                    "conta": c.get("name"), "conta_id": c.get("account_id"), "data": ev.get("event_time"),
                    "de": STATUS.get(int(num(extra.get("old_value"))), extra.get("old_value")),
                    "para": STATUS.get(int(num(extra.get("new_value"))), extra.get("new_value")),
                })
                continue
            # cobrança: new_value; crédito pré-pago: amount; ambos em centavos. Cartão add/remove: sem valor.
            bruto = extra.get("new_value", extra.get("amount"))
            valor = num(bruto) / 100.0 if bruto is not None else None
            cobrancas.append({
                "conta": c.get("name"), "conta_id": c.get("account_id"), "moeda": extra.get("currency", moeda),
                "data": ev.get("event_time"), "tipo": tipo, "valor": valor,
                # o Meta só informa o cartão atual da conta; num cartão removido isso confundiria
                "cartao": fonte.get("display_string", "") if tipo in PAGAMENTO else "",
            })
            if tipo in PAGAMENTO and valor:
                pagos += valor
                if not ultima or ev.get("event_time", "") > ultima["data"]:
                    ultima = {"data": ev.get("event_time"), "valor": valor}
            elif "chargeback" in tipo or "refund" in tipo:
                estornos += valor or 0.0
            elif "fail" in tipo or "decline" in tipo:
                falhas += 1

        r = todos_ads.get(cid)
        if isinstance(r, dict):
            erros.append({"conta": c.get("name"), "onde": "anúncios", "erro": r["erro"]})
            r = []
        # imagem usada em cada anúncio (para reconhecer o "white")
        hash_ad = {}
        for ad in r or []:
            h = (ad.get("creative") or {}).get("image_hash") or (
                (((ad.get("creative") or {}).get("object_story_spec") or {}).get("link_data") or {}).get("image_hash"))
            if h and (ad.get("created_time") or "")[:10] >= inicio:
                hash_ad[ad.get("id")] = h
        nome_img = {}
        if hash_ad:
            try:
                for im in meta.get("%s/adimages" % cid, hashes=json.dumps(sorted(set(hash_ad.values()))),
                                   fields="hash,name").get("data", []):
                    nome_img[im.get("hash")] = im.get("name", "")
            except Exception as e:  # noqa: BLE001
                erros.append({"conta": c.get("name"), "onde": "imagens dos anúncios", "erro": str(e)})
        for ad in r or []:
            if (ad.get("created_time") or "")[:10] < inicio:
                continue  # anúncio antigo (de antes do início do painel)
            motivos = []
            for grupo in (ad.get("ad_review_feedback") or {}).values():
                if isinstance(grupo, dict):
                    motivos.extend("%s: %s" % (k, v) for k, v in grupo.items())
            camp, cj = ad.get("campaign") or {}, ad.get("adset") or {}
            orc = num(cj.get("daily_budget")) or num(camp.get("daily_budget"))
            orc_total = num(cj.get("lifetime_budget")) or num(camp.get("lifetime_budget"))
            inicios = [x for x in (camp.get("start_time"), cj.get("start_time")) if x]
            item = {
                "conta": c.get("name"), "conta_id": c.get("account_id"), "moeda": moeda,
                "id": ad.get("id"), "anuncio": ad.get("name"), "status": ad.get("effective_status"),
                "status_config": ad.get("configured_status"),
                "campanha": camp.get("name", ""), "campanha_status": camp.get("effective_status", ""),
                "campanha_id": camp.get("id", ""), "conjunto_id": cj.get("id", ""),
                "campanha_config": camp.get("status", ""), "conjunto_config": cj.get("status", ""),
                "objetivo": camp.get("objective", ""),
                "conjunto": cj.get("name", ""), "conjunto_status": cj.get("effective_status", ""),
                "inicio": max(inicios, key=lambda t: datetime.strptime(t, "%Y-%m-%dT%H:%M:%S%z")) if inicios else "",
                "fim": cj.get("end_time") or camp.get("stop_time") or "",
                "orcamento_dia": orc / 100.0 if orc else None,
                "orcamento_total": orc_total / 100.0 if orc_total else None,
                "orcamento_nivel": "conjunto" if (num(cj.get("daily_budget")) or num(cj.get("lifetime_budget"))) else "campanha",
                "lance": num(cj.get("bid_amount")) / 100.0 if cj.get("bid_amount") else None,
                "estrategia": camp.get("bid_strategy", ""), "otimizacao": cj.get("optimization_goal", ""),
                "motivo": " | ".join(motivos), "criado": ad.get("created_time", ""),
                "atualizado": ad.get("updated_time", ""),
            }
            item["hoje_impressoes"], item["hoje_gasto"] = hoje_por_ad.get(ad.get("id"), (0.0, 0.0))
            img = nome_img.get(hash_ad.get(ad.get("id")), "")
            item["imagem"] = img
            # a troca pela imagem white só aconteceu na EMAG 04 (os nomes se repetem nas outras contas)
            item["white"] = eh_white(c.get("account_id"), item["anuncio"], img, hash_ad.get(ad.get("id")),
                                     (ad.get("creative") or {}).get("effective_object_story_id"))
            # histórico: anúncio que já foi reprovado uma vez continua contado como reprovado
            if item["status"] == "DISAPPROVED" and item["id"] not in HIST_REPROV:
                HIST_REPROV[item["id"]] = {"conta": item["conta"], "anuncio": item["anuncio"],
                                           "motivo": item["motivo"][:300], "visto_em": agora.isoformat(timespec="minutes")}
            item["ja_reprovado"] = item["id"] in HIST_REPROV
            anuncios.append(item)
            if item["status"] in ("DISAPPROVED", "WITH_ISSUES", "PENDING_REVIEW"):
                reprovados.append(item)

        st = int(num(c.get("account_status")))
        saida_contas.append({
            "id": c.get("account_id"), "nome": c.get("name"),
            "bm": (c.get("business") or {}).get("name", ""),
            "status_cod": st, "status": STATUS.get(st, str(st)),
            "motivo": MOTIVO.get(int(num(c.get("disable_reason"))), ""),
            "moeda": moeda, "cartao": fonte.get("display_string", ""),
            "prepaga": bool(c.get("is_prepay_account")),
            "gasto_total": num(c.get("amount_spent")) / 100.0,
            "a_pagar": num(c.get("balance")) / 100.0,
            "limite": num(c.get("spend_cap")) / 100.0,
            "pago_periodo": pagos, "ultima_cobranca": ultima,
            "cobrancas_falhas": falhas, "estornos": estornos, "conferencia": conferencia,
        })

    dados_vturb = vturb(cfg, inicio, hoje, erros)
    usd, fonte_cot = cotacao(cfg)
    return {
        "gerado_em": agora.isoformat(timespec="seconds"), "inicio": inicio, "hoje": hoje,
        "cotacao_usd_brl": usd, "cotacao_fonte": fonte_cot,
        "alerta_gasto_sem_venda": float(cfg.get("ALERTA_GASTO_SEM_VENDA", "300")),
        "contas": saida_contas, "linhas": linhas, "cobrancas": cobrancas,
        "status_historico": status_hist, "reprovados": reprovados, "anuncios": anuncios, "erros": erros,
        "avisos": ler_avisos(), "historico_reprovados": HIST_REPROV, "chamadas_api": meta.chamadas, "vturb": dados_vturb,
    }


# ---------------------------------------------------------------- saída
def gerar_html(dados, destino=None):
    with open(os.path.join(PASTA, "painel_modelo.html"), encoding="utf-8") as f:
        modelo = f.read()
    js = json.dumps(dados, ensure_ascii=False).replace("</", "<\\/")
    destino = destino or PASTA
    os.makedirs(destino, exist_ok=True)
    with open(os.path.join(destino, "painel.html"), "w", encoding="utf-8") as f:
        f.write(modelo.replace("/*__DADOS__*/null", js))
    with open(os.path.join(destino, "data.json"), "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)
    # versão do expert: só gasto por dia (sem nomes de anúncio, conta ou campanha)
    fx = dados.get("cotacao_usd_brl") or 5.4
    gasto_dia, pixel_dia = {}, {}
    for r in dados.get("linhas", []):
        m = fx if r.get("moeda") == "USD" else 1
        gasto_dia[r["data"]] = round(gasto_dia.get(r["data"], 0) + (r.get("gasto") or 0) * m, 2)
        p = pixel_dia.setdefault(r["data"], {"n": 0, "valor": 0})
        p["n"] += r.get("compras") or 0
        p["valor"] = round(p["valor"] + (r.get("receita") or 0) * m, 2)
    exp = {"gerado_em": dados["gerado_em"], "inicio": dados["inicio"], "hoje": dados["hoje"],
           "cotacao_usd_brl": fx, "gasto_dia": gasto_dia, "pixel_dia": pixel_dia}
    with open(os.path.join(PASTA, "expert_modelo.html"), encoding="utf-8") as f:
        modelo_exp = f.read()
    with open(os.path.join(destino, "expert.html"), "w", encoding="utf-8") as f:
        f.write(modelo_exp.replace("/*__DADOS__*/null", json.dumps(exp, ensure_ascii=False).replace("</", "<\\/")))


def main():
    destino = None
    if "--saida" in sys.argv:
        destino = sys.argv[sys.argv.index("--saida") + 1]
    if "--exemplo" in sys.argv:
        from exemplo import dados_exemplo
        dados = dados_exemplo()
    else:
        cfg = ler_env()
        if not cfg.get("META_TOKEN"):
            sys.exit("Falta o META_TOKEN (no .env ou como variável de ambiente).")
        dados = coletar(cfg)
        salvar_hist()
    gerar_html(dados, destino)
    print("Painel gerado (%d contas, %d linhas, %d chamadas à API, %d erros, desde %s)" % (
        len(dados["contas"]), len(dados["linhas"]), dados.get("chamadas_api", 0),
        len(dados["erros"]), dados["inicio"]))
    if dados["erros"]:
        for e in dados["erros"]:
            print("  erro:", e["conta"], "-", e["onde"], "-", e["erro"])


if __name__ == "__main__":
    main()
