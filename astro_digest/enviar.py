"""Página "Enviar paper" do site: arraste um PDF (ou cole um link do arXiv) e a análise roda sozinha.

O site é estático (GitHub Pages), então não guarda nenhuma chave. Quem envia usa um token do GitHub
próprio (fine-grained, só este repositório, permissões Contents e Actions: read and write), colado uma
vez e salvo só no navegador. Com ele, a página:

1. sobe o PDF para o branch `entrada` (pasta uploads/) pela API do GitHub;
2. dispara o workflow "Analisar paper avulso" (workflow_dispatch) com o caminho do arquivo;
3. calcula o ID que a página vai ter (pdf-<sha1 do arquivo>[:10], o mesmo de `avulso.id_pdf`) e fica
   conferindo até a página `avulsos/<id>.html` ir ao ar.

O workflow apaga o PDF do branch `entrada` depois da análise. Sem token, a página não faz nada: visitantes
não conseguem gastar os créditos do LLM.
"""

from __future__ import annotations

import json

TEXTOS = {
    "pt": {
        "title": "astro-digest · enviar paper", "nav": "Enviar",
        "h1": "Enviar um paper",
        "hero": "Arraste um PDF ou cole um link do arXiv. A análise em três passagens fica pronta em poucos minutos, "
                "aqui no site e no seu e-mail.",
        "drop": "Arraste o PDF aqui ou clique para escolher",
        "or": "ou",
        "arxiv": "Link ou ID do arXiv",
        "arxiv_ph": "ex.: 2412.01234 ou https://arxiv.org/abs/2412.01234",
        "titulo": "Título (opcional, ajuda com PDFs sem metadados)",
        "send": "Analisar",
        "token_sum": "Token do GitHub",
        "token_help": "Só o dono do repositório consegue enviar. Crie um token fine-grained em "
                      "<a href='https://github.com/settings/personal-access-tokens/new'>github.com/settings/tokens</a>, "
                      "só para o repositório astro-digest, com as permissões <b>Contents</b> e <b>Actions</b> em "
                      "<i>Read and write</i>. Ele fica salvo só neste navegador.",
        "token_ph": "github_pat_...",
        "remember": "Lembrar neste navegador",
        "forget": "Esquecer token",
        "public": "O repositório é público: o PDF fica visível por alguns minutos, até a análise terminar e o arquivo "
                  "ser apagado. Use com papers abertos (arXiv, acesso aberto).",
        "s_need_token": "Cole o seu token do GitHub (em \"Token do GitHub\", abaixo).",
        "s_need_input": "Escolha um PDF ou cole um link do arXiv.",
        "s_not_pdf": "Esse arquivo não é um PDF.",
        "s_big": "PDF grande demais (máximo 20 MB).",
        "s_bad_arxiv": "Não reconheci esse link/ID do arXiv.",
        "s_upload": "Enviando o PDF…",
        "s_dispatch": "Disparando a análise…",
        "s_wait": "Análise em andamento (leva uns 3 a 6 minutos). Esta página avisa quando ficar pronta.",
        "s_run": "Acompanhar no GitHub Actions",
        "s_ready": "Pronto! Abrir a análise →",
        "s_timeout": "Está demorando mais que o normal. Veja o andamento no GitHub Actions; se falhou, o log diz o motivo.",
        "s_401": "Token inválido ou expirado.",
        "s_403": "O token não tem permissão. Confira: só este repositório, Contents e Actions em Read and write.",
        "s_err": "Erro do GitHub:",
        "s_exists": "Este paper já foi analisado:",
    },
    "en": {
        "title": "astro-digest · send a paper", "nav": "Send",
        "h1": "Send a paper",
        "hero": "Drop a PDF or paste an arXiv link. The three-pass analysis is ready in a few minutes, here on the "
                "site and in your inbox.",
        "drop": "Drop the PDF here or click to choose",
        "or": "or",
        "arxiv": "arXiv link or ID",
        "arxiv_ph": "e.g. 2412.01234 or https://arxiv.org/abs/2412.01234",
        "titulo": "Title (optional, helps with PDFs without metadata)",
        "send": "Analyze",
        "token_sum": "GitHub token",
        "token_help": "Only the repository owner can send papers. Create a fine-grained token at "
                      "<a href='https://github.com/settings/personal-access-tokens/new'>github.com/settings/tokens</a>, "
                      "for the astro-digest repository only, with <b>Contents</b> and <b>Actions</b> set to "
                      "<i>Read and write</i>. It is stored only in this browser.",
        "token_ph": "github_pat_...",
        "remember": "Remember in this browser",
        "forget": "Forget token",
        "public": "The repository is public: the PDF is visible for a few minutes, until the analysis finishes and the "
                  "file is deleted. Use it with open papers (arXiv, open access).",
        "s_need_token": "Paste your GitHub token (under \"GitHub token\", below).",
        "s_need_input": "Choose a PDF or paste an arXiv link.",
        "s_not_pdf": "This file is not a PDF.",
        "s_big": "PDF too large (20 MB max).",
        "s_bad_arxiv": "I could not recognize this arXiv link/ID.",
        "s_upload": "Uploading the PDF…",
        "s_dispatch": "Starting the analysis…",
        "s_wait": "Analysis running (about 3 to 6 minutes). This page will tell you when it is ready.",
        "s_run": "Follow it on GitHub Actions",
        "s_ready": "Done! Open the analysis →",
        "s_timeout": "This is taking longer than usual. Check GitHub Actions; if it failed, the log says why.",
        "s_401": "Invalid or expired token.",
        "s_403": "The token lacks permission. Check: this repository only, Contents and Actions set to Read and write.",
        "s_err": "GitHub error:",
        "s_exists": "This paper was already analyzed:",
    },
}

