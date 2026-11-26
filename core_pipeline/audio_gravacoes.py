# core_pipeline/audio_gravacoes.py
import glob
import os
from typing import Optional


def garantir_pasta_comentarios(pasta: str = os.path.join("assets", "comentarios_voz")) -> str:
    os.makedirs(pasta, exist_ok=True)
    return pasta


def buscar_comentario_gravado(
    pasta: str = os.path.join("assets", "comentarios_voz"),
) -> Optional[str]:
    caminho_pasta = garantir_pasta_comentarios(pasta)
    arquivos = sorted(
        glob.glob(os.path.join(caminho_pasta, "*")),
        key=os.path.getmtime,
        reverse=True,
    )
    for arq in arquivos:
        if arq.lower().endswith((".mp3", ".wav", ".m4a", ".ogg")):
            return arq
    return None