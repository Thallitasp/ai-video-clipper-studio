import logging
import os
import subprocess
from typing import List, Optional, Tuple
import cv2
import numpy as np

logger = logging.getLogger("core_pipeline.sinais")


def extrair_frames_ffmpeg_pipe(
    ffmpeg_exe: str,
    caminho_video: str,
    fps: float = 1.0,
    largura: int = 160,
    altura: int = 90,
) -> List[np.ndarray]:
    cmd = [
        ffmpeg_exe,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        caminho_video,
        "-vf",
        f"fps={fps},scale={largura}:{altura}",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "pipe:1",
    ]
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0:
        logger.warning("FFmpeg falhou ao extrair frames: %s", (res.stderr or b"").decode("utf-8", errors="replace"))
        return []

    tam_frame = largura * altura * 3
    brutos = res.stdout or b""
    total_frames = len(brutos) // tam_frame
    frames: List[np.ndarray] = []
    for i in range(total_frames):
        inicio = i * tam_frame
        fim = inicio + tam_frame
        arr = np.frombuffer(brutos[inicio:fim], dtype=np.uint8).reshape((altura, largura, 3))
        frames.append(arr.copy())
    return frames


def calcular_variacao_visual_frames(frames: List[np.ndarray]) -> List[float]:
    if len(frames) < 2:
        return [0.0 for _ in frames]
    scores = [0.0]
    cinza_ant = cv2.cvtColor(frames[0], cv2.COLOR_BGR2GRAY)
    for frame in frames[1:]:
        cinza_atual = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        diff = cv2.absdiff(cinza_atual, cinza_ant)
        val = min(100.0, float(np.mean(diff)) * 3.5)
        scores.append(round(val, 2))
        cinza_ant = cinza_atual
    return scores


def detectar_facecam_yunet(
    frame: np.ndarray,
    modelo_onnx_path: Optional[str] = None,
    score_threshold: float = 0.65,
) -> Tuple[bool, Optional[Tuple[int, int, int, int]]]:
    if not hasattr(cv2, "FaceDetectorYN"):
        raise RuntimeError("Esta build do OpenCV não possui cv2.FaceDetectorYN (YuNet).")

    caminho_modelo = modelo_onnx_path or os.path.join("assets", "face_detection_yunet_2023mar.onnx")
    if not os.path.exists(caminho_modelo):
        raise FileNotFoundError(
            f"Modelo YuNet não encontrado em '{caminho_modelo}'. Baixe o ONNX oficial do OpenCV Zoo para usar YuNet."
        )

    h, w = frame.shape[:2]
    detector = cv2.FaceDetectorYN.create(
        model=caminho_modelo,
        config="",
        input_size=(w, h),
        score_threshold=score_threshold,
        nms_threshold=0.3,
        top_k=5,
    )
    _, faces = detector.detect(frame)
    if faces is None or len(faces) == 0:
        return False, None

    x, y, fw, fh = [int(v) for v in faces[0][:4]]
    return True, (max(0, x), max(0, y), max(1, fw), max(1, fh))