CSS = """
.send-form{display:flex;flex-direction:column;gap:14px}
.drop{display:flex;align-items:center;justify-content:center;text-align:center;min-height:150px;padding:20px;
border:2px dashed var(--line);border-radius:14px;color:var(--muted);cursor:pointer;background:var(--bg);font-size:15px}
.drop:hover,.drop.over{border-color:var(--accent);color:var(--accent);background:var(--accent-soft)}
.drop.has{border-style:solid;border-color:var(--good);color:var(--good);background:var(--good-soft);font-weight:600}
.or{text-align:center;color:var(--muted);font-size:13px;text-transform:uppercase;letter-spacing:.08em}
.send-form label{font-size:13px;font-weight:600;color:var(--muted);display:block;margin-bottom:4px}
.send-form input[type=text],.send-form input[type=password]{width:100%;font:inherit;font-size:15px;padding:9px 12px;
border:1px solid var(--line);border-radius:10px;background:var(--card);color:var(--fg)}
.send-form input:focus{outline:2px solid var(--accent);outline-offset:1px}
.btn{font:inherit;font-weight:700;font-size:15px;border:0;border-radius:10px;padding:11px 18px;background:var(--accent);
color:#fff;cursor:pointer;align-self:flex-start}
.btn:disabled{opacity:.6;cursor:default}.btn-ghost{background:transparent;color:var(--muted);border:1px solid var(--line);
font-weight:600;font-size:13px;padding:6px 12px}
.token{border-top:1px solid var(--line);padding-top:12px}.token summary{cursor:pointer;font-weight:600;font-size:14px}
.token p{font-size:13.5px;color:var(--muted)}.token .row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:8px}
.token .row label{display:inline;font-weight:400;margin:0}
.status{border-radius:10px;padding:12px 14px;font-size:14.5px}.status:empty{display:none}
.status.info{background:var(--accent-soft)}.status.ok{background:var(--good-soft);color:var(--good)}
.status.err{background:var(--warn-soft);color:var(--warn)}.status a{font-weight:700}
"""

