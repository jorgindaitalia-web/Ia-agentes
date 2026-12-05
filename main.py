import os
import re
import io
import base64
import socket
from datetime import datetime, timezone, timedelta
from typing import Optional, List
from fastapi import FastAPI, UploadFile, File
from fastapi.responses import HTMLResponse, JSONResponse, Response, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from groq import Groq
import edge_tts
import httpx
import dns.resolver

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

_orig_getaddrinfo = socket.getaddrinfo
def _custom_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    if isinstance(host, bytes):
        host = host.decode()
    try:
        return _orig_getaddrinfo(host, port, family, type, proto, flags)
    except socket.gaierror:
        res = dns.resolver.Resolver(configure=False)
        res.nameservers = ["8.8.8.8", "1.1.1.1"]
        ans = res.resolve(host, "A")
        ip = next(iter(ans)).to_text()
        return _orig_getaddrinfo(ip, port, family, type, proto, flags)

socket.getaddrinfo = _custom_getaddrinfo

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

cliente_groq = Groq(api_key=os.environ.get("GROQ_API_KEY"))

PAGINA = (
    '<!DOCTYPE html><html lang="pt-BR"><head><meta charset="UTF-8"/>'
    '<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no"/>'
    '<meta name="theme-color" content="#0b111a"/>'
    '<link rel="manifest" href="/manifest.json"/>'
    '<title>Agentes IA</title><style>'
    '*{box-sizing:border-box;margin:0;padding:0;font-family:sans-serif}'
    'body{background:#0b111a;color:#e2e8f0;display:flex;flex-direction:column;height:100dvh}'
    'header{background:#131c2a;padding:10px 12px;display:flex;justify-content:space-between;align-items:center;gap:6px;border-bottom:1px solid #1e293b}'
    'select{background:#1e293b;color:#38bdf8;border:1px solid #334155;padding:6px 8px;border-radius:14px;font-size:13px;font-weight:bold;outline:none;max-width:135px}'
    '.hb{display:flex;gap:5px;flex-shrink:0}'
    '.hbtn{background:#334155;color:#e2e8f0;border:none;padding:6px 9px;border-radius:16px;font-weight:bold;font-size:12px}'
    '.hbtn.on{background:#10b981;color:#fff}'
    '#c{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:10px}'
    '.m{max-width:85%;padding:12px;border-radius:16px;font-size:15px;line-height:1.4;word-wrap:break-word;white-space:pre-line}'
    '.u{background:#0284c7;color:#fff;align-self:flex-end}'
    '.b{background:#1e293b;color:#f1f5f9;align-self:flex-start}'
    '.m img{max-width:100%;border-radius:10px;margin-top:8px;display:block}'
    '.acoes{display:flex;gap:6px;margin-top:8px;flex-wrap:wrap}'
    '.o{background:#334155;color:#38bdf8;border:none;padding:5px 10px;border-radius:8px;font-size:12px}'
    'footer{background:#131c2a;padding:8px;display:flex;gap:6px;align-items:center;border-top:1px solid #1e293b}'
    'input[type=text]{flex:1;min-width:0;background:#1e293b;border:1px solid #334155;color:#fff;padding:11px;border-radius:24px;font-size:15px;outline:none}'
    '.i{width:42px;height:42px;border-radius:50%;border:none;background:#1e293b;color:#38bdf8;font-size:17px;flex-shrink:0}'
    '.g{background:#ef4444!important;color:#fff!important}'
    '.ok{background:#10b981!important;color:#fff!important}'
    '#e{background:#10b981;color:#fff}'
    '#camBox{position:fixed;inset:0;background:#000;display:none;flex-direction:column;z-index:99}'
    '#camBox video{flex:1;width:100%;object-fit:cover}'
    '.camCtr{padding:18px;background:#0b111a;display:flex;justify-content:space-around;align-items:center}'
    '.camBtn{padding:12px 18px;border-radius:24px;border:none;font-size:15px;font-weight:bold;color:#fff;background:#334155}'
    '#btnTirar{background:#10b981;padding:14px 26px}'
    '</style></head><body>'
    '<header><select id="ag"><option value="geral">Assistente</option><option value="compras">Compras</option>'
    '<option value="professor">Professor</option><option value="redator">Redator</option></select>'
    '<div class="hb"><button class="hbtn" id="l">Limpar</button>'
    '<button class="hbtn" id="cm">Auto-Mic</button>'
    '<button class="hbtn on" id="v">Voz: ON</button></div></header>'
    '<div id="c"></div>'
    '<div id="camBox"><video id="vid" autoplay playsinline></video>'
    '<div class="camCtr"><button class="camBtn" id="btnFecharCam">Cancelar</button>'
    '<button class="camBtn" id="btnVirarCam">Virar</button>'
    '<button class="camBtn" id="btnTirar">Tirar Foto</button></div></div>'
    '<footer><input type="file" id="f" accept="image/*,.pdf,.txt" style="display:none"/>'
    '<button class="i" id="bc" title="Camera">📷</button>'
    '<button class="i" id="bf" title="Galeria ou PDF">📎</button>'
    '<input type="text" id="t" placeholder="Escreva ou fale..."/>'
    '<button class="i" id="bm">🎤</button>'
    '<button class="i" id="e">➤</button></footer>'
    '<script>'
    'if("serviceWorker" in navigator){navigator.serviceWorker.register("/sw.js").catch(()=>{})}'
    'const c=document.getElementById("c"),t=document.getElementById("t"),e=document.getElementById("e"),'
    'bm=document.getElementById("bm"),bf=document.getElementById("bf"),bc=document.getElementById("bc"),'
    'f=document.getElementById("f"),v=document.getElementById("v"),l=document.getElementById("l"),'
    'cm=document.getElementById("cm"),ag=document.getElementById("ag"),'
    'camBox=document.getElementById("camBox"),vid=document.getElementById("vid");'
    'let va=true,cont=false,fb=null,arqB64=null,arqNome=null,mr=null,ac=[],aa=null,camStream=null,facing="environment";'
    'let hist=JSON.parse(localStorage.getItem("ia_hist")||"[]");'
    'function salvarHist(){try{localStorage.setItem("ia_hist",JSON.stringify(hist.slice(-20)))}catch(e){}}'
    'v.onclick=()=>{va=!va;v.textContent=va?"Voz: ON":"Voz: OFF";v.classList.toggle("on",va)};'
    'cm.onclick=()=>{cont=!cont;cm.classList.toggle("on",cont)};'
    'l.onclick=()=>{hist=[];localStorage.removeItem("ia_hist");fb=null;arqB64=null;arqNome=null;'
    'bc.classList.remove("ok");bf.classList.remove("ok");c.innerHTML="";'
    'add("Memoria limpa! Como posso ajudar?","b")};'
    'function pararCam(){if(camStream){camStream.getTracks().forEach(k=>k.stop());camStream=null}camBox.style.display="none"}'
    'async function abrirCam(){pararCam();try{'
    'camStream=await navigator.mediaDevices.getUserMedia({video:{facingMode:facing},audio:false});'
    'vid.srcObject=camStream;camBox.style.display="flex"}'
    'catch(err){alert("Permita a camera no navegador ou use o clipe.")}}'
    'bc.onclick=()=>{facing="environment";abrirCam()};'
    'document.getElementById("btnFecharCam").onclick=pararCam;'
    'document.getElementById("btnVirarCam").onclick=()=>{facing=facing==="environment"?"user":"environment";abrirCam()};'
    'document.getElementById("btnTirar").onclick=()=>{if(!vid.videoWidth)return;'
    'const max=1024;let w=vid.videoWidth,h=vid.videoHeight;'
    'if(w>max||h>max){if(w>h){h=Math.round(h*max/w);w=max}else{w=Math.round(w*max/h);h=max}}'
    'const cv=document.createElement("canvas");cv.width=w;cv.height=h;'
    'cv.getContext("2d").drawImage(vid,0,0,w,h);fb=cv.toDataURL("image/jpeg",0.82);arqB64=null;arqNome=null;'
    'pararCam();bc.classList.add("ok");bf.classList.remove("ok");t.placeholder="Foto capturada! Digite ou envie"};'
    'bf.onclick=()=>f.click();'
    'f.onchange=ev=>{const fl=ev.target.files[0];if(!fl)return;'
    'if(fl.type.startsWith("image/")){t.placeholder="Carregando foto...";const u=URL.createObjectURL(fl);const img=new Image();'
    'img.onload=()=>{const max=1024;let w=img.width,h=img.height;'
    'if(w>max||h>max){if(w>h){h=Math.round(h*max/w);w=max}else{w=Math.round(w*max/h);h=max}}'
    'const cv=document.createElement("canvas");cv.width=w;cv.height=h;'
    'cv.getContext("2d").drawImage(img,0,0,w,h);fb=cv.toDataURL("image/jpeg",0.82);arqB64=null;arqNome=null;'
    'URL.revokeObjectURL(u);f.value="";bf.classList.add("ok");bc.classList.remove("ok");t.placeholder="Foto pronta! Digite ou envie"};'
    'img.src=u}else{const rd=new FileReader();rd.onload=()=>{arqB64=rd.result;arqNome=fl.name;fb=null;'
    'f.value="";bf.classList.add("ok");bc.classList.remove("ok");t.placeholder="Arquivo: "+fl.name};rd.readAsDataURL(fl)}};'
    'function toc(b,autoMic=false){if(!b){if(autoMic&&cont)iniciarMic();return}'
    'if(aa)aa.pause();aa=new Audio(b);aa.onended=()=>{if(autoMic&&cont)iniciarMic()};aa.play().catch(()=>{})}'
    'function add(tx,tp,im=null,au=null,falar=true){const d=document.createElement("div");d.className="m "+tp;'
    'const sp=document.createElement("span");sp.textContent=tx;d.appendChild(sp);'
    'if(im){const i=document.createElement("img");i.src=im;d.appendChild(i)}'
    'if(tp==="b"){const acDiv=document.createElement("div");acDiv.className="acoes";'
    'if(au){const b=document.createElement("button");b.className="o";b.textContent="Ouvir";b.onclick=()=>toc(au,false);acDiv.appendChild(b)}'
    'const cp=document.createElement("button");cp.className="o";cp.textContent="Copiar";'
    'cp.onclick=()=>{navigator.clipboard.writeText(tx);cp.textContent="Copiado!";setTimeout(()=>cp.textContent="Copiar",1500)};'
    'acDiv.appendChild(cp);d.appendChild(acDiv);if(falar&&va)toc(au,true)}'
    'c.appendChild(d);c.scrollTop=c.scrollHeight;return d}'
    'if(hist.length>0){hist.forEach(m=>add(m.content,m.role==="user"?"u":"b",null,null,false))}'
    'else{add("Ola! Escolha um agente acima, tire foto, envie PDF ou fale comigo.","b",null,null,false)}'
    'async function env(tm=null){const tx=tm||t.value.trim();if(!tx&&!fb&&!arqB64)return;'
    'const im=fb,ab=arqB64,an=arqNome;fb=null;arqB64=null;arqNome=null;bc.classList.remove("ok");bf.classList.remove("ok");'
    'const rotulo=tx||(im?"Foto enviada":"Arquivo: "+an);add(rotulo,"u",im,null,false);'
    't.value="";t.placeholder="Escreva ou fale...";const cg=add("Pensando...","b",null,null,false);'
    'try{const r=await fetch("/chat",{method:"POST",headers:{"Content-Type":"application/json"},'
    'body:JSON.stringify({texto:tx||"Analise este conteudo em detalhes.",imagem_base64:im,arquivo_base64:ab,arquivo_nome:an,agente:ag.value,historico:hist.slice(-10)})});'
    'const d=await r.json();cg.remove();add(d.resposta,"b",d.imagem_gerada,d.audio_mp3,true);'
    'hist.push({role:"user",content:rotulo});hist.push({role:"assistant",content:d.resposta});salvarHist();'
    '}catch(er){cg.textContent="Erro de rede: "+er.message}}'
    'e.onclick=()=>env();t.onkeypress=ev=>{if(ev.key==="Enter")env()};'
    'async function iniciarMic(){if(mr&&mr.state==="recording")return;'
    'try{const s=await navigator.mediaDevices.getUserMedia({audio:true});mr=new MediaRecorder(s);ac=[];'
    'mr.ondataavailable=ev=>ac.push(ev.data);mr.onstop=async()=>{s.getTracks().forEach(k=>k.stop());'
    'const b=new Blob(ac,{type:"audio/webm"}),fd=new FormData();fd.append("audio",b,"v.webm");'
    't.placeholder="Ouvindo...";const r=await fetch("/transcrever",{method:"POST",body:fd});'
    'const d=await r.json();t.placeholder="Escreva ou fale...";if(d.texto)env(d.texto)};'
    'mr.start();bm.classList.add("g")}catch(er){alert("Permita o microfone no navegador!")}}'
    'bm.onclick=()=>{if(mr&&mr.state==="recording"){mr.stop();bm.classList.remove("g")}else{iniciarMic()}};'
    '</script></body></html>'
)
class ItemHistorico(BaseModel):
    role: str
    content: str

