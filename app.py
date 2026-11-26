import asyncio
import glob
import json
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import uvicorn

import extensao_studio as ext
import inicializar as motor
from hardware_optimizer import aplicar_preset_hardware, detectar_hardware_e_recomendar

from pydantic import BaseModel, Field, model_validator

from core_pipeline.perfis_nicho import obter_perfil_nicho


app = FastAPI(title="AI Video Clipper Studio", version="1.3.0")

ARQUIVO_FILA = os.path.join("assets", "fila_pipeline.json")

for pasta in (
    "static",
    "1_brutos",
    "2_recortes_manuais",
    "3_prontos_shorts_tiktok",
    "4_prontos_youtube_longo",
    "assets",
    ext.PASTA_CENAS_EPISODIO,
):
    os.makedirs(pasta, exist_ok=True)

app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/shorts", StaticFiles(directory="3_prontos_shorts_tiktok"), name="shorts")
app.mount("/longos", StaticFiles(directory="4_prontos_youtube_longo"), name="longos")
app.mount("/assets_files", StaticFiles(directory="assets"), name="assets_files")

ESTADO: Dict[str, Any] = {
    "status": "ocioso",
    "etapa": "Ocioso",
    "progresso": 0,
    "logs": [],
}
CLIENTES_WS = set()
LOCK_TAREFA = threading.Lock()
PROCESSOS_ATIVOS = set()


