from typing import List
from core_pipeline.schemas import CandidatoCorte


def filtrar_spoilers_e_tema(
    cortes: List[CandidatoCorte],
    tema: str = "",
    palavras_bloqueadas: List[str] | None = None,
) -> List[CandidatoCorte]:
    bloqueadas = [p.lower().strip() for p in (palavras_bloqueadas or []) if p.strip()]
    tema_limpo = (tema or "").lower().strip()
    resultado: List[CandidatoCorte] = []

    for c in cortes:
        texto_alvo = f"{c.hook} {c.motivo}".lower()
        if any(p in texto_alvo for p in bloqueadas):
            continue
        if tema_limpo and tema_limpo not in texto_alvo:
            continue
        resultado.append(c)

    return resultado or cortes


def diversificar_cortes(
    cortes: List[CandidatoCorte],
    min_separacao_seg: float = 15.0,
    limite: int = 10,
) -> List[CandidatoCorte]:
    selecionados: List[CandidatoCorte] = []
    for candidato in sorted(cortes, key=lambda x: x.score, reverse=True):
        conflito = any(
            abs(candidato.inicio_seg - existente.inicio_seg) < min_separacao_seg
            and abs(candidato.fim_seg - existente.fim_seg) < min_separacao_seg
            for existente in selecionados
        )
        if not conflito:
            selecionados.append(candidato)
        if len(selecionados) >= limite:
            break
    return selecionados