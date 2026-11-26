import os
import subprocess

PASTA_VOZ = os.path.join("assets", "comentarios_voz")
os.makedirs(PASTA_VOZ, exist_ok=True)


def gravar_comentario_microfone(nome_chave, segundos_max=20):
    """Retorna arquivo de voz pré-gravado pelo criador caso exista na pasta assets/comentarios_voz."""
    for ext in ("wav", "mp3", "m4a", "ogg"):
        cand = os.path.join(PASTA_VOZ, f"{nome_chave}.{ext}")
        if os.path.exists(cand):
            return cand
    return None


def limpar_audio_voz_humana(ffmpeg_bin, entrada_audio, saida_mp3):
    subprocess.run([
        ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
        "-i", entrada_audio,
        "-af", "highpass=f=85,lowpass=f=12000,acompressor=threshold=-18dB:ratio=3:attack=10:release=120,loudnorm=I=-15:TP=-1.5:LRA=9",
        "-c:a", "libmp3lame", "-b:a", "192k", saida_mp3
    ], check=True)