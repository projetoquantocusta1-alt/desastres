"""Baixa o recorte do N/NE da chuva e da temperatura diárias da NOAA CPC (1991–2025).

Uso: python -m src.download_clima        (≈ 35 anos × 3 variáveis; cerca de 6 MB por arquivo)

Usa OPeNDAP: o servidor envia só o pedaço do mapa que pedimos, em vez do mundo inteiro.
"""
import time

import xarray as xr

from src import config
from src.download import _registrar

DESTINO = config.RAW / "noaa_cpc"


def baixar(var: str, ano: int) -> str:
    destino = DESTINO / f"{var}.{ano}.nc"
    if destino.exists():
        return f"[ok] {destino.name}"
    url = config.CPC_OPENDAP[var].format(ano=ano)
    for tentativa in range(5):
        try:
            with xr.open_dataset(url) as d:
                lat, lon = config.CPC_RECORTE["lat"], config.CPC_RECORTE["lon"]
                rec = d[[var]].sel(lat=slice(*lat), lon=slice(*lon)).load()
            # Os metadados vindos do servidor remoto (OPeNDAP) conflitam ao gravar: guardamos só o essencial
            rec.attrs = {"fonte": url}
            for nome in rec.variables:
                unidade = rec[nome].attrs.get("units")
                rec[nome].attrs = {"units": unidade} if unidade else {}
                rec[nome].encoding = {}
            tmp = destino.with_name(destino.stem + ".tmp.nc")
            rec.to_netcdf(tmp, engine="netcdf4",
                          encoding={var: {"zlib": True, "complevel": 4, "dtype": "float32"}})
            tmp.replace(destino)
            _registrar(f"NOAA CPC {var} {ano} (recorte N/NE via OPeNDAP)", url, destino)
            return f"[baixado] {destino.name}"
        except Exception as e:  # servidor limita pedidos (429) ou derruba a conexão: espera e tenta de novo
            erro = e
            print(f"  tentativa {tentativa + 1} falhou ({var} {ano}): {e}", flush=True)
            time.sleep(30 * 2 ** tentativa)
    return f"[ERRO] {var} {ano}: {erro}"


def main():
    DESTINO.mkdir(parents=True, exist_ok=True)
    tarefas = [(v, a) for a in config.CPC_ANOS for v in config.CPC_OPENDAP]
    # Um arquivo por vez: o servidor da NOAA recusa (429) muitos pedidos simultâneos.
    for v, a in tarefas:
        print(baixar(v, a), flush=True)


if __name__ == "__main__":
    main()
