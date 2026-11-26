import numpy as np

TERMOS_ENCERRAMENTO_CREDITOS = (
    "end credits", "créditos finais", "creditos finais",
    "to be continued", "continua no próximo", "fim do episódio",
    "final boss defeated", "ending scene"
)


def avaliar_risco_cutscene_e_semantica(caminho_video, candidatos, letterbox_seg, hud_seg=None):
    filtrados = []
    for cand in candidatos:
        i0 = max(0, int(cand["inicio"]))
        i1 = min(len(letterbox_seg), int(cand["fim"]))

        # Penaliza apenas trechos longos com barras pretas + ausência total de elementos de tela
        risco_cutscene = 0.0
        if i1 > i0:
            pct_letterbox = float(np.mean(letterbox_seg[i0:i1] > 50.0))
            if pct_letterbox > 0.75:
                risco_cutscene += 25.0
                if hud_seg is not None and i1 <= len(hud_seg):
                    if float(np.mean(hud_seg[i0:i1])) < 12.0:
                        risco_cutscene += 25.0

        texto_junto = " ".join(s.get("txt", "").lower() for s in cand.get("segmentos", []))
        if any(termo in texto_junto for termo in TERMOS_ENCERRAMENTO_CREDITOS):
            risco_cutscene += 35.0

        if risco_cutscene >= 65.0:
            continue

        if risco_cutscene > 0:
            cand["score_sinais"] = round(max(10.0, float(cand["score_sinais"]) - (risco_cutscene * 0.25)), 1)

        filtrados.append(cand)

    return filtrados


def filtrar_diversidade_mmr(candidatos, percentil_relativo=95.0, lambda_div=0.72):
    if len(candidatos) <= 2:
        return candidatos

    ordenados = sorted(candidatos, key=lambda c: float(c.get("score_sinais", 0.0)), reverse=True)
    selecionados = [ordenados[0]]
    restantes = ordenados[1:]

    while restantes:
        melhor_cand = None
        melhor_mmr = -1e9
        for cand in restantes:
            relevancia = float(cand.get("score_sinais", 0.0)) / 100.0
            dist_min = min(abs(float(cand["inicio"]) - float(s["inicio"])) for s in selecionados)
            similaridade = max(0.0, 1.0 - (dist_min / 180.0))
            mmr = lambda_div * relevancia - (1.0 - lambda_div) * similaridade
            if mmr > melhor_mmr:
                melhor_mmr = mmr
                melhor_cand = cand
        selecionados.append(melhor_cand)
        restantes.remove(melhor_cand)

    return selecionados