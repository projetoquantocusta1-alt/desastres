"""Etapa 2b — ranking, sazonalidade e mapas dos eventos do N/NE.

Entrada : data/processed/eventos_n_ne.parquet (gerado por src.eventos)
Saídas  : outputs/tabelas/*.csv, outputs/figuras/*.png, outputs/mapas/*.html
"""
import json

import folium
import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap, ListedColormap

from src import config
from src.eventos import SAIDA as EVENTOS

# Paleta (rampas sequenciais de um só tom; azul = excesso de água, laranja = falta, violeta = fogo)
AZUL = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
VIOLETA = ["#e3dcfb", "#c7b9f6", "#a996f0", "#8a73e9", "#6a4ce2", "#5236bf", "#3b2690"]
LARANJA = ["#fde0cc", "#fbc29e", "#f8a26f", "#f47230", "#d95a1a", "#b04612", "#83340d"]
SERIES = {"Inundação": "#257de0", "Enxurrada": "#00b894", "Chuvas intensas": "#6a4ce2",
          "Alagamento": "#f2a600", "Estiagem": "#f47230", "Seca": "#ec4647",
          "Incêndio em área protegida": "#6a4ce2", "Incêndio em outras áreas": "#ee7fac"}
TEXTO, TEXTO2, GRADE = "#191919", "#666666", "#e5e5e5"
TIPOS_AGUA = ["Inundação", "Enxurrada", "Chuvas intensas", "Alagamento"]
TIPOS_SECA = ["Estiagem", "Seca"]
TIPOS_FOGO = ["Incêndio em área protegida", "Incêndio em outras áreas"]
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": GRADE,
    "axes.labelcolor": TEXTO2, "xtick.color": TEXTO2, "ytick.color": TEXTO2,
    "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 110,
    "savefig.dpi": 160, "savefig.bbox": "tight", "text.color": TEXTO,
})


def _salvar(fig, nome):
    config.FIGURAS.mkdir(parents=True, exist_ok=True)
    fig.savefig(config.FIGURAS / nome, facecolor="white")
    plt.close(fig)
    print(f"  figura: outputs/figuras/{nome}")


# --------------------------------------------------------------------------- tabelas
def ranking(ev: pd.DataFrame, tipos: list[str]) -> pd.DataFrame:
    """Uma linha por município: nº de registros por tipo, anos distintos com registro,
    pessoas desabrigadas/desalojadas e primeiro/último ano."""
    sub = ev[ev["tipo"].isin(tipos)]
    chave = ["cod_ibge", "municipio", "uf"]
    por_tipo = sub.pivot_table(index=chave, columns="tipo", values="protocolo",
                               aggfunc="count", fill_value=0)
    por_tipo = por_tipo.reindex(columns=[t for t in tipos if t in por_tipo.columns])
    g = sub.groupby(chave)
    r = por_tipo.assign(
        total_registros=por_tipo.sum(axis=1),
        anos_com_registro=g["ano"].nunique(),
        primeiro_ano=g["ano"].min(),
        ultimo_ano=g["ano"].max(),
        desabrigados_desalojados=g["desabrigados"].sum() + g["desalojados"].sum(),
        mortos=g["mortos"].sum(),
    ).reset_index()
    ordem = ["total_registros", "anos_com_registro"]
    return r.sort_values(ordem, ascending=False).reset_index(drop=True)


def tabelas(ev: pd.DataFrame) -> dict[str, pd.DataFrame]:
    config.TABELAS.mkdir(parents=True, exist_ok=True)
    t = {}
    t["ranking_excesso_agua"] = ranking(ev, TIPOS_AGUA)
    t["ranking_inundacao"] = ranking(ev, ["Inundação"])
    t["ranking_seca_estiagem"] = ranking(ev, TIPOS_SECA)
    t["ranking_incendio"] = ranking(ev, TIPOS_FOGO)
    t["calendario_uf_tipo_mes"] = (ev.pivot_table(index=["uf", "tipo"], columns="mes", values="protocolo",
                                                  aggfunc="count", fill_value=0)
                                   .reindex(columns=range(1, 13), fill_value=0)
                                   .rename(columns=dict(enumerate(MESES, 1))).reset_index())
    t["resumo_uf"] = (ev.pivot_table(index="uf", columns="tipo", values="protocolo",
                                     aggfunc="count", fill_value=0)
                      .reindex(columns=TIPOS_AGUA + TIPOS_SECA + TIPOS_FOGO, fill_value=0).reset_index())
    t["eventos_por_ano"] = (ev.pivot_table(index="ano", columns="tipo", values="protocolo",
                                           aggfunc="count", fill_value=0)
                            .reindex(columns=TIPOS_AGUA + TIPOS_SECA + TIPOS_FOGO, fill_value=0).reset_index())
    for nome, df in t.items():
        df.to_csv(config.TABELAS / f"{nome}.csv", index=False)
        print(f"  tabela: outputs/tabelas/{nome}.csv ({len(df)} linhas)")
    return t


