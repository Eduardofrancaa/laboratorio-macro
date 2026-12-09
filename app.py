import html
import json
import re
import unicodedata
from datetime import date, timedelta
from urllib.request import Request, urlopen

import altair as alt
import pandas as pd
import streamlit as st
import yfinance as yf
from google import genai
from google.genai import types

DOLAR = "Dólar comercial (R$)"
ANUAL = "IPCA anual (%)"
OPCOES = ["IPCA mensal (%)", ANUAL, "Meta Selic (% ao ano)", DOLAR]
CODIGOS = {"IPCA mensal (%)": 433, "Meta Selic (% ao ano)": 432}


def consultar_bc(codigo, inicio, fim):
    url = (
        f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json"
        f"&dataInicial={inicio:%d/%m/%Y}&dataFinal={fim:%d/%m/%Y}"
    )
    dados = pd.read_json(url)
    dados["data"] = pd.to_datetime(dados["data"], format="%d/%m/%Y")
    return dados


@st.cache_data(ttl=3600)
def buscar_serie(codigo, anos=1):
    hoje = date.today()
    return consultar_bc(codigo, hoje - timedelta(days=365 * anos), hoje)


# Início do histórico completo. O IPCA começa em 1995 para a hiperinflação não achatar o gráfico
INICIOS = {433: date(1995, 1, 1), 432: date(1999, 3, 5)}


@st.cache_data(ttl=3600)
def serie_completa(codigo):
    hoje = date.today()
    inicio = INICIOS[codigo]
    partes = []
    while inicio <= hoje:
        fim = min(date(inicio.year + 9, 12, 31), hoje)
        partes.append(consultar_bc(codigo, inicio, fim))
        inicio = date(fim.year + 1, 1, 1)
    return pd.concat(partes).drop_duplicates("data").sort_values("data")


@st.cache_data(ttl=3600)
def historico_selic():
    hoje = date.today()
    dados = consultar_bc(432, date(hoje.year - 5, 1, 1), hoje)
    return dados.groupby(dados["data"].dt.year)["valor"].last().to_dict()


@st.cache_data(ttl=900)
def historico_dolar():
    historico = yf.Ticker("BRL=X").history(period="max")
    if historico.empty:
        raise ValueError("o Yahoo Finance não retornou dados")
    dados = pd.DataFrame(
        {"data": historico.index.tz_localize(None).normalize(), "valor": historico["Close"].values}
    )
    # O Yahoo usa o horário de Londres: a cotação mais recente pode vir com a data de amanhã
    hoje_brasil = pd.Timestamp.now(tz="America/Sao_Paulo").tz_localize(None).normalize()
    dados.loc[dados["data"] > hoje_brasil, "data"] = hoje_brasil
    return dados.dropna().drop_duplicates("data", keep="last").sort_values("data")


def consultar_copom(caminho):
    pedido = Request(
        f"https://www.bcb.gov.br/api/servico/sitebcb/copom/{caminho}",
        headers={"User-Agent": "laboratorio-macro"},
    )
    with urlopen(pedido, timeout=20) as retorno:
        return json.load(retorno)["conteudo"]


@st.cache_data(ttl=3600)
def ultima_ata():
    # Pega a reunião mais recente e separa o texto da ata em trechos
    reunioes = consultar_copom("atas?quantidade=5")
    numero = max(reuniao["nroReuniao"] for reuniao in reunioes)
    texto = consultar_copom(f"atas_detalhes?nro_reuniao={numero}")[0]["textoAta"]
    texto = re.sub(r"(?i)</p>|</div>|</li>|<br\s*/?>", "\n", texto)
    texto = html.unescape(re.sub(r"<[^>]+>", " ", texto))
    trechos = [" ".join(linha.split()) for linha in texto.split("\n")]
    trechos = [trecho for trecho in trechos if len(trecho) > 80]
    if not trechos:
        raise ValueError("a ata veio sem texto")
    return numero, trechos


def palavras(texto):
    sem_acento = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return set(re.findall(r"[a-z]{4,}", sem_acento))


