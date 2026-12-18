"""Formato da análise de investigador (Pydantic) e JSON Schema para structured outputs."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from astro_digest.resumo.schema import Incerteza, TermoTecnico, TipoEstudo, _Base, _inline


class Evidencia(_Base):
    local: str = Field(min_length=1, max_length=80,
                       description="Onde está no texto: 'Abstract', 'Seção 3.2', 'Tabela 1', 'Figura 4'...")
    trecho: str = Field(min_length=1, max_length=600,
                        description="Trecho copiado literalmente do texto (no idioma original), curto.")


class Resultado(_Base):
    afirmacao: str = Field(min_length=1, max_length=600, description="Resultado-chave, em português.")
    evidencia: Evidencia


class Observacao(_Base):
    ponto: str = Field(min_length=1, max_length=600,
                       description="Limitação, ameaça à validade ou ressalva percebida por você (inferência).")
    evidencia: Evidencia


class Metodo(_Base):
    dados: str = Field(min_length=1, max_length=750, description="Dados, amostras, simulações, levantamentos.")
    tecnicas: str = Field(min_length=1, max_length=750, description="Técnicas, modelos e algoritmos.")
    metricas_e_comparacoes: str = Field(min_length=1, max_length=750,
                                        description="Métricas de avaliação, baselines e validação.")


class Reprodutibilidade(_Base):
    codigo: str = Field(min_length=1, max_length=300, description="Disponibilidade do código, ou 'não mencionado'.")
    dados: str = Field(min_length=1, max_length=300, description="Disponibilidade dos dados, ou 'não mencionado'.")
    links: list[str] = Field(max_length=5, description="URLs que aparecem no texto (código/dados). Vazio se não houver.")


# ----- Leitura em três passagens (método de David Stuckler) -----

Veredito = Literal["ler_a_fundo", "mergulho", "panorama"]
NivelLeitura = Literal["acessivel", "intermediario", "avancado"]


class Panoramica(_Base):
    """1ª passagem (visão panorâmica): vale a pena ler, para o objetivo do leitor?"""
    veredito: Veredito = Field(
        description="ler_a_fundo: vale a leitura detalhada (visão de rua); mergulho: vale 3 a 5 minutos nas "
                    "seções indicadas; panorama: este resumo basta para o objetivo do leitor.")
    motivo: str = Field(min_length=1, max_length=375,
                        description="Por que esse veredito, pensando no objetivo do leitor (ciência de dados em astrofísica).")
    dificuldade: NivelLeitura = Field(
        description="acessivel: dá para ler com base de graduação; intermediario: exige conhecer a subárea; "
                    "avancado: muito técnico ou denso.")
    dica_de_leitura: str = Field(min_length=1, max_length=375,
                                 description="Como atacar o texto se travar: por onde começar, o que pular, o que revisar antes.")


class Mergulho(_Base):
    """2ª passagem (swoop): pontos-chave sem ler na ordem tradicional."""
    debate: str = Field(min_length=1, max_length=450,
                        description="Em que conversa/debate da área o paper entra e com que posição.")
    pergunta: str = Field(min_length=1, max_length=375, description="A pergunta de pesquisa, em uma frase.")
    metodo: str = Field(min_length=1, max_length=375, description="O método em uma frase.")
    conclusao: str = Field(min_length=1, max_length=450,
                           description="A conclusão principal, com o grau de certeza dos autores.")


class ParadaDeRua(_Base):
    """3ª passagem (street view): onde ler a fundo e o que reconstruir."""
    local: str = Field(min_length=1, max_length=80,
                       description="Seção, tabela, figura ou equação do paper: 'Seção 3.2', 'Figura 4', 'Apêndice A'.")
    o_que_procurar: str = Field(min_length=1, max_length=375,
                                description="O que ler ou reconstruir ali e por que vale a pena.")


class AnalisePaper(_Base):
    titulo_pt: str = Field(min_length=1, max_length=375)
    tldr: str = Field(min_length=1, max_length=525, description="Uma frase: o que o paper faz e o resultado central.")
    problema: str = Field(min_length=1, max_length=1050, description="Pergunta de pesquisa e lacuna que o trabalho ataca.")
    metodo: Metodo
    resultados: list[Resultado] = Field(min_length=1, max_length=5)
    limitacoes_dos_autores: list[str] = Field(max_length=5,
                                              description="Limitações que os próprios autores declaram.")
    observacoes_criticas: list[Observacao] = Field(max_length=4)
    reprodutibilidade: Reprodutibilidade
    relevancia_ciencia_de_dados: str = Field(min_length=1, max_length=600,
                                             description="O que um cientista de dados aprende ou reaproveita aqui.")
    termos_tecnicos: list[TermoTecnico] = Field(max_length=6)
    tipo_de_estudo: TipoEstudo
    incerteza: Incerteza
    # Leitura em três passagens (prompt inv-v3). Análises antigas não têm estes campos.
    panoramica: Panoramica
    mergulho: Mergulho
    visao_de_rua: list[ParadaDeRua] = Field(min_length=1, max_length=4)
    patinho_de_borracha: str = Field(
        min_length=1, max_length=900,
        description="O paper explicado sem jargão, como para um amigo curioso, em 3 a 5 frases.")


def json_schema() -> dict[str, Any]:
    bruto = AnalisePaper.model_json_schema()
    return _inline(bruto, bruto.get("$defs", {}))