# --------------------------------------------------------------------------- figuras
def fig_ranking(r: pd.DataFrame, tipos, titulo, nome, n=25):
    top = r.head(n).iloc[::-1]
    rot = top["municipio"] + " (" + top["uf"] + ")"
    fig, ax = plt.subplots(figsize=(9, 0.32 * n + 1.4))
    esq = np.zeros(len(top))
    for tp in tipos:
        if tp not in top:
            continue
        v = top[tp].to_numpy()
        ax.barh(rot, v, left=esq, color=SERIES[tp], height=0.7, label=tp,
                edgecolor="white", linewidth=1)
        esq += v
    for y, (tot, anos) in enumerate(zip(top["total_registros"], top["anos_com_registro"])):
        ax.text(esq[y] + 0.3, y, f"{tot}  ({anos} anos)", va="center", fontsize=8, color=TEXTO2)
    ax.set_xlabel("nº de registros de desastre (1991–2025)")
    ax.set_title(titulo, loc="left", fontsize=12, fontweight="bold")
    ax.grid(axis="x", color=GRADE, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.tick_params(axis="y", length=0)
    ax.set_xlim(0, esq.max() * 1.18)
    if len(tipos) > 1:
        ax.legend(loc="lower right", frameon=False, fontsize=9)
    fig.text(0.01, -0.01, "Entre parênteses: nº de anos distintos com registro. Fonte: Atlas Digital de Desastres (MIDR), v1.1 ago/2026.",
             fontsize=7.5, color=TEXTO2)
    _salvar(fig, nome)


def fig_sazonalidade(ev: pd.DataFrame):
    """Para cada região e tipo: % dos eventos daquele tipo que começaram em cada mês."""
    tipos = TIPOS_AGUA + TIPOS_SECA + TIPOS_FOGO
    cmap = LinearSegmentedColormap.from_list("azul", ["#f7fbff"] + AZUL)
    fig, axes = plt.subplots(1, 2, figsize=(14, 4.6), sharey=True)
    for ax, reg in zip(axes, ["Norte", "Nordeste"]):
        sub = ev[ev["regiao"] == reg]
        m = (sub.pivot_table(index="tipo", columns="mes", values="protocolo", aggfunc="count", fill_value=0)
             .reindex(index=tipos, columns=range(1, 13), fill_value=0))
        n = m.sum(axis=1)
        pct = m.div(n.replace(0, np.nan), axis=0) * 100
        ax.imshow(pct.fillna(0), cmap=cmap, vmin=0, vmax=40, aspect="auto")
        for i in range(pct.shape[0]):
            for j in range(12):
                v = pct.iat[i, j]
                if v >= 5:
                    ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=7.5,
                            color="white" if v >= 22 else TEXTO)
        ax.set_xticks(range(12), MESES)
        ax.set_yticks(range(len(tipos)), [f"{t} (n={n[t]:,})".replace(",", ".") for t in tipos])
        ax.set_title(reg, loc="left", fontweight="bold")
        ax.tick_params(length=0)
        for s in ax.spines.values():
            s.set_visible(False)
    fig.suptitle("Em que mês os desastres começam? (% dos registros de cada tipo, 1991–2025)",
                 x=0.01, ha="left", fontsize=12, fontweight="bold")
    fig.text(0.01, -0.03, "Números < 5% omitidos. Cada linha soma 100%. Data = data do evento informada no registro.",
             fontsize=7.5, color=TEXTO2)
    fig.tight_layout()
    _salvar(fig, "sazonalidade_regiao_tipo.png")


def fig_calendario_anos(ev: pd.DataFrame, tipos, rampa, titulo, nome):
    """Mapa de calor ano × mês: quantos municípios registraram o evento."""
    cmap = ListedColormap(["#f4f4f4"] + rampa)
    limites = [1, 3, 6, 11, 21, 41, 81]   # classes: 0 | 1–2 | 3–5 | ... | 81+
    fig, axes = plt.subplots(1, 2, figsize=(12, 9), sharey=True)
    anos = range(int(ev["ano"].min()), int(ev["ano"].max()) + 1)
    for ax, reg in zip(axes, ["Norte", "Nordeste"]):
        sub = ev[(ev["regiao"] == reg) & ev["tipo"].isin(tipos)]
        m = (sub.pivot_table(index="ano", columns="mes", values="cod_ibge", aggfunc="nunique", fill_value=0)
             .reindex(index=anos, columns=range(1, 13), fill_value=0))
        im = ax.imshow(np.digitize(m.to_numpy(), limites), cmap=cmap, vmin=-0.5, vmax=7.5, aspect="auto")
        ax.set_xticks(range(12), MESES)
        ax.set_yticks(range(len(m)), m.index)
        ax.set_title(reg, loc="left", fontweight="bold")
        ax.tick_params(length=0, labelsize=8)
        for s in ax.spines.values():
            s.set_visible(False)
    cb = fig.colorbar(im, ax=axes, shrink=0.5, pad=0.02, ticks=range(8))
    cb.ax.set_yticklabels(["0", "1–2", "3–5", "6–10", "11–20", "21–40", "41–80", "81+"])
    cb.set_label("municípios com registro no mês")
    cb.outline.set_visible(False)
    fig.suptitle(titulo, x=0.01, ha="left", fontsize=12, fontweight="bold")
    _salvar(fig, nome)


