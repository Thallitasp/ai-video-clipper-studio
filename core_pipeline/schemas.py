import re
from typing import Any, Dict, List, Literal
from pydantic import BaseModel, Field, field_validator

MOVIMENTOS_PERMITIDOS = ("zoom_in", "zoom_out", "pan_dir", "pan_esq", "shake")
TipoCorteLiteral = Literal[
    "perseguicao",
    "tiroteio",
    "bug",
    "manobra",
    "reacao_improvavel",
    "historia_engracada",
    "polemica",
    "debate_quente",
    "bastidor",
    "analise_tatica",
    "reflexao",
    "palavra_do_dia",
    "historia_fe",
    "oracao_curta",
    "geral",
]


def _limitar_palavras(texto: str, max_palavras: int = 5) -> str:
    palavras = [p for p in str(texto or "").strip().split() if p]
    if len(palavras) <= max_palavras:
        return " ".join(palavras)
    return " ".join(palavras[:max_palavras])


class CandidatoCorte(BaseModel):
    inicio_seg: float = Field(..., ge=0)
    fim_seg: float = Field(..., gt=0)
    score: float = Field(default=0.0, ge=0.0, le=100.0)
    tipo: TipoCorteLiteral = "geral"
    hook: str = Field(default="", description="Máximo de 5 palavras")
    motivo: str = ""
    sinais: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("hook", mode="before")
    @classmethod
    def validar_hook(cls, v: Any) -> str:
        return _limitar_palavras(str(v or ""), max_palavras=5)


class CenaStoryboard(BaseModel):
    narracao: str = ""
    prompt_visual: str = ""
    movimento: str = "zoom_in"
    duracao_seg: float = 8.0

    @field_validator("movimento", mode="before")
    @classmethod
    def validar_movimento(cls, v: Any) -> str:
        val = str(v or "zoom_in").strip().lower()
        return val if val in MOVIMENTOS_PERMITIDOS else "zoom_in"

    @field_validator("duracao_seg", mode="before")
    @classmethod
    def validar_duracao(cls, v: Any) -> float:
        if isinstance(v, (int, float)):
            num = float(v)
        else:
            m = re.search(r"(\d+(?:[.,]\d+)?)", str(v or "8"))
            num = float(m.group(1).replace(",", ".")) if m else 8.0
        return max(3.0, min(30.0, num))


class RoteiroStoryboardSchema(BaseModel):
    hook: str = "GANCHO EM DESTAQUE"
    titulo_youtube: str = "Episódio #Shorts"
    descricao_youtube: str = ""
    legenda_tiktok: str = ""
    resumo_episodio: str = ""
    cenas: List[CenaStoryboard] = Field(default_factory=list)

    @field_validator("hook", mode="before")
    @classmethod
    def validar_hook_roteiro(cls, v: Any) -> str:
        limpo = _limitar_palavras(str(v or "GANCHO"), max_palavras=5).upper()
        return limpo or "GANCHO"


class ResultadoAnalise(BaseModel):
    origem: str
    cortes: List[CandidatoCorte] = Field(default_factory=list)