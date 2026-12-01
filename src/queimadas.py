"""Focos de queimada (INPE/BDQueimadas) por município do N/NE, 2003–2025.

Entrada : data/raw/inpe/focos_br_ref_*.zip (baixados por src.download)
Saídas  : data/processed/focos_mun_mes.parquet  (município × ano × mês, nº de focos)
          outputs/tabelas/focos_*.csv, outputs/figuras/focos_*.png, outputs/mapas/mapa_queimadas.html

O que é um "foco": um pixel de ~1 km em que o satélite detectou temperatura anormalmente alta
(fogo ativo) no momento da passagem. Não é o mesmo que "um incêndio": um incêndio grande gera
vários focos, e um fogo pequeno, rápido ou coberto por nuvens pode não gerar nenhum.

Por que o "satélite de referência": o INPE tem dezenas de satélites, e o número total de focos
muda quando um satélite entra ou sai de operação. O satélite de referência (AQUA, passagem da
tarde) é sempre o mesmo, então a série é comparável de um ano para outro. Serve para tendência
e comparação; não é o número absoluto de queimadas.
"""
import zipfile

import folium
import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import ListedColormap, LinearSegmentedColormap

from src import config
from src.analise_eventos import (GRADE, MESES, TEXTO, TEXTO2, TIPOS_FOGO, VIOLETA,
                                 _salvar, carregar_malha)
from src.eventos import SAIDA as EVENTOS

SAIDA = config.PROCESSED / "focos_mun_mes.parquet"
SAIDA_DIA = config.PROCESSED / "focos_mun_dia.parquet"  # município × dia (usado no teste de limiares)
CORES_REG = {"Norte": "#257de0", "Nordeste": "#f47230"}


# --------------------------------------------------------------------------- processamento
def ler_ano(ano: int) -> pd.DataFrame:
    with zipfile.ZipFile(config.RAW / "inpe" / f"focos_br_ref_{ano}.zip") as z:
        with z.open(z.namelist()[0]) as f:
            df = pd.read_csv(f, usecols=["lat", "lon", "data_pas", "estado", "bioma"],
                             skipinitialspace=True)
    df["estado"] = df["estado"].str.strip().str.upper()
    df = df[df["estado"].isin(config.NOME_UF_INPE)]
    df["data_pas"] = pd.to_datetime(df["data_pas"].str.strip())
    return df


def processar() -> pd.DataFrame:
    mun = carregar_malha()
    partes, dias = [], []
    for ano in config.INPE_ANOS:
        df = ler_ano(ano)
        pts = gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df["lon"], df["lat"]), crs=mun.crs)
        # Liga cada foco ao município onde ele caiu (pelas coordenadas, não pelo nome)
        j = gpd.sjoin(pts, mun[["cod_ibge", "geometry"]], how="left", predicate="within")
        sem = j["cod_ibge"].isna().sum()
        j = j.dropna(subset=["cod_ibge"])
        g = (j.assign(ano=j["data_pas"].dt.year, mes=j["data_pas"].dt.month)
             .groupby(["cod_ibge", "ano", "mes"]).size().rename("focos").reset_index())
        partes.append(g)
        dias.append(j.assign(data=j["data_pas"].dt.normalize()).groupby(["cod_ibge", "data"]).size()
                    .rename("focos").astype("int32").reset_index())
        print(f"  {ano}: {len(df):>7,} focos no N/NE ({sem} fora dos polígonos municipais, ex.: no mar/borda)")
    out = pd.concat(partes, ignore_index=True)
    out = out.merge(mun[["cod_ibge", "municipio", "uf"]], on="cod_ibge", how="left")
    out["regiao"] = np.where(out["uf"].isin(config.UFS_NORTE), "Norte", "Nordeste")
    out.to_parquet(SAIDA, index=False)
    pd.concat(dias, ignore_index=True).to_parquet(SAIDA_DIA, index=False)
    return out