def fig_mapas_estaticos(mun: gpd.GeoDataFrame, r_agua, r_seca, r_fogo):
    mun = mun[mun["cod_ibge"] != "2605459"]  # Fernando de Noronha (ilha) distorce o enquadramento
    fig, axes = plt.subplots(1, 3, figsize=(21, 6.2))
    configs = [
        (axes[0], r_agua, AZUL, "Excesso de água: anos com registro\n(inundação, enxurrada, alagamento, chuvas intensas)"),
        (axes[1], r_seca, LARANJA, "Seca e estiagem: anos com registro"),
        (axes[2], r_fogo, VIOLETA, "Incêndio florestal: anos com registro"),
    ]
    for ax, r, rampa, tit in configs:
        g = mun.merge(r[["cod_ibge", "anos_com_registro"]], on="cod_ibge", how="left")
        g["anos_com_registro"] = g["anos_com_registro"].fillna(0)
        cmap = ListedColormap(["#f4f4f4"] + rampa[:6])
        g["classe"] = np.digitize(g["anos_com_registro"], [1, 2, 4, 7, 11, 16])
        g.plot(ax=ax, column="classe", cmap=cmap, vmin=-0.5, vmax=6.5, edgecolor="white", linewidth=0.08)
        ufs = mun.dissolve("uf")
        ufs.boundary.plot(ax=ax, color="#555555", linewidth=0.5)
        ax.set_axis_off()
        ax.set_title(tit, loc="left", fontsize=11, fontweight="bold")
        sm = plt.cm.ScalarMappable(cmap=cmap, norm=plt.Normalize(-0.5, 6.5))
        cb = fig.colorbar(sm, ax=ax, shrink=0.45, orientation="horizontal", pad=0.02, ticks=range(7))
        cb.ax.set_xticklabels(["0", "1", "2–3", "4–6", "7–10", "11–15", "16+"], fontsize=8)
        cb.outline.set_visible(False)
    fig.text(0.01, 0.04, "Nº de anos distintos (1991–2025) com ao menos um registro no Atlas Digital de Desastres (MIDR).",
             fontsize=8, color=TEXTO2)
    _salvar(fig, "mapa_municipios_anos_com_registro.png")


# --------------------------------------------------------------------------- mapa interativo
def carregar_malha() -> gpd.GeoDataFrame:
    partes = []
    for uf in config.UFS:
        g = gpd.read_file(config.RAW / "ibge" / f"malha_{uf}.geojson")
        g["uf"] = uf
        partes.append(g)
    mun = pd.concat(partes, ignore_index=True)
    mun = gpd.GeoDataFrame(mun, geometry="geometry", crs=partes[0].crs)
    mun = mun.rename(columns={"codarea": "cod_ibge"})
    mun["geometry"] = mun.geometry.make_valid()  # algumas geometrias do IBGE vêm com auto-interseção
    nomes = {str(m["id"]): m["nome"] for m in json.load(open(config.RAW / "ibge" / "municipios.json", encoding="utf-8"))}
    mun["municipio"] = mun["cod_ibge"].map(nomes)
    return mun[["cod_ibge", "municipio", "uf", "geometry"]]


