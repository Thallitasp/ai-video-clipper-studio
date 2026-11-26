import os
import sys
import json
import glob
import math
import shutil
import uuid
import random
import asyncio
import threading
import subprocess
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont, ImageEnhance
import cv2
import numpy as np
import edge_tts
from faster_whisper import WhisperModel
import ollama

from core_pipeline.schemas import AvaliacaoCorte, RoteiroLongoSchema
from core_pipeline.sinais import (
    executar_extracao_paralela_v20,
    extrair_vetor_features,
    calcular_voz_vs_jogo_vad,
    calcular_dinamica_audio_trecho
)
from core_pipeline.filtro_spoiler import (
    avaliar_risco_cutscene_e_semantica,
    filtrar_diversidade_mmr
)
from core_pipeline.painel_rotulos import (
    gerar_id_estavel_corte,
    gerar_painel_html,
    pontuar_com_modelo_ml
)
from core_pipeline.voz_humana import (
    PASTA_VOZ,
    gravar_comentario_microfone,
    limpar_audio_voz_humana
)
from core_pipeline.tendencias import garantir_tendencias_atualizadas

nvidia_base = os.path.join(sys.prefix, "Lib", "site-packages", "nvidia")
if os.path.exists(nvidia_base):
    for pasta in os.listdir(nvidia_base):
        bin_dir = os.path.join(nvidia_base, pasta, "bin")
        if os.path.isdir(bin_dir):
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(bin_dir)
            os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")

os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"


def obter_ffmpeg():
    caminho_padrao = shutil.which("ffmpeg")
    if caminho_padrao:
        return caminho_padrao
    busca_winget = glob.glob(
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\*FFmpeg*\**\bin\ffmpeg.exe"),
        recursive=True
    )
    return busca_winget[0] if busca_winget else "ffmpeg"


def obter_ffprobe():
    caminho_padrao = shutil.which("ffprobe")
    if caminho_padrao:
        return caminho_padrao
    busca_winget = glob.glob(
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\*FFmpeg*\**\bin\ffprobe.exe"),
        recursive=True
    )
    return busca_winget[0] if busca_winget else "ffprobe"


def resolver_fonte_sistema():
    candidatos = [
        "C:/Windows/Fonts/ariblk.ttf",
        "C:/Windows/Fonts/impact.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Black.ttf"
    ]
    for c in candidatos:
        if os.path.exists(c):
            return c
    return ""


FFMPEG = obter_ffmpeg()
FFPROBE = obter_ffprobe()
FONTE_SISTEMA = resolver_fonte_sistema()

PASTAS = [
    "1_brutos",
    "2_recortes_manuais",
    "3_prontos_shorts_tiktok",
    "4_prontos_youtube_longo",
    "assets",
    "hooks",
    "temp_blocos",
    "temp_longo"
]
for p in PASTAS:
    os.makedirs(p, exist_ok=True)

PASTA_HOOKS = os.path.join("hooks")
ARQUIVO_CONFIG = os.path.join("assets", "config_studio.json")
ARQUIVO_PERFIS = os.path.join("assets", "perfis_canais.json")
ARQUIVO_HISTORICO_CORTES = os.path.join("assets", "historico_cortes.json")

CANCELAR_EVENTO = threading.Event()


class TarefaCanceladaError(Exception):
    pass


def verificar_cancelamento():
    if CANCELAR_EVENTO.is_set():
        raise TarefaCanceladaError("Processamento cancelado pelo usuário.")


