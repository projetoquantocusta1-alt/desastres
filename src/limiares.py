"""Teste de limiares: chuva e temperatura separam os dias de desastre dos dias normais?

Ideia: para cada desastre registrado, olhar a chuva e a temperatura no município naquele dia
(e nos dias/meses anteriores) e comparar com os dias "normais" do MESMO município no MESMO mês
do ano, em outros anos. Comparar no mesmo mês evita uma conclusão falsa do tipo "alagamento
acontece quando chove" só porque ambos acontecem na estação chuvosa.

Entradas : data/raw/noaa_cpc/{precip,tmax,tmin}.AAAA.nc  (src.download_clima)
           data/processed/eventos_n_ne.parquet            (src.eventos)
           data/processed/focos_mun_dia.parquet           (src.queimadas)
Saídas   : outputs/tabelas/limiares_*.csv, outputs/figuras/limiares_*.png

Medida de separação — AUC ("nota de separação"):
    sorteie um dia de desastre e um dia normal. AUC é a chance de o dia de desastre ter o valor
    mais "extremo" (mais chuva, mais calor...). 0,5 = moeda (não separa nada); 0,7 = separa
    razoavelmente; 0,8+ = separa bem; 1,0 = separa perfeitamente.
"""
import numpy as np
import pandas as pd
import xarray as xr
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from sklearn.metrics import roc_auc_score

from src import config
from src.analise_eventos import AZUL, GRADE, TEXTO, TEXTO2, _salvar, carregar_malha
from src.eventos import SAIDA as EVENTOS
from src.queimadas import SAIDA_DIA as FOCOS_DIA

CPC = config.RAW / "noaa_cpc"
MESES_PT = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]

VARS_DIA = {  # nome -> (rótulo, direção esperada: +1 = maior no desastre, -1 = menor)
    "chuva_dia": "Chuva no dia (mm)",
    "chuva_3d": "Chuva acumulada 3 dias (mm)",
    "chuva_7d": "Chuva acumulada 7 dias (mm)",
    "chuva_30d": "Chuva acumulada 30 dias (mm)",
    "chuva_90d": "Chuva acumulada 90 dias (mm)",
    "dias_sem_chuva": "Dias seguidos sem chuva (< 1 mm)",
    "tmax": "Temperatura máxima (°C)",
    "tmax_anom": "Temp. máxima acima do normal do mês (°C)",
    "tmin": "Temperatura mínima (°C)",
    "amplitude": "Amplitude térmica: máx − mín (°C)",
}
VARS_MES = {
    "chuva_1m_pct": "Chuva do mês (percentil)",
    "chuva_3m_pct": "Chuva de 3 meses (percentil)",
    "chuva_6m_pct": "Chuva de 6 meses (percentil)",
    "chuva_12m_pct": "Chuva de 12 meses (percentil)",
    "tmax_3m_anom": "Temp. máxima de 3 meses acima do normal (°C)",
}
TIPOS_DIA = ["Alagamento", "Enxurrada", "Chuvas intensas", "Inundação"]
FOLGA_DIAS = 10  # dias "normais" não podem estar a menos de 10 dias de um evento do mesmo tipo


# ----------------------------------------------------------------------------- grade -> município
def carregar_grade():
    def abrir(var):
        arqs = sorted(CPC.glob(f"{var}.*.nc"))
        partes = []
        for a in arqs:
            with xr.open_dataset(a) as d:
                partes.append(d[var].load())
        return xr.concat(partes, dim="time").sortby("time")
    p, tx, tn = abrir("precip"), abrir("tmax"), abrir("tmin")
    tx, tn = tx.reindex_like(p), tn.reindex_like(p)
    return p, tx, tn


def celula_por_municipio(p: xr.DataArray, tx: xr.DataArray) -> pd.DataFrame:
    """Para cada município, a célula de 0,5° mais próxima de um ponto dentro dele que tenha dados
    de chuva e temperatura (células no mar ou na borda ficam sem dado)."""
    mun = carregar_malha()
    pts = mun.geometry.representative_point()
    valido = (p.notnull().mean("time") > 0.9) & (tx.notnull().mean("time") > 0.9)
    ii, jj = np.where(valido.values)
    lat_v, lon_v = p.lat.values[ii], p.lon.values[jj] - 360
    out = []
    for cod, pt in zip(mun["cod_ibge"], pts):
        d = (lat_v - pt.y) ** 2 + ((lon_v - pt.x) * np.cos(np.radians(pt.y))) ** 2
        k = int(np.argmin(d))
        out.append((cod, ii[k], jj[k], float(np.sqrt(d[k]) * 111)))
    cel = pd.DataFrame(out, columns=["cod_ibge", "i", "j", "dist_km"])
    cel["celula"] = cel["i"] * len(p.lon) + cel["j"]
    return cel


