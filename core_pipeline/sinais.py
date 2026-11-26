import os
import math
import subprocess
import concurrent.futures
import cv2
import numpy as np


def _extrair_rms_audio_por_segundo(ffmpeg_bin, caminho_video, duracao_total):
    n_segs = max(1, int(math.ceil(duracao_total)))
    sr = 8000
    cmd = [
        ffmpeg_bin, "-hide_banner", "-loglevel", "error",
        "-i", caminho_video, "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"
    ]
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0 or not res.stdout:
        rms = np.ones(n_segs, dtype=np.float32) * 100.0
        return rms, np.ones(n_segs, dtype=np.float32)

    amostras = np.frombuffer(res.stdout, dtype=np.int16).astype(np.float32)
    total_blocos = len(amostras) // sr
    if total_blocos <= 0:
        rms = np.ones(n_segs, dtype=np.float32) * 100.0
        return rms, np.ones(n_segs, dtype=np.float32)

    blocos = amostras[:total_blocos * sr].reshape(total_blocos, sr)
    rms_bruto = np.sqrt(np.mean(blocos ** 2, axis=1)) + 1.0

    rms = np.zeros(n_segs, dtype=np.float32)
    copia = min(n_segs, len(rms_bruto))
    rms[:copia] = rms_bruto[:copia]
    if copia < n_segs and copia > 0:
        rms[copia:] = rms_bruto[-1]

    mediana = float(np.percentile(rms, 50)) or 1.0
    ratio = np.clip(rms / mediana, 0.1, 8.0)
    return rms, ratio


def _analisar_timeline_visual(caminho_video, duracao_total):
    n_segs = max(1, int(math.ceil(duracao_total)))
    ratio_vis = np.ones(n_segs, dtype=np.float32)
    letterbox_seg = np.zeros(n_segs, dtype=np.float32)
    hud_seg = np.ones(n_segs, dtype=np.float32) * 50.0
    timeline_facial = np.zeros(n_segs, dtype=np.float32)

    cap = cv2.VideoCapture(caminho_video)
    if not cap.isOpened():
        return ratio_vis, letterbox_seg, hud_seg, timeline_facial, None

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 1280
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 720
    facecam_rect = detectar_facecam_yunet_vod(caminho_video)

    diffs = np.zeros(n_segs, dtype=np.float32)
    prev_gray = None
    prev_cam = None

    for seg in range(n_segs):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(seg * fps))
        ok, frame = cap.read()
        if not ok:
            continue

        peq = cv2.resize(frame, (160, 90))
        gray = cv2.cvtColor(peq, cv2.COLOR_BGR2GRAY).astype(np.float32)

        if prev_gray is not None:
            diffs[seg] = float(np.mean(np.abs(gray - prev_gray)))
        prev_gray = gray

        topo = float(np.mean(gray[:11, :]))
        base = float(np.mean(gray[-11:, :]))
        centro = float(np.mean(gray[20:70, :]))
        if centro > 28.0 and topo < 14.0 and base < 14.0:
            letterbox_seg[seg] = 90.0

        bordas = np.concatenate([gray[:14, :].flatten(), gray[-14:, :].flatten()])
        hud_seg[seg] = min(100.0, float(np.std(bordas)) * 1.6)

        if facecam_rect:
            cw, ch, cx, cy = facecam_rect
            x0, y0 = max(0, cx), max(0, cy)
            x1, y1 = min(w, cx + cw), min(h, cy + ch)
            if x1 > x0 and y1 > y0:
                cam_crop = cv2.resize(frame[y0:y1, x0:x1], (64, 36))
                cam_gray = cv2.cvtColor(cam_crop, cv2.COLOR_BGR2GRAY).astype(np.float32)
                if prev_cam is not None:
                    timeline_facial[seg] = min(100.0, float(np.mean(np.abs(cam_gray - prev_cam))) * 3.2)
                prev_cam = cam_gray

    cap.release()
    med_vis = float(np.percentile(diffs[diffs > 0], 50)) if np.any(diffs > 0) else 1.0
    ratio_vis = np.clip(diffs / max(1.0, med_vis), 0.1, 8.0)
    return ratio_vis, letterbox_seg, hud_seg, timeline_facial, facecam_rect