CONFIG_PADRAO = {
    "perfil_ativo": "Canal Principal",
    "channel_name": "Meu Canal de Cortes",
    "channel_handle": "@meucanal",
    "channel_url": "youtube.com/@meucanal",
    "niche_preset": "gaming",
    "default_hashtags": "#Shorts #Clips #Gaming #Viral",
    "bgm_path": "",
    "bgm_volume": 0.14,
    "bgm_ducking": True,
    "modelo_ollama": "qwen2.5:14b",
    "modelo_visao_ollama": "auto",
    "modelo_whisper": "large-v3-turbo",
    "usar_whisperx": True,
    "gerar_variante_ab_video": True,
    "dispositivo_ia": "cuda",
    "tipo_computacao": "float16",
    "encoder_video": "h264_nvenc",
    "ffmpeg_preset": "p4",
    "cpu_threads": max(2, (os.cpu_count() or 4) - 2),
    "voz_narracao_pt": "pt-BR-AntonioNeural",
    "voz_narracao_en": "en-US-AndrewNeural",
    "voz_narracao_es": "es-MX-JorgeNeural",
    "gerar_faixas_multilingue_longo": True,
    "ativar_jump_cuts_shorts": True,
    "silencio_min_jump_cut_seg": 1.35,
    "ativar_punch_in_climax": True,
    "palavras_por_bloco_legenda": 2,
    "ativar_teaser_abertura_longo": True,
    "initial_prompt_whisper": (
        "Gameplay ao vivo, stream, podcast, reação, perseguição, tiroteio, "
        "missão, momento épico, bug engraçado, clipe viral."
    ),
    "margem_antes_seg": 0.8,
    "margem_depois_seg": 2.2,
    "duracao_min_corte": 26.0,
    "duracao_max_corte": 78.0,
    "ativar_cold_open": True,
    "duracao_cold_open_seg": 2.5,
    "volume_efeito_sonoro": 0.35,
    "min_nota_climax_rubrica": 5.0,
    "min_nota_llm_global": 55.0,
    "min_score_sinais_faixa_longo": 45.0,
    "max_proporcao_tipo_corte": 0.40,
    "max_proporcao_sem_fala_sem_vlm": 0.20,
    "peso_sinais": 0.55,
    "peso_llm": 0.45,
    "pesos_rubrica": {
        "gancho_primeiros_3s": 0.25,
        "tem_climax": 0.25,
        "desfecho_claro": 0.15,
        "entendivel_sem_contexto": 0.15,
        "emocao": 0.20
    },
    "palavras_gatilho_pt": [
        "meu deus", "não acredito", "nao acredito", "cuidado", "olha isso",
        "socorro", "caramba", "nossa", "mentira", "impossível", "impossivel",
        "morri", "explodiu", "polícia", "policia", "corre", "ferrou", "que isso",
        "kkkk", "haha"
    ]
}


def carregar_config():
    os.makedirs("assets", exist_ok=True)
    if not os.path.exists(ARQUIVO_CONFIG):
        with open(ARQUIVO_CONFIG, "w", encoding="utf-8") as f:
            json.dump(CONFIG_PADRAO, f, ensure_ascii=False, indent=2)
        return dict(CONFIG_PADRAO)
    try:
        with open(ARQUIVO_CONFIG, "r", encoding="utf-8") as f:
            user_cfg = json.load(f)
        merged = dict(CONFIG_PADRAO)
        merged.update(user_cfg)
        return merged
    except Exception:
        return dict(CONFIG_PADRAO)


CFG = carregar_config()


def _campos_perfil_de_cfg(cfg_dict):
    chaves = [
        "channel_name", "channel_handle", "channel_url", "niche_preset",
        "default_hashtags", "bgm_path", "bgm_volume", "bgm_ducking",
        "voz_narracao_pt", "voz_narracao_en", "voz_narracao_es",
        "initial_prompt_whisper", "palavras_por_bloco_legenda"
    ]
    return {k: cfg_dict.get(k, CONFIG_PADRAO.get(k)) for k in chaves}


def carregar_perfis_canais():
    os.makedirs("assets", exist_ok=True)
    if os.path.exists(ARQUIVO_PERFIS):
        try:
            with open(ARQUIVO_PERFIS, "r", encoding="utf-8") as f:
                dados = json.load(f)
            if isinstance(dados, dict) and dados:
                return dados
        except Exception:
            pass
    nome_atual = CFG.get("perfil_ativo") or CFG.get("channel_name") or "Canal Principal"
    perfis_iniciais = {
        nome_atual: _campos_perfil_de_cfg(CFG)
    }
    salvar_perfis_canais(perfis_iniciais)
    return perfis_iniciais


def salvar_perfis_canais(perfis_dict):
    os.makedirs("assets", exist_ok=True)
    with open(ARQUIVO_PERFIS, "w", encoding="utf-8") as f:
        json.dump(perfis_dict, f, ensure_ascii=False, indent=2)