# ----------------------------------------------------------------------------- variáveis diárias
def _rolling_sum(a: np.ndarray, n: int) -> np.ndarray:
    c = np.cumsum(np.nan_to_num(a), axis=0)
    out = c.copy()
    out[n:] = c[n:] - c[:-n]
    out[: n - 1] = np.nan
    return out


def variaveis_diarias(p, tx, tn, celulas: np.ndarray) -> tuple[pd.DatetimeIndex, dict[str, np.ndarray]]:
    """Retorna as variáveis como matrizes (dias × células usadas)."""
    nlon = len(p.lon)
    i, j = celulas // nlon, celulas % nlon
    P = p.values[:, i, j].astype("float32")
    TX = tx.values[:, i, j].astype("float32")
    TN = tn.values[:, i, j].astype("float32")
    datas = pd.DatetimeIndex(p.time.values)
    seco = np.zeros_like(P)
    cont = np.zeros(P.shape[1], dtype="float32")
    for t in range(P.shape[0]):
        cont = np.where(P[t] < 1, cont + 1, 0)
        seco[t] = cont
    mes = datas.month.values
    clim = np.stack([np.nanmean(TX[mes == m], axis=0) for m in range(1, 13)])  # 12 × células
    v = {
        "chuva_dia": P, "chuva_3d": _rolling_sum(P, 3), "chuva_7d": _rolling_sum(P, 7),
        "chuva_30d": _rolling_sum(P, 30), "chuva_90d": _rolling_sum(P, 90),
        "dias_sem_chuva": seco, "tmax": TX, "tmax_anom": TX - clim[mes - 1], "tmin": TN,
        "amplitude": TX - TN,
    }
    return datas, v


# ----------------------------------------------------------------------------- medida de separação
def auc_por_mes(valores: np.ndarray, rotulo: np.ndarray, mes: np.ndarray) -> float:
    """AUC calculada dentro de cada mês do ano e depois combinada (peso = nº de eventos do mês).
    Assim, comparamos dias de desastre só com dias normais do mesmo mês."""
    soma, peso = 0.0, 0
    for m in range(1, 13):
        s = (mes == m) & ~np.isnan(valores)
        y = rotulo[s]
        n1 = int(y.sum())
        if n1 < 5 or n1 == len(y):
            continue
        soma += roc_auc_score(y, valores[s]) * n1
        peso += n1
    return soma / peso if peso else np.nan


def limiar_tabela(valores, rotulo, nome, tipo, fracoes=(0.9, 0.75, 0.5, 0.25)):
    """Para cada limiar (valor superado por 90/75/50/25% dos eventos), quantos dias normais também
    o superam = com que frequência o alerta dispararia sem desastre."""
    ok = ~np.isnan(valores)
    ev, nor = valores[ok & (rotulo == 1)], valores[ok & (rotulo == 0)]
    linhas = []
    for f in fracoes:
        lim = np.quantile(ev, 1 - f)
        taxa_normal = (nor >= lim).mean()
        linhas.append({"tipo": tipo, "variavel": nome, "limiar": round(float(lim), 1),
                       "eventos_capturados_pct": round(f * 100),
                       "dias_normais_acima_pct": round(taxa_normal * 100, 1),
                       "vezes_mais_provavel": round(f / taxa_normal, 1) if taxa_normal > 0 else np.inf})
    return linhas


def avaliar(v: dict, rotulo: np.ndarray, mes: np.ndarray, tipo: str, rotulos_vars: dict) -> tuple[list, list]:
    res, lim = [], []
    for nome in rotulos_vars:
        x = v[nome]
        auc = auc_por_mes(x, rotulo, mes)
        direcao = 1 if auc >= 0.5 else -1
        ok = ~np.isnan(x)
        res.append({
            "tipo": tipo, "variavel": nome, "descricao": rotulos_vars[nome],
            "n_eventos": int(rotulo[ok].sum()), "n_normais": int((rotulo[ok] == 0).sum()),
            "mediana_evento": round(float(np.nanmedian(x[rotulo == 1])), 1),
            "mediana_normal": round(float(np.nanmedian(x[rotulo == 0])), 1),
            "auc": round(auc, 3), "separacao": round(max(auc, 1 - auc), 3),
            "direcao": "maior no evento" if direcao > 0 else "menor no evento",
        })
        if direcao > 0:
            lim += limiar_tabela(x, rotulo, nome, tipo)
        else:  # para variáveis em que o evento tem valor MENOR, invertemos o sinal
            for l in limiar_tabela(-x, rotulo, nome, tipo):
                l["limiar"] = -l["limiar"]
                l["variavel"] = nome + " (abaixo de)"
                lim.append(l)
    return res, lim