def detectar_facecam_yunet_vod(caminho_video):
    cap = cv2.VideoCapture(caminho_video)
    if not cap.isOpened():
        return None

    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    if w <= h or total <= 0:
        cap.release()
        return None

    cascade_path = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
    face_cascade = cv2.CascadeClassifier(cascade_path)

    deteccoes = []
    for frac in (0.15, 0.30, 0.50, 0.70, 0.85):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(total * frac))
        ok, frame = cap.read()
        if not ok:
            continue
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = face_cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=(45, 45))
        for (fx, fy, fw, fh) in faces:
            cx_rel = (fx + fw / 2.0) / w
            cy_rel = (fy + fh / 2.0) / h
            nos_cantos = (cx_rel < 0.32 or cx_rel > 0.68) and (cy_rel < 0.42 or cy_rel > 0.58)
            if nos_cantos and fw < w * 0.30:
                deteccoes.append((fx, fy, fw, fh))

    cap.release()
    if len(deteccoes) < 2:
        return None

    fx = int(np.median([d[0] for d in deteccoes]))
    fy = int(np.median([d[1] for d in deteccoes]))
    fw = int(np.median([d[2] for d in deteccoes]))
    fh = int(np.median([d[3] for d in deteccoes]))

    cam_w = min(w, max(240, int(fw * 2.6)))
    cam_h = min(h, max(160, int(fh * 2.1)))
    cam_x = max(0, min(w - cam_w, fx - (cam_w - fw) // 2))
    cam_y = max(0, min(h - cam_h, fy - (cam_h - fh) // 2))
    return (cam_w, cam_h, cam_x, cam_y)


def executar_extracao_paralela_v20(ffmpeg_bin, caminho_video, duracao_total, fn_whisper):
    wav_temp = f"{os.path.splitext(caminho_video)[0]}_temp_16k.wav"
    subprocess.run([
        ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
        "-i", caminho_video, "-vn", "-ac", "1", "-ar", "16000", wav_temp
    ], check=True)

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            fut_audio = pool.submit(_extrair_rms_audio_por_segundo, ffmpeg_bin, caminho_video, duracao_total)
            fut_vis = pool.submit(_analisar_timeline_visual, caminho_video, duracao_total)
            segmentos_brutos = fn_whisper(wav_temp)
            rms_seg, ratio_audio = fut_audio.result()
            ratio_visual, letterbox_seg, hud_seg, timeline_facial, facecam_rect = fut_vis.result()
    finally:
        if os.path.exists(wav_temp):
            try:
                os.remove(wav_temp)
            except OSError:
                pass

    n_segs = len(ratio_audio)
    timeline_ast = np.clip((ratio_audio - 1.0) * 35.0, 0.0, 100.0)
    timeline_emocao = np.zeros(n_segs, dtype=np.float32)

    for seg in segmentos_brutos:
        s0 = max(0, int(seg["ini"]))
        s1 = min(n_segs, max(s0 + 1, int(seg["fim"]) + 1))
        txt = seg.get("txt", "")
        wps = float(seg.get("wps", 2.0))
        bonus_pont = 25.0 if ("!" in txt or "?" in txt) else 0.0
        energia_local = float(np.max(ratio_audio[s0:s1])) if s1 > s0 else 1.0
        emo = min(100.0, (wps * 12.0) + (energia_local * 15.0) + bonus_pont)
        timeline_emocao[s0:s1] = np.maximum(timeline_emocao[s0:s1], emo)

    return {
        "rms_seg": rms_seg,
        "ratio_audio": ratio_audio,
        "ratio_visual": ratio_visual,
        "letterbox_seg": letterbox_seg,
        "hud_seg": hud_seg,
        "timeline_ast": timeline_ast,
        "timeline_facial": timeline_facial,
        "timeline_emocao": timeline_emocao,
        "facecam_rect": facecam_rect,
        "segmentos_brutos": segmentos_brutos
    }


def calcular_voz_vs_jogo_vad(rms_seg, segmentos, ini, fim):
    i0, i1 = max(0, int(ini)), min(len(rms_seg), int(fim))
    if i1 <= i0 + 1:
        return 1.0
    mascara_fala = np.zeros(i1 - i0, dtype=bool)
    for s in segmentos:
        a = max(0, int(s["ini"]) - i0)
        b = min(i1 - i0, int(s["fim"]) - i0 + 1)
        if b > a:
            mascara_fala[a:b] = True
    trecho = rms_seg[i0:i1]
    if not np.any(mascara_fala) or np.all(mascara_fala):
        return 1.0
    rms_fala = float(np.mean(trecho[mascara_fala]))
    rms_fundo = float(np.mean(trecho[~mascara_fala])) + 1.0
    return round(min(5.0, rms_fala / rms_fundo), 2)


def calcular_dinamica_audio_trecho(rms_seg, ini, fim):
    i0, i1 = max(0, int(ini)), min(len(rms_seg), int(fim))
    if i1 <= i0 + 1:
        return 0.0
    trecho = rms_seg[i0:i1]
    media = float(np.mean(trecho)) + 1.0
    desvio = float(np.std(trecho))
    return round(min(100.0, (desvio / media) * 100.0), 1)


def extrair_vetor_features(cand):
    return {
        "score_sinais": float(cand.get("score_sinais", 0.0)),
        "score_audio": float(cand.get("score_audio", 0.0)),
        "score_vis": float(cand.get("score_vis", 0.0)),
        "score_gatilho": float(cand.get("score_gatilho", 0.0)),
        "wps_medio": float(cand.get("wps_medio", 0.0)),
        "pico_wps": float(cand.get("pico_wps", 0.0)),
        "voz_vs_jogo_ratio": float(cand.get("voz_vs_jogo_ratio", 1.0)),
        "dinamica_audio_score": float(cand.get("dinamica_audio_score", 0.0)),
        "reacao_facial_score": float(cand.get("reacao_facial_score", 0.0)),
        "evento_audio_score": float(cand.get("evento_audio_score", 0.0)),
        "emocao_voz_score": float(cand.get("emocao_voz_score", 0.0))
    }