class Mensagem(BaseModel):
    texto: str
    imagem_base64: Optional[str] = None
    arquivo_base64: Optional[str] = None
    arquivo_nome: Optional[str] = None
    agente: Optional[str] = "geral"
    historico: Optional[List[ItemHistorico]] = []

AGENTES_PROMPT = {
    "geral": "Voce e um assistente pessoal rapido, inteligente e direto.",
    "compras": "Voce e um especialista em compras e produtos. Compare modelos, fichas tecnicas, custo-beneficio e precos atuais no Brasil.",
    "professor": "Voce e um professor didatico. Explique assuntos passo a passo de forma simples e faca resumos claros.",
    "redator": "Voce e um redator profissional. Escreva mensagens, textos, legendas e e-mails prontos para copiar e usar."
}

def extrair_texto_arquivo(b64_data: str, nome: str) -> str:
    try:
        raw = base64.b64decode(b64_data.split(",", 1)[-1])
        if nome and nome.lower().endswith(".pdf"):
            if not PdfReader:
                return "[Aviso: adicione pypdf no requirements.txt para ler PDFs]"
            leitor = PdfReader(io.BytesIO(raw))
            paginas = [p.extract_text() or "" for p in leitor.pages[:15]]
            return "\n".join(paginas).strip()[:12000]
        return raw.decode("utf-8", errors="ignore").strip()[:12000]
    except Exception as e:
        return f"[Erro ao ler arquivo: {str(e)}]"

