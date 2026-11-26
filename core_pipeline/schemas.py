from typing import List, Literal
from pydantic import BaseModel, Field


class RubricaViralidade(BaseModel):
    gancho_primeiros_3s: int = Field(ge=0, le=10, description="Força do gancho visual ou verbal nos primeiros 3 segundos (0 a 10).")
    tem_climax: int = Field(ge=0, le=10, description="Intensidade do pico de ação, reviravolta, humor ou tensão (0 a 10).")
    desfecho_claro: int = Field(ge=0, le=10, description="O trecho tem conclusão satisfatória sem cortar no meio de uma frase (0 a 10).")
    entendivel_sem_contexto: int = Field(ge=0, le=10, description="Qualquer espectador entende a cena sem precisar assistir o vídeo inteiro (0 a 10).")
    emocao: int = Field(ge=0, le=10, description="Grau de surpresa, adrenalina, tensão ou humor genuíno (0 a 10).")


class AvaliacaoCorte(BaseModel):
    inicio_id: str = Field(description="ID do segmento inicial (ex: S0012) ou JANELA/AVULSO.")
    fim_id: str = Field(description="ID do segmento final (ex: S0024) ou JANELA/AVULSO.")
    tipo: Literal["perseguicao", "tiroteio", "bug", "humor", "dialogo", "acao"] = Field(
        description="Categoria predominante do momento."
    )
    seguro_anunciantes: bool = Field(
        default=True,
        description="False apenas se houver discurso de ódio, nudez explícita ou violência extrema gratuita."
    )
    rubrica: RubricaViralidade
    analise: str = Field(description="Justificativa curta e objetiva em português (1 a 2 frases) sobre o potencial viral da cena.")
    hook: str = Field(description="Frase curta de impacto em CAIXA ALTA (máximo 5 palavras) para o topo do vídeo.")
    hook_alternativo_ab: str = Field(description="Segunda opção de hook em CAIXA ALTA (máximo 5 palavras) com ângulo diferente para Teste A/B.")
    titulo_youtube: str = Field(description="Título otimizado para YouTube Shorts com #Shorts.")
    descricao_youtube: str = Field(description="Descrição curta e envolvente de 1 a 2 frases para o YouTube.")
    legenda_tiktok: str = Field(description="Legenda curta para TikTok/Reels com chamada para comentários.")
    hashtags: str = Field(description="De 4 a 6 hashtags relevantes separadas por espaço.")


class CenaRoteiroLongo(BaseModel):
    faixa_num: int = Field(ge=1, description="Número da faixa cronológica correspondente.")
    inicio_id: str = Field(description="ID inicial da fala na faixa.")
    fim_id: str = Field(description="ID final da fala na faixa.")
    titulo_capitulo: str = Field(description="Título curto do capítulo em CAIXA ALTA (até 5 palavras).")
    comentario_narrado: str = Field(description="Comentário curto de transição (máximo 16 palavras) sobre o que acontece nesta faixa.")


class RoteiroLongoSchema(BaseModel):
    titulo_principal: str = Field(description="Título principal de alta taxa de clique para YouTube 16:9.")
    titulos_alternativos: List[str] = Field(default_factory=list, description="2 variações de título para Teste A/B no YouTube.")
    texto_thumbnail: str = Field(description="Texto curto de impacto para a thumbnail (até 4 palavras em CAIXA ALTA).")
    roteiro_introducao: str = Field(description="Narração de abertura curta e envolvente (até 25 palavras).")
    descricao_youtube: str = Field(description="Resumo atrativo do vídeo longo em 2 parágrafos curtos.")
    tags: str = Field(description="Tags separadas por vírgula para SEO do YouTube.")
    cenas: List[CenaRoteiroLongo]