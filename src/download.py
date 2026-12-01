"""Downloads reprodutíveis das fontes da fase 1.

Uso:
    python -m src.download            # baixa tudo o que faltar
    python -m src.download --forcar   # baixa de novo, sobrescrevendo

Cada download grava um registro em data/raw/downloads_log.csv (fonte, URL,
data/hora, tamanho e hash SHA-256), para que fique rastro de qual versão foi usada.
"""
import argparse
import csv
import hashlib
from datetime import datetime, timezone
from pathlib import Path

import requests

from src import config

LOG = config.RAW / "downloads_log.csv"


def _sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _registrar(fonte: str, url: str, caminho: Path) -> None:
    novo = not LOG.exists()
    with open(LOG, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if novo:
            w.writerow(["fonte", "url", "arquivo", "baixado_em_utc", "bytes", "sha256"])
        w.writerow([
            fonte, url, caminho.relative_to(config.RAIZ).as_posix(),
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
            caminho.stat().st_size, _sha256(caminho),
        ])


def baixar(fonte: str, url: str, destino: Path, forcar: bool = False) -> Path:
    if destino.exists() and not forcar:
        print(f"[ok] já existe: {destino.relative_to(config.RAIZ)}")
        return destino
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(destino.suffix + ".part")
    print(f"[baixando] {fonte}: {url}")
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for bloco in r.iter_content(1 << 20):
                f.write(bloco)
    tmp.replace(destino)
    _registrar(fonte, url, destino)
    print(f"    -> {destino.relative_to(config.RAIZ)} ({destino.stat().st_size / 1e6:.1f} MB)")
    return destino


def baixar_atlas(forcar: bool = False) -> Path:
    return baixar("Atlas Digital de Desastres (MIDR)", config.ATLAS_URL, config.ATLAS_ARQUIVO, forcar)


def baixar_malhas(forcar: bool = False) -> None:
    for uf in config.UFS:
        url = config.IBGE_MALHA_URL.format(cod=config.COD_UF[uf])
        baixar(f"Malha municipal IBGE ({uf})", url, config.RAW / "ibge" / f"malha_{uf}.geojson", forcar)
    baixar("Lista de municípios IBGE", config.IBGE_MUNICIPIOS_URL,
           config.RAW / "ibge" / "municipios.json", forcar)


def baixar_focos_inpe(forcar: bool = False) -> None:
    for ano in config.INPE_ANOS:
        url = config.INPE_FOCOS_URL.format(ano=ano)
        baixar(f"INPE BDQueimadas – focos {ano} (satélite de referência)", url,
               config.RAW / "inpe" / f"focos_br_ref_{ano}.zip", forcar)


def baixar_oni(forcar: bool = False) -> Path:
    # Arquivo pequeno e atualizado todo mês: baixamos sempre de novo.
    return baixar("NOAA CPC – índice ONI (El Niño/La Niña)", config.ONI_URL,
                  config.RAW / "noaa" / "oni.ascii.txt", forcar=True)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--forcar", action="store_true", help="baixa de novo mesmo se o arquivo existir")
    a = p.parse_args()
    baixar_atlas(a.forcar)
    baixar_malhas(a.forcar)
    baixar_focos_inpe(a.forcar)
    baixar_oni(a.forcar)


if __name__ == "__main__":
    main()
