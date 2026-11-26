import json
import logging
import os
import platform
import shutil
import subprocess
from typing import Any, Dict, List, Optional

import psutil

logger = logging.getLogger("hardware_optimizer")


def _detectar_gpu_nvidia(erros: List[str]) -> Optional[Dict[str, Any]]:
    nvidia_smi = shutil.which("nvidia-smi")
    if not nvidia_smi:
        erros.append("nvidia-smi não encontrado no PATH; usando fallback de hardware.")
        return None
    try:
        res = subprocess.run(
            [nvidia_smi, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if res.returncode != 0:
            msg = f"nvidia-smi retornou código {res.returncode}: {(res.stderr or '').strip()}"
            logger.warning(msg)
            erros.append(msg)
            return None
        if res.stdout.strip():
            linha = res.stdout.strip().splitlines()[0]
            partes = [p.strip() for p in linha.split(",")]
            nome = partes[0]
            vram_mb = int(float(partes[1])) if len(partes) > 1 else 0
            return {
                "fabricante": "NVIDIA",
                "modelo": nome,
                "vram_gb": round(vram_mb / 1024.0, 1),
            }
    except Exception as exc:
        msg = f"Falha ao consultar GPU NVIDIA: {exc}"
        logger.error(msg)
        erros.append(msg)
    return None


def detectar_hardware_e_recomendar() -> Dict[str, Any]:
    erros: List[str] = []
    cpu_nome = platform.processor() or platform.machine()
    nucleos_fisicos = psutil.cpu_count(logical=False) or 4
    nucleos_logicos = psutil.cpu_count(logical=True) or 8
    ram_total_gb = round(psutil.virtual_memory().total / (1024 ** 3), 1)
    gpu = _detectar_gpu_nvidia(erros)

    if gpu and gpu["vram_gb"] >= 10.0:
        perfil = "Ultra GPU (NVIDIA 10GB+ VRAM)"
        preset = {
            "dispositivo_ia": "cuda",
            "tipo_computacao": "float16",
            "modelo_whisper": "large-v3-turbo",
            "usar_whisperx": True,
            "modelo_ollama": "qwen2.5:14b",
            "encoder_video": "h264_nvenc",
            "ffmpeg_preset": "p4",
            "cpu_threads": max(2, nucleos_fisicos - 2),
        }
    elif gpu and gpu["vram_gb"] >= 5.5:
        perfil = "Equilibrado GPU (NVIDIA 6GB–8GB VRAM)"
        preset = {
            "dispositivo_ia": "cuda",
            "tipo_computacao": "float16",
            "modelo_whisper": "medium",
            "usar_whisperx": True,
            "modelo_ollama": "qwen2.5:7b",
            "encoder_video": "h264_nvenc",
            "ffmpeg_preset": "p4",
            "cpu_threads": max(2, nucleos_fisicos - 2),
        }
    elif gpu:
        perfil = "GPU de Entrada (NVIDIA <6GB VRAM)"
        preset = {
            "dispositivo_ia": "cuda",
            "tipo_computacao": "int8_float16",
            "modelo_whisper": "small",
            "usar_whisperx": False,
            "modelo_ollama": "qwen2.5:7b",
            "encoder_video": "h264_nvenc",
            "ffmpeg_preset": "p2",
            "cpu_threads": max(2, nucleos_fisicos - 2),
        }
    else:
        perfil = "Modo CPU Otimizado (Sem GPU NVIDIA dedicada; fallback libx264)"
        preset = {
            "dispositivo_ia": "cpu",
            "tipo_computacao": "int8",
            "modelo_whisper": "small",
            "usar_whisperx": False,
            "modelo_ollama": "qwen2.5:7b",
            "encoder_video": "libx264",
            "ffmpeg_preset": "veryfast",
            "cpu_threads": max(2, nucleos_fisicos - 1),
        }

    return {
        "sistema_operacional": f"{platform.system()} {platform.release()}",
        "cpu": cpu_nome,
        "nucleos_fisicos": nucleos_fisicos,
        "nucleos_logicos": nucleos_logicos,
        "ram_total_gb": ram_total_gb,
        "gpu": gpu or {"fabricante": "Não detectada (fallback CPU)", "modelo": "N/A", "vram_gb": 0.0},
        "perfil_detectado": perfil,
        "preset_recomendado": preset,
        "diagnostico_erros": erros,
    }


def aplicar_preset_hardware(arquivo_config: str, preset: Dict[str, Any]) -> Dict[str, Any]:
    os.makedirs(os.path.dirname(arquivo_config) or ".", exist_ok=True)
    cfg: Dict[str, Any] = {}
    if os.path.exists(arquivo_config):
        try:
            with open(arquivo_config, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception as exc:
            logger.warning("Não foi possível ler %s ao aplicar preset: %s", arquivo_config, exc)
            cfg = {}
    cfg.update(preset)
    with open(arquivo_config, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return cfg