# JS sem dependências. Os textos vêm de T (JSON) e as constantes de C, injetados pelo Python.
JS = r"""
(function(){
var T=__T__, C=__C__;
var $=function(id){return document.getElementById(id)};
var file=null, drop=$('drop'), inp=$('pdf'), st=$('status'), btn=$('send'), tok=$('token'), rem=$('remember');
var saved=localStorage.getItem('gh_token')||sessionStorage.getItem('gh_token')||'';
if(saved){tok.value=saved;rem.checked=!!localStorage.getItem('gh_token')}else{$('tokbox').open=true}
function say(cls,html){st.className='status '+cls;st.innerHTML=html}
function pick(f){file=f||null;drop.classList.toggle('has',!!file);drop.textContent=file?('📄 '+file.name):T.drop}
drop.addEventListener('click',function(){inp.click()});
drop.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();inp.click()}});
inp.addEventListener('change',function(){pick(inp.files[0])});
['dragenter','dragover'].forEach(function(ev){drop.addEventListener(ev,function(e){e.preventDefault();drop.classList.add('over')})});
['dragleave','drop'].forEach(function(ev){drop.addEventListener(ev,function(e){e.preventDefault();drop.classList.remove('over')})});
drop.addEventListener('drop',function(e){if(e.dataTransfer.files.length)pick(e.dataTransfer.files[0])});
$('forget').addEventListener('click',function(){localStorage.removeItem('gh_token');sessionStorage.removeItem('gh_token');tok.value='';$('tokbox').open=true});

function api(method,path,body){
  return fetch('https://api.github.com/repos/'+C.repo+path,{method:method,headers:{
    'Authorization':'Bearer '+tok.value.trim(),'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'},
    body:body?JSON.stringify(body):undefined}).then(function(r){
      if(r.ok||r.status===404&&method==='GET')return r.status===204?{}:r.json().then(function(j){j.__status=r.status;return j},function(){return{__status:r.status}});
      if(r.status===401)throw new Error(T.s_401);
      if(r.status===403||r.status===404)throw new Error(T.s_403);
      return r.text().then(function(t){var m=t;try{m=JSON.parse(t).message}catch(e){}throw new Error(T.s_err+' '+r.status+' '+m)});
    });
}
function hex(buf){return Array.prototype.map.call(new Uint8Array(buf),function(b){return('0'+b.toString(16)).slice(-2)}).join('')}
function b64(buf){var s='',a=new Uint8Array(buf),n=0x8000;for(var i=0;i<a.length;i+=n)s+=String.fromCharCode.apply(null,a.subarray(i,i+n));return btoa(s)}
function arxivId(s){var m=/(?:arxiv\.org\/(?:abs|pdf|html)\/|arxiv:\s*|^|\s)((?:[a-z\-]+(?:\.[A-Z]{2})?\/\d{7})|(?:\d{4}\.\d{4,5}))(v\d+)?/i.exec(s||'');return m?m[1]:null}
function ensureBranch(){
  return api('GET','/git/ref/heads/'+C.branch).then(function(r){
    if(r.__status!==404)return;
    return api('GET','/git/ref/heads/main').then(function(m){return api('POST','/git/refs',{ref:'refs/heads/'+C.branch,sha:m.object.sha})});
  });
}
function exists(url){return fetch(url,{method:'HEAD',cache:'no-store'}).then(function(r){return r.ok},function(){return false})}
function poll(url,t0){
  if(Date.now()-t0>15*60*1000){say('err',T.s_timeout+' <a href="'+C.runs+'">'+T.s_run+'</a>');btn.disabled=false;return}
  exists(url).then(function(ok){
    if(ok){say('ok','<a href="'+url+'">'+T.s_ready+'</a>');btn.disabled=false}
    else setTimeout(function(){poll(url,t0)},20000);
  });
}
$('form').addEventListener('submit',function(e){
  e.preventDefault();
  var token=tok.value.trim(), link=$('arxiv').value.trim(), titulo=$('titulo').value.trim();
  if(!token){$('tokbox').open=true;return say('err',T.s_need_token)}
  if(!file&&!link)return say('err',T.s_need_input);
  if(rem.checked){localStorage.setItem('gh_token',token);sessionStorage.removeItem('gh_token')}
  else{sessionStorage.setItem('gh_token',token);localStorage.removeItem('gh_token')}
  btn.disabled=true;
  var job;
  if(file){
    if(file.size>20*1024*1024){btn.disabled=false;return say('err',T.s_big)}
    job=file.arrayBuffer().then(function(buf){
      var head=String.fromCharCode.apply(null,new Uint8Array(buf.slice(0,4)));
      if(head!=='%PDF')throw new Error(T.s_not_pdf);
      return crypto.subtle.digest('SHA-1',buf).then(function(h){
        var id='pdf-'+hex(h).slice(0,10), path='uploads/'+Date.now()+'-'+id+'.pdf';
        say('info',T.s_upload);
        return ensureBranch().then(function(){
          return api('PUT','/contents/'+path,{message:'Upload '+id,content:b64(buf),branch:C.branch});
        }).then(function(){return{id:id,inputs:{arquivo:path,fonte:'',titulo:titulo}}});
      });
    });
  }else{
    var id=arxivId(link);
    if(!id){btn.disabled=false;return say('err',T.s_bad_arxiv)}
    job=Promise.resolve({id:id,inputs:{fonte:link,arquivo:'',titulo:titulo}});
  }
  job.then(function(j){
    say('info',T.s_dispatch);
    return api('POST','/actions/workflows/'+C.workflow+'/dispatches',{ref:'main',inputs:j.inputs}).then(function(){return j});
  }).then(function(j){
    var url=C.site+'/avulsos/'+j.id+'.html';
    say('info',T.s_wait+' <a href="'+C.runs+'">'+T.s_run+'</a>');
    pick(null);inp.value='';
    poll(url,Date.now());
  }).catch(function(err){btn.disabled=false;say('err',String(err.message||err))});
});
})();
"""