def aplicar_mix_bgm_ducking(caminho_audio_principal, caminho_saida, duracao_seg=None):
    bgm = str(CFG.get("bgm_path") or "").strip()
    if not bgm or not os.path.exists(bgm):
        shutil.copy2(caminho_audio_principal, caminho_saida)
        return caminho_saida

    vol_bgm = max(0.02, min(0.60, float(CFG.get("bgm_volume", 0.14))))
    usar_ducking = bool(CFG.get("bgm_ducking", True))
    dur_arg = ["-t", f"{float(duracao_seg):.2f}"] if duracao_seg and duracao_seg > 0 else []

    if usar_ducking:
        filtro = (
            "[0:a]aformat=sample_rates=48000:channel_layouts=stereo[voz];"
            f"[1:a]aloop=loop=-1:size=2e+09,aformat=sample_rates=48000:channel_layouts=stereo,volume={vol_bgm}[mus_raw];"
            "[mus_raw][voz]sidechaincompress=threshold=0.03:ratio=6:attack=40:release=350[mus_duck];"
            "[voz][mus_duck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[out]"
        )
    else:
        filtro = (
            "[0:a]aformat=sample_rates=48000:channel_layouts=stereo[voz];"
            f"[1:a]aloop=loop=-1:size=2e+09,aformat=sample_rates=48000:channel_layouts=stereo,volume={vol_bgm}[mus];"
            "[voz][mus]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[out]"
        )

    res = subprocess.run([
        FFMPEG, "-y", "-i", caminho_audio_principal, *dur_arg, "-stream_loop", "-1", "-i", bgm,
        "-filter_complex", filtro, "-map", "[out]",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", caminho_saida
    ], capture_output=True)
    if res.returncode != 0 or not os.path.exists(caminho_saida):
        shutil.copy2(caminho_audio_principal, caminho_saida)
    return caminho_saida


def obter_args_encoder_video(cq_valor="19"):
    enc = str(CFG.get("encoder_video", "libx264"))
    preset = str(CFG.get("ffmpeg_preset", "fast"))
    if enc == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", preset, "-cq", str(cq_valor)]
    if enc == "h264_amf":
        return ["-c:v", "h264_amf", "-quality", "balanced", "-qp_i", str(cq_valor), "-qp_p", str(cq_valor)]
    if enc == "h264_qsv":
        return ["-c:v", "h264_qsv", "-preset", "medium", "-global_quality", str(cq_valor)]
    if enc == "h264_videotoolbox":
        return ["-c:v", "h264_videotoolbox", "-q:v", "65"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(cq_valor)]


def obter_expressao_drawtext_fonte():
    if sys.platform == "win32":
        return "font='Arial Black':"
    if not FONTE_SISTEMA:
        return ""
    esc = FONTE_SISTEMA.replace("\\", "/").replace(":", r"\:")
    return f"fontfile='{esc}':"


def carregar_fonte_pil(tamanho):
    if FONTE_SISTEMA and os.path.exists(FONTE_SISTEMA):
        try:
            return ImageFont.truetype(FONTE_SISTEMA, tamanho)
        except Exception:
            pass
    return ImageFont.load_default()


def obter_cta_youtube():
    nome = CFG.get("channel_name", "Meu Canal de Cortes")
    url = CFG.get("channel_url", "youtube.com/@meucanal")
    handle = CFG.get("channel_handle", "@meucanal")
    return (
        f"\n\nInscreva-se em {nome} ({url}) para acompanhar diariamente os melhores momentos e clipes!\n"
        f"TikTok / Reels: {handle}"
    )