def limpar_texto(texto: str) -> str:
    texto = re.sub(r'【[^】]*】', '', texto)
    texto = re.sub(r'\[\d+\]', '', texto)
    texto = re.sub(r'https?://\S+', '', texto)
    texto = texto.replace('**', '').replace('__', '').replace('###', '').replace('##', '').replace('`', '')
    texto = re.sub(r'\n{3,}', '\n\n', texto)
    return texto.strip()

async def gerar_voz_mp3(texto: str) -> Optional[str]:
    if not texto:
        return None
    try:
        comunicador = edge_tts.Communicate(texto, "pt-BR-AntonioNeural")
        bytes_audio = b""
        async for pedaco in comunicador.stream():
            if pedaco["type"] == "audio":
                bytes_audio += pedaco["data"]
        if not bytes_audio:
            return None
        audio_b64 = base64.b64encode(bytes_audio).decode("utf-8")
        return f"data:audio/mp3;base64,{audio_b64}"
    except Exception:
        return None
async def buscar_imagens_web(termo: str) -> Optional[str]:
    headers = {"User-Agent": "AgentesIA/1.0 (https://github.com)"}
    serper_key = os.environ.get("SERPER_API_KEY")

    if serper_key:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.post(
                    "https://serper.dev",
                    headers={"X-API-KEY": serper_key.strip(), "Content-Type": "application/json"},
                    json={"q": termo, "gl": "br", "hl": "pt-br", "num": 5}
                )
                imgs = r.json().get("images", [])
                for item in imgs:
                    u = item.get("thumbnailUrl") or item.get("imageUrl")
                    if u:
                        return u
        except Exception:
            pass

    for lang in ("pt", "en"):
        try:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                r = await client.get(
                    f"https://{lang}.wikipedia.org/w/api.php",
                    params={
                        "action": "query",
                        "generator": "search",
                        "gsrsearch": termo,
                        "gsrlimit": 3,
                        "prop": "pageimages",
                        "piprop": "thumbnail",
                        "pithumbsize": 600,
                        "format": "json"
                    },
                    headers=headers
                )
                for p in r.json().get("query", {}).get("pages", {}).values():
                    u = p.get("thumbnail", {}).get("source")
                    if u:
                        return u
        except Exception:
            continue
    return None

