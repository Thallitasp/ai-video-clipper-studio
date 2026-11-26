from typing import List
import numpy as np
from core_pipeline.schemas import CandidatoCorte


def ordenar_por_diversidade(
    cortes: List[CandidatoCorte],
    min_separacao_seg: float = 15.0,
    percentil_relativo: float = 0.0,
    top_k: int = 10,
) -> List[CandidatoCorte]:
    if not cortes:
        return []

    pct = max(0.0, min(95.0, float(percentil_relativo or 0.0)))
    if pct > 0.0:
        corte_min = float(np.percentile([c.score for c in cortes], pct))
        elegiveis = [c for c in cortes if c.score >= corte_min] or list(cortes)
    else:
        elegiveis = list(cortes)

    selecionados: List[CandidatoCorte] = []
    for candidato in sorted(elegiveis, key=lambda x: x.score, reverse=True):
        conflito = any(
            abs(candidato.inicio_seg - existente.inicio_seg) < min_separacao_seg
            and abs(candidato.fim_seg - existente.fim_seg) < min_separacao_seg
            for existente in selecionados
        )
        if not conflito:
            selecionados.append(candidato)
        if top_k > 0 and len(selecionados) >= top_k:
            break

    return selecionados