# ----------------------------------------------------------------------------- montagem das amostras
def amostra_atlas(ev, tipo, datas, v, col_de):
    """Eventos do tipo + dias normais (mesmo município, mesmo mês, longe de qualquer evento do tipo)."""
    e = ev[(ev["tipo"] == tipo) & ev["data_evento"].between(datas[90], datas[-1])]
    e = e[e["cod_ibge"].isin(col_de)]
    idx_data = pd.Series(np.arange(len(datas)), index=datas)
    linhas_t, linhas_c, rot = [], [], []
    mes_d = datas.month.values
    for cod, g in e.groupby("cod_ibge"):
        c = col_de[cod]
        t_ev = idx_data.reindex(g["data_evento"].dt.normalize()).dropna().astype(int).values
        if len(t_ev) == 0:
            continue
        perto = np.zeros(len(datas), bool)
        for t in t_ev:
            perto[max(0, t - FOLGA_DIAS): t + FOLGA_DIAS + 1] = True
        meses_ev = np.unique(mes_d[t_ev])
        t_nor = np.where(~perto & np.isin(mes_d, meses_ev))[0]
        t_nor = t_nor[t_nor >= 90]
        for ts, r in ((t_ev, 1), (t_nor, 0)):
            linhas_t.append(ts)
            linhas_c.append(np.full(len(ts), c))
            rot.append(np.full(len(ts), r, dtype=np.int8))
    T, C, R = np.concatenate(linhas_t), np.concatenate(linhas_c), np.concatenate(rot)
    vals = {k: a[T, C] for k, a in v.items()}
    return vals, R, mes_d[T]


def amostra_fogo(focos, datas, v, col_de, minimo_focos=1, n_normais_max=4_000_000, semente=0):
    """Dias com foco (≥ minimo_focos) × dias sem foco, mesmo município (2003–2025)."""
    f = focos[focos["cod_ibge"].isin(col_de) & (focos["focos"] >= minimo_focos)]
    idx_data = pd.Series(np.arange(len(datas)), index=datas)
    t_ev = idx_data.reindex(f["data"]).values
    ok = ~np.isnan(t_ev)
    T_ev = t_ev[ok].astype(int)
    C_ev = f["cod_ibge"].map(col_de).values[ok].astype(int)
    # dias normais: sorteio de (município, dia) de 2003–2025 que não tiveram foco nenhum
    rng = np.random.default_rng(semente)
    t0 = int(idx_data[pd.Timestamp("2003-01-01")])
    cods = np.array(list(col_de.keys()))
    n = n_normais_max
    T_n = rng.integers(t0, len(datas), n)
    cod_n = cods[rng.integers(0, len(cods), n)]
    com_foco = set(zip(focos["cod_ibge"], idx_data.reindex(focos["data"]).fillna(-1).astype(int)))
    livre = np.array([(c, t) not in com_foco for c, t in zip(cod_n, T_n)])
    T_n, C_n = T_n[livre], np.array([col_de[c] for c in cod_n[livre]])
    T = np.concatenate([T_ev, T_n]); C = np.concatenate([C_ev, C_n])
    R = np.concatenate([np.ones(len(T_ev), np.int8), np.zeros(len(T_n), np.int8)])
    vals = {k: a[T, C] for k, a in v.items()}
    return vals, R, datas.month.values[T]


# ----------------------------------------------------------------------------- seca (mensal)
def variaveis_mensais(p, tx, celulas):
    nlon = len(p.lon)
    i, j = celulas // nlon, celulas % nlon
    Pm = p.isel().resample(time="MS").sum(min_count=20).values[:, i, j]
    TXm = tx.resample(time="MS").mean().values[:, i, j]
    meses = pd.DatetimeIndex(p.resample(time="MS").sum().time.values)
    mes = meses.month.values
    v = {}
    for k in (1, 3, 6, 12):
        s = pd.DataFrame(Pm).rolling(k, min_periods=k).sum().values
        pct = np.full_like(s, np.nan)
        for m in range(1, 13):  # percentil dentro do mesmo mês do calendário, por célula
            sel = mes == m
            pct[sel] = pd.DataFrame(s[sel]).rank(pct=True).values * 100
        v[f"chuva_{k}m_pct"] = pct
    clim = np.stack([np.nanmean(TXm[mes == m], axis=0) for m in range(1, 13)])
    v["tmax_3m_anom"] = pd.DataFrame(TXm - clim[mes - 1]).rolling(3, min_periods=3).mean().values
    return meses, v


