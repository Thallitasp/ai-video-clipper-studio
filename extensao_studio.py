import asyncio
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

import edge_tts
import ollama
from PIL import Image, ImageDraw

from core_pipeline.perfis_nicho import obter_perfil_nicho
from core_pipeline.schemas import RoteiroStoryboardSchema, _limitar_palavras

ARQUIVO_PERFIS = os.path.join("assets", "perfis_canais.json")
ARQUIVO_SERIES = os.path.join("assets", "series_historico.json")
ARQUIVO_STORYBOARD = os.path.join("assets", "storyboard_atual.json")
PASTA_CENAS_EPISODIO = os.path.join("assets", "cenas_episodio")
os.makedirs(PASTA_CENAS_EPISODIO, exist_ok=True)

CAMPOS_PERFIL = [
    "channel_name",
    "channel_handle",
    "channel_url",
    "niche_preset",
    "default_hashtags",
    "bgm_path",
    "bgm_volume",
    "bgm_ducking",
    "voz_narracao_pt",
    "voz_narracao_en",
    "voz_narracao_es",
    "initial_prompt_whisper",
    "palavras_por_bloco_legenda",
]


def extrair_campos_perfil(cfg_dict: Dict[str, Any]) -> Dict[str, Any]:
    return {k: cfg_dict.get(k) for k in CAMPOS_PERFIL if k in cfg_dict}


