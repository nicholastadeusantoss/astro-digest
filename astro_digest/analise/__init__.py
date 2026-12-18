"""Análise de investigador: leitura em camadas do texto completo, com evidência rastreada."""

from .analisar import ResultadoAnalise, analisar_paper
from .schema import AnalisePaper, json_schema

import json


def exemplo_offline_json() -> str:
    """Análise fixa para testar o fluxo sem LLM (`analyze --offline`)."""
    return json.dumps({
        "titulo_pt": "Título de exemplo", "tldr": "Exemplo offline, sem LLM.",
        "problema": "não mencionado",
        "metodo": {"dados": "não mencionado", "tecnicas": "não mencionado", "metricas_e_comparacoes": "não mencionado"},
        "resultados": [{"afirmacao": "Resultado de exemplo.", "evidencia": {"local": "Abstract", "trecho": "não mencionado"}}],
        "limitacoes_dos_autores": [], "observacoes_criticas": [],
        "reprodutibilidade": {"codigo": "não mencionado", "dados": "não mencionado", "links": []},
        "relevancia_ciencia_de_dados": "não mencionado", "termos_tecnicos": [], "tipo_de_estudo": "outro",
        "incerteza": {"nivel": "alta", "motivos": "Resposta fixa do modo offline."},
        "panoramica": {"veredito": "panorama", "motivo": "Exemplo offline.", "dificuldade": "acessivel",
                       "dica_de_leitura": "não mencionado"},
        "mergulho": {"debate": "não mencionado", "pergunta": "não mencionado", "metodo": "não mencionado",
                     "conclusao": "não mencionado"},
        "visao_de_rua": [{"local": "Abstract", "o_que_procurar": "Exemplo offline."}],
        "patinho_de_borracha": "Exemplo offline, sem LLM.",
    }, ensure_ascii=False)


__all__ = ["AnalisePaper", "ResultadoAnalise", "analisar_paper", "exemplo_offline_json", "json_schema"]
