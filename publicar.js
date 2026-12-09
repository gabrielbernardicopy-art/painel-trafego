// Criptografa o painel.html com senha (AES-GCM 256, chave PBKDF2-SHA256 600 mil rodadas)
// e gera uma página que só mostra o painel depois de digitar a senha.
// Uso: PAINEL_SENHA=... node publicar.js entrada/painel.html saida/index.html
const fs = require("fs"), path = require("path"), crypto = require("crypto");
const [, , entrada, saida] = process.argv;
const senha = process.env.PAINEL_SENHA;
if (!senha || senha.length < 8) { console.error("Falta PAINEL_SENHA (mínimo 8 caracteres)."); process.exit(1); }
const ITER = 600000;
const sal = crypto.randomBytes(16), iv = crypto.randomBytes(12);
const chave = crypto.pbkdf2Sync(senha, sal, ITER, 32, "sha256");
const c = crypto.createCipheriv("aes-256-gcm", chave, iv);
const cifrado = Buffer.concat([c.update(fs.readFileSync(entrada)), c.final(), c.getAuthTag()]);
const b = x => x.toString("base64");
const pagina = `<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow"><title>Painel de Tráfego</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;font:15px -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:#f6f7f9;color:#16181d}
@media (prefers-color-scheme:dark){body{background:#0f1115;color:#e8eaee}form{background:#171a21!important;border-color:#2a2f3a!important}input{background:#0f1115;color:#e8eaee;border-color:#2a2f3a!important}}
form{background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:24px;width:min(340px,90vw)}h1{font-size:18px;margin:0 0 14px}
input,button{width:100%;font:inherit;padding:10px;border-radius:8px;border:1px solid #e5e7eb;box-sizing:border-box}button{margin-top:10px;background:#1d4ed8;color:#fff;border:0;cursor:pointer}
p{color:#b91c1c;font-size:13px;min-height:18px;margin:8px 0 0}label{display:flex;gap:6px;align-items:center;font-size:13px;margin-top:10px;color:#6b7280}label input{width:auto}</style></head>
<body><form id="f"><h1>Painel de Tráfego</h1><input type="password" id="s" placeholder="Senha" autofocus autocomplete="current-password">
<label><input type="checkbox" id="lem"> lembrar neste aparelho</label><button>Entrar</button><p id="m"></p></form>
<script>
const SAL="${b(sal)}",IV="${b(iv)}",DADOS="${b(cifrado)}",ITER=${ITER};
const u=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
async function abrir(senha,lembrar){
  const base=await crypto.subtle.importKey("raw",new TextEncoder().encode(senha),"PBKDF2",false,["deriveKey"]);
  const k=await crypto.subtle.deriveKey({name:"PBKDF2",salt:u(SAL),iterations:ITER,hash:"SHA-256"},base,{name:"AES-GCM",length:256},false,["decrypt"]);
  const html=new TextDecoder().decode(await crypto.subtle.decrypt({name:"AES-GCM",iv:u(IV)},k,u(DADOS)));
  if(lembrar)localStorage.setItem("painel_s",senha);
  document.open();document.write(html);document.close();
}
document.getElementById("f").onsubmit=async e=>{e.preventDefault();const m=document.getElementById("m");m.textContent="Abrindo...";
  try{await abrir(document.getElementById("s").value,document.getElementById("lem").checked)}catch(x){m.textContent="Senha errada."}};
const g=localStorage.getItem("painel_s");if(g)abrir(g,false).catch(()=>localStorage.removeItem("painel_s"));
</script></body></html>`;
fs.mkdirSync(path.dirname(saida), {recursive: true});
fs.writeFileSync(saida, pagina);
console.log("Página com senha gerada:", saida, "(" + Math.round(pagina.length / 1024) + " KB)");