async def buscar_web_rapida(consulta: str) -> str:
    serper_key = os.environ.get("SERPER_API_KEY")
    if not serper_key:
        return ""
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            r = await client.post(
                "https://serper.dev",
                headers={"X-API-KEY": serper_key.strip(), "Content-Type": "application/json"},
                json={"q": consulta, "gl": "br", "hl": "pt-br", "num": 4}
            )
            dados = r.json()
            trechos = []
            if dados.get("answerBox", {}).get("snippet"):
                trechos.append(dados["answerBox"]["snippet"])
            for item in dados.get("organic", [])[:3]:
                titulo = item.get("title", "")
                snip = item.get("snippet", "")
                if snip:
                    trechos.append(f"{titulo}: {snip}")
            return "\n".join(trechos)[:1500]
    except Exception:
        return ""

async def gerar_imagem_segura(prompt_en: str):
    acc_id = os.environ.get("CF_ACCOUNT_ID")
    token = os.environ.get("CF_API_TOKEN")
    if not acc_id or not token:
        return None, "Configure CF_ACCOUNT_ID e CF_API_TOKEN no Render."
    try:
        host = "api." + "cloudflare.com"
        url = f"https://{host}/client/v4/accounts/{acc_id.strip()}/ai/run/@cf/black-forest-labs/flux-1-schnell"
        headers = {"Authorization": f"Bearer {token.strip()}"}
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(url, headers=headers, json={"prompt": prompt_en})
            dados = resp.json()
            if dados.get("success") and dados.get("result", {}).get("image"):
                b64 = dados["result"]["image"]
                return f"data:image/jpeg;base64,{b64}", None
            return None, f"Aviso Cloudflare: {str(dados.get('errors'))[:120]}"
    except Exception as e:
        return None, f"Erro Cloudflare: {str(e)[:120]}"
async def finalizar_resposta(texto_bruto: str):
    busca = re.search(r'BUSCA_IMG:\s*(.+)', texto_bruto)
    gerar = re.search(r'GERAR_IMG:\s*(.+)', texto_bruto)
    texto_sem_tag = re.sub(r'(BUSCA_IMG|GERAR_IMG):\s*.+', '', texto_bruto).strip()
    texto_limpo = limpar_texto(texto_sem_tag)

    if busca:
        termo = busca.group(1).strip()
        img_real = await buscar_imagens_web(termo)
        if img_real:
            msg = texto_limpo or f"Aqui esta uma imagem real de {termo}."
            audio_mp3 = await gerar_voz_mp3(msg)
            return {"resposta": msg, "imagem_gerada": img_real, "audio_mp3": audio_mp3}
        msg = (texto_limpo + "\n\nNao encontrei uma foto direta disponivel para esse modelo especifico.").strip()
        audio_mp3 = await gerar_voz_mp3(msg)
        return {"resposta": msg, "imagem_gerada": None, "audio_mp3": audio_mp3}

    if gerar:
        prompt_en = gerar.group(1).strip()
        img_pronta, motivo_erro = await gerar_imagem_segura(prompt_en)
        if img_pronta:
            msg = texto_limpo or "Aqui esta a imagem que voce pediu para criar."
            audio_mp3 = await gerar_voz_mp3(msg)
            return {"resposta": msg, "imagem_gerada": img_pronta, "audio_mp3": audio_mp3}
        audio_mp3 = await gerar_voz_mp3(motivo_erro)
        return {"resposta": motivo_erro, "imagem_gerada": None, "audio_mp3": audio_mp3}

    audio_mp3 = await gerar_voz_mp3(texto_limpo)
    return {"resposta": texto_limpo, "imagem_gerada": None, "audio_mp3": audio_mp3}

@app.get("/", response_class=HTMLResponse)
def abrir_app():
    return PAGINA

@app.get("/icon.png")
def icone_png():
    return FileResponse("file_00000000ceec820eaa300b53a0278936.png", media_type="image/png")

@app.get("/manifest.json")
def manifesto_pwa():
    return JSONResponse({
        "name": "Agentes IA",
        "short_name": "Agentes IA",
        "id": "/",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0b111a",
        "theme_color": "#0b111a",
        "icons": [{"src": "/icon.png", "sizes": "512x512", "type": "image/png", "purpose": "any"}]
    })