def pagina(lang: str, repo: str, site_url: str) -> str:
    """Corpo (dentro de <main>) da página Enviar."""
    t = TEXTOS[lang]
    consts = {"repo": repo, "branch": "entrada", "workflow": "analisar-paper.yml", "site": site_url.rstrip("/"),
              "runs": f"https://github.com/{repo}/actions/workflows/analisar-paper.yml"}
    js = JS.replace("__T__", json.dumps({k: v for k, v in t.items() if k.startswith("s_") or k == "drop"},
                                        ensure_ascii=False)).replace("__C__", json.dumps(consts))
    return f"""<div class="prose"><form id="form" class="send-form" novalidate>
<div id="drop" class="drop" role="button" tabindex="0">{t['drop']}</div>
<input id="pdf" type="file" accept="application/pdf,.pdf" hidden>
<div class="or">{t['or']}</div>
<div><label for="arxiv">{t['arxiv']}</label><input id="arxiv" type="text" placeholder="{t['arxiv_ph']}" autocomplete="off"></div>
<div><label for="titulo">{t['titulo']}</label><input id="titulo" type="text" autocomplete="off"></div>
<button id="send" class="btn" type="submit">{t['send']}</button>
<div id="status" class="status" role="status" aria-live="polite"></div>
<p class="small">{t['public']}</p>
<details id="tokbox" class="token"><summary>{t['token_sum']}</summary><p>{t['token_help']}</p>
<input id="token" type="password" placeholder="{t['token_ph']}" autocomplete="off" aria-label="{t['token_sum']}">
<div class="row"><label><input id="remember" type="checkbox" checked> {t['remember']}</label>
<button id="forget" class="btn btn-ghost" type="button">{t['forget']}</button></div></details>
</form></div>
<style>{CSS}</style>
<script>{js}</script>"""
