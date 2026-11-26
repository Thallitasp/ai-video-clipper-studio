from typing import Any, Dict, List

PERFIS_NICHO: Dict[str, Dict[str, Any]] = {
    "gta": {
        "modo_principal": "cortes",
        "sinais_ativos": ["energia_audio", "variacao_visual", "facecam", "emocao_evento", "densidade_chat"],
        "pesos": {
            "energia_audio": 0.25,
            "variacao_visual": 0.25,
            "facecam": 0.15,
            "emocao_evento": 0.20,
            "densidade_chat": 0.15,
        },
        "categorias": [
            "perseguicao",
            "tiroteio",
            "bug",
            "manobra",
            "reacao_improvavel",
        ],
        "hashtags_padrao": "#GTAVI #GTA6 #ViceCity #Gameplay #Shorts",
        "ritmo_sugerido_dia": 3,
    },
    "podcast_futebol": {
        "modo_principal": "cortes",
        "sinais_ativos": ["energia_audio", "emocao_evento"],
        "pesos": {
            "energia_audio": 0.45,
            "emocao_evento": 0.55,
        },
        "categorias": [
            "historia_engracada",
            "polemica",
            "debate_quente",
            "bastidor",
            "analise_tatica",
        ],
        "hashtags_padrao": "#Futebol #PodcastFutebol #Resenha #CortesPodcast #Shorts",
        "ritmo_sugerido_dia": 3,
    },
    "evangelho": {
        "modo_principal": "dark_criacao",
        "sinais_ativos": [],
        "pesos": {},
        "categorias": [
            "reflexao",
            "palavra_do_dia",
            "historia_fe",
            "oracao_curta",
        ],
        "hashtags_padrao": "#Fe #Reflexao #PalavraDeDeus #Evangelho #Shorts",
        "ritmo_sugerido_dia": 2,
    },
}


def obter_perfil_nicho(nicho: str | None) -> Dict[str, Any]:
    chave = (nicho or "gta").strip().lower()
    if chave in PERFIS_NICHO:
        return PERFIS_NICHO[chave]
    return PERFIS_NICHO["gta"]


def listar_categorias_nicho(nicho: str | None) -> List[str]:
    return list(obter_perfil_nicho(nicho).get("categorias", []))