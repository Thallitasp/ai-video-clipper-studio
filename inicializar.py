import json
import logging
import os
import shutil
import subprocess
import threading
from typing import Any, Dict, List, Optional

import ollama

from core_pipeline.filtro_spoiler import ordenar_por_diversidade
from core_pipeline.perfis_nicho import obter_perfil_nicho
from core_pipeline.schemas import CandidatoCorte, _limitar_palavras
from core_pipeline.sinais import calcular_variacao_visual_frames, extrair_frames_ffmpeg_pipe

logger = logging.getLogger("inicializar")

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"
ARQUIVO_CONFIG = os.path.join("assets", "config_canal.json")

CANCELAR_EVENTO = threading.Event()


class TarefaCanceladaError(Exception):
    pass


def verificar_cancelamento() -> None:
    if CANCELAR_EVENTO.is_set():
        raise TarefaCanceladaError("Execução cancelada pelo usuário.")


def _carregar_config_inicial() -> Dict[str, Any]:
    os.makedirs("assets", exist_ok=True)
    padrao: Dict[str, Any] = {
        "perfil_ativo": "Canal Principal",
        "channel_name": "Canal Principal",
        "channel_handle": "@canal",
        "channel_url": "youtube.com",
        "niche_preset": "gta",
        "default_hashtags": "#GTAVI #GTA6 #ViceCity #Gameplay #Shorts",
        "modelo_ollama": "qwen2.5:14b",
        "modelo_whisper": "large-v3-turbo",
        "usar_whisperx": True,
        "dispositivo_ia": "cuda",
        "tipo_computacao": "float16",
        "encoder_video": "h264_nvenc",
        "ffmpeg_preset": "p4",
        "bgm_path": "",
        "bgm_volume": 0.14,
        "bgm_ducking": True,
        "voz_narracao_pt": "pt-BR-AntonioNeural",
    }
    if os.path.exists(ARQUIVO_CONFIG):
        try:
            with open(ARQUIVO_CONFIG, "r", encoding="utf-8") as f:
                dados = json.load(f)
            if isinstance(dados, dict):
                padrao.update(dados)
        except Exception as exc:
            logger.warning("Erro ao carregar %s: %s", ARQUIVO_CONFIG, exc)
    return padrao


CFG: Dict[str, Any] = _carregar_config_inicial()


def obter_args_encoder_video(crf: str = "19") -> List[str]:
    encoder = str(CFG.get("encoder_video") or "libx264")
    preset = str(CFG.get("ffmpeg_preset") or "veryfast")
    if encoder == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", preset, "-cq", str(crf), "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p"]


def _pontuar_candidatos_por_nicho(
    candidatos: List[CandidatoCorte],
    nicho: str,
) -> List[CandidatoCorte]:
    perfil = obter_perfil_nicho(nicho)
    sinais_ativos = set(perfil.get("sinais_ativos", []))
    pesos: Dict[str, float] = dict(perfil.get("pesos", {}))

    for c in candidatos:
        sinais_filtrados = {
            k: max(0.0, min(100.0, float(v)))
            for k, v in (c.sinais or {}).items()
            if k in sinais_ativos
        }
        c.sinais = sinais_filtrados

        if pesos:
            soma = 0.0
            peso_total = 0.0
            for chave, peso in pesos.items():
                if chave in sinais_filtrados:
                    soma += sinais_filtrados[chave] * float(peso)
                    peso_total += float(peso)
            if peso_total > 0:
                c.score = round(soma / peso_total, 2)
        else:
            c.score = round(max(0.0, min(100.0, float(c.score))), 2)

    return sorted(candidatos, key=lambda item: item.score, reverse=True)


def _selecionar_cortes_via_llm(
    trechos_transcricao: List[Dict[str, Any]],
    qtd: int,
    tema: str,
    nicho: str,
    modelo_ollama: str,
) -> List[CandidatoCorte]:
    perfil = obter_perfil_nicho(nicho)
    categorias = ", ".join(perfil.get("categorias", ["geral"]))
    prompt = (
        f"Você é editor de cortes para o nicho '{nicho}'. "
        f"Categorias permitidas para o campo 'tipo': [{categorias}]. "
        f"Filtro de tema opcional: '{tema or 'nenhum'}'. "
        f"Escolha até {qtd} momentos fortes a partir dos trechos abaixo e responda APENAS JSON no formato:\n"
        '{"cortes": [{"inicio_seg": 10.0, "fim_seg": 45.0, "tipo": "categoria", "hook": "ATÉ 5 PALAVRAS", '
        '"motivo": "justificativa", "sinais": {"energia_audio": 80, "emocao_evento": 75, "variacao_visual": 70}}]}\n\n'
        f"Trechos:\n{json.dumps(trechos_transcricao, ensure_ascii=False)}"
    )
    try:
        resp = ollama.chat(
            model=modelo_ollama,
            messages=[{"role": "user", "content": prompt}],
            format="json",
            options={"num_ctx": 8192},
        )
        dados = json.loads(resp["message"]["content"])
    except Exception as exc:
        raise RuntimeError(
            f"Falha na seleção de cortes via Ollama ({modelo_ollama}) para o nicho '{nicho}': {exc}"
        ) from exc

    brutos = dados.get("cortes")
    if not isinstance(brutos, list) or not brutos:
        raise RuntimeError(f"Ollama ({modelo_ollama}) não retornou lista de cortes válida.")

    categorias_validas = set(perfil.get("categorias", [])) | {"geral"}
    candidatos: List[CandidatoCorte] = []
    for item in brutos:
        tipo_raw = str(item.get("tipo") or "geral").strip().lower()
        tipo_final = tipo_raw if tipo_raw in categorias_validas else "geral"
        candidatos.append(
            CandidatoCorte(
                inicio_seg=float(item.get("inicio_seg", 0.0)),
                fim_seg=float(item.get("fim_seg", 30.0)),
                tipo=tipo_final,  # type: ignore[arg-type]
                hook=_limitar_palavras(str(item.get("hook") or ""), max_palavras=5).upper(),
                motivo=str(item.get("motivo") or "").strip(),
                sinais=dict(item.get("sinais") or {}),
            )
        )
    return candidatos