@app.get("/sw.js")
def service_worker():
    return Response(content="self.addEventListener('fetch', e => e.respondWith(fetch(e.request)));", media_type="application/javascript")

@app.post("/transcrever")
async def transcrever_audio(audio: UploadFile = File(...)):
    try:
        conteudo = await audio.read()
        transcricao = cliente_groq.audio.transcriptions.create(
            file=(audio.filename or "voz.webm", conteudo),
            model="whisper-large-v3-turbo",
            language="pt"
        )
        return {"texto": transcricao.text}
    except Exception as erro:
        return {"texto": "", "erro": str(erro)}

@app.post("/chat")
async def conversar(dados: Mensagem):
    try:
        fuso_br = timezone(timedelta(hours=-3))
        data_atual = datetime.now(fuso_br).strftime("%d/%m/%Y %H:%M")
        perfil = AGENTES_PROMPT.get(dados.agente or "geral", AGENTES_PROMPT["geral"])

        mensagens_api = [
            {
                "role": "system",
                "content": (
                    f"{perfil} Hoje e {data_atual} (horario de Brasilia). "
                    "Voce tem acesso em tempo real a internet atraves dos resultados fornecidos. Nunca diga que seu conhecimento vai ate 2024. "
                    "Mantenha o contexto das mensagens anteriores da conversa. "
                    "REGRAS DE FORMATACAO: NUNCA use asteriscos (**), hashtags (#), tabelas com barras (|), links/URLs (http/imgur) ou marcadores markdown. Responda em texto corrido natural e direto em portugues. "
                    "REGRAS DE IMAGEM: "
                    "1) Sempre que o usuario pedir uma imagem ou foto de algo que existe, NAO escreva links nem diga para buscar no Google. Escreva uma frase curta sobre o item e adicione obrigatoriamente na ultima linha: BUSCA_IMG: apenas 2 a 4 palavras-chave exatas (ex: BUSCA_IMG: Smart TV LG 60 polegadas). "
                    "2) SOMENTE se o usuario pedir explicitamente para criar, gerar, desenhar ou inventar uma arte/imagem nova, responda com: GERAR_IMG: descricao detalhada em ingles."
                )
            }
        ]

        if dados.historico:
            for item in dados.historico[-6:]:
                if item.role in ("user", "assistant") and item.content:
                    mensagens_api.append({"role": item.role, "content": item.content[:800]})

        if dados.imagem_base64:
            mensagens_api.append({
                "role": "user",
                "content": [
                    {"type": "text", "text": dados.texto or "Descreva e analise esta imagem em detalhes em portugues."},
                    {"type": "image_url", "image_url": {"url": dados.imagem_base64}}
                ]
            })
            resposta = cliente_groq.chat.completions.create(
                model="qwen/qwen3.8-27b",
                messages=mensagens_api,
                temperature=0.5
            )
            texto_bruto = next(iter(resposta.choices)).message.content.strip()
            return await finalizar_resposta(texto_bruto)

        prompt_usuario = dados.texto
        if dados.arquivo_base64:
            conteudo_doc = extrair_texto_arquivo(dados.arquivo_base64, dados.arquivo_nome or "arquivo.txt")
            prompt_usuario = f"Conteudo do arquivo ({dados.arquivo_nome}):\n{conteudo_doc[:6000]}\n\nPedido do usuario: {dados.texto}"
        else:
            contexto_web = await buscar_web_rapida(dados.texto)
            if contexto_web:
                prompt_usuario = f"Informacoes atuais da web:\n{contexto_web}\n\nPergunta do usuario: {dados.texto}"

        mensagens_api.append({"role": "user", "content": prompt_usuario})

        ultimo_erro = None
        for modelo in ("openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"):
            try:
                resposta = cliente_groq.chat.completions.create(
                    model=modelo,
                    messages=mensagens_api,
                    temperature=0.6
                )
                texto_bruto = next(iter(resposta.choices)).message.content.strip()
                return await finalizar_resposta(texto_bruto)
            except Exception as e:
                ultimo_erro = e
                continue

        return {"resposta": f"Limite temporario atingido, tente em alguns segundos. ({str(ultimo_erro)[:80]})", "imagem_gerada": None, "audio_mp3": None}

    except Exception as erro:
        return {"resposta": f"Erro no servidor: {str(erro)[:120]}", "imagem_gerada": None, "audio_mp3": None}
