"""Configurações compartilhadas: caminhos, escopo geográfico e URLs das fontes."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
RAW = RAIZ / "data" / "raw"
PROCESSED = RAIZ / "data" / "processed"
OUTPUTS = RAIZ / "outputs"
FIGURAS = OUTPUTS / "figuras"
TABELAS = OUTPUTS / "tabelas"
MAPAS = OUTPUTS / "mapas"

UFS_NORTE = ["AC", "AM", "AP", "PA", "RO", "RR", "TO"]
UFS_NORDESTE = ["AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"]
UFS = UFS_NORTE + UFS_NORDESTE

# Códigos IBGE das UFs (usados para baixar as malhas municipais)
COD_UF = {
    "RO": 11, "AC": 12, "AM": 13, "RR": 14, "PA": 15, "AP": 16, "TO": 17,
    "MA": 21, "PI": 22, "CE": 23, "RN": 24, "PB": 25, "PE": 26, "AL": 27, "SE": 28, "BA": 29,
}

# Atlas Digital de Desastres no Brasil (MIDR). Versão publicada na página
# https://atlasdigital.mdr.gov.br/paginas/downloads.xhtml
ATLAS_URL = (
    "https://atlasdigital.mdr.gov.br/arquivos/2026/"
    "BD_Atlas_1991_2025_v1.1_2026.08.06_Consolidado.csv"
)
ATLAS_ARQUIVO = RAW / "atlas" / "BD_Atlas_1991_2025_v1.1_2026.08.06_Consolidado.csv"

# Malhas municipais do IBGE (API de malhas v3, GeoJSON)
IBGE_MALHA_URL = (
    "https://servicodados.ibge.gov.br/api/v3/malhas/estados/{cod}"
    "?formato=application/vnd.geo+json&intrarregiao=municipio&qualidade=intermediaria"
)
IBGE_MUNICIPIOS_URL = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios"

# INPE – BDQueimadas: focos de calor do "satélite de referência" (série comparável entre anos).
# Índice: https://dataserver-coids.inpe.br/queimadas/queimadas/focos/csv/anual/Brasil_sat_ref/
INPE_FOCOS_URL = (
    "https://dataserver-coids.inpe.br/queimadas/queimadas/focos/csv/anual/"
    "Brasil_sat_ref/focos_br_ref_{ano}.zip"
)
INPE_ANOS = range(2003, 2026)

# Nome das UFs como aparece nos arquivos do INPE
NOME_UF_INPE = {
    "ACRE": "AC", "AMAZONAS": "AM", "AMAPÁ": "AP", "PARÁ": "PA", "RONDÔNIA": "RO",
    "RORAIMA": "RR", "TOCANTINS": "TO", "ALAGOAS": "AL", "BAHIA": "BA", "CEARÁ": "CE",
    "MARANHÃO": "MA", "PARAÍBA": "PB", "PERNAMBUCO": "PE", "PIAUÍ": "PI",
    "RIO GRANDE DO NORTE": "RN", "SERGIPE": "SE",
}

# Índice Oceânico do Niño (ONI), NOAA/CPC: anomalia de temperatura do Pacífico em médias móveis de 3 meses.
# >= +0,5 por vários trimestres = El Niño; <= -0,5 = La Niña.
ONI_URL = "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt"

# NOAA CPC: chuva diária (CPC Unified Gauge-Based) e temperatura máx/mín diária (CPC Global Temperature),
# grade de 0,5° (~55 km), 1979–hoje. Baixamos só o recorte do N/NE via OPeNDAP.
CPC_OPENDAP = {
    "precip": "https://psl.noaa.gov/thredds/dodsC/Datasets/cpc_global_precip/precip.{ano}.nc",
    "tmax": "https://psl.noaa.gov/thredds/dodsC/Datasets/cpc_global_temp/tmax.{ano}.nc",
    "tmin": "https://psl.noaa.gov/thredds/dodsC/Datasets/cpc_global_temp/tmin.{ano}.nc",
}
CPC_ANOS = range(1991, 2026)
# Recorte N/NE em graus: latitude 6N a 19S; longitude 74W a 34W (a grade usa 0–360: 286 a 326)
CPC_RECORTE = {"lat": (6, -19), "lon": (286, 326)}