def amostra_seca(ev, meses, v, col_de):
    e = ev[ev["grupo"] == "Falta de água"].copy()
    e["mes_ini"] = e["data_evento"].dt.to_period("M").dt.to_timestamp()
    e = e[e["cod_ibge"].isin(col_de) & e["mes_ini"].between(meses[12], meses[-1])]
    idx = pd.Series(np.arange(len(meses)), index=meses)
    mes_d = meses.month.values
    Ts, Cs, Rs = [], [], []
    for cod, g in e.groupby("cod_ibge"):
        t_ev = np.unique(idx.reindex(g["mes_ini"]).values.astype(int))
        perto = np.zeros(len(meses), bool)
        for t in t_ev:
            perto[max(0, t - 6): t + 7] = True  # 6 meses de folga (secas duram e são renovadas)
        t_nor = np.where(~perto & np.isin(mes_d, np.unique(mes_d[t_ev])))[0]
        t_nor = t_nor[t_nor >= 12]
        for ts, r in ((t_ev, 1), (t_nor, 0)):
            Ts.append(ts); Cs.append(np.full(len(ts), col_de[cod])); Rs.append(np.full(len(ts), r, np.int8))
    T, C, R = np.concatenate(Ts), np.concatenate(Cs), np.concatenate(Rs)
    return {k: a[T, C] for k, a in v.items()}, R, mes_d[T]


# ----------------------------------------------------------------------------- figuras
def fig_resumo(res: pd.DataFrame):
    ordem_tipos = TIPOS_DIA + ["Queimada (focos INPE)", "Seca e estiagem"]
    vars_ = list(VARS_DIA) + list(VARS_MES)
    rot_vars = {**VARS_DIA, **VARS_MES}
    m = res.pivot_table(index="tipo", columns="variavel", values="auc").reindex(index=ordem_tipos, columns=vars_)
    sep = (m - 0.5).abs() * 2 + 0.5  # mesma escala da "separação" (0,5 a 1)
    sep = m.where(m >= 0.5, 1 - m)
    cmap = ListedColormap(["#f4f4f4", AZUL[0], AZUL[1], AZUL[2], AZUL[3], AZUL[5]])
    classes = np.digitize(sep.values, [0.55, 0.6, 0.65, 0.7, 0.8])
    classes = np.where(np.isnan(sep.values), -1, classes)
    fig, ax = plt.subplots(figsize=(14, 4.8))
    ax.imshow(np.ma.masked_less(classes, 0), cmap=cmap, vmin=-0.5, vmax=5.5, aspect="auto")
    for i in range(m.shape[0]):
        for j in range(m.shape[1]):
            a = m.iat[i, j]
            if np.isnan(a):
                ax.text(j, i, "–", ha="center", va="center", color=TEXTO2, fontsize=8)
                continue
            seta = "↑" if a >= 0.5 else "↓"
            s = max(a, 1 - a)
            ax.text(j, i, f"{s:.2f}{seta}", ha="center", va="center", fontsize=8,
                    color="white" if s >= 0.7 else TEXTO)
    ax.set_xticks(range(len(vars_)), [rot_vars[v] for v in vars_], rotation=35, ha="right", fontsize=8.5)
    n = res.groupby("tipo")["n_eventos"].max()
    ax.set_yticks(range(len(ordem_tipos)), [f"{t}  (n={n.get(t, 0):,})".replace(",", ".") for t in ordem_tipos])
    ax.axvline(len(VARS_DIA) - 0.5, color="white", lw=3)
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title("Chuva e temperatura separam os dias de desastre dos dias normais do mesmo mês?",
                 loc="left", fontweight="bold")
    fig.text(0.01, -0.40,
             "Nota de separação (AUC): 0,50 = não separa (cara ou coroa) · 0,60 = fraco · 0,70 = razoável · 0,80+ = bom.  "
             "↑ = valor maior no desastre; ↓ = menor.\nVariáveis diárias à esquerda da linha branca; mensais (só para seca) à direita. "
             "Dados: NOAA CPC (grade 0,5°), Atlas Digital de Desastres, INPE.", fontsize=7.5, color=TEXTO2)
    _salvar(fig, "limiares_resumo.png")


