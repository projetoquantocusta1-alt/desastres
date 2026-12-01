"""Etapa 2a — limpeza e classificação dos eventos do Atlas Digital de Desastres.

Entrada : data/raw/atlas/BD_Atlas_*.csv  (todas as UFs, 1991-2025)
Saída   : data/processed/eventos_n_ne.parquet (+ .csv)

Como classificamos (código COBRADE = Classificação e Codificação Brasileira de Desastres):

    12100  Inundação     -> rio sai do leito de forma GRADUAL (é a "cheia" clássica:
                            a água sobe ao longo de dias/semanas, ex.: Rio Acre, Parnaíba)
    12200  Enxurrada     -> subida BRUSCA e violenta, horas após chuva forte (rios pequenos,
                            encostas). Difícil de prever com dias de antecedência.
    12300  Alagamento    -> acúmulo de água nas ruas por falha de drenagem urbana
                            (não depende do rio)
    13214  Chuvas intensas -> o decreto cita a chuva, sem dizer o tipo de inundação.
                            É meteorológico no COBRADE, mas no N/NE muitas vezes é uma
                            cheia na prática; por isso entra no grupo "excesso de água".
    14110  Estiagem      -> falta de chuva temporária
    14120  Seca          -> estiagem prolongada, com impacto mais grave
    14131  Incêndio florestal em parques, APAs e APPs (áreas protegidas)
    14132  Incêndio florestal em áreas não protegidas (inclui queimadas que fogem
           do controle e afetam a população, ex.: fumaça, perda de lavouras)

Atenção: o Atlas só tem incêndios que geraram registro/decreto municipal. Para medir
a ocorrência real de fogo, a fonte certa é o BDQueimadas do INPE (focos por satélite).

Não existe código "cheia" no COBRADE: o que a população chama de cheia é registrado
como Inundação (12100). Para o projeto de previsão por rio, a categoria mais relevante
é Inundação; enxurrada/alagamento/chuvas intensas ficam como contexto.
"""
import json

import pandas as pd

from src import config

CLASSES = {
    "12100": ("Inundação", "Excesso de água"),
    "12200": ("Enxurrada", "Excesso de água"),
    "12300": ("Alagamento", "Excesso de água"),
    "13214": ("Chuvas intensas", "Excesso de água"),
    "14110": ("Estiagem", "Falta de água"),
    "14120": ("Seca", "Falta de água"),
    "14131": ("Incêndio em área protegida", "Fogo"),
    "14132": ("Incêndio em outras áreas", "Fogo"),
}

COLUNAS_NUM = {
    "DH_MORTOS": "mortos",
    "DH_FERIDOS": "feridos",
    "DH_DESABRIGADOS": "desabrigados",
    "DH_DESALOJADOS": "desalojados",
    "DH_DESAPARECIDOS": "desaparecidos",
    "DH_total_danos_humanos_diretos": "danos_humanos_total",
    "DH_AFETADOS_SECA_ESTIAGEM": "afetados_seca",
    "DM_total_danos_materiais": "danos_materiais_rs",
    "PE_PLePR": "prejuizos_rs",
}

SAIDA = config.PROCESSED / "eventos_n_ne.parquet"


def carregar_atlas() -> pd.DataFrame:
    # O arquivo vem em Latin-1 (padrão do Excel em português), separado por ";".
    return pd.read_csv(config.ATLAS_ARQUIVO, sep=";", encoding="latin1", dtype=str)


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.str.replace(",", ".", regex=False), errors="coerce").fillna(0)


def processar(bruto: pd.DataFrame) -> pd.DataFrame:
    df = bruto[bruto["Sigla_UF"].isin(config.UFS)].copy()
    df = df[df["Cod_Cobrade"].isin(CLASSES)]

    out = pd.DataFrame({
        "protocolo": df["Protocolo_S2iD"],
        "cod_ibge": df["Cod_IBGE_Mun"],
        "municipio": df["Nome_Municipio"],
        "uf": df["Sigla_UF"],
        "regiao": df["Sigla_UF"].map(lambda u: "Norte" if u in config.UFS_NORTE else "Nordeste"),
        "data_evento": pd.to_datetime(df["Data_Evento"], dayfirst=True, errors="coerce"),
        "data_registro": pd.to_datetime(df["Data_Registro"], dayfirst=True, errors="coerce"),
        "cobrade": df["Cod_Cobrade"],
        "tipo": df["Cod_Cobrade"].map(lambda c: CLASSES[c][0]),
        "grupo": df["Cod_Cobrade"].map(lambda c: CLASSES[c][1]),
        "status": df["Status"],  # Reconhecido = decreto reconhecido pelo governo federal
    })
    for orig, novo in COLUNAS_NUM.items():
        out[novo] = _num(df[orig]) if orig in df else 0

    # O Atlas grafa alguns nomes de formas diferentes (ex.: "D`Oeste" e "DOeste"), o que partiria
    # o município em duas linhas nos rankings. Usamos o nome oficial do IBGE, pelo código.
    nomes = {str(m["id"]): m["nome"] for m in json.load(open(config.RAW / "ibge" / "municipios.json", encoding="utf-8"))}
    out["municipio"] = out["cod_ibge"].map(nomes).fillna(out["municipio"])

    # Remove duplicatas exatas de município + tipo + data (mesmo evento registrado 2x)
    antes = len(out)
    out = out.drop_duplicates(["cod_ibge", "cobrade", "data_evento"])
    out = out.dropna(subset=["data_evento"])
    out["ano"] = out["data_evento"].dt.year
    out["mes"] = out["data_evento"].dt.month
    out = out.sort_values(["data_evento", "uf", "municipio"]).reset_index(drop=True)
    print(f"Eventos N/NE classificados: {len(out):,} (removidas {antes - len(out)} duplicatas)")
    return out


def main() -> pd.DataFrame:
    df = processar(carregar_atlas())
    config.PROCESSED.mkdir(parents=True, exist_ok=True)
    df.to_parquet(SAIDA, index=False)
    df.to_csv(SAIDA.with_suffix(".csv"), index=False)
    print(df.groupby(["grupo", "tipo"]).size().to_string())
    return df


if __name__ == "__main__":
    main()