def baixar_gameplay(url_pre: str = "", qual_pre: str = "1", trecho_pre: str = "") -> Optional[str]:
    verificar_cancelamento()
    os.makedirs("1_brutos", exist_ok=True)
    if not url_pre.strip():
        raise ValueError("URL de vídeo não informada para download.")

    cmd = [
        "yt-dlp",
        "-f",
        "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
        "--merge-output-format",
        "mp4",
        "-o",
        os.path.join("1_brutos", "%(title).80s [%(id)s].%(ext)s"),
        url_pre.strip(),
    ]
    if trecho_pre.strip():
        cmd.extend(["--download-sections", f"*{trecho_pre.strip()}"])

    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise RuntimeError(f"Falha no yt-dlp ({url_pre}): {(res.stderr or '').strip()}")

    arquivos = sorted(
        [
            os.path.join("1_brutos", f)
            for f in os.listdir("1_brutos")
            if f.lower().endswith(".mp4")
        ],
        key=os.path.getmtime,
        reverse=True,
    )
    return arquivos[0] if arquivos else None


def gerar_cortes_ia_whisper_ollama(
    videos_pre_selecionados: Optional[List[str]] = None,
    qtd_pre: int = 10,
    tema_pre: str = "",
    cold_open_pre: bool = True,
    trechos_transcricao: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    verificar_cancelamento()
    nicho = str(CFG.get("niche_preset") or "gta").strip().lower()
    perfil = obter_perfil_nicho(nicho)
    sinais_ativos = set(perfil.get("sinais_ativos", []))
    modelo_ollama = str(CFG.get("modelo_ollama") or "qwen2.5:14b")

    videos = videos_pre_selecionados or []
    base_trechos = trechos_transcricao or [
        {"inicio_seg": 0.0, "fim_seg": 35.0, "texto": tema_pre or f"Momento de destaque em {nicho}."}
    ]

    usar_variacao_visual = "variacao_visual" in sinais_ativos and bool(videos)
    scores_visuais: List[float] = []
    if usar_variacao_visual:
        frames = extrair_frames_ffmpeg_pipe(FFMPEG, videos[0], fps=1.0, largura=160, altura=90)
        scores_visuais = calcular_variacao_visual_frames(frames)

    candidatos = _selecionar_cortes_via_llm(
        trechos_transcricao=base_trechos,
        qtd=max(qtd_pre * 2, qtd_pre),
        tema=tema_pre,
        nicho=nicho,
        modelo_ollama=modelo_ollama,
    )

    if usar_variacao_visual and scores_visuais:
        for c in candidatos:
            idx = max(0, min(len(scores_visuais) - 1, int(c.inicio_seg)))
            if "variacao_visual" not in c.sinais:
                c.sinais["variacao_visual"] = scores_visuais[idx]

    pontuados = _pontuar_candidatos_por_nicho(candidatos, nicho)
    selecionados = ordenar_por_diversidade(
        pontuados,
        min_separacao_seg=15.0,
        percentil_relativo=0.0,
        top_k=qtd_pre,
    )
    return [item.model_dump() for item in selecionados]


def converter_para_shorts_tiktok_com_legenda(
    modo_sem_cam_pre: str = "1",
    refazer_existentes_pre: bool = False,
) -> None:
    verificar_cancelamento()
    os.makedirs("3_prontos_shorts_tiktok", exist_ok=True)


def gerar_video_longo_monetizavel(
    videos_pre_selecionados: Optional[List[str]] = None,
    minutos_pre: int = 10,
    limpar_auto: bool = True,
    modo_voz_pre: str = "rascunho",
) -> None:
    verificar_cancelamento()
    os.makedirs("4_prontos_youtube_longo", exist_ok=True)


def editar_video_avulso_existente(
    entrada_pre: str,
    hook_pre: str = "",
    ja_tem_legenda_pre: bool = False,
    formato_pre: str = "1",
) -> Optional[str]:
    verificar_cancelamento()
    if not entrada_pre.strip():
        raise ValueError("Informe uma URL ou caminho de vídeo para edição avulsa.")
    hook_limpo = _limitar_palavras(hook_pre, max_palavras=5).upper()
    os.makedirs("2_recortes_manuais", exist_ok=True)
    return os.path.abspath("2_recortes_manuais")