def obter_duracao_video(caminho_video):
    res = subprocess.run([
        FFPROBE, "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", caminho_video
    ], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def obter_fps_video(caminho_video):
    res = subprocess.run([
        FFPROBE, "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=r_frame_rate",
        "-of", "default=noprint_wrappers=1:nokey=1", caminho_video
    ], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        taxa = res.stdout.strip()
        if "/" in taxa:
            num, den = taxa.split("/")
            fps = float(num) / float(den)
        else:
            fps = float(taxa)
        return round(fps, 2) if 15.0 <= fps <= 120.0 else 60.0
    except Exception:
        return 60.0


def obter_resolucao_video(caminho_video):
    cap = cv2.VideoCapture(caminho_video)
    if not cap.isOpened():
        return 1080, 1920
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 1080
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 1920
    cap.release()
    return w, h


def formatar_tempo_ass(segundos):
    segundos = max(0.0, float(segundos))
    horas = int(segundos // 3600)
    minutos = int((segundos % 3600) // 60)
    segs = int(segundos % 60)
    centesimos = int((segundos - int(segundos)) * 100)
    return f"{horas}:{minutos:02d}:{segs:02d}.{centesimos:02d}"


def limpar_nome_arquivo(texto):
    limpo = re.sub(r'[\\/*?:"<>|\'\r\n\t]', "", str(texto or "")) if "re" in globals() else "".join(c for c in str(texto or "") if c.isalnum() or c in " _-")
    limpo = " ".join(limpo.split()).strip(" .")[:42].strip(" .")
    return limpo or "CLIP_VIRAL"


import re


def limpar_nome_arquivo(texto):
    limpo = re.sub(r'[\\/*?:"<>|\'\r\n\t]', "", str(texto or ""))
    limpo = re.sub(r"\s+", " ", limpo).strip(" .")[:42].strip(" .")
    return limpo or "CLIP_VIRAL"


def criar_pasta_unica(pasta_base, nome_pasta):
    base_limpa = limpar_nome_arquivo(nome_pasta)
    destino = os.path.join(pasta_base, base_limpa)
    if not os.path.exists(destino):
        os.makedirs(destino, exist_ok=True)
        return destino, base_limpa
    idx = 2
    while True:
        cand_nome = f"{base_limpa}_{idx}"
        cand_dir = os.path.join(pasta_base, cand_nome)
        if not os.path.exists(cand_dir):
            os.makedirs(cand_dir, exist_ok=True)
            return cand_dir, cand_nome
        idx += 1


async def _gerar_tts_async(texto, arquivo_saida, voz=None):
    comunicador = edge_tts.Communicate(texto, voz or CFG.get("voz_narracao_pt", "pt-BR-AntonioNeural"), rate="+8%")
    await comunicador.save(arquivo_saida)


def gerar_narracao_tts(texto, arquivo_saida, voz=None):
    asyncio.run(_gerar_tts_async(texto, arquivo_saida, voz=voz))


def animar_cena_movimento_ffmpeg(entrada_midia, duracao_seg, saida_mp4, vertical=True):
    """Aplica animação dinâmica de movimento (Ken Burns / pan & zoom) em imagem ou vídeo curto."""
    verificar_cancelamento()
    w, h = (1080, 1920) if vertical else (1920, 1080)
    es_imagem = str(entrada_midia).lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
    frames = max(30, int(math.ceil(duracao_seg * 30)))

    if es_imagem:
        vf = (
            f"scale={int(w*1.25)}:{int(h*1.25)}:force_original_aspect_ratio=increase,"
            f"zoompan=z='min(zoom+0.0012,1.16)':d={frames}:x='(iw-iw/zoom)/2+(iw*0.04)*sin(on/{max(1,frames)}*3.14)':"
            f"y='(ih-ih/zoom)/2':s={w}x{h}:fps=30,format=yuv420p"
        )
        subprocess.run([
            FFMPEG, "-y", "-loop", "1", "-t", f"{duracao_seg:.2f}", "-i", entrada_midia,
            "-vf", vf, *obter_args_encoder_video("20"), "-r", "30", saida_mp4
        ], check=True)
    else:
        vf = (
            f"scale={int(w*1.14)}:{int(h*1.14)}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h}:x='(iw-{w})/2+(iw*0.03)*sin(t*0.8)':y='(ih-{h})/2+(ih*0.02)*cos(t*0.7)',"
            "fps=30,format=yuv420p"
        )
        subprocess.run([
            FFMPEG, "-y", "-ss", "0", "-t", f"{duracao_seg:.2f}", "-i", entrada_midia,
            "-vf", vf, "-an", *obter_args_encoder_video("20"), "-r", "30", saida_mp4
        ], check=True)
    return saida_mp4


def gerar_video_dark_por_tema(tema, duracao_alvo_seg=60, midia_fundo_custom=""):
    """Gera roteiro narrado por IA, narra com Edge-TTS, anima cenas e monta Short 9:16 com legenda karaokê."""
    verificar_cancelamento()
    canal_nome = CFG.get("channel_name", "Meu Canal")
    canal_handle = CFG.get("channel_handle", "@meucanal")
    nicho = CFG.get("niche_preset", "gaming")
    tags_padrao = CFG.get("default_hashtags", "#Shorts #Viral #Curiosidades")

    prompt_roteiro = f"""Você é roteirista de vídeos curtos verticais (Shorts/TikTok) para o canal '{canal_nome}' ({canal_handle}), nicho '{nicho}'.
Crie um roteiro em PORTUGUÊS (PT-BR) envolvente, direto e de alto ritmo sobre o tema: "{tema}".
Duração aproximada: {duracao_alvo_seg} segundos (entre 5 e 7 cenas curtas).
Responda APENAS com JSON válido neste formato:
{{
  "hook": "GANCHO EM CAIXA ALTA ATÉ 5 PALAVRAS",
  "titulo_youtube": "Título chamativo com #Shorts",
  "descricao_youtube": "Descrição curta do vídeo.",
  "legenda_tiktok": "Legenda curta convidando para comentar.",
  "cenas": [
    {{"narracao": "Frase curta de narração em PT-BR.", "duracao_seg": 9}}
  ]
}}"""

    roteiro = {}
    try:
        resp = ollama.chat(
            model=CFG["modelo_ollama"],
            messages=[{"role": "user", "content": prompt_roteiro}],
            format="json",
            options={"num_ctx": 8192}
        )
        roteiro = json.loads(resp["message"]["content"])
    except Exception:
        roteiro = {}

    hook_txt = str(roteiro.get("hook") or tema).strip().upper()[:42]
    titulo_yt = str(roteiro.get("titulo_youtube") or f"{hook_txt} #Shorts").strip()
    desc_yt = str(roteiro.get("descricao_youtube") or f"{tema}.{obter_cta_youtube()}").strip()
    legenda_tk = str(roteiro.get("legenda_tiktok") or f"Comenta o que achou! 👇 {canal_handle}").strip()
    cenas = roteiro.get("cenas") or [
        {"narracao": f"Você sabe o que existe por trás de {tema}? Fica até o final.", "duracao_seg": 8},
        {"narracao": "Pouca gente percebe os detalhes que mudam completamente essa história.", "duracao_seg": 9},
        {"narracao": "E o desfecho surpreendeu todo mundo. Comenta o que você achou!", "duracao_seg": 8}
    ]

    # Fontes visuais disponíveis para animação de movimento
    fontes_visuais = []
    if midia_fundo_custom and os.path.exists(midia_fundo_custom):
        fontes_visuais.append(midia_fundo_custom)
    for base_img in ("fundo_tema", "fundo_vicecity", "banner_marca", "logo_circular"):
        for ext in ("png", "jpg", "jpeg", "webp"):
            p = os.path.join("assets", f"{base_img}.{ext}")
            if os.path.exists(p):
                fontes_visuais.append(p)
    fontes_visuais.extend(glob.glob("1_brutos/*.mp4"))

    if not fontes_visuais:
        tela_base = os.path.join("temp_blocos", f"dark_bg_{uuid.uuid4().hex[:6]}.png")
        img = Image.new("RGB", (1080, 1920), (14, 16, 28))
        draw = ImageDraw.Draw(img)
        draw.ellipse([(140, 420), (940, 1220)], fill=(28, 16, 52))
        img.save(tela_base, quality=95)
        fontes_visuais.append(tela_base)

    sub_dir = os.path.join("temp_blocos", f"dark_{uuid.uuid4().hex[:6]}")
    os.makedirs(sub_dir, exist_ok=True)

    clipes_cenas = []
    audios_cenas = []
    palavras_legenda = []
    tempo_cursor = 0.0

    for idx, cena in enumerate(cenas):
        verificar_cancelamento()
        texto_nar = str(cena.get("narracao") or "").strip()
        if not texto_nar:
            continue
        mp3_c = os.path.join(sub_dir, f"voz_{idx:02d}.mp3")
        gerar_narracao_tts(texto_nar, mp3_c)
        dur_audio = obter_duracao_video(mp3_c)
        dur_cena = max(dur_audio + 0.35, float(cena.get("duracao_seg") or dur_audio + 0.5))

        src_midia = fontes_visuais[idx % len(fontes_visuais)]
        mp4_c = os.path.join(sub_dir, f"cena_{idx:02d}.mp4")
        animar_cena_movimento_ffmpeg(src_midia, dur_cena, mp4_c, vertical=True)

        m4a_c = os.path.join(sub_dir, f"audio_{idx:02d}.m4a")
        subprocess.run([
            FFMPEG, "-y", "-i", mp3_c,
            "-af", f"apad=whole_dur={dur_cena:.3f},atrim=0:{dur_cena:.3f}",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", m4a_c
        ], check=True)

        tokens = [t for t in texto_nar.split() if t.strip()]
        if tokens:
            passo_w = max(0.14, dur_audio / len(tokens))
            w_cursor = tempo_cursor
            for tok in tokens:
                palavras_legenda.append({
                    "s": round(w_cursor, 2),
                    "e": round(w_cursor + passo_w, 2),
                    "w": tok
                })
                w_cursor += passo_w

        clipes_cenas.append(os.path.abspath(mp4_c))
        audios_cenas.append(os.path.abspath(m4a_c))
        tempo_cursor += dur_cena

    if not clipes_cenas:
        return None

    lista_v = os.path.join(sub_dir, "videos.txt")
    lista_a = os.path.join(sub_dir, "audios.txt")
    with open(lista_v, "w", encoding="utf-8") as fv:
        for c in clipes_cenas:
            fv.write(f"file '{c}'\n")
    with open(lista_a, "w", encoding="utf-8") as fa:
        for a in audios_cenas:
            fa.write(f"file '{a}'\n")

    video_concat = os.path.join(sub_dir, "video_concat.mp4")
    audio_concat = os.path.join(sub_dir, "audio_concat.m4a")
    audio_final = os.path.join(sub_dir, "audio_mix.m4a")

    subprocess.run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", lista_v, "-c", "copy", video_concat], check=True)
    subprocess.run([FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", lista_a, "-c", "copy", audio_concat], check=True)
    aplicar_mix_bgm_ducking(audio_concat, audio_final, duracao_seg=tempo_cursor)

    pasta_saida, nome_pasta = criar_pasta_unica("3_prontos_shorts_tiktok", f"DARK_{hook_txt}")
    saida_mp4 = os.path.join(pasta_saida, "video_final.mp4")
    saida_seo = os.path.join(pasta_saida, "seo.txt")
    saida_json = os.path.join(pasta_saida, "metadados.json")

    # Gera legenda ASS simples sincronizada
    ass_path = os.path.join(sub_dir, "legenda.ass")
    cab = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Arial Black,72,&H0000F5FF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,1,0,1,5,2,2,50,50,360,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    eventos = []
    for i in range(0, len(palavras_legenda), 3):
        grp = palavras_legenda[i:i + 3]
        t0 = formatar_tempo_ass(grp[0]["s"])
        t1 = formatar_tempo_ass(max(grp[-1]["e"], grp[0]["s"] + 0.35))
        txt_grp = " ".join(x["w"].upper() for x in grp)
        eventos.append(f"Dialogue: 0,{t0},{t1},Default,,0,0,0,,{txt_grp}")
    with open(ass_path, "w", encoding="utf-8") as f_ass:
        f_ass.write(cab + "\n".join(eventos) + "\n")

    ass_esc = ass_path.replace("\\", "/").replace(":", r"\:")
    subprocess.run([
        FFMPEG, "-y", "-i", video_concat, "-i", audio_final,
        "-vf", f"ass='{ass_esc}'",
        "-map", "0:v", "-map", "1:a",
        *obter_args_encoder_video("19"), "-c:a", "aac", "-b:a", "192k", saida_mp4
    ], check=True)

    with open(saida_seo, "w", encoding="utf-8") as fs:
        fs.write(f"=== HOOK ===\n{hook_txt}\n\n=== TÍTULO YOUTUBE ===\n{titulo_yt}\n\n=== DESCRIÇÃO ===\n{desc_yt}\n\n=== LEGENDA + HASHTAGS ===\n{legenda_tk}\n{tags_padrao}\n")

    with open(saida_json, "w", encoding="utf-8") as fj:
        json.dump({
            "tipo": "dark_ia",
            "virality_score": 88,
            "hook": hook_txt,
            "hook_alternativo_ab": "",
            "titulo_youtube": titulo_yt,
            "descricao_youtube": desc_yt,
            "legenda_tiktok": legenda_tk,
            "hashtags": tags_padrao,
            "motivo_viral": f"Roteiro Dark gerado por IA sobre: {tema}"
        }, fj, ensure_ascii=False, indent=2)

    shutil.rmtree(sub_dir, ignore_errors=True)
    return pasta_saida