def mapa_interativo(mun: gpd.GeoDataFrame, r_inund, r_agua, r_seca, r_fogo):
    base = mun.copy()
    base["geometry"] = base.geometry.simplify(0.005, preserve_topology=True)
    camadas = [
        ("Inundação (cheia de rio)", r_inund, AZUL, True),
        ("Excesso de água (todos os tipos)", r_agua, AZUL, False),
        ("Seca e estiagem", r_seca, LARANJA, False),
        ("Incêndio florestal", r_fogo, VIOLETA, False),
    ]
    m = folium.Map(location=[-7, -52], zoom_start=4, tiles="cartodbpositron", control_scale=True)
    limites = [0, 1, 2, 4, 7, 11, 16, 50]
    for nome, r, rampa, mostrar in camadas:
        cols = ["cod_ibge", "anos_com_registro", "total_registros", "desabrigados_desalojados", "primeiro_ano", "ultimo_ano"]
        g = base.merge(r[cols], on="cod_ibge", how="left").fillna({"anos_com_registro": 0, "total_registros": 0,
                                                                    "desabrigados_desalojados": 0})
        g["desabrigados_desalojados"] = g["desabrigados_desalojados"].astype(int)
        g[["primeiro_ano", "ultimo_ano"]] = g[["primeiro_ano", "ultimo_ano"]].fillna(0).astype(int).astype(str).replace("0", "–")
        cores = ["#f4f4f4"] + rampa[:6]

        def estilo(f, cores=cores):
            v = f["properties"]["anos_com_registro"]
            i = int(np.searchsorted(limites, v, side="right")) - 1
            return {"fillColor": cores[min(i, len(cores) - 1)], "color": "#ffffff", "weight": 0.2, "fillOpacity": 0.85}

        folium.GeoJson(
            g, name=nome, show=mostrar, style_function=estilo,
            highlight_function=lambda f: {"weight": 2, "color": "#191919"},
            tooltip=folium.GeoJsonTooltip(
                fields=["municipio", "uf", "anos_com_registro", "total_registros", "desabrigados_desalojados",
                        "primeiro_ano", "ultimo_ano"],
                aliases=["Município", "UF", "Anos com registro", "Total de registros",
                         "Desabrigados + desalojados (soma)", "Primeiro ano", "Último ano"],
                localize=True, sticky=True),
        ).add_to(m)
    folium.LayerControl(collapsed=False).add_to(m)
    legenda = """
    <div style="position:fixed;bottom:24px;left:12px;z-index:9999;background:#fff;padding:8px 10px;
                border-radius:6px;font:12px sans-serif;color:#191919;box-shadow:0 1px 4px rgba(0,0,0,.25)">
      <b>Anos com registro (1991–2025)</b><br>
      {itens}
      <div style="color:#666;margin-top:4px">azul = excesso de água · laranja = seca · violeta = incêndio<br>Fonte: Atlas Digital de Desastres (MIDR)</div>
    </div>"""
    rot = ["0", "1", "2–3", "4–6", "7–10", "11–15", "16+"]
    itens = "".join(
        f'<span style="display:inline-block;width:12px;height:12px;background:{a};margin-right:2px"></span>'
        f'<span style="display:inline-block;width:12px;height:12px;background:{b};margin-right:2px"></span>'
        f'<span style="display:inline-block;width:12px;height:12px;background:{c};margin-right:6px"></span>{t}<br>'
        for a, b, c, t in zip(["#f4f4f4"] + AZUL[:6], ["#f4f4f4"] + LARANJA[:6], ["#f4f4f4"] + VIOLETA[:6], rot))
    m.get_root().html.add_child(folium.Element(legenda.format(itens=itens)))
    config.MAPAS.mkdir(parents=True, exist_ok=True)
    m.save(config.MAPAS / "mapa_eventos_municipios.html")
    print("  mapa: outputs/mapas/mapa_eventos_municipios.html")


def main():
    ev = pd.read_parquet(EVENTOS)
    t = tabelas(ev)
    fig_ranking(t["ranking_excesso_agua"], TIPOS_AGUA,
                "Municípios do N/NE mais atingidos por excesso de água", "ranking_excesso_agua.png")
    fig_ranking(t["ranking_inundacao"], ["Inundação"],
                "Municípios do N/NE com mais registros de INUNDAÇÃO (cheia de rio)", "ranking_inundacao.png")
    fig_ranking(t["ranking_seca_estiagem"], TIPOS_SECA,
                "Municípios do N/NE mais atingidos por seca e estiagem", "ranking_seca_estiagem.png")
    fig_ranking(t["ranking_incendio"], TIPOS_FOGO,
                "Municípios do N/NE com mais registros de INCÊNDIO FLORESTAL", "ranking_incendio.png")
    fig_sazonalidade(ev)
    fig_calendario_anos(ev, TIPOS_AGUA, AZUL, "Excesso de água: municípios com registro, por mês e ano",
                        "calendario_excesso_agua.png")
    fig_calendario_anos(ev, TIPOS_SECA, LARANJA, "Seca e estiagem: municípios com registro, por mês e ano",
                        "calendario_seca_estiagem.png")
    fig_calendario_anos(ev, TIPOS_FOGO, VIOLETA, "Incêndio florestal: municípios com registro, por mês e ano",
                        "calendario_incendio.png")
    mun = carregar_malha()
    fig_mapas_estaticos(mun, t["ranking_excesso_agua"], t["ranking_seca_estiagem"], t["ranking_incendio"])
    mapa_interativo(mun, t["ranking_inundacao"], t["ranking_excesso_agua"], t["ranking_seca_estiagem"], t["ranking_incendio"])


if __name__ == "__main__":
    main()
