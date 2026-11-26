# core_pipeline/banco_hooks.py
import json
import logging
import os
import time
from typing import Any, Dict, List
import ollama

logger = logging.getLogger("core_pipeline.banco_hooks")
CACHE_PATH = os.path.join("assets", "banco_hooks_cache.json")


def obter_banco_hooks_genericos(
    nicho: str,
    modelo_ollama: str = "qwen2.5:14b",
    ttl_seg: int = 86400,
) -> List[str]:
    agora = time.time()
    if os.path.exists(CACHE_PATH):
        try:
            with open(CACHE_PATH, "r", encoding="utf-8") as f:
                dados: Dict[str, Any] = json.load(f)
            entrada = dados.get(nicho)
            if entrada and (agora - float(entrada.get("ts", 0))) < ttl_seg:
                return list(entrada.get("hooks", []))
        except Exception as exc:
            logger.warning("Falha ao ler cache de banco de hooks: %s", exc)

    prompt = (
        f"Gere 8 hooks curtos (até 5 palavras cada) em PT-BR para vídeos curtos do nicho '{nicho}'. "
        "Responda apenas com JSON: {\"hooks\": [\"...\"]}."
    )
    hooks: List[str] = ["VOCÊ NÃO VAI ACREDITAR", "OLHA O QUE ACONTECEU", "ISSO MUDOU O JOGO"]
    try:
        resp = ollama.chat(model=modelo_ollama, messages=[{"role": "user", "content": prompt}], format="json")
        parsed = json.loads(resp["message"]["content"])
        if isinstance(parsed.get("hooks"), list) and parsed["hooks"]:
            hooks = [str(h).strip().upper() for h in parsed["hooks"] if str(h).strip()]
    except Exception as exc:
        logger.error("Erro ao gerar banco de hooks via Ollama (%s): %s", modelo_ollama, exc)

    try:
        os.makedirs("assets", exist_ok=True)
        cache_atual: Dict[str, Any] = {}
        if os.path.exists(CACHE_PATH):
            with open(CACHE_PATH, "r", encoding="utf-8") as f:
                cache_atual = json.load(f)
        cache_atual[nicho] = {"ts": agora, "hooks": hooks}
        with open(CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(cache_atual, f, ensure_ascii=False, indent=2)
    except Exception as exc:
        logger.warning("Falha ao salvar cache de banco de hooks: %s", exc)

    return hooks