# --------------------------------------------------------------------------- tabelas
def tabelas(f: pd.DataFrame, mun: gpd.GeoDataFrame) -> dict[str, pd.DataFrame]:
    n_anos = len(config.INPE_ANOS)
    area = mun.to_crs(5880).area / 1e6  # km² (projeção cônica de Albers/Policônica SIRGAS)
    area = pd.Series(area.values, index=mun["cod_ibge"], name="area_km2")
    r = (f.groupby(["cod_ibge", "municipio", "uf"])
         .agg(focos_total=("focos", "sum"))
         .reset_index())
    anual = f.groupby(["cod_ibge", "ano"])["focos"].sum().unstack(fill_value=0)
    r = r.merge(anual.idxmax(axis=1).rename("ano_pico").reset_index(), on="cod_ibge")
    r = r.merge(anual.max(axis=1).rename("focos_ano_pico").reset_index(), on="cod_ibge")
    r["focos_media_anual"] = (r["focos_total"] / n_anos).round(1)
    r = r.merge(area.reset_index(), on="cod_ibge", how="left")
    r["focos_por_100km2_ano"] = (r["focos_media_anual"] / r["area_km2"] * 100).round(2)
    r["area_km2"] = r["area_km2"].round(0)
    r = r.sort_values("focos_total", ascending=False).reset_index(drop=True)

    t = {
        "focos_ranking_municipios": r,
        "focos_uf_ano": f.pivot_table(index="ano", columns="uf", values="focos", aggfunc="sum", fill_value=0).reset_index(),
        "focos_uf_mes": (f.pivot_table(index="uf", columns="mes", values="focos", aggfunc="sum", fill_value=0)
                         .rename(columns=dict(enumerate(MESES, 1))).reset_index()),
    }
    for nome, df in t.items():
        df.to_csv(config.TABELAS / f"{nome}.csv", index=False)
        print(f"  tabela: outputs/tabelas/{nome}.csv ({len(df)} linhas)")
    return t


# --------------------------------------------------------------------------- figuras
def fig_serie_anual(f: pd.DataFrame, ev: pd.DataFrame):
    """Em cima: focos de satélite por ano. Embaixo: registros de incêndio no Atlas por ano.
    Duas escalas diferentes -> dois painéis (nunca dois eixos y no mesmo gráfico)."""
    anos = list(config.INPE_ANOS)
    focos = f.pivot_table(index="ano", columns="regiao", values="focos", aggfunc="sum").reindex(anos)
    atlas = (ev[ev["tipo"].isin(TIPOS_FOGO)].pivot_table(index="ano", columns="regiao", values="protocolo",
                                                          aggfunc="count").reindex(anos).fillna(0))
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 7), sharex=True, gridspec_kw={"height_ratios": [3, 2]})
    for reg, cor in CORES_REG.items():
        a1.plot(anos, focos[reg] / 1000, color=cor, lw=2, marker="o", ms=4, label=reg)
        a1.text(anos[-1] + 0.3, focos[reg].iloc[-1] / 1000, reg, color=TEXTO, va="center", fontsize=9)
        a2.plot(anos, atlas.get(reg, 0), color=cor, lw=2, marker="o", ms=4, label=reg)
    a1.set_ylabel("mil focos (satélite de referência)")
    a1.set_title("Focos de queimada detectados por satélite (INPE)", loc="left", fontweight="bold")
    a2.set_ylabel("nº de registros")
    a2.set_title("Registros de incêndio florestal no Atlas Digital de Desastres", loc="left", fontweight="bold")
    for a in (a1, a2):
        a.grid(axis="y", color=GRADE, lw=0.6)
        a.set_ylim(bottom=0)
        a.legend(frameon=False, loc="upper left", fontsize=9)
    a2.set_xticks(anos[::2])
    fig.text(0.01, -0.01, "O satélite vê o fogo todo ano; o Atlas só registra o incêndio que gerou decreto municipal, "
             "quase sempre a partir de 2019.", fontsize=8, color=TEXTO2)
    fig.tight_layout()
    _salvar(fig, "focos_serie_anual_vs_atlas.png")


def fig_sazonalidade_uf(f: pd.DataFrame):
    ordem = config.UFS_NORTE + config.UFS_NORDESTE
    m = (f.pivot_table(index="uf", columns="mes", values="focos", aggfunc="sum", fill_value=0)
         .reindex(index=ordem, columns=range(1, 13), fill_value=0))
    tot = m.sum(axis=1)
    pct = m.div(tot, axis=0) * 100
    cmap = LinearSegmentedColormap.from_list("v", ["#f7f5ff"] + VIOLETA)
    fig, ax = plt.subplots(figsize=(10, 6.6))
    ax.imshow(pct, cmap=cmap, vmin=0, vmax=45, aspect="auto")
    for i in range(pct.shape[0]):
        for j in range(12):
            v = pct.iat[i, j]
            if v >= 5:
                ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=7.5, color="white" if v >= 22 else TEXTO)
    ax.set_xticks(range(12), MESES)
    ax.set_yticks(range(len(ordem)), [f"{u}  ({tot[u] / 1000:,.0f} mil)".replace(",", ".") for u in ordem])
    ax.axhline(len(config.UFS_NORTE) - 0.5, color="white", lw=3)
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title("Em que mês acontecem as queimadas? (% dos focos de cada UF, 2003–2025)", loc="left", fontweight="bold")
    fig.text(0.01, -0.01, "Norte acima da linha, Nordeste abaixo. Entre parênteses: total de focos no período. "
             "Valores < 5% omitidos. Fonte: INPE/BDQueimadas.", fontsize=7.5, color=TEXTO2)
    _salvar(fig, "focos_sazonalidade_uf.png")