def run_cancelavel(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess:
    if hasattr(motor, "verificar_cancelamento"):
        motor.verificar_cancelamento()
    capture = kwargs.pop("capture_output", False)
    check = kwargs.pop("check", False)
    input_data = kwargs.pop("input", None)
    if input_data is not None:
        kwargs["stdin"] = subprocess.PIPE
    if capture:
        kwargs.setdefault("stdout", subprocess.PIPE)
        kwargs.setdefault("stderr", subprocess.PIPE)

    proc = subprocess.Popen(*args, **kwargs)
    PROCESSOS_ATIVOS.add(proc)
    try:
        first_pass = True
        while proc.poll() is None:
            if hasattr(motor, "CANCELAR_EVENTO") and motor.CANCELAR_EVENTO.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except Exception:
                    proc.kill()
                raise motor.TarefaCanceladaError("Subprocesso interrompido pelo usuário.")
            try:
                out, err = proc.communicate(
                    input=input_data if first_pass else None,
                    timeout=0.35,
                )
                first_pass = False
                if check and proc.returncode != 0:
                    raise subprocess.CalledProcessError(
                        proc.returncode, proc.args, output=out, stderr=err
                    )
                return subprocess.CompletedProcess(proc.args, proc.returncode, out, err)
            except subprocess.TimeoutExpired:
                first_pass = False
                continue
        out, err = proc.communicate()
        if check and proc.returncode != 0:
            raise subprocess.CalledProcessError(proc.returncode, proc.args, output=out, stderr=err)
        return subprocess.CompletedProcess(proc.args, proc.returncode, out, err)
    finally:
        PROCESSOS_ATIVOS.discard(proc)


def registrar_log(
    mensagem: str,
    progresso: Optional[int] = None,
    etapa: Optional[str] = None,
    status: Optional[str] = None,
) -> None:
    if progresso is not None:
        ESTADO["progresso"] = max(0, min(100, int(progresso)))
    if etapa is not None:
        ESTADO["etapa"] = etapa
    if status is not None:
        ESTADO["status"] = status
    if mensagem:
        ESTADO["logs"].append(mensagem)
        if len(ESTADO["logs"]) > 250:
            ESTADO["logs"] = ESTADO["logs"][-250:]
        print(mensagem)


def _persistir_fila(fila_estado: Dict[str, Any]) -> None:
    os.makedirs("assets", exist_ok=True)
    with open(ARQUIVO_FILA, "w", encoding="utf-8") as f:
        json.dump(fila_estado, f, ensure_ascii=False, indent=2)


def _carregar_fila() -> Dict[str, Any]:
    if os.path.exists(ARQUIVO_FILA):
        try:
            with open(ARQUIVO_FILA, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {"pendentes": [], "concluidos": [], "atual": None}


class PipelineRequest(BaseModel):
    modo: str = "link"
    url: str = ""
    urls_lote: List[str] = Field(default_factory=list)
    trecho: str = ""
    qualidade: str = "1"
    qtd_shorts: int = Field(default=10, ge=1, le=50)
    tema: str = ""
    cold_open: bool = True
    gerar_longo: bool = False
    minutos_longo: int = Field(default=10, ge=1, le=180)
    modo_voz_longo: str = "rascunho"
    modo_sem_cam: str = "1"
    refazer_existentes: bool = False


class DarkVideoRequest(BaseModel):
    tema: str
    duracao_seg: int = Field(default=60, ge=15, le=240)
    midia_fundo: str = ""
    nome_serie: str = ""
    elenco_universo: str = ""
    usar_continuidade: bool = True
    usar_storyboard_atual: bool = False


class RebrandRequest(BaseModel):
    entrada: str
    hook: str = ""
    ja_tem_legenda: bool = False
    formato: str = "1"


class ConfigSchema(BaseModel):
    perfil_ativo: Optional[str] = None
    channel_name: Optional[str] = None
    channel_handle: Optional[str] = None
    channel_url: Optional[str] = None
    niche_preset: Optional[str] = None
    default_hashtags: Optional[str] = None
    modelo_ollama: Optional[str] = None
    modelo_whisper: Optional[str] = None
    bgm_path: Optional[str] = None
    bgm_volume: Optional[float] = Field(default=None, ge=0.02, le=0.60)
    bgm_ducking: Optional[bool] = None
    voz_narracao_pt: Optional[str] = None
    voz_narracao_en: Optional[str] = None
    voz_narracao_es: Optional[str] = None
    initial_prompt_whisper: Optional[str] = None
    palavras_por_bloco_legenda: Optional[int] = Field(default=None, ge=1, le=12)

    @model_validator(mode="after")
    def sincronizar_hashtags_nicho(self) -> "ConfigSchema":
        if self.niche_preset and not (self.default_hashtags and self.default_hashtags.strip()):
            perfil = obter_perfil_nicho(self.niche_preset)
            self.default_hashtags = perfil.get("hashtags_padrao", "")
        return self


class ConfigUpdateRequest(BaseModel):
    config: ConfigSchema


class PerfilRequest(BaseModel):
    nome_perfil: str
    dados: Optional[Dict[str, Any]] = None


class AbrirPastaRequest(BaseModel):
    pasta_short: str


def _extrair_lista_urls(req: PipelineRequest) -> List[str]:
    brutas = list(req.urls_lote or [])
    if req.url:
        for linha in req.url.splitlines():
            for parte in linha.split(","):
                u = parte.strip()
                if u:
                    brutas.append(u)
    unicas: List[str] = []
    for u in brutas:
        if u not in unicas:
            unicas.append(u)
    return unicas


def _executar_pipeline_worker(req: PipelineRequest) -> None:
    try:
        motor.CANCELAR_EVENTO.clear()
        registrar_log("Iniciando pipeline...", progresso=5, etapa="Preparando", status="executando")

        if req.modo == "render_shorts":
            registrar_log("Renderizando Shorts 9:16...", progresso=30, etapa="Renderizando 9:16")
            motor.converter_para_shorts_tiktok_com_legenda(
                modo_sem_cam_pre=req.modo_sem_cam,
                refazer_existentes_pre=req.refazer_existentes,
            )
            registrar_log("Renderização 9:16 concluída!", progresso=100, etapa="Concluído", status="concluido")
            return

        if req.modo == "link":
            lista_urls = _extrair_lista_urls(req)
            if not lista_urls:
                registrar_log("Erro: Nenhum link informado.", progresso=0, etapa="Erro", status="erro")
                return

            fila_estado = {
                "pendentes": list(lista_urls),
                "concluidos": [],
                "atual": None,
            }
            _persistir_fila(fila_estado)

            total_u = len(lista_urls)
            for idx_u, url_item in enumerate(list(lista_urls)):
                motor.verificar_cancelamento()
                fila_estado["atual"] = url_item
                if url_item in fila_estado["pendentes"]:
                    fila_estado["pendentes"].remove(url_item)
                _persistir_fila(fila_estado)

                base_pct = int((idx_u / total_u) * 85) + 5
                registrar_log(
                    f"[{idx_u+1}/{total_u}] Baixando mídia: {url_item}",
                    progresso=base_pct,
                    etapa=f"Fila {idx_u+1}/{total_u}",
                )
                arq = motor.baixar_gameplay(
                    url_pre=url_item,
                    qual_pre=req.qualidade,
                    trecho_pre=req.trecho.strip(),
                )
                if not arq or not os.path.exists(arq):
                    registrar_log(f"Aviso: Falha ao baixar {url_item}, pulando...", progresso=base_pct + 3)
                    continue

                registrar_log(f"[{idx_u+1}/{total_u}] Analisando cortes com IA...", progresso=base_pct + 6, etapa="Análise IA")
                motor.gerar_cortes_ia_whisper_ollama(
                    videos_pre_selecionados=[arq],
                    qtd_pre=req.qtd_shorts,
                    tema_pre=req.tema.strip(),
                    cold_open_pre=req.cold_open,
                )

                registrar_log(f"[{idx_u+1}/{total_u}] Renderizando Shorts 9:16...", progresso=base_pct + 12, etapa="Renderizando 9:16")
                motor.converter_para_shorts_tiktok_com_legenda(
                    modo_sem_cam_pre=req.modo_sem_cam,
                    refazer_existentes_pre=req.refazer_existentes,
                )

                if req.gerar_longo:
                    registrar_log(f"[{idx_u+1}/{total_u}] Gerando vídeo longo 16:9...", progresso=base_pct + 16, etapa="Vídeo Longo 16:9")
                    motor.gerar_video_longo_monetizavel(
                        videos_pre_selecionados=[arq],
                        minutos_pre=req.minutos_longo,
                        limpar_auto=True,
                        modo_voz_pre=req.modo_voz_longo,
                    )

                fila_estado["concluidos"].append(url_item)
                fila_estado["atual"] = None
                _persistir_fila(fila_estado)

            registrar_log("Fila de processamento concluída!", progresso=100, etapa="Concluído", status="concluido")
            return

        videos_alvo = sorted(glob.glob("1_brutos/*.mp4"), key=os.path.getmtime, reverse=True)
        if not videos_alvo:
            registrar_log("Nenhum arquivo .mp4 encontrado em 1_brutos/.", progresso=0, etapa="Erro", status="erro")
            return

        if req.modo == "longo":
            registrar_log("Gerando vídeo longo 16:9...", progresso=35, etapa="Vídeo Longo 16:9")
            motor.gerar_video_longo_monetizavel(
                videos_pre_selecionados=videos_alvo,
                minutos_pre=req.minutos_longo,
                limpar_auto=True,
                modo_voz_pre=req.modo_voz_longo,
            )
            registrar_log("Vídeo longo 16:9 finalizado!", progresso=100, etapa="Concluído", status="concluido")
            return

        registrar_log("Executando análise multimodal (Whisper + Sinais + LLM)...", progresso=30, etapa="Análise IA")
        motor.gerar_cortes_ia_whisper_ollama(
            videos_pre_selecionados=videos_alvo,
            qtd_pre=req.qtd_shorts,
            tema_pre=req.tema.strip(),
            cold_open_pre=req.cold_open,
        )
        registrar_log("Renderizando Shorts verticais 9:16...", progresso=70, etapa="Renderizando 9:16")
        motor.converter_para_shorts_tiktok_com_legenda(
            modo_sem_cam_pre=req.modo_sem_cam,
            refazer_existentes_pre=req.refazer_existentes,
        )
        if req.gerar_longo:
            registrar_log("Gerando vídeo longo 16:9...", progresso=88, etapa="Vídeo Longo 16:9")
            motor.gerar_video_longo_monetizavel(
                videos_pre_selecionados=videos_alvo,
                minutos_pre=req.minutos_longo,
                limpar_auto=True,
                modo_voz_pre=req.modo_voz_longo,
            )
        registrar_log("Pipeline finalizado com sucesso!", progresso=100, etapa="Concluído", status="concluido")

    except Exception as exc:
        if isinstance(exc, motor.TarefaCanceladaError):
            registrar_log("Processamento cancelado pelo usuário.", progresso=0, etapa="Cancelado", status="cancelado")
        else:
            registrar_log(f"Erro durante a execução: {exc}", progresso=0, etapa="Erro", status="erro")
    finally:
        if LOCK_TAREFA.locked():
            LOCK_TAREFA.release()


def _executar_dark_worker(req: DarkVideoRequest) -> None:
    try:
        motor.CANCELAR_EVENTO.clear()
        registrar_log(f"Montando episódio/vídeo IA: {req.tema}", progresso=25, etapa="Série / Dark IA", status="executando")
        sb_pre = None
        if req.usar_storyboard_atual and os.path.exists(ext.ARQUIVO_STORYBOARD):
            with open(ext.ARQUIVO_STORYBOARD, "r", encoding="utf-8") as f:
                sb_pre = json.load(f)

        enc_args = (
            motor.obter_args_encoder_video("19")
            if hasattr(motor, "obter_args_encoder_video")
            else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "19"]
        )
        pasta = ext.gerar_video_dark_por_tema(
            ffmpeg_exe=motor.FFMPEG,
            ffprobe_exe=motor.FFPROBE,
            encoder_args=enc_args,
            cfg=motor.CFG,
            verificar_cancelamento_fn=motor.verificar_cancelamento,
            tema=req.tema.strip(),
            duracao_alvo_seg=req.duracao_seg,
            midia_fundo_custom=req.midia_fundo.strip(),
            nome_serie=req.nome_serie.strip(),
            elenco_universo=req.elenco_universo.strip(),
            usar_continuidade=req.usar_continuidade,
            storyboard_pre=sb_pre,
            runner_fn=run_cancelavel,
        )
        if pasta:
            registrar_log(f"Episódio renderizado em: {pasta}", progresso=100, etapa="Concluído", status="concluido")
        else:
            registrar_log("Não foi possível gerar o episódio.", progresso=0, etapa="Erro", status="erro")
    except Exception as exc:
        if isinstance(exc, motor.TarefaCanceladaError):
            registrar_log("Geração cancelada pelo usuário.", progresso=0, etapa="Cancelado", status="cancelado")
        else:
            registrar_log(f"Erro na geração: {exc}", progresso=0, etapa="Erro", status="erro")
    finally:
        if LOCK_TAREFA.locked():
            LOCK_TAREFA.release()


def _executar_rebrand_worker(req: RebrandRequest) -> None:
    try:
        motor.CANCELAR_EVENTO.clear()
        registrar_log("Iniciando edição/rebrand do vídeo avulso...", progresso=25, etapa="Editando Avulso", status="executando")
        pasta = motor.editar_video_avulso_existente(
            entrada_pre=req.entrada,
            hook_pre=req.hook,
            ja_tem_legenda_pre=req.ja_tem_legenda,
            formato_pre=req.formato,
        )
        if pasta:
            registrar_log(f"Vídeo avulso pronto em: {pasta}", progresso=100, etapa="Concluído", status="concluido")
        else:
            registrar_log("Não foi possível processar o vídeo informado.", progresso=0, etapa="Erro", status="erro")
    except Exception as exc:
        if isinstance(exc, motor.TarefaCanceladaError):
            registrar_log("Edição avulsa cancelada pelo usuário.", progresso=0, etapa="Cancelado", status="cancelado")
        else:
            registrar_log(f"Erro no rebrand: {exc}", progresso=0, etapa="Erro", status="erro")
    finally:
        if LOCK_TAREFA.locked():
            LOCK_TAREFA.release()


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    html_path = os.path.join("static", "index.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            return f.read()
    return "<h1>AI Video Clipper Studio</h1>"


@app.get("/api/status")
def api_status() -> Dict[str, Any]:
    return ESTADO


@app.get("/api/fila")
def api_fila() -> Dict[str, Any]:
    return _carregar_fila()


@app.post("/api/executar")
def api_executar(req: PipelineRequest):
    if not LOCK_TAREFA.acquire(blocking=False):
        return JSONResponse(status_code=409, content={"ok": False, "erro": "Já existe uma tarefa em execução."})
    ESTADO["logs"] = []
    threading.Thread(target=_executar_pipeline_worker, args=(req,), daemon=True).start()
    return {"ok": True}


@app.post("/api/gerar-dark")
def api_gerar_dark(req: DarkVideoRequest):
    if not req.tema.strip():
        return JSONResponse(status_code=400, content={"ok": False, "erro": "Informe um tema para o roteiro."})
    if not LOCK_TAREFA.acquire(blocking=False):
        return JSONResponse(status_code=409, content={"ok": False, "erro": "Já existe uma tarefa em execução."})
    ESTADO["logs"] = []
    threading.Thread(target=_executar_dark_worker, args=(req,), daemon=True).start()
    return {"ok": True}


@app.post("/api/storyboard")
def api_gerar_storyboard(req: DarkVideoRequest):
    if not req.tema.strip():
        return JSONResponse(status_code=400, content={"ok": False, "erro": "Informe o tema do episódio."})
    try:
        sb = ext.gerar_storyboard_episodio(
            cfg=motor.CFG,
            verificar_cancelamento_fn=motor.verificar_cancelamento,
            tema=req.tema.strip(),
            nome_serie=req.nome_serie.strip(),
            elenco_universo=req.elenco_universo.strip(),
            duracao_alvo_seg=req.duracao_seg,
            usar_continuidade=req.usar_continuidade,
        )
        return {"ok": True, "storyboard": sb}
    except Exception as exc:
        return JSONResponse(status_code=500, content={"ok": False, "erro": str(exc)})


@app.get("/api/series")
def api_listar_series() -> Dict[str, Any]:
    cenas_qtd = len([
        p for p in glob.glob(os.path.join(ext.PASTA_CENAS_EPISODIO, "*"))
        if p.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".mkv"))
    ])
    return {
        "series": ext.carregar_series_historico(),
        "cenas_prontas_na_pasta": cenas_qtd,
        "pasta_cenas": os.path.abspath(ext.PASTA_CENAS_EPISODIO),
    }


