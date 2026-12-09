// Ações do Painel de Tráfego no Meta: pausar/ativar e mudar orçamento diário.
// O token do Meta fica só aqui (secret META_TOKEN). Toda ação exige a senha do painel (secret SENHA_HASH = sha256 da senha).
// POST /acao  {senha, tipo: "status"|"orcamento", id, valor, quem}
// POST /log   {senha} -> últimas ações
const ORIGENS = ["https://gabrielbernardicopy-art.github.io"];
const G = "https://graph.facebook.com/v25.0/";

function cab(req) {
  const o = req.headers.get("origin") || "";
  return {
    "access-control-allow-origin": ORIGENS.includes(o) || o.startsWith("http://127.0.0.1:") ? o : ORIGENS[0],
    "access-control-allow-methods": "POST, OPTIONS",
    "access-control-allow-headers": "content-type",
    "cache-control": "no-store",
    "content-type": "application/json; charset=utf-8",
  };
}
const resp = (req, obj, st = 200) => new Response(JSON.stringify(obj), {status: st, headers: cab(req)});

async function sha(t) {
  const b = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(t));
  return [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, "0")).join("");
}
function igual(a, b) {
  if (a.length !== b.length) return false;
  let d = 0; for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

async function meta(env, caminho, params = {}, metodo = "GET") {
  const u = new URL(G + caminho);
  const corpo = new URLSearchParams({...params, access_token: env.META_TOKEN});
  let r;
  if (metodo === "GET") { for (const [k, v] of corpo) u.searchParams.set(k, v); r = await fetch(u); }
  else r = await fetch(u, {method: "POST", body: corpo});
  const j = await r.json();
  if (j.error) throw new Error(j.error.error_user_msg || j.error.message);
  return j;
}

// lê o item no nível informado pelo painel (anuncio, conjunto ou campanha)
const CAMPOS = {
  anuncio: "name,status,effective_status,account_id,campaign_id,adset_id",
  conjunto: "name,status,effective_status,account_id,campaign_id,daily_budget,lifetime_budget",
  campanha: "name,status,effective_status,account_id,daily_budget,lifetime_budget",
};
async function objeto(env, id, nivel) {
  if (!CAMPOS[nivel]) throw new Error("nível inválido");
  const o = await meta(env, id, {fields: CAMPOS[nivel]});
  if (!o.account_id) throw new Error("item não encontrado");
  o.nivel = nivel;
  if (nivel === "campanha") o.campaign_id = o.id;
  return o;
}

function permitido(env, o) {
  const contas = env.CONTAS.split(",").map(s => s.trim());
  if (!contas.includes(String(o.account_id))) return "conta fora do painel";
  const so = {};
  for (const p of (env.SO_CAMP || "").split(",")) { const [c, k] = p.split(":"); if (c && k) (so[c.trim()] ||= []).push(k.trim()); }
  if (so[o.account_id] && !so[o.account_id].includes(String(o.campaign_id))) return "campanha de outro produto nesta conta";
  return "";
}

// registro numa chave só (o list() do KV tem limite diário baixo)
async function registra(env, reg) {
  let l = [];
  try { l = JSON.parse(await env.LOG.get("acoes") || "[]"); } catch { l = []; }
  l.unshift(reg);
  await env.LOG.put("acoes", JSON.stringify(l.slice(0, 300)));
}

export default {
  async fetch(req, env) {
    if (req.method === "OPTIONS") return new Response(null, {headers: cab(req)});
    const url = new URL(req.url);
    if (req.method !== "POST" || !["/acao", "/log", "/entrar"].includes(url.pathname)) return resp(req, {erro: "não encontrado"}, 404);

    // trava contra tentativa de senha: 5 erros por IP em 15 min
    const ip = req.headers.get("cf-connecting-ip") || "?";
    const kErr = "erro:" + ip;
    const erros = +(await env.LOG.get(kErr) || 0);
    if (erros >= 5) return resp(req, {erro: "muitas tentativas; espere 15 minutos"}, 429);

    let b; try { b = await req.json(); } catch { return resp(req, {erro: "corpo inválido"}, 400); }
    if (!b.senha || !igual(await sha(String(b.senha)), env.SENHA_HASH || "x")) {
      await env.LOG.put(kErr, String(erros + 1), {expirationTtl: 900});
      return resp(req, {erro: "senha incorreta"}, 401);
    }
    if (url.pathname === "/entrar") return resp(req, {ok: true});

    if (url.pathname === "/log") {
      let l = [];
      try { l = JSON.parse(await env.LOG.get("acoes") || "[]"); } catch { l = []; }
      return resp(req, {acoes: l.slice(0, 50)});
    }

    try {
      const id = String(b.id || "").replace(/\D/g, "");
      if (!id) return resp(req, {erro: "id faltando"}, 400);
      const o = await objeto(env, id, String(b.nivel || ""));
      const neg = permitido(env, o);
      if (neg) return resp(req, {erro: "não permitido: " + neg}, 403);
      const reg = {quando: new Date().toISOString(), quem: String(b.quem || "").slice(0, 40), ip, nivel: o.nivel, id, nome: o.name, conta: o.account_id};

      if (b.tipo === "status") {
        const novo = b.valor === "ACTIVE" ? "ACTIVE" : b.valor === "PAUSED" ? "PAUSED" : "";
        if (!novo) return resp(req, {erro: "status inválido"}, 400);
        await meta(env, id, {status: novo}, "POST");
        const depois = await meta(env, id, {fields: "status,effective_status"});
        await registra(env, {...reg, acao: "status", de: o.status, para: depois.status});
        return resp(req, {ok: true, nivel: o.nivel, nome: o.name, de: o.status, status: depois.status, effective_status: depois.effective_status});
      }

      if (b.tipo === "orcamento") {
        if (o.nivel === "anuncio") return resp(req, {erro: "anúncio não tem orçamento; mude no conjunto ou na campanha"}, 400);
        if (!o.daily_budget) return resp(req, {erro: o.lifetime_budget ? "este item usa orçamento total, não diário" : "o orçamento não fica neste nível"}, 400);
        const v = Number(b.valor);
        if (!(v >= 1) || v > Number(env.ORC_MAX || 1000)) return resp(req, {erro: `orçamento precisa ficar entre 1 e ${env.ORC_MAX}`}, 400);
        const cent = Math.round(v * 100);
        await meta(env, id, {daily_budget: String(cent)}, "POST");
        const depois = await meta(env, id, {fields: "daily_budget"});
        await registra(env, {...reg, acao: "orcamento", de: o.daily_budget / 100, para: depois.daily_budget / 100});
        return resp(req, {ok: true, nivel: o.nivel, nome: o.name, de: o.daily_budget / 100, orcamento: depois.daily_budget / 100});
      }
      return resp(req, {erro: "tipo inválido"}, 400);
    } catch (e) {
      return resp(req, {erro: "Meta: " + e.message}, 502);
    }
  },
};