def fig_ranking(r: pd.DataFrame, n=25):
    top = r.head(n).iloc[::-1]
    rot = top["municipio"] + " (" + top["uf"] + ")"
    fig, ax = plt.subplots(figsize=(9, 0.32 * n + 1.4))
    ax.barh(rot, top["focos_media_anual"], color=VIOLETA[4], height=0.7)
    for y, (v, pico, ano) in enumerate(zip(top["focos_media_anual"], top["focos_ano_pico"], top["ano_pico"])):
        ax.text(v + top["focos_media_anual"].max() * 0.01, y, f"{v:,.0f}/ano · pico {pico:,} em {ano}".replace(",", "."), va="center",
                fontsize=8, color=TEXTO2)
    ax.set_xlim(0, top["focos_media_anual"].max() * 1.45)
    ax.set_xlabel("média anual de focos (2003–2025)")
    ax.set_title("Municípios do N/NE com mais focos de queimada", loc="left", fontsize=12, fontweight="bold")
    ax.grid(axis="x", color=GRADE, lw=0.6)
    ax.set_axisbelow(True)
    ax.tick_params(axis="y", length=0)
    fig.text(0.01, -0.01, "Municípios grandes tendem a ter mais focos; a tabela traz também focos por 100 km². "
             "Fonte: INPE/BDQueimadas, satélite de referência.", fontsize=7.5, color=TEXTO2)
    _salvar(fig, "focos_ranking_municipios.png")


def carregar_oni() -> pd.DataFrame:
    oni = pd.read_csv(config.RAW / "noaa" / "oni.ascii.txt", sep=r"\s+")
    oni.columns = ["trimestre", "ano", "total", "anom"]
    return oni


def fig_oni_x_fogo(f: pd.DataFrame):
    """Cada ponto é um ano: ONI médio de jan a set (antes do pico das queimadas) × nº de focos."""
    anos = list(config.INPE_ANOS)
    oni = carregar_oni()
    tri = ["DJF", "JFM", "FMA", "MAM", "AMJ", "MJJ", "JJA", "JAS", "ASO"]  # centrados de jan a set
    oni_ano = oni[oni["trimestre"].isin(tri)].groupby("ano")["anom"].mean().reindex(anos)
    focos = f.pivot_table(index="ano", columns="regiao", values="focos", aggfunc="sum").reindex(anos)
    pd.DataFrame({"oni_jan_set": oni_ano.round(2), "focos_norte": focos["Norte"],
                  "focos_nordeste": focos["Nordeste"]}).to_csv(config.TABELAS / "focos_vs_oni_ano.csv")
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), sharex=True)
    for ax, reg in zip(axes, ["Norte", "Nordeste"]):
        x, y = oni_ano, focos[reg] / 1000
        ax.axvspan(0.5, 2.5, color="#fde0cc", alpha=0.5, lw=0)
        ax.axvspan(-2.5, -0.5, color="#cce3fd", alpha=0.5, lw=0)
        ax.scatter(x, y, s=46, color=CORES_REG[reg], edgecolor="white", lw=1.5, zorder=3)
        for a in anos:
            ax.annotate(str(a)[2:], (x[a], y[a]), xytext=(4, 3), textcoords="offset points", fontsize=7.5, color=TEXTO2)
        rho = x.corr(y, method="spearman")
        ax.set_title(f"{reg}  (Spearman = {rho:+.2f})", loc="left", fontweight="bold")
        ax.set_xlabel("ONI médio jan–set  (← La Niña | El Niño →)")
        ax.set_ylabel("mil focos no ano")
        ax.set_xlim(-1.7, 1.9)
        ax.set_ylim(bottom=0)
        ax.grid(color=GRADE, lw=0.6)
        ax.text(1.85, 2, "El Niño", ha="right", fontsize=8, color=TEXTO2)
        ax.text(-1.65, 2, "La Niña", ha="left", fontsize=8, color=TEXTO2)
    fig.suptitle("El Niño traz mais fogo? (cada ponto é um ano, 2003–2025; rótulo = ano)", x=0.01, ha="left",
                 fontsize=12, fontweight="bold")
    fig.text(0.01, -0.02, "Spearman mede se as duas coisas sobem juntas (+1 = sempre, 0 = sem relação), sem supor linha reta. "
             "Com só 23 anos, valores abaixo de ~0,4 em módulo podem ser acaso. Fonte: NOAA/CPC (ONI) e INPE.",
             fontsize=7.5, color=TEXTO2)
    fig.tight_layout()
    _salvar(fig, "focos_vs_el_nino.png")