def carregar_perfis_canais(cfg_fallback: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    os.makedirs("assets", exist_ok=True)
    if os.path.exists(ARQUIVO_PERFIS):
        try:
            with open(ARQUIVO_PERFIS, "r", encoding="utf-8") as f:
                dados = json.load(f)
            if isinstance(dados, dict) and dados:
                return dados
        except Exception:
            pass
    base = cfg_fallback or {}
    nome_atual = base.get("perfil_ativo") or base.get("channel_name") or "Canal Principal"
    perfis = {nome_atual: extrair_campos_perfil(base)}
    salvar_perfis_canais(perfis)
    return perfis


def salvar_perfis_canais(perfis_dict: Dict[str, Any]) -> None:
    os.makedirs("assets", exist_ok=True)
    with open(ARQUIVO_PERFIS, "w", encoding="utf-8") as f:
        json.dump(perfis_dict, f, ensure_ascii=False, indent=2)


def carregar_series_historico() -> Dict[str, Any]:
    os.makedirs("assets", exist_ok=True)
    if os.path.exists(ARQUIVO_SERIES):
        try:
            with open(ARQUIVO_SERIES, "r", encoding="utf-8") as f:
                dados = json.load(f)
            if isinstance(dados, dict):
                return dados
        except Exception:
            pass
    return {}


def salvar_series_historico(dados: Dict[str, Any]) -> None:
    os.makedirs("assets", exist_ok=True)
    with open(ARQUIVO_SERIES, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)


def _executar_comando(
    cmd: List[str],
    runner_fn: Optional[Callable[..., Any]] = None,
    **kwargs: Any,
) -> subprocess.CompletedProcess:
    executor = runner_fn or subprocess.run
    return executor(cmd, **kwargs)


def aplicar_mix_bgm_ducking(
    ffmpeg_exe: str,
    cfg: Dict[str, Any],
    caminho_audio_principal: str,
    caminho_saida: str,
    duracao_seg: Optional[float] = None,
    runner_fn: Optional[Callable[..., Any]] = None,
) -> str:
    bgm = str(cfg.get("bgm_path") or "").strip()
    if not bgm or not os.path.exists(bgm):
        shutil.copy2(caminho_audio_principal, caminho_saida)
        return caminho_saida

    vol_bgm = max(0.02, min(0.60, float(cfg.get("bgm_volume", 0.14))))
    usar_ducking = bool(cfg.get("bgm_ducking", True))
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

    res = _executar_comando(
        [
            ffmpeg_exe, "-y", "-i", caminho_audio_principal, *dur_arg,
            "-stream_loop", "-1", "-i", bgm,
            "-filter_complex", filtro, "-map", "[out]",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", caminho_saida,
        ],
        runner_fn=runner_fn,
        capture_output=True,
    )
    if res.returncode != 0 or not os.path.exists(caminho_saida):
        shutil.copy2(caminho_audio_principal, caminho_saida)
    return caminho_saida


def _formatar_tempo_ass(segundos: float) -> str:
    segundos = max(0.0, float(segundos))
    horas = int(segundos // 3600)
    minutos = int((segundos % 3600) // 60)
    segs = int(segundos % 60)
    centesimos = int((segundos - int(segundos)) * 100)
    return f"{horas}:{minutos:02d}:{segs:02d}.{centesimos:02d}"


def _limpar_nome_pasta(texto: str) -> str:
    limpo = re.sub(r'[\\/*?:"<>|\'\r\n\t]', "", str(texto or ""))
    limpo = re.sub(r"\s+", " ", limpo).strip(" .")[:42].strip(" .")
    return limpo or "EPISODIO_IA"


def _criar_pasta_unica(pasta_base: str, nome_pasta: str) -> str:
    base = _limpar_nome_pasta(nome_pasta)
    destino = os.path.join(pasta_base, base)
    if not os.path.exists(destino):
        os.makedirs(destino, exist_ok=True)
        return destino
    idx = 2
    while True:
        cand = os.path.join(pasta_base, f"{base}_{idx}")
        if not os.path.exists(cand):
            os.makedirs(cand, exist_ok=True)
            return cand
        idx += 1


def _obter_duracao_midia(
    ffprobe_exe: str,
    caminho: str,
    runner_fn: Optional[Callable[..., Any]] = None,
) -> float:
    res = _executar_comando(
        [
            ffprobe_exe, "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", caminho,
        ],
        runner_fn=runner_fn,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        return float((res.stdout or "").strip())
    except ValueError:
        return 0.0


async def _salvar_tts_async(texto: str, arquivo_saida: str, voz: str) -> None:
    comunicador = edge_tts.Communicate(texto, voz, rate="+8%")
    await comunicador.save(arquivo_saida)


def _sintetizar_tts_seguro(texto: str, arquivo_saida: str, voz: str) -> None:
    try:
        asyncio.get_running_loop()
        erro_holder: List[BaseException] = []

        def _runner() -> None:
            try:
                asyncio.run(_salvar_tts_async(texto, arquivo_saida, voz))
            except BaseException as exc:
                erro_holder.append(exc)

        t = threading.Thread(target=_runner)
        t.start()
        t.join()
        if erro_holder:
            raise erro_holder[0]
    except RuntimeError:
        asyncio.run(_salvar_tts_async(texto, arquivo_saida, voz))


def animar_cena_movimento_ffmpeg(
    ffmpeg_exe: str,
    encoder_args: List[str],
    verificar_cancelamento_fn: Callable[[], None],
    entrada_midia: str,
    duracao_seg: float,
    saida_mp4: str,
    vertical: bool = True,
    movimento: str = "zoom_in",
    runner_fn: Optional[Callable[..., Any]] = None,
) -> str:
    verificar_cancelamento_fn()
    w, h = (1080, 1920) if vertical else (1920, 1080)
    es_imagem = str(entrada_midia).lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
    frames = max(30, int(math.ceil(duracao_seg * 30)))

    if es_imagem:
        if movimento == "zoom_out":
            z_expr = "max(1.18-on*0.0011,1.0)"
            x_expr = "(iw-iw/zoom)/2"
            y_expr = "(ih-ih/zoom)/2"
        elif movimento == "pan_dir":
            z_expr = "1.14"
            x_expr = f"min((iw-iw/zoom)*(on/{frames}),iw-iw/zoom)"
            y_expr = "(ih-ih/zoom)/2"
        elif movimento == "pan_esq":
            z_expr = "1.14"
            x_expr = f"max((iw-iw/zoom)*(1-on/{frames}),0)"
            y_expr = "(ih-ih/zoom)/2"
        elif movimento == "shake":
            z_expr = "1.12"
            x_expr = "(iw-iw/zoom)/2+8*sin(on*1.7)"
            y_expr = "(ih-ih/zoom)/2+6*cos(on*2.1)"
        else:
            z_expr = "min(zoom+0.0012,1.16)"
            x_expr = f"(iw-iw/zoom)/2+(iw*0.03)*sin(on/{frames}*3.14)"
            y_expr = "(ih-ih/zoom)/2"

        vf = (
            f"scale={int(w*1.28)}:{int(h*1.28)}:force_original_aspect_ratio=increase,"
            f"zoompan=z='{z_expr}':d={frames}:x='{x_expr}':y='{y_expr}':s={w}x{h}:fps=30,format=yuv420p"
        )
        _executar_comando(
            [
                ffmpeg_exe, "-y", "-loop", "1", "-t", f"{duracao_seg:.2f}", "-i", entrada_midia,
                "-vf", vf, *encoder_args, "-r", "30", saida_mp4,
            ],
            runner_fn=runner_fn,
            check=True,
        )
    else:
        vf = (
            f"scale={int(w*1.14)}:{int(h*1.14)}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h}:x='(iw-{w})/2+(iw*0.03)*sin(t*0.8)':y='(ih-{h})/2+(ih*0.02)*cos(t*0.7)',"
            "fps=30,format=yuv420p"
        )
        _executar_comando(
            [
                ffmpeg_exe, "-y", "-ss", "0", "-t", f"{duracao_seg:.2f}", "-i", entrada_midia,
                "-vf", vf, "-an", *encoder_args, "-r", "30", saida_mp4,
            ],
            runner_fn=runner_fn,
            check=True,
        )
    return saida_mp4


def gerar_storyboard_episodio(
    cfg: Dict[str, Any],
    verificar_cancelamento_fn: Callable[[], None],
    tema: str,
    nome_serie: str = "",
    elenco_universo: str = "",
    duracao_alvo_seg: int = 60,
    usar_continuidade: bool = True,
) -> Dict[str, Any]:
    verificar_cancelamento_fn()
    canal_nome = cfg.get("channel_name", "Canal Principal")
    canal_handle = cfg.get("channel_handle", "@canal")
    canal_url = cfg.get("channel_url", "youtube.com")
    perfil_nicho = obter_perfil_nicho(cfg.get("niche_preset"))
    nicho = cfg.get("niche_preset") or "gta"
    categorias_nicho = ", ".join(perfil_nicho.get("categorias", []))
    tags_padrao = str(cfg.get("default_hashtags") or "").strip() or perfil_nicho["hashtags_padrao"]

    series_db = carregar_series_historico()
    serie_key = (nome_serie or "").strip()
    ep_num = 1
    resumo_anterior = ""

    if serie_key and usar_continuidade:
        hist = series_db.get(serie_key, {"episodios": [], "elenco": elenco_universo})
        ep_num = len(hist.get("episodios", [])) + 1
        if not elenco_universo.strip() and hist.get("elenco"):
            elenco_universo = hist["elenco"]
        if hist.get("episodios"):
            ult = hist["episodios"][-1]
            resumo_anterior = f"EP. {ult.get('numero', ep_num - 1):02d} ({ult.get('titulo', '')}): {ult.get('resumo', '')}"

    bloco_serie = ""
    if serie_key:
        bloco_serie = (
            f'\nSérie: "{serie_key}" | Episódio atual: EP. {ep_num:02d}.\n'
            f"Elenco & Universo Fixo (mantenha aparência, roupas e cenário consistentes em TODOS os prompts visuais):\n"
            f"{elenco_universo or 'Estilo cinematográfico com iluminação marcante e enquadramento vertical 9:16.'}\n"
        )
        if resumo_anterior:
            bloco_serie += (
                f"\nContexto do episódio anterior (faça um recap rápido na Cena 1 e continue a trama):\n"
                f"{resumo_anterior}\n"
            )

    prompt_roteiro = f"""Você é roteirista e diretor de arte de séries curtas verticais (Shorts/TikTok) para o canal '{canal_nome}' ({canal_handle}), nicho '{nicho}' (categorias foco: {categorias_nicho}).
Crie o roteiro do vídeo sobre o tema: "{tema}".
{bloco_serie}
Duração alvo: ~{duracao_alvo_seg} segundos (5 a 7 cenas dinâmicas).
Para cada cena, entregue:
- "narracao": frase envolvente em PT-BR para narração TTS;
- "prompt_visual": prompt detalhado em INGLÊS para gerar imagem/vídeo da cena (mantendo o Elenco & Universo Fixo, enquadramento vertical 9:16, sem texto na imagem);
- "movimento": escolha entre "zoom_in", "zoom_out", "pan_dir", "pan_esq" ou "shake";
- "duracao_seg": duração estimada em segundos (entre 6 e 11).

Responda APENAS com JSON válido:
{{
  "hook": "GANCHO CURTO EM CAIXA ALTA (ATÉ 5 PALAVRAS)",
  "titulo_youtube": "Título chamativo com #Shorts",
  "descricao_youtube": "Descrição curta do episódio.",
  "legenda_tiktok": "Legenda curta com CTA para comentar.",
  "resumo_episodio": "Resumo em 2 frases do que aconteceu neste episódio para continuidade futura.",
  "cenas": [
    {{
      "narracao": "Texto falado em PT-BR",
      "prompt_visual": "Detailed English image generation prompt, vertical 9:16, cinematic lighting",
      "movimento": "zoom_in",
      "duracao_seg": 8
    }}
  ]
}}"""

    modelo_ollama = cfg.get("modelo_ollama", "qwen2.5:14b")
    try:
        resp = ollama.chat(
            model=modelo_ollama,
            messages=[{"role": "user", "content": prompt_roteiro}],
            format="json",
            options={"num_ctx": 8192},
        )
        bruto_json = json.loads(resp["message"]["content"])
        roteiro_validado = RoteiroStoryboardSchema.model_validate(bruto_json)
    except Exception as exc:
        raise RuntimeError(
            f"Falha ao gerar/validar storyboard via Ollama ({modelo_ollama}): {exc}"
        ) from exc

    if not roteiro_validado.cenas:
        raise RuntimeError(f"Ollama ({modelo_ollama}) retornou roteiro sem cenas válidas.")

    prefixo_ep = f"EP.{ep_num:02d} • " if serie_key else ""
    hook_base = _limitar_palavras(roteiro_validado.hook, max_palavras=5).upper()
    hook_txt = f"{prefixo_ep}{hook_base}" if prefixo_ep else hook_base
    titulo_yt = roteiro_validado.titulo_youtube.strip() or f"{hook_txt} #Shorts"
    cta = f"\n\nInscreva-se em {canal_nome} ({canal_url}) • {canal_handle}"
    desc_yt = (roteiro_validado.descricao_youtube.strip() or tema) + cta
    legenda_tk = roteiro_validado.legenda_tiktok.strip() or f"Comenta aí o que você achou! {canal_handle}"
    resumo_ep = roteiro_validado.resumo_episodio.strip() or tema

    cenas_limpas = []
    for i, c in enumerate(roteiro_validado.cenas, start=1):
        narracao_limpa = c.narracao.strip()
        if not narracao_limpa:
            continue
        cenas_limpas.append({
            "numero": i,
            "arquivo_esperado": f"{i:02d}.png (ou {i:02d}.mp4)",
            "narracao": narracao_limpa,
            "prompt_visual": c.prompt_visual.strip(),
            "movimento": c.movimento,
            "duracao_seg": float(c.duracao_seg),
        })

    if not cenas_limpas:
        raise RuntimeError("Nenhuma cena com narração válida foi gerada pelo modelo.")

    storyboard = {
        "serie": serie_key,
        "episodio": ep_num if serie_key else 0,
        "nicho": nicho,
        "elenco_universo": elenco_universo,
        "tema": tema,
        "hook": hook_txt,
        "titulo_youtube": titulo_yt,
        "descricao_youtube": desc_yt,
        "legenda_tiktok": legenda_tk,
        "hashtags": tags_padrao,
        "resumo_episodio": resumo_ep,
        "cenas": cenas_limpas,
    }

    with open(ARQUIVO_STORYBOARD, "w", encoding="utf-8") as fsb:
        json.dump(storyboard, fsb, ensure_ascii=False, indent=2)

    return storyboard


def gerar_video_dark_por_tema(
    ffmpeg_exe: str,
    ffprobe_exe: str,
    encoder_args: List[str],
    cfg: Dict[str, Any],
    verificar_cancelamento_fn: Callable[[], None],
    tema: str,
    duracao_alvo_seg: int = 60,
    midia_fundo_custom: str = "",
    nome_serie: str = "",
    elenco_universo: str = "",
    usar_continuidade: bool = True,
    storyboard_pre: Optional[Dict[str, Any]] = None,
    runner_fn: Optional[Callable[..., Any]] = None,
) -> Optional[str]:
    verificar_cancelamento_fn()
    storyboard = storyboard_pre or gerar_storyboard_episodio(
        cfg=cfg,
        verificar_cancelamento_fn=verificar_cancelamento_fn,
        tema=tema,
        nome_serie=nome_serie,
        elenco_universo=elenco_universo,
        duracao_alvo_seg=duracao_alvo_seg,
        usar_continuidade=usar_continuidade,
    )

    hook_txt = storyboard["hook"]
    titulo_yt = storyboard["titulo_youtube"]
    desc_yt = storyboard["descricao_youtube"]
    legenda_tk = storyboard["legenda_tiktok"]
    tags_padrao = storyboard["hashtags"]
    cenas = storyboard["cenas"]
    eh_podcast_audio = (storyboard.get("nicho") == "podcast_futebol")

    cenas_pasta = [] if eh_podcast_audio else sorted([
        p for p in glob.glob(os.path.join(PASTA_CENAS_EPISODIO, "*"))
        if p.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".mkv"))
    ])

    fontes_fallback = []
    if midia_fundo_custom and os.path.exists(midia_fundo_custom):
        fontes_fallback.append(midia_fundo_custom)
    for base_img in ("fundo_tema", "fundo_vicecity", "banner_marca", "logo_circular"):
        for ext in ("png", "jpg", "jpeg", "webp"):
            p = os.path.join("assets", f"{base_img}.{ext}")
            if os.path.exists(p):
                fontes_fallback.append(p)
    if not eh_podcast_audio:
        fontes_fallback.extend(glob.glob("1_brutos/*.mp4"))

    os.makedirs("temp_blocos", exist_ok=True)
    if not cenas_pasta and not fontes_fallback:
        tela_base = os.path.join("temp_blocos", f"dark_bg_{uuid.uuid4().hex[:6]}.png")
        img = Image.new("RGB", (1080, 1920), (14, 16, 28))
        draw = ImageDraw.Draw(img)
        draw.ellipse([(140, 420), (940, 1220)], fill=(38, 16, 68))
        img.save(tela_base, quality=95)
        fontes_fallback.append(tela_base)

    sub_dir = os.path.join("temp_blocos", f"serie_{uuid.uuid4().hex[:6]}")
    os.makedirs(sub_dir, exist_ok=True)

    clipes_cenas = []
    audios_cenas = []
    palavras_legenda = []
    tempo_cursor = 0.0
    voz = cfg.get("voz_narracao_pt", "pt-BR-AntonioNeural")

    for idx, cena in enumerate(cenas):
        verificar_cancelamento_fn()
        texto_nar = str(cena.get("narracao") or "").strip()
        if not texto_nar:
            continue
        mp3_c = os.path.join(sub_dir, f"voz_{idx:02d}.mp3")
        _sintetizar_tts_seguro(texto_nar, mp3_c, voz)
        dur_audio = _obter_duracao_midia(ffprobe_exe, mp3_c, runner_fn=runner_fn)
        dur_cena = max(dur_audio + 0.35, float(cena.get("duracao_seg") or dur_audio + 0.5))

        if cenas_pasta:
            src_midia = cenas_pasta[idx] if idx < len(cenas_pasta) else cenas_pasta[idx % len(cenas_pasta)]
        else:
            src_midia = fontes_fallback[idx % len(fontes_fallback)]

        mp4_c = os.path.join(sub_dir, f"cena_{idx:02d}.mp4")
        animar_cena_movimento_ffmpeg(
            ffmpeg_exe=ffmpeg_exe,
            encoder_args=encoder_args,
            verificar_cancelamento_fn=verificar_cancelamento_fn,
            entrada_midia=src_midia,
            duracao_seg=dur_cena,
            saida_mp4=mp4_c,
            vertical=True,
            movimento=cena.get("movimento", "zoom_in"),
            runner_fn=runner_fn,
        )

        m4a_c = os.path.join(sub_dir, f"audio_{idx:02d}.m4a")
        _executar_comando(
            [
                ffmpeg_exe, "-y", "-i", mp3_c,
                "-af", f"apad=whole_dur={dur_cena:.3f},atrim=0:{dur_cena:.3f}",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", m4a_c,
            ],
            runner_fn=runner_fn,
            check=True,
        )

        tokens = [t for t in texto_nar.split() if t.strip()]
        if tokens:
            passo_w = max(0.14, dur_audio / len(tokens))
            w_cursor = tempo_cursor
            for tok in tokens:
                palavras_legenda.append({
                    "s": round(w_cursor, 2),
                    "e": round(w_cursor + passo_w, 2),
                    "w": tok,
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

    _executar_comando(
        [ffmpeg_exe, "-y", "-f", "concat", "-safe", "0", "-i", lista_v, "-c", "copy", video_concat],
        runner_fn=runner_fn,
        check=True,
    )
    _executar_comando(
        [ffmpeg_exe, "-y", "-f", "concat", "-safe", "0", "-i", lista_a, "-c", "copy", audio_concat],
        runner_fn=runner_fn,
        check=True,
    )
    aplicar_mix_bgm_ducking(ffmpeg_exe, cfg, audio_concat, audio_final, duracao_seg=tempo_cursor, runner_fn=runner_fn)

    prefixo_pasta = f"SERIE_EP{storyboard['episodio']:02d}_" if storyboard.get("serie") else "DARK_"
    pasta_saida = _criar_pasta_unica("3_prontos_shorts_tiktok", f"{prefixo_pasta}{hook_txt}")
    saida_mp4 = os.path.join(pasta_saida, "video_final.mp4")
    saida_seo = os.path.join(pasta_saida, "seo.txt")
    saida_json = os.path.join(pasta_saida, "metadados.json")
    saida_sb = os.path.join(pasta_saida, "storyboard_prompts.txt")

    ass_path = os.path.join(sub_dir, "legenda.ass")
    fonte_ass = "Arial Black" if sys.platform == "win32" else "DejaVu Sans"
    cab = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n"
        "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{fonte_ass},72,&H0000F5FF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,1,0,1,5,2,2,50,50,360,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    eventos = []
    for i in range(0, len(palavras_legenda), 3):
        grp = palavras_legenda[i:i + 3]
        t0 = _formatar_tempo_ass(grp[0]["s"])
        t1 = _formatar_tempo_ass(max(grp[-1]["e"], grp[0]["s"] + 0.35))
        txt_grp = " ".join(x["w"].upper() for x in grp)
        eventos.append(f"Dialogue: 0,{t0},{t1},Default,,0,0,0,,{txt_grp}")
    with open(ass_path, "w", encoding="utf-8") as f_ass:
        f_ass.write(cab + "\n".join(eventos) + "\n")

    ass_esc = ass_path.replace("\\", "/").replace(":", r"\:")
    _executar_comando(
        [
            ffmpeg_exe, "-y", "-i", video_concat, "-i", audio_final,
            "-vf", f"ass='{ass_esc}'",
            "-map", "0:v", "-map", "1:a",
            *encoder_args, "-c:a", "aac", "-b:a", "192k", saida_mp4,
        ],
        runner_fn=runner_fn,
        check=True,
    )

    with open(saida_seo, "w", encoding="utf-8") as fs:
        fs.write(
            f"=== HOOK ===\n{hook_txt}\n\n"
            f"=== TÍTULO YOUTUBE ===\n{titulo_yt}\n\n"
            f"=== DESCRIÇÃO ===\n{desc_yt}\n\n"
            f"=== LEGENDA + HASHTAGS ===\n{legenda_tk}\n{tags_padrao}\n"
        )

    with open(saida_sb, "w", encoding="utf-8") as fsb_txt:
        for c in cenas:
            fsb_txt.write(
                f"CENA {c['numero']:02d} ({c['arquivo_esperado']}) | Movimento: {c['movimento']}\n"
                f"Narração: {c['narracao']}\n"
                f"Prompt Visual (EN): {c['prompt_visual']}\n"
                + ("-" * 60) + "\n"
            )

    with open(saida_json, "w", encoding="utf-8") as fj:
        json.dump({
            "tipo": "serie_ia" if storyboard.get("serie") else "dark_ia",
            "nicho": storyboard.get("nicho", "gta"),
            "virality_score": 90,
            "hook": hook_txt,
            "hook_alternativo_ab": "",
            "titulo_youtube": titulo_yt,
            "descricao_youtube": desc_yt,
            "legenda_tiktok": legenda_tk,
            "hashtags": tags_padrao,
            "motivo_viral": f"Série/Roteiro IA: {tema}",
        }, fj, ensure_ascii=False, indent=2)

    if storyboard.get("serie"):
        series_db = carregar_series_historico()
        s_nome = storyboard["serie"]
        reg = series_db.get(s_nome, {"elenco": storyboard.get("elenco_universo", ""), "episodios": []})
        if storyboard.get("elenco_universo"):
            reg["elenco"] = storyboard["elenco_universo"]
        reg["episodios"].append({
            "numero": storyboard["episodio"],
            "titulo": titulo_yt,
            "tema": tema,
            "resumo": storyboard["resumo_episodio"],
            "data": datetime.now().strftime("%Y-%m-%d %H:%M"),
        })
        series_db[s_nome] = reg
        salvar_series_historico(series_db)

    shutil.rmtree(sub_dir, ignore_errors=True)
    return pasta_saida