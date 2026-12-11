// Receptor do webhook da Hubla para o Painel de Tráfego.
// POST /hubla  -> valida o cabeçalho x-hubla-token e guarda a venda (sem dados pessoais na saída pública)
// GET  /vendas?desde=AAAA-MM-DD -> lista as vendas (só campos de negócio: hora, tipo, produto, valor, UTMs)
const ORIGENS = ["https://gabrielbernardicopy-art.github.io"];

function cors(req) {
  const o = req.headers.get("origin") || "";
  return {
    "access-control-allow-origin": ORIGENS.includes(o) ? o : ORIGENS[0],
    "access-control-allow-methods": "GET, OPTIONS",
    "cache-control": "no-store",
    "content-type": "application/json; charset=utf-8",
  };
}

// procura a primeira chave com esse nome em qualquer nível do JSON
function achar(obj, nomes, prof = 0) {
  if (!obj || typeof obj !== "object" || prof > 6) return undefined;
  for (const n of nomes) if (obj[n] !== undefined && obj[n] !== null && obj[n] !== "") return obj[n];
  for (const v of Object.values(obj)) {
    const r = achar(v, nomes, prof + 1);
    if (r !== undefined) return r;
  }
  return undefined;
}

function utms(obj) {
  const out = {};
  const u = achar(obj, ["utm", "utms", "tracking"]);
  if (u && typeof u === "object") for (const k of ["source", "medium", "campaign", "content", "term"])
    if (u[k] !== undefined && u[k] !== null && typeof u[k] !== "object") out["utm_" + k] = String(u[k]).slice(0, 300);
  for (const k of ["utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "src", "sck"]) {
    const camel = k.replace(/_(\w)/g, (_, c) => c.toUpperCase());
    const v = achar(obj, [k, camel]);
    if (v !== undefined && typeof v !== "object" && !out[k]) out[k] = String(v).slice(0, 300);
  }
  return out;
}

function resumir(body) {
  const tipo = body.type || body.event_type || achar(body, ["type"]) || "desconhecido";
  const ev = body.event || body.data || body;
  const centavos = achar(ev, ["totalCents", "total_cents", "amountCents", "subtotalCents"]);
  const valorBruto = achar(ev, ["totalValue", "total_value", "amount", "value"]);
  let valor = null;
  if (typeof centavos === "number") valor = centavos / 100;
  else if (typeof valorBruto === "number") valor = valorBruto;
  else if (valorBruto && typeof valorBruto === "object") {
    const c = achar(valorBruto, ["totalCents", "cents"]); if (typeof c === "number") valor = c / 100;
  }
  const produto = (ev.product && ev.product.name) || (ev.products && ev.products[0] && ev.products[0].name)
    || achar(ev, ["productName", "product_name", "offerName"]) || "";
  return {
    id: String((ev.invoice && ev.invoice.id) || achar(ev, ["invoiceId", "invoice_id", "transactionId", "transaction_id", "saleId"])
      || ev.id || crypto.randomUUID()),
    tipo, produto: String(produto).slice(0, 200),
    produto_id: String((ev.product && ev.product.id) || (ev.products && ev.products[0] && ev.products[0].id)
      || achar(ev, ["productId", "product_id"]) || ""),
    valor,
    metodo: String(achar(ev, ["paymentMethod", "payment_method", "method"]) || ""),
    utm: utms(ev),
  };
}

// só os produtos da Aline (ids ou nomes em PRODUTOS, separados por vírgula). Vazio = todos.
function doPainel(v, env) {
  const lista = (env.PRODUTOS || "").split(",").map(x => x.trim().toLowerCase()).filter(Boolean);
  if (!lista.length) return true;
  const id = (v.produto_id || "").toLowerCase(), nome = (v.produto || "").toLowerCase();
  return lista.some(p => p === id || (p.length > 5 && nome.includes(p)));
}

// Cota grátis do KV: 1.000 listagens/dia. Por isso:
// 1) cada venda vai com um resumo no "metadata" da chave, e a listagem já traz tudo, sem ler chave por chave;
// 2) a lista fica 2 min em cache, então no máximo ~720 listagens/dia, com qualquer número de abas abertas.
const CACHE_SEG = 120;
function meta(v) {
  const m = {...v, utm: {...v.utm}};
  for (const lim of [300, 120, 60, 30]) {
    for (const k in m.utm) m.utm[k] = String(m.utm[k]).slice(0, lim);
    if (JSON.stringify(m).length <= 1000) return m;
  }
  return undefined; // grande demais: a leitura cai na chave inteira
}
async function listaCache(env, ctx) {
  const cache = caches.default, chave = new Request("https://cache.interno/vendas-todas");
  const hit = await cache.match(chave);
  if (hit) return hit.json();
  const out = [];
  let cursor;
  do {
    const pag = await env.VENDAS.list({prefix: "v:", cursor});
    for (const k of pag.keys) {
      let v = k.metadata;
      if (!v) { // venda antiga, sem resumo: lê uma vez e regrava com o resumo
        v = await env.VENDAS.get(k.name, "json");
        if (v) { const m = meta(v); if (m) ctx.waitUntil(env.VENDAS.put(k.name, JSON.stringify(v), {metadata: m})); }
      }
      if (v) out.push(v);
    }
    cursor = pag.list_complete ? null : pag.cursor;
  } while (cursor);
  ctx.waitUntil(cache.put(chave, new Response(JSON.stringify(out), {headers: {"cache-control": "max-age=" + CACHE_SEG}})));
  return out;
}

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    if (req.method === "OPTIONS") return new Response(null, {headers: cors(req)});

    if (req.method === "POST" && url.pathname === "/hubla") {
      const tok = req.headers.get("x-hubla-token") || "";
      if (!env.HUBLA_TOKEN || tok.trim() !== env.HUBLA_TOKEN.trim()) {
        // diagnóstico sem expor o token: só tamanho e começo do hash
        const h = async x => [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(x)))].slice(0, 4).map(b => b.toString(16).padStart(2, "0")).join("");
        const cab = [...req.headers.keys()].filter(k => /token|auth|signature|hubla/i.test(k));
        console.log(JSON.stringify({diag: "401", cabecalhos: cab, recebido_tam: tok.length, esperado_tam: (env.HUBLA_TOKEN || "").length,
          recebido_hash: tok ? await h(tok.trim()) : "", esperado_hash: await h((env.HUBLA_TOKEN || "").trim())}));
        return new Response("token inválido", {status: 401});
      }
      let body;
      try { body = await req.json(); } catch (e) { return new Response("json inválido", {status: 400}); }
      const agora = new Date().toISOString();
      const v = {...resumir(body), recebido: agora,
        teste: /true|1/i.test(req.headers.get("x-hubla-sandbox") || "") || /tester|sandbox/i.test(JSON.stringify(body).slice(0, 5000))};
      await env.VENDAS.put(`v:${agora}:${v.id}:${v.tipo}`, JSON.stringify(v), {metadata: meta(v)});
      // cópia completa só para ajustar a leitura; some em 7 dias e nunca sai pelo GET
      await env.VENDAS.put(`bruto:${agora}:${v.id}`, JSON.stringify(body).slice(0, 20000), {expirationTtl: 604800});
      return new Response("ok", {status: 200});
    }

    if (req.method === "GET" && url.pathname === "/vendas") {
      const desde = (url.searchParams.get("desde") || "2026-12-08").slice(0, 10);
      const testes = url.searchParams.get("testes") === "1";
      const todas = await listaCache(env, ctx);
      const out = todas.filter(v => v.recebido.slice(0, 10) >= desde && doPainel(v, env) && (!v.teste || testes));
      return new Response(JSON.stringify({vendas: out}), {headers: cors(req)});
    }

    return new Response("Painel de Tráfego · receptor Hubla", {status: 200});
  },
};