@app.post("/api/abrir-cenas")
def api_abrir_pasta_cenas() -> Dict[str, Any]:
    pasta_abs = os.path.abspath(ext.PASTA_CENAS_EPISODIO)
    os.makedirs(pasta_abs, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(pasta_abs)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", pasta_abs])
    else:
        subprocess.Popen(["xdg-open", pasta_abs])
    return {"ok": True}


@app.post("/api/rebrand")
def api_rebrand(req: RebrandRequest):
    if not LOCK_TAREFA.acquire(blocking=False):
        return JSONResponse(status_code=409, content={"ok": False, "erro": "Já existe uma tarefa em execução."})
    ESTADO["logs"] = []
    threading.Thread(target=_executar_rebrand_worker, args=(req,), daemon=True).start()
    return {"ok": True}


@app.post("/api/cancelar")
def api_cancelar() -> Dict[str, Any]:
    motor.CANCELAR_EVENTO.set()
    for proc in list(PROCESSOS_ATIVOS):
        try:
            proc.terminate()
        except Exception:
            pass
    registrar_log("Sinal de cancelamento acionado. Encerrando etapa atual...", etapa="Cancelando...", status="cancelando")
    return {"ok": True}


@app.get("/api/hardware")
def api_hardware() -> Dict[str, Any]:
    hw = detectar_hardware_e_recomendar()
    perfis = ext.carregar_perfis_canais(motor.CFG)
    return {"hardware": hw, "config_atual": motor.CFG, "perfis": perfis}


@app.post("/api/hardware/aplicar-preset")
def api_aplicar_preset() -> Dict[str, Any]:
    hw = detectar_hardware_e_recomendar()
    nova_cfg = aplicar_preset_hardware(motor.ARQUIVO_CONFIG, hw["preset_recomendado"])
    motor.CFG.clear()
    motor.CFG.update(nova_cfg)
    return {"ok": True, "hardware": hw, "config_atual": motor.CFG}


@app.post("/api/config")
def api_salvar_config(req: ConfigUpdateRequest) -> Dict[str, Any]:
    dados_validados = {k: v for k, v in req.config.model_dump().items() if v is not None}
    motor.CFG.update(dados_validados)
    os.makedirs("assets", exist_ok=True)
    with open(motor.ARQUIVO_CONFIG, "w", encoding="utf-8") as f:
        json.dump(motor.CFG, f, ensure_ascii=False, indent=2)
    perfil_nome = motor.CFG.get("perfil_ativo") or motor.CFG.get("channel_name") or "Canal Principal"
    perfis = ext.carregar_perfis_canais(motor.CFG)
    perfis[perfil_nome] = ext.extrair_campos_perfil(motor.CFG)
    ext.salvar_perfis_canais(perfis)
    return {"ok": True, "config_atual": motor.CFG, "perfis": perfis}


@app.post("/api/perfis/salvar")
def api_salvar_perfil(req: PerfilRequest):
    nome = req.nome_perfil.strip()
    if not nome:
        return JSONResponse(status_code=400, content={"ok": False, "erro": "Nome de perfil inválido."})
    perfis = ext.carregar_perfis_canais(motor.CFG)
    base_dados = req.dados if req.dados else ext.extrair_campos_perfil(motor.CFG)
    perfis[nome] = {**ext.extrair_campos_perfil(motor.CFG), **base_dados}
    ext.salvar_perfis_canais(perfis)
    return {"ok": True, "perfis": perfis}


@app.post("/api/perfis/ativar")
def api_ativar_perfil(req: PerfilRequest):
    nome = req.nome_perfil.strip()
    perfis = ext.carregar_perfis_canais(motor.CFG)
    if nome not in perfis:
        return JSONResponse(status_code=404, content={"ok": False, "erro": "Perfil não encontrado."})
    motor.CFG["perfil_ativo"] = nome
    motor.CFG.update(perfis[nome])
    with open(motor.ARQUIVO_CONFIG, "w", encoding="utf-8") as f:
        json.dump(motor.CFG, f, ensure_ascii=False, indent=2)
    return {"ok": True, "config_atual": motor.CFG, "perfis": perfis}


@app.post("/api/upload-asset")
async def api_upload_asset(tipo: str = Form(...), arquivo: UploadFile = File(...)) -> Dict[str, Any]:
    mapa = {
        "logo": "logo_circular.png",
        "banner": "banner_marca.png",
        "fundo": "fundo_tema.png",
        "sfx": "whoosh.mp3",
        "bgm": "trilha_fundo.mp3",
    }
    destino_nome = mapa.get(tipo, arquivo.filename)
    destino = os.path.join("assets", destino_nome)
    with open(destino, "wb") as f:
        shutil.copyfileobj(arquivo.file, f)
    if tipo == "bgm":
        motor.CFG["bgm_path"] = destino
        with open(motor.ARQUIVO_CONFIG, "w", encoding="utf-8") as fc:
            json.dump(motor.CFG, fc, ensure_ascii=False, indent=2)
    return {"ok": True, "arquivo": destino}


@app.post("/api/abrir-pasta")
def api_abrir_pasta(req: AbrirPastaRequest):
    nome_limpo = os.path.basename(req.pasta_short)
    pasta_abs = os.path.abspath(os.path.join("3_prontos_shorts_tiktok", nome_limpo))
    if not os.path.exists(pasta_abs):
        return JSONResponse(status_code=404, content={"ok": False, "erro": "Pasta não encontrada."})
    if sys.platform == "win32":
        os.startfile(pasta_abs)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", pasta_abs])
    else:
        subprocess.Popen(["xdg-open", pasta_abs])
    return {"ok": True, "caminho": pasta_abs}


@app.get("/api/shorts")
def api_listar_shorts() -> Dict[str, Any]:
    itens = []
    for pasta in sorted(glob.glob("3_prontos_shorts_tiktok/*"), key=os.path.getmtime, reverse=True):
        if not os.path.isdir(pasta):
            continue
        nome = os.path.basename(pasta)
        vid_a = os.path.join(pasta, "video_final.mp4")
        if not os.path.exists(vid_a):
            continue
        vid_b = os.path.join(pasta, "video_final_B.mp4")
        capa = os.path.join(pasta, "capa.jpg")
        meta_path = os.path.join(pasta, "metadados.json")
        meta: Dict[str, Any] = {}
        if os.path.exists(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                pass
        itens.append({
            "pasta": nome,
            "video_a": f"/shorts/{nome}/video_final.mp4",
            "video_b": f"/shorts/{nome}/video_final_B.mp4" if os.path.exists(vid_b) else None,
            "capa": f"/shorts/{nome}/capa.jpg" if os.path.exists(capa) else None,
            "score": meta.get("virality_score", 0),
            "tipo": meta.get("tipo", "geral"),
            "hook_a": meta.get("hook", nome),
            "hook_b": meta.get("hook_alternativo_ab", ""),
            "titulo_youtube": meta.get("titulo_youtube", ""),
            "descricao_youtube": meta.get("descricao_youtube", ""),
            "legenda_tiktok": meta.get("legenda_tiktok", ""),
            "hashtags": meta.get("hashtags", ""),
            "motivo": meta.get("motivo_viral", ""),
        })
    return {"shorts": itens}


@app.websocket("/ws/progresso")
async def ws_progresso(websocket: WebSocket) -> None:
    await websocket.accept()
    CLIENTES_WS.add(websocket)
    try:
        while True:
            await websocket.send_json(ESTADO)
            await asyncio.sleep(0.8)
    except WebSocketDisconnect:
        pass
    finally:
        CLIENTES_WS.discard(websocket)


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    def _silenciar_reset_win(loop: asyncio.AbstractEventLoop, context: Dict[str, Any]) -> None:
        if isinstance(context.get("exception"), ConnectionResetError):
            return
        loop.default_exception_handler(context)

    threading.Timer(1.2, lambda: webbrowser.open("http://127.0.0.1:8000")).start()
    config_uv = uvicorn.Config(app, host="127.0.0.1", port=8000, log_level="warning")
    server_uv = uvicorn.Server(config_uv)

    orig_startup = server_uv.startup

    async def _startup_com_handler(*args: Any, **kwargs: Any) -> None:
        await orig_startup(*args, **kwargs)
        asyncio.get_running_loop().set_exception_handler(_silenciar_reset_win)

    server_uv.startup = _startup_com_handler
    asyncio.run(server_uv.serve())

class ExecutarRequest(BaseModel):
modo: str = "link"
url: str = ""
qtd_shorts: int = 6
trecho: str = ""
tema: str = ""
gerar_longo: bool = False
videos_selecionados: List[str] = Field(default_factory=list)


@app.get("/api/brutos")
def api_listar_brutos() -> Dict[str, Any]:
    pasta_brutos = "1_brutos"
    extensoes_validas = (".mp4", ".mkv", ".mov", ".webm", ".avi")
    os.makedirs(pasta_brutos, exist_ok=True)
    arquivos: List[str] = []
    for ext in extensoes_validas:
        arquivos.extend(glob.glob(os.path.join(pasta_brutos, f"*{ext}")))

    arquivos_ordenados = sorted(set(arquivos), key=os.path.getmtime, reverse=True)
    itens: List[Dict[str, Any]] = []
    for caminho in arquivos_ordenados:
        try:
            stat = os.stat(caminho)
            itens.append({
                "caminho": caminho,
                "nome": os.path.basename(caminho),
                "tamanho_mb": round(stat.st_size / (1024 * 1024), 1),
            })
        except OSError:
            continue
    return {"videos": itens}