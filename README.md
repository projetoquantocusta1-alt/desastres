# Desastres hidrológicos no Norte e Nordeste: mapeamento histórico e previsão

Projeto para entender, com dados históricos, onde e quando ocorrem cheias, inundações,
enxurradas, secas e estiagens nos 16 estados do Norte e do Nordeste, e depois construir
um sistema de previsão do nível dos rios nas cidades mais afetadas.

**Escopo:** AC, AM, AP, PA, RO, RR, TO (Norte) · AL, BA, CE, MA, PB, PE, PI, RN, SE (Nordeste)

## Status das etapas

| Etapa | Descrição | Status |
|---|---|---|
| 1 | Estrutura do projeto e downloads por script | ✅ concluída |
| 2 | Inventário de eventos: ranking, sazonalidade e mapa | ✅ concluída |
| 2b | Queimadas: focos de satélite do INPE por município | ✅ concluída |
| 3 | Rede hidrográfica (BHO) dos ~20 municípios mais afetados | ⏳ |
| 4 | Estações da ANA por bacia (período de dados, % de falhas) | ⏳ |
| 5 | Análise exploratória em bacias piloto (defasagem rio acima → cidade) | ⏳ |
| 6 | Modelo baseline (regressão / gradient boosting) | ⏳ |
| 7 | Validação temporal e taxa de acerto dos alertas | ⏳ |

## Como reproduzir

Requer Python 3.11+.

```bash
pip install -r requirements.txt
python -m src.download          # Atlas (~86 MB), malhas IBGE (~5 MB), focos INPE (~130 MB), ONI
python -m src.eventos           # limpa e classifica os eventos -> data/processed/
python -m src.analise_eventos   # tabelas, figuras e mapa -> outputs/
python -m src.queimadas         # focos de queimada por município -> data/processed/ e outputs/
```

`data/raw` e `data/processed` não são versionados: os scripts recriam tudo. Cada download
fica registrado em `data/raw/downloads_log.csv`, com URL, data e hora (UTC), tamanho e hash SHA-256.

## Estrutura

```
data/raw/         dados brutos, como baixados (não versionado)
data/processed/   dados limpos (não versionado)
notebooks/        explorações
src/              código: config.py, download.py, eventos.py, analise_eventos.py, queimadas.py
outputs/          tabelas (csv), figuras (png) e mapas interativos (html)
```

## Fontes de dados

| Fonte | Uso | Acesso (testado em 01/12/2026) |
|---|---|---|
| [Atlas Digital de Desastres no Brasil](https://atlasdigital.mdr.gov.br/paginas/downloads.xhtml) (MIDR), base 1991–2025 v1.1, publicada em 06/08/2026 | eventos por município (etapa 2) | ✅ CSV direto, sem cadastro |
| S2iD (MIDR) | decretos de emergência e calamidade | ❌ o servidor recusa o acesso a partir do ambiente de nuvem usado (HTTP 403). Não faz falta: o Atlas é montado a partir dos registros do S2iD e traz o protocolo S2iD de cada um |
| [IBGE – API de malhas v3](https://servicodados.ibge.gov.br/api/docs/malhas?versao=3) e de localidades | limites e nomes dos municípios | ✅ |
| ANA – HidroWeb (serviço `telemetriaws1.ana.gov.br/ServiceANA.asmx`) | séries diárias de cota, vazão e chuva, inventário de estações (etapas 4 e 5) | ✅ testado sem cadastro. A API nova (HidroWebService) exige cadastro |
| ANA – Base Hidrográfica Ottocodificada (BHO) | rede de rios e bacias (etapa 3) | ✅ catálogo acessível. O tamanho será avaliado antes de baixar |
| CHIRPS (UCSB) | chuva em grade para preencher lacunas | ✅ servidor acessível |
| NOAA CPC – [índice ONI](https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt) | anos de El Niño e La Niña | ✅ (baixado de novo a cada execução, pois é atualizado todo mês) |
| [INPE – BDQueimadas](https://dataserver-coids.inpe.br/queimadas/queimadas/focos/csv/anual/Brasil_sat_ref/), focos anuais do satélite de referência, 2003–2025 | queimadas por município | ✅ CSV compactado por ano, sem cadastro |
| INMET – BDMEP | estações meteorológicas | ⚠️ sem resposta (a conexão expira). Alternativa: pluviômetros da ANA (rede mais densa) e CHIRPS |
| ERA5 (Copernicus) | reanálise climática | exige chave gratuita. Só será usado se necessário |

## Etapa 2: inventário de eventos

### Como os eventos são classificados

O Atlas usa a **COBRADE** (Classificação e Codificação Brasileira de Desastres). Não existe
um código "cheia": o que a população chama de cheia do rio é registrado como **Inundação**.

| COBRADE | Tipo | O que é | Relevância para a previsão por rio |
|---|---|---|---|
| 12100 | Inundação | o rio transborda **gradualmente**, ao longo de dias ou semanas | **alta**: é o alvo principal |
| 12200 | Enxurrada | subida **brusca**, poucas horas após chuva forte | baixa (pouco tempo de antecedência) |
| 12300 | Alagamento | água acumulada nas ruas por falha de drenagem | baixa (não depende do rio) |
| 13214 | Chuvas intensas | o decreto cita a chuva sem dizer o tipo de inundação | média: no N/NE costuma ser cheia na prática |
| 14110 | Estiagem | falta de chuva temporária | (seca) |
| 14120 | Seca | estiagem prolongada e grave | (seca) |
| 14131 | Incêndio em área protegida | incêndio florestal em parques, APAs e APPs | (fogo) |
| 14132 | Incêndio em outras áreas | incêndio florestal fora de áreas protegidas, com impacto na qualidade do ar | (fogo) |

Os quatro primeiros tipos formam o grupo "Excesso de água", os dois seguintes, o grupo "Falta de água", e os incêndios, o grupo "Fogo".

### Números gerais (1991–2025, N/NE)

- 30.715 registros: **7.608 de excesso de água**, **22.047 de seca ou estiagem** e **1.060 de incêndio florestal**.
- Foram removidas 4 duplicatas exatas (mesmo município, tipo e data).

### Resultados

| Arquivo | Conteúdo |
|---|---|
| `outputs/tabelas/ranking_inundacao.csv` | ranking dos municípios por registros de inundação |
| `outputs/tabelas/ranking_excesso_agua.csv` | ranking dos municípios pelos 4 tipos de excesso de água |
| `outputs/tabelas/ranking_seca_estiagem.csv` | ranking dos municípios por seca e estiagem |
| `outputs/tabelas/ranking_incendio.csv` | ranking dos municípios por incêndio florestal |
| `outputs/tabelas/calendario_uf_tipo_mes.csv` | contagem de registros por UF × tipo × mês |
| `outputs/tabelas/resumo_uf.csv`, `eventos_por_ano.csv` | totais por UF e por ano |
| `outputs/figuras/ranking_*.png` | os 25 municípios com mais registros |
| `outputs/figuras/sazonalidade_regiao_tipo.png` | mês de início dos eventos (% por tipo) |
| `outputs/figuras/calendario_*.png` | mapa de calor ano × mês |
| `outputs/figuras/mapa_municipios_anos_com_registro.png` | mapa coroplético estático |
| `outputs/mapas/mapa_eventos_municipios.html` | mapa interativo com camadas e dados ao passar o mouse (abrir no navegador) |

Os rankings têm duas medidas: **total de registros** e **anos distintos com registro**.
A segunda é mais robusta, porque uma mesma seca longa pode gerar vários decretos (renovações).

### Limitações dos dados de eventos

1. **Subnotificação, sobretudo antes de ~2003.** Os registros de excesso de água sobem de
   cerca de 67 por ano (1991–2002) para cerca de 313 por ano (2013–2025). Parte desse aumento é
   mudança na forma de registrar (o S2iD começou em 2012), não aumento real dos desastres.
   Comparações de tendência ao longo do tempo devem ser feitas com cuidado.
2. **Registro depende do município.** Só aparece no Atlas o evento que gerou registro ou decreto.
   Capitais com mais estrutura às vezes registram menos: **Teresina tem só 3 registros de
   inundação (2007–2009)**, embora o Parnaíba cause cheias na cidade com frequência.
3. **A data é a informada pelo município** (início do desastre). Ela pode diferir alguns dias
   do pico do rio, e há casos de registro feito meses depois.
4. **Os tipos são preenchidos manualmente** (por exemplo, a mesma cheia pode estar registrada como
   "Inundação" num município e como "Chuvas intensas" no vizinho).
5. **Incêndios estão muito sub-registrados no Atlas.** Quase todos os registros são de 2019
   em diante, e poucos municípios concentram muitos registros (Uruburetama (CE) tem 53 em 4 anos,
   provavelmente um registro por foco ou por localidade). Grandes temporadas de fogo, como a da
   Amazônia em 2024, aparecem em poucos municípios. Para medir a ocorrência real de fogo, a fonte
   adequada é o **BDQueimadas do INPE** (focos de calor por satélite, desde 1998), que ainda não foi
   integrado.
6. **Os valores de danos** (desabrigados, prejuízos) são autodeclarados e incompletos.
   O Atlas mantém um log de correções (`2026.08-logs-correcoes.xlsx`).

## Etapa 2b: queimadas (INPE)

O Atlas registra poucos incêndios (veja a limitação 5 acima). Por isso, o fogo é medido com os
**focos de calor do INPE**: pontos de ~1 km em que o satélite detectou fogo ativo.

- **Satélite de referência:** usamos só os focos do satélite de referência (AQUA, passagem da tarde),
  que é sempre o mesmo. Assim a série é comparável entre anos. O número absoluto é menor que o total
  de queimadas: serve para comparar anos, meses e municípios, não para contar incêndios.
- **Ligação ao município:** cada foco é ligado ao município pelas **coordenadas** (junção espacial com a
  malha do IBGE), e não pelo nome. Cerca de 10 a 30 focos por ano caem fora dos polígonos
  (no mar ou na borda) e são descartados.
- **Densidade:** municípios grandes têm mais focos só por serem grandes. Por isso a tabela e o mapa
  também trazem **focos por 100 km² por ano**.

| Arquivo | Conteúdo |
|---|---|
| `outputs/tabelas/focos_ranking_municipios.csv` | focos por município: total, média anual, densidade, ano de pico |
| `outputs/tabelas/focos_uf_ano.csv`, `focos_uf_mes.csv` | focos por UF e ano, e por UF e mês |
| `outputs/tabelas/focos_vs_oni_ano.csv` | focos por ano × índice ONI |
| `outputs/figuras/focos_serie_anual_vs_atlas.png` | focos por ano comparados com os registros do Atlas |
| `outputs/figuras/focos_sazonalidade_uf.png` | mês das queimadas em cada UF |
| `outputs/figuras/focos_ranking_municipios.png` | os 25 municípios com mais focos |
| `outputs/figuras/focos_mapa_densidade.png` | mapa de focos por 100 km² por ano |
| `outputs/figuras/focos_vs_el_nino.png` | focos por ano × El Niño/La Niña |
| `outputs/mapas/mapa_queimadas.html` | mapa interativo (abrir no navegador) |

**Primeiras observações**
- **No Norte, o fogo caiu muito desde o pico de 2003–2007** (de 120 a 165 mil focos por ano para 50 a 100 mil),
  junto com a queda do desmatamento. Houve uma volta forte em 2024 (126 mil) e uma queda brusca em 2025 (41 mil).
- **A temporada é bem definida:** agosto a outubro no AC, AM, RO, PA e TO; outubro a dezembro no
  CE, PB, PE e RN; e de dezembro a março em RR, SE e AL, por causa do regime de chuvas diferente.
- **El Niño explica pouco** do total anual (Spearman +0,33 no Norte e +0,07 no Nordeste, com 23 anos).
  Os grandes anos de fogo (2005, 2010) foram secas causadas pelo aquecimento do **Atlântico Norte**,
  não do Pacífico, e o desmatamento pesa tanto quanto o clima. Um índice do Atlântico (por exemplo, o AMO
  ou o gradiente de temperatura do Atlântico tropical) pode ser testado depois.
- **Os registros de seca do Atlas não servem como medida de clima** para esse cruzamento: no Norte
  quase não há registro de seca antes de 2023, e no Nordeste o número de registros cresce por causa da notificação.

**Limitações:** nuvens e fumaça escondem focos; fogo rasteiro, rápido ou sob a copa das árvores pode
não ser detectado; e um mesmo incêndio grande gera muitos focos.