def fig_distribuicoes(amostras: dict, melhores: pd.DataFrame):
    tipos = list(amostras)
    ncol = 3
    nlin = int(np.ceil(len(tipos) / ncol))
    fig, axes = plt.subplots(nlin, ncol, figsize=(14, 4 * nlin))
    for ax, tipo in zip(axes.flat, tipos):
        vals, R = amostras[tipo]
        linha = melhores.loc[tipo]
        x = vals[linha["variavel"]]
        ok = ~np.isnan(x)
        ev, nor = x[ok & (R == 1)], x[ok & (R == 0)]
        lo, hi = np.nanquantile(np.concatenate([ev, nor]), [0.005, 0.995])
        bins = np.linspace(lo, hi, 40)
        ax.hist(nor, bins=bins, density=True, histtype="step", lw=2, color="#257de0", label="dias normais (mesmo mês)")
        ax.hist(ev, bins=bins, density=True, histtype="step", lw=2, color="#f47230", label="dias com desastre")
        ax.set_title(f"{tipo}\n{linha['descricao']}  ·  separação {linha['separacao']:.2f}", loc="left",
                     fontsize=10, fontweight="bold")
        ax.set_yticks([])
        ax.spines["left"].set_visible(False)
        ax.grid(axis="x", color=GRADE, lw=0.6)
    for ax in list(axes.flat)[len(tipos):]:
        ax.set_visible(False)
    axes.flat[0].legend(frameon=False, fontsize=8.5, loc="upper right")
    fig.suptitle("A variável que mais separa, em cada tipo de desastre", x=0.01, ha="left", fontsize=12,
                 fontweight="bold")
    fig.text(0.01, -0.01, "Curvas de frequência: quanto menos as duas curvas se sobrepõem, melhor a variável serve de alerta.",
             fontsize=7.5, color=TEXTO2)
    fig.tight_layout()
    _salvar(fig, "limiares_distribuicoes.png")


# ----------------------------------------------------------------------------- principal
def main():
    print("Carregando grades da NOAA...")
    p, tx, tn = carregar_grade()
    cel = celula_por_municipio(p, tx)
    cel.to_csv(config.TABELAS / "limiares_celula_municipio.csv", index=False)
    print(f"  municípios: {len(cel)}; distância mediana até a célula: {cel['dist_km'].median():.0f} km")
    usadas, inv = np.unique(cel["celula"].values, return_inverse=True)
    col_de = dict(zip(cel["cod_ibge"], inv))  # município -> coluna da matriz

    datas, v = variaveis_diarias(p, tx, tn, usadas)
    ev = pd.read_parquet(EVENTOS)
    res, lims, amostras = [], [], {}

    for tipo in TIPOS_DIA:
        vals, R, mes = amostra_atlas(ev, tipo, datas, v, col_de)
        r, l = avaliar(vals, R, mes, tipo, VARS_DIA)
        res += r; lims += l; amostras[tipo] = (vals, R)
        print(f"  {tipo}: {int(R.sum())} eventos × {int((R == 0).sum()):,} dias normais")

    focos = pd.read_parquet(FOCOS_DIA)
    tipo = "Queimada (focos INPE)"
    vals, R, mes = amostra_fogo(focos, datas, v, col_de)
    r, l = avaliar(vals, R, mes, tipo, VARS_DIA)
    res += r; lims += l; amostras[tipo] = (vals, R)
    print(f"  {tipo}: {int(R.sum()):,} dias com foco × {int((R == 0).sum()):,} dias sem foco (amostra)")

    meses, vm = variaveis_mensais(p, tx, usadas)
    tipo = "Seca e estiagem"
    vals, R, mes = amostra_seca(ev, meses, vm, col_de)
    r, l = avaliar(vals, R, mes, tipo, VARS_MES)
    res += r; lims += l; amostras[tipo] = (vals, R)
    print(f"  {tipo}: {int(R.sum())} meses com decreto × {int((R == 0).sum()):,} meses normais")

    res = pd.DataFrame(res)
    res.to_csv(config.TABELAS / "limiares_resumo.csv", index=False)
    lims = pd.DataFrame(lims)
    lims.to_csv(config.TABELAS / "limiares_alerta.csv", index=False)
    melhores = res.loc[res.groupby("tipo")["separacao"].idxmax()].set_index("tipo")
    melhores.to_csv(config.TABELAS / "limiares_melhor_variavel.csv")
    print(melhores[["descricao", "separacao", "direcao", "mediana_evento", "mediana_normal"]].to_string())
    fig_resumo(res)
    fig_distribuicoes(amostras, melhores)


if __name__ == "__main__":
    main()