def buscar_trechos(pergunta, trechos, quantidade=5):
    # Busca simples: pontua cada trecho pelas palavras em comum com a pergunta
    procuradas = palavras(pergunta + " decisao juros inflacao")
    ordem = sorted(range(len(trechos)), key=lambda i: len(procuradas & palavras(trechos[i])), reverse=True)
    return [(i + 1, trechos[i]) for i in sorted(ordem[:quantidade])]


def calcular_juro_real(selic, inflacao):
    return ((1 + selic / 100) / (1 + inflacao / 100) - 1) * 100


def simular_meta(inicial, aporte, taxa_real_anual, meta, limite_meses=600):
    # Valores em dinheiro de hoje: a taxa usada já desconta a inflação
    taxa_mensal = (1 + taxa_real_anual / 100) ** (1 / 12) - 1
    saldos = [inicial]
    while saldos[-1] < meta and len(saldos) <= limite_meses:
        saldos.append(saldos[-1] * (1 + taxa_mensal) + aporte)
    meses = len(saldos) - 1 if saldos[-1] >= meta else None
    return meses, saldos


def reais(valor):
    texto = f"{abs(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("-" if valor < 0 else "") + "R$ " + texto


def prazo(meses):
    anos, resto = divmod(meses, 12)
    partes = []
    if anos:
        partes.append(f"{anos} ano" + ("s" if anos > 1 else ""))
    if resto:
        partes.append(f"{resto} " + ("meses" if resto > 1 else "mês"))
    return " e ".join(partes) or "0 meses"


def grafico_meta(saldos):
    evolucao = pd.DataFrame({"Mês": range(len(saldos)), "Patrimônio": saldos})
    evolucao["Valor"] = evolucao["Patrimônio"].apply(reais)
    eixo_reais = alt.Axis(labelExpr="'R$ ' + replace(format(datum.value, ',.0f'), /,/g, '.')")
    base = alt.Chart(evolucao).encode(
        x=alt.X("Mês:Q", title="Meses a partir de hoje", axis=alt.Axis(tickMinStep=1, format="d")),
        y=alt.Y("Patrimônio:Q", title="Quanto você teria", axis=eixo_reais, scale=alt.Scale(zero=True)),
    )
    # Linha contínua; o ponto só aparece onde o mouse está
    mouse = alt.selection_point(on="pointerover", nearest=True, fields=["Mês"], empty=False)
    ponto = (
        base.mark_circle(size=90, color="#1B4D89")
        .encode(
            opacity=alt.condition(mouse, alt.value(1), alt.value(0)),
            tooltip=[alt.Tooltip("Mês:Q", title="Mês"), alt.Tooltip("Valor:N", title="Você teria")],
        )
        .add_params(mouse)
    )
    return base.mark_line(color="#1B4D89", strokeWidth=2.5) + ponto


def aporte_necessario(inicial, meta, meses, taxa_real_anual):
    # Quanto guardar por mês para chegar à meta no prazo desejado
    taxa = (1 + taxa_real_anual / 100) ** (1 / 12) - 1
    fator = (1 + taxa) ** meses
    soma_aportes = meses if abs(taxa) < 1e-12 else (fator - 1) / taxa
    return max((meta - inicial * fator) / soma_aportes, 0.0)


ESTILO = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, .stApp, .stApp p, .stApp label, .stApp input, .stApp button, .stApp h2, .stApp h3 {
    font-family: 'Inter', sans-serif;
}
.block-container { max-width: 880px; padding-top: 3.5rem; }
.topo {
    background: linear-gradient(120deg, #0B1F3A 0%, #1B4D89 100%);
    border-radius: 14px; padding: 28px 32px; margin-bottom: 18px;
}
.stApp .topo p.topo-titulo { color: #FFFFFF; font-size: 2rem; font-weight: 700; margin: 0; letter-spacing: -0.5px; }
.stApp .topo p.topo-texto { color: #C9D8EC; font-size: 0.98rem; margin: 6px 0 0 0; }
[data-testid="stMetric"] {
    background: #FFFFFF; border: 1px solid #E3E8EF; border-top: 3px solid #1B4D89;
    border-radius: 10px; padding: 14px 16px; box-shadow: 0 2px 8px rgba(11, 31, 58, 0.06);
}
[data-testid="stMetricLabel"] p { color: #5B6B82; font-size: 0.8rem; font-weight: 500; }
[data-testid="stMetricValue"] { color: #0B1F3A; font-size: 1.5rem; font-weight: 700; }
button[data-baseweb="tab"], button[role="tab"] { padding: 10px 14px; }
button[role="tab"] p { font-weight: 600; }
h2, h3 { color: #0B1F3A; letter-spacing: -0.3px; }
.stApp h2 { font-size: 1.5rem; }
.stApp h3 { font-size: 1.15rem; }
[data-testid="stForm"] { border: 1px solid #E3E8EF; border-radius: 12px; background: #F8FAFC; }
footer { visibility: hidden; }
@media (max-width: 640px) {
    .st-key-cartoes [data-testid="stHorizontalBlock"] { flex-direction: row; flex-wrap: wrap; gap: 0.6rem; }
    .st-key-cartoes [data-testid="stColumn"] { min-width: calc(50% - 0.3rem) !important; flex: 1 1 calc(50% - 0.3rem) !important; width: auto !important; }
    .stApp .topo p.topo-titulo { font-size: 1.6rem; }
}
</style>
"""


PERIODOS = {"1 ano": 1, "5 anos": 5, "10 anos": 10, "Histórico completo": None}


def grafico_historico(dados, indicador):
    # Gráfico em ECharts: zoom com o mouse no computador e com dois dedos no celular
    pontos = [[f"{d:%Y-%m-%d}", round(float(v), 2)] for d, v in zip(dados["data"], dados["valor"])]
    config = json.dumps(
        {
            "pontos": pontos,
            "nome": indicador,
            "dolar": indicador == DOLAR,
            "mensal": indicador.startswith("IPCA"),
            "degrau": "Selic" in indicador,
        }
    )
    return MODELO_GRAFICO.replace("__CONFIG__", config)


MODELO_GRAFICO = """
<style>
  body { margin: 0; font-family: Inter, sans-serif; }
  #grafico { width: 100%; height: 360px; touch-action: pan-y; }
  #voltar { display: block; margin-left: auto; padding: 5px 12px; font: inherit; font-size: 12px;
            color: #1B4D89; background: #F1F5F9; border: 1px solid #E3E8EF; border-radius: 6px; cursor: pointer; }
</style>
<button id="voltar">Ver tudo</button>
<div id="grafico"></div>
<script src="https://cdn.jsdelivr.net/npm/echarts@5.6.0/dist/echarts.min.js"></script>
<script>
const c = __CONFIG__;
const area = document.getElementById("grafico");
if (typeof echarts === "undefined") {
  area.textContent = "Não foi possível carregar o gráfico. Recarregue a página.";
} else {
  const grafico = echarts.init(area);
  const numero = v => v.toFixed(2).replace(".", ",");
  const valor = v => c.dolar ? "R$ " + numero(v) : numero(v) + "%";
  const dois = n => String(n).padStart(2, "0");
  const data = t => {
    const d = new Date(t);
    const mes = dois(d.getMonth() + 1) + "/" + d.getFullYear();
    return c.mensal ? mes : dois(d.getDate()) + "/" + mes;
  };
  grafico.setOption({
    animation: false,
    grid: { left: 48, right: 16, top: 34, bottom: 36 },
    title: { text: c.nome, textStyle: { fontSize: 12, color: "#5B6B82", fontWeight: 500 } },
    tooltip: {
      trigger: "axis", confine: true,
      formatter: p => data(p[0].value[0]) + "<br><b>" + valor(p[0].value[1]) + "</b>"
    },
    xAxis: {
      type: "time",
      axisLabel: { hideOverlap: true, formatter: t => { const d = new Date(t); return dois(d.getMonth() + 1) + "/" + d.getFullYear(); } }
    },
    yAxis: { type: "value", scale: true, axisLabel: { formatter: v => String(+v.toFixed(2)).replace(".", ",") } },
    dataZoom: [{ type: "inside", filterMode: "filter", zoomOnMouseWheel: true, moveOnMouseMove: true }],
    series: [{
      type: "line", showSymbol: false, step: c.degrau ? "end" : false,
      lineStyle: { color: "#1B4D89", width: 2 }, itemStyle: { color: "#1B4D89" },
      data: c.pontos.map(p => [p[0] + "T00:00:00", p[1]])
    }]
  });
  const voltar = () => grafico.dispatchAction({ type: "dataZoom", start: 0, end: 100 });
  grafico.getZr().on("dblclick", voltar);
  document.getElementById("voltar").addEventListener("click", voltar);
  window.addEventListener("resize", () => grafico.resize());
  // Impede que o gesto de pinça amplie a página inteira
  area.addEventListener("touchmove", e => { if (e.touches.length > 1) e.preventDefault(); }, { passive: false });
  document.addEventListener("gesturestart", e => e.preventDefault());
}
</script>
"""


def ipca_por_ano(mensal):
    # Acumula os meses de cada ano com juros compostos
    grupos = mensal.groupby(mensal["data"].dt.year)
    anual = grupos["valor"].apply(lambda v: ((1 + v / 100).prod() - 1) * 100).round(2)
    return pd.DataFrame(
        {"ano": anual.index, "valor": anual.values, "ultimo_mes": grupos["data"].max().dt.month.values}
    )


def grafico_anual(anual):
    anual = anual.copy()
    anual["texto"] = anual["valor"].apply(lambda v: f"{v:.2f}".replace(".", ",") + "%")
    anual["periodo"] = [
        f"{a} (ano completo)" if m == 12 else f"{a} (até o mês {m:02d})"
        for a, m in zip(anual["ano"], anual["ultimo_mes"])
    ]
    base = alt.Chart(anual).encode(
        x=alt.X("ano:O", title=None),
        y=alt.Y("valor:Q", title="IPCA acumulado no ano (%)"),
        tooltip=[alt.Tooltip("periodo:N", title="Ano"), alt.Tooltip("texto:N", title="IPCA")],
    )
    barras = base.mark_bar(color="#1B4D89")
    if len(anual) <= 12:  # poucos anos: escreve o valor em cima de cada barra
        barras = barras + base.mark_text(dy=-8, color="#0B1F3A").encode(text="texto:N")
    return barras.properties(height=360)


# Interface
st.set_page_config(page_title="Laboratório Macro", layout="centered")
st.markdown(ESTILO, unsafe_allow_html=True)


def br(numero):
    return f"{numero:.2f}".replace(".", ",")


st.markdown(
    """
    <div class="topo">
        <p class="topo-titulo">Laboratório Macro</p>
        <p class="topo-texto">A economia brasileira em dados: indicadores, planejamento e inteligência artificial.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

try:
    selic_hoje = float(buscar_serie(432)["valor"].iloc[-1])
    ipca_12m = float(buscar_serie(13522)["valor"].iloc[-1])
except Exception:
    st.error("Não consegui buscar os dados no Banco Central. Tente novamente em instantes.")
    st.stop()

dados_dolar = None
texto_dolar = "Cotação do dólar comercial indisponível no momento."
card_dolar, data_dolar = "Indisponível", ""

try:
    dados_dolar = historico_dolar()
    valor_dolar = float(dados_dolar["valor"].iloc[-1])
    dia_dolar = dados_dolar["data"].iloc[-1]
    card_dolar, data_dolar = f"R$ {br(valor_dolar)}", f" Dólar de {dia_dolar:%d/%m/%Y}."
    por_ano = dados_dolar.groupby(dados_dolar["data"].dt.year)["valor"].last().tail(6).round(2).to_dict()
    texto_dolar = (
        f"Dólar comercial: R$ {valor_dolar:.2f} em {dia_dolar:%d/%m/%Y}. "
        f"No fim de cada ano (no ano atual, o mais recente): {por_ano}."
    )
except Exception as erro:
    st.warning(f"Dólar comercial indisponível no momento. Motivo: {erro}")

colunas = st.container(key="cartoes").columns(4)
cartoes = [
    ("Selic (ao ano)", f"{br(selic_hoje)}%"),
    ("IPCA 12 meses", f"{br(ipca_12m)}%"),
    ("Juro real", f"{br(calcular_juro_real(selic_hoje, ipca_12m))}%"),
    ("Dólar", card_dolar),
]
for coluna, (nome, valor) in zip(colunas, cartoes):
    with coluna:
        st.metric(nome, valor)
st.caption("Valores mais recentes disponíveis." + data_dolar)

aba_graficos, aba_juro, aba_plano, aba_assistente, aba_sobre = st.tabs(
    ["Gráficos", "Juro real", "Meu planejamento", "Assistente", "Sobre"]
)

with aba_graficos:
    escolha = st.selectbox("Escolha o indicador", OPCOES)
    periodo = st.radio("Período do gráfico", list(PERIODOS), index=3, horizontal=True)
    anos = PERIODOS[periodo]
    if escolha == ANUAL:
        try:
            anual = ipca_por_ano(serie_completa(433))
            if anos:
                anual = anual[anual["ano"] >= date.today().year - anos]
            st.altair_chart(grafico_anual(anual), width="stretch")
            ultimo = anual.iloc[-1]
            parcial = "" if ultimo["ultimo_mes"] == 12 else (
                f" {ultimo['ano']:.0f} ainda está incompleto: soma até o mês {ultimo['ultimo_mes']:02.0f}, "
                "por isso difere do IPCA de 12 meses."
            )
            st.caption("IPCA acumulado em cada ano, calculado a partir dos valores mensais." + parcial)
        except Exception:
            st.error("Não consegui buscar o histórico agora. Tente novamente em instantes.")
    else:
        dados = None
        try:
            if escolha == DOLAR:
                dados = dados_dolar
            else:
                dados = serie_completa(CODIGOS[escolha])
            if dados is not None and anos:
                dados = dados[dados["data"] >= pd.Timestamp(date.today() - timedelta(days=365 * anos))]
        except Exception:
            st.error("Não consegui buscar o histórico agora. Tente novamente em instantes.")
        if dados is not None and not dados.empty:
            st.iframe(grafico_historico(dados, escolha), height=400)
            st.caption(
                f"De {dados['data'].iloc[0]:%m/%Y} a {dados['data'].iloc[-1]:%m/%Y}. "
                "Toque ou passe o mouse sobre a linha para ver cada valor."
            )
        st.caption("Para ampliar: role o mouse no computador ou use dois dedos no celular. Use o botão Ver tudo para voltar.")

with aba_juro:
    st.write("Simule cenários alterando os valores abaixo.")
    esquerda, direita = st.columns(2)
    selic = esquerda.number_input("Selic (% ao ano)", value=selic_hoje)
    inflacao = direita.number_input("IPCA em 12 meses (%)", value=ipca_12m)
    st.metric("Juro real", f"{br(calcular_juro_real(selic, inflacao))}%")
    st.caption("Equação de Fisher, usando a inflação passada (aproximação ex-post).")

# Meu planejamento
with aba_plano:
    st.header("Em quanto tempo você alcança sua meta?")
    st.write(
        "Informe quanto você **ganha**, **gasta** e já **guardou**. "
        "O site mostra quanto sobra por mês e quando você pode chegar ao valor que deseja."
    )
    st.caption(
        "Os números já preenchidos são só exemplos: troque pelos que quiser. "
        "Este projeto não salva o que você digita. Os valores só vão para a IA se você usar a pergunta no fim da página."
    )

    st.subheader("Seu mês")
    col1, col2 = st.columns(2)
    renda = col1.number_input("Quanto você ganha por mês (R$)", min_value=0.0, value=3000.0, step=100.0)
    gastos = col2.number_input("Quanto você gasta por mês (R$)", min_value=0.0, value=2000.0, step=100.0)

    st.subheader("Seu objetivo")
    col3, col4 = st.columns(2)
    guardado = col3.number_input("Quanto você já tem guardado (R$)", min_value=0.0, value=1000.0, step=100.0)
    meta = col4.number_input("Quanto você quer juntar (R$)", min_value=0.0, value=10000.0, step=500.0)

    st.write("**Em quanto tempo você quer bater a meta?**")
    col_anos, col_meses = st.columns(2)
    prazo_anos = col_anos.number_input("Anos", min_value=0, max_value=50, value=1, step=1)
    prazo_meses = col_meses.number_input("Meses", min_value=0, max_value=11, value=0, step=1)
    prazo_desejado = max(int(prazo_anos) * 12 + int(prazo_meses), 1)

    investe = st.checkbox("Meu dinheiro vai ficar investido (contar o rendimento)", value=True)
    if investe:
        col5, col6 = st.columns(2)
        rendimento = col5.number_input(
            "Quanto seu dinheiro rende por ano (%)", min_value=0.0, value=selic_hoje,
            help="Começa igual à Selic. Sua aplicação pode render menos.",
        )
        inflacao_esperada = col6.number_input(
            "Inflação esperada por ano - IPCA (%)", min_value=0.0, value=ipca_12m,
            help="Quanto os preços devem subir no ano. Começa igual ao IPCA dos últimos 12 meses.",
        )
        ganho_real = calcular_juro_real(rendimento, inflacao_esperada)
    else:
        ganho_real = 0.0
        st.caption("Conta simples: soma o que você já tem com o que sobra a cada mês, sem rendimento e sem inflação.")

    sobra = renda - gastos

    st.subheader("Seu resultado")
    necessario = aporte_necessario(guardado, meta, prazo_desejado, ganho_real)
    falta = max(necessario - sobra, 0.0)
    frase = f"Para chegar a **{reais(meta)}** em **{prazo(prazo_desejado)}**, guarde cerca de **{reais(necessario)} por mês**."
    if falta > 0:
        frase += f" São **{reais(falta)} a mais** do que sobra hoje."
    else:
        frase += " O que sobra hoje já é suficiente."
    st.info(frase.replace("$", "\\$"))

    st.write("**No ritmo de hoje:**")
    with st.container():
        st.metric("Sobra por mês", reais(sobra))
        st.caption("É o que você ganha menos o que gasta.")
    with st.container():
        cobre = f"{guardado / gastos:.1f}".replace(".", ",") + " meses" if gastos > 0 else "-"
        st.metric("Se a renda parasse, o guardado pagaria", cobre)
        st.caption("Quantos meses de gastos você já tem de reserva.")
    if investe:
        with st.container():
            st.metric("Rendimento acima da inflação", f"{br(ganho_real)}% ao ano")
            st.caption("É o quanto seu poder de compra cresce. Se for negativo, o dinheiro perde para os preços.")

    meses, saldos = simular_meta(guardado, sobra, ganho_real, meta)
    if guardado >= meta:
        st.success("**Você já tem o valor da sua meta.**")
    elif sobra < 0:
        st.warning(
            "**Você está gastando mais do que ganha.** "
            "Antes de projetar a meta, veja quais gastos podem diminuir."
        )
    elif meses is None:
        st.info("Com esses valores, a meta **não é alcançada em 50 anos**. Tente guardar mais por mês.")
    else:
        resumo = (
            f"Guardando **{reais(sobra)} por mês**, você chega a **{reais(meta)}** "
            f"em **{prazo(meses)}**."
        )
        st.success(resumo.replace("$", "\\$"))
        st.write("**Como seu dinheiro cresce até a meta:**")
        st.altair_chart(grafico_meta(saldos), width="stretch")
        tipo = "Com rendimento, em dinheiro de hoje." if investe else "Sem rendimento e sem inflação."
        st.caption(f"{tipo} Passe o mouse sobre um ponto para ver quanto você teria naquele mês.")

    st.divider()
    st.markdown("**Pergunte à IA sobre sua meta**")
    with st.form("assistente_plano"):
        pergunta_plano = st.text_input(
            "Sua pergunta", max_chars=300, placeholder="Como posso bater minha meta em 1 ano?"
        )
        st.caption(
            "Ao clicar no botão, sua pergunta e os valores da simulação são enviados ao Google Gemini, "
            "que no plano gratuito pode usá-los para melhorar seus produtos. Não escreva dados pessoais."
        )
        enviar_plano = st.form_submit_button("Enviar para a IA")

    if enviar_plano and pergunta_plano:
        instrucoes_plano = (
            "Você é um assistente de educação financeira. Responda em português simples, curto e em tópicos. "
            "Use somente os números fornecidos e não faça novas contas: se a pergunta exigir outro prazo, "
            "peça para a pessoa mudar os campos de anos e meses em Seu objetivo. Sugira formas gerais de reduzir gastos ou aumentar renda. "
            "Não recomende investimentos, produtos ou instituições e não prometa resultados. "
            f"Dados: renda mensal {reais(renda)}; gastos {reais(gastos)}; sobra {reais(sobra)}; "
            f"já guardado {reais(guardado)}; meta {reais(meta)}; "
            f"rendimento acima da inflação considerado {ganho_real:.2f}% ao ano; "
            f"prazo no ritmo atual: {prazo(meses) if meses is not None and sobra >= 0 else 'sem previsão'}; "
            f"para bater em {prazo(prazo_desejado)} é preciso guardar {reais(necessario)} por mês, "
            f"ou seja, {reais(falta)} a mais."
        )
        try:
            cliente = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
            with st.spinner("Pensando..."):
                resposta_plano = cliente.models.generate_content(
                    model="gemini-3.5-flash-lite",
                    contents=pergunta_plano,
                    config=types.GenerateContentConfig(system_instruction=instrucoes_plano),
                )
            st.write(resposta_plano.text.replace("$", "\\$"))
        except Exception:
            st.error("O assistente não conseguiu responder agora. Tente novamente em instantes.")

    st.caption(
        "Simulação educativa: supõe que toda a sobra é guardada e que os valores e taxas não mudam. "
        "Com rendimento, não considera impostos nem taxas. Não é recomendação de investimento."
    )

# Assistente de IA
with aba_assistente:
    st.subheader("Pergunte ao assistente")
    st.caption("Conteúdo educativo, não é recomendação de investimento. A IA pode errar. Não informe dados pessoais.")

    with st.form("assistente"):
        pergunta = st.text_input("Sua pergunta sobre Selic, IPCA, dólar, juro real ou a última ata do Copom", max_chars=300)
        enviar = st.form_submit_button("Perguntar")

    if enviar and pergunta:
        trechos_usados = []
        texto_ata = "Ata do Copom indisponível no momento."
        try:
            numero_ata, todos_trechos = ultima_ata()
            trechos_usados = buscar_trechos(pergunta, todos_trechos)
            texto_ata = f"Trechos da ata da reunião {numero_ata} do Copom:\n" + "\n".join(
                f"[{n}] {trecho}" for n, trecho in trechos_usados
            )
        except Exception as erro:
            st.warning(f"Não consegui ler a ata do Copom. Motivo: {erro}")

        try:
            anual_ia = ipca_por_ano(serie_completa(433)).tail(6)
            ipca_anos = {int(a): float(v) for a, v in zip(anual_ia["ano"], anual_ia["valor"])}
            contexto = f"""
            IPCA acumulado em cada ano (o ano atual está incompleto): {ipca_anos}.
            Meta Selic: {selic_hoje}% ao ano.
            Meta Selic no fim de cada ano (no ano atual, a mais recente): {historico_selic()}.
            IPCA acumulado em 12 meses (último disponível): {ipca_12m}%.
            Juro real calculado: {calcular_juro_real(selic_hoje, ipca_12m):.2f}%.
            {texto_dolar}
            """
            instrucoes = (
                "Você é um assistente de educação econômica. Responda em português simples e curto. "
                "Para números, use somente os dados fornecidos. Se não souber, diga que não sabe. "
                "Não recomende investimentos. "
                "Ao explicar decisões do Copom, use somente os trechos da ata e cite o número, como [3]. "
                "Se os trechos não responderem, diga isso. Dados: " + contexto + texto_ata
            )
            cliente = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
            with st.spinner("Pensando..."):
                resposta = cliente.models.generate_content(
                    model="gemini-3.5-flash-lite",
                    contents=pergunta,
                    config=types.GenerateContentConfig(system_instruction=instrucoes),
                )
            st.write(resposta.text.replace("$", "\\$"))
            if trechos_usados:
                with st.expander(f"Ver trechos consultados da ata {numero_ata}"):
                    for n, trecho in trechos_usados:
                        st.write(f"[{n}] {trecho}".replace("$", "\\$"))
        except Exception:
            st.error("O assistente não conseguiu responder agora. Tente novamente em instantes.")

with aba_sobre:
    st.subheader("Sobre o projeto")
    st.write("Projeto de portfólio em Python que une dados econômicos e inteligência artificial.")
    st.write("**Fontes:** Banco Central (Selic, IPCA calculado pelo IBGE e atas do Copom) e Yahoo Finance (dólar).")
    st.write("**Autor:** Eduardo França, estudante de Ciências Econômicas na UFF. Desenvolvido com apoio de IA.")
    st.write("**Limitações:** conteúdo educativo, sem recomendação de investimento. A IA pode errar.")
