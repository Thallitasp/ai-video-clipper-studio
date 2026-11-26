import os
import json
import time
import ollama

ARQUIVO_CACHE_TREND = os.path.join("assets", "tendencias_cache.json")


def garantir_tendencias_atualizadas(modelo_ollama="qwen2.5:7b", nicho="gaming", forcar=False):
    agora = time.time()
    if not forcar and os.path.exists(ARQUIVO_CACHE_TREND):
        try:
            with open(ARQUIVO_CACHE_TREND, "r", encoding="utf-8") as f:
                cache = json.load(f)
            if cache.get("nicho") == nicho and (agora - float(cache.get("timestamp", 0))) < 86400:
                return cache
        except Exception:
            pass

    prompt = (
        f"Gere padrões atuais de retenção para vídeos curtos (Shorts/TikTok/Reels) no nicho '{nicho}'. "
        'Responda APENAS com um JSON válido no formato: '
        '{"palavras_chave_filtro": "", "padroes_hooks_virais": ["HOOK 1", "HOOK 2", "HOOK 3"]}'
    )

    dados = {
        "nicho": nicho,
        "timestamp": agora,
        "palavras_chave_filtro": "",
        "padroes_hooks_virais": [
            "NINGUÉM ESPERAVA ESSE FINAL",
            "OLHA O QUE ACONTECEU AQUI",
            "ISSO FOI INSANO DEMAIS"
        ]
    }

    try:
        resp = ollama.chat(
            model=modelo_ollama,
            messages=[{"role": "user", "content": prompt}],
            format="json",
            options={"num_ctx": 4096}
        )
        parsed = json.loads(resp["message"]["content"])
        if isinstance(parsed.get("padroes_hooks_virais"), list) and parsed["padroes_hooks_virais"]:
            dados["padroes_hooks_virais"] = [str(h).upper() for h in parsed["padroes_hooks_virais"][:5]]
        dados["palavras_chave_filtro"] = str(parsed.get("palavras_chave_filtro", "")).strip()
    except Exception:
        pass

    os.makedirs("assets", exist_ok=True)
    with open(ARQUIVO_CACHE_TREND, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)

    return dados