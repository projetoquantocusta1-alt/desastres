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