def fig_mapa(mun: gpd.GeoDataFrame, r: pd.DataFrame):
    mun = mun[mun["cod_ibge"] != "2605459"]
    g = mun.merge(r[["cod_ibge", "focos_por_100km2_ano"]], on="cod_ibge", how="left").fillna({"focos_por_100km2_ano": 0})
    limites = [0.1, 0.5, 1, 2, 4, 8]
    rot = ["< 0,1", "0,1–0,5", "0,5–1", "1–2", "2–4", "4–8", "8+"]
    g["classe"] = np.digitize(g["focos_por_100km2_ano"], limites)
    cmap = ListedColormap(["#f4f4f4"] + VIOLETA[:6])
    fig, ax = plt.subplots(figsize=(10, 6.4))
    g.plot(ax=ax, column="classe", cmap=cmap, vmin=-0.5, vmax=6.5, edgecolor="white", linewidth=0.08)
    mun.dissolve("uf").boundary.plot(ax=ax, color="#555555", lw=0.5)
    ax.set_axis_off()
    ax.set_title("Densidade de queimadas: focos por 100 km² por ano (média 2003–2025)", loc="left", fontweight="bold")
    sm = plt.cm.ScalarMappable(cmap=cmap, norm=plt.Normalize(-0.5, 6.5))
    cb = fig.colorbar(sm, ax=ax, shrink=0.55, orientation="horizontal", pad=0.02, ticks=range(7))
    cb.ax.set_xticklabels(rot, fontsize=8)
    cb.outline.set_visible(False)
    fig.text(0.01, 0.03, "Fonte: INPE/BDQueimadas (satélite de referência). Áreas do IBGE.", fontsize=8, color=TEXTO2)
    _salvar(fig, "focos_mapa_densidade.png")
    return g


def mapa_interativo(mun: gpd.GeoDataFrame, r: pd.DataFrame):
    base = mun.copy()
    base["geometry"] = base.geometry.simplify(0.005, preserve_topology=True)
    cols = ["cod_ibge", "focos_total", "focos_media_anual", "focos_por_100km2_ano", "ano_pico", "focos_ano_pico"]
    g = base.merge(r[cols], on="cod_ibge", how="left").fillna(0)
    g["ano_pico"] = g["ano_pico"].astype(int).astype(str).replace("0", "–")
    g[["focos_total", "focos_ano_pico"]] = g[["focos_total", "focos_ano_pico"]].astype(int)
    limites = [0.1, 0.5, 1, 2, 4, 8]
    cores = ["#f4f4f4"] + VIOLETA[:6]
    m = folium.Map(location=[-7, -52], zoom_start=4, tiles="cartodbpositron", control_scale=True)
    folium.GeoJson(
        g, name="Focos por 100 km²/ano",
        style_function=lambda f: {"fillColor": cores[int(np.digitize(f["properties"]["focos_por_100km2_ano"], limites))],
                                  "color": "#fff", "weight": 0.2, "fillOpacity": 0.85},
        highlight_function=lambda f: {"weight": 2, "color": "#191919"},
        tooltip=folium.GeoJsonTooltip(
            fields=["municipio", "uf", "focos_total", "focos_media_anual", "focos_por_100km2_ano", "ano_pico", "focos_ano_pico"],
            aliases=["Município", "UF", "Focos 2003–2025", "Média anual", "Focos/100 km²/ano", "Ano de pico", "Focos no pico"],
            localize=True, sticky=True),
    ).add_to(m)
    rot = ["< 0,1", "0,1–0,5", "0,5–1", "1–2", "2–4", "4–8", "8+"]
    itens = "".join(f'<span style="display:inline-block;width:12px;height:12px;background:{c};margin-right:6px"></span>{t}<br>'
                    for c, t in zip(cores, rot))
    m.get_root().html.add_child(folium.Element(
        f'<div style="position:fixed;bottom:24px;left:12px;z-index:9999;background:#fff;padding:8px 10px;border-radius:6px;'
        f'font:12px sans-serif;color:#191919;box-shadow:0 1px 4px rgba(0,0,0,.25)"><b>Focos por 100 km² por ano</b><br>{itens}'
        f'<div style="color:#666;margin-top:4px">Média 2003–2025 · Fonte: INPE/BDQueimadas</div></div>'))
    m.save(config.MAPAS / "mapa_queimadas.html")
    print("  mapa: outputs/mapas/mapa_queimadas.html")


def main():
    print("Processando focos do INPE...")
    f = processar()
    mun = carregar_malha()
    ev = pd.read_parquet(EVENTOS)
    t = tabelas(f, mun)
    fig_serie_anual(f, ev)
    fig_sazonalidade_uf(f)
    fig_ranking(t["focos_ranking_municipios"])
    fig_oni_x_fogo(f)
    fig_mapa(mun, t["focos_ranking_municipios"])
    mapa_interativo(mun, t["focos_ranking_municipios"])


if __name__ == "__main__":
    main()
