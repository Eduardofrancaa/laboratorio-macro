import json
from datetime import date, timedelta
from urllib.request import Request, urlopen

import pandas as pd
import streamlit as st
from google import genai
from google.genai import types

DOLAR = "Dólar comercial (R$)"
OPCOES = ["IPCA mensal (%)", "Meta Selic (% ao ano)", DOLAR]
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


@st.cache_data(ttl=3600)
def historico_selic():
    hoje = date.today()
    dados = consultar_bc(432, date(hoje.year - 5, 1, 1), hoje)
    return dados.groupby(dados["data"].dt.year)["valor"].last().to_dict()


def consultar_cambio(caminho):
    cabecalhos = {"User-Agent": "laboratorio-macro"}
    chave = st.secrets.get("AWESOMEAPI_KEY")
    if chave:
        cabecalhos["x-api-key"] = chave
    pedido = Request(f"https://economia.awesomeapi.com.br/json/{caminho}", headers=cabecalhos)
    with urlopen(pedido, timeout=15) as retorno:
        return json.load(retorno)


@st.cache_data(ttl=300)
def dolar_agora():
    cotacao = consultar_cambio("last/USD-BRL")["USDBRL"]
    return float(cotacao["bid"]), cotacao["create_date"]


@st.cache_data(ttl=3600)
def historico_dolar():
    hoje = date.today()
    linhas = []
    for ano in range(5):
        fim = hoje - timedelta(days=365 * ano)
        inicio = fim - timedelta(days=364)
        linhas += consultar_cambio(
            f"daily/USD-BRL/360?start_date={inicio:%Y%m%d}&end_date={fim:%Y%m%d}"
        )
    dados = pd.DataFrame(linhas)
    horario = pd.to_datetime(dados["timestamp"].astype(int), unit="s") - pd.Timedelta(hours=3)
    dados["data"] = horario.dt.normalize()
    dados["valor"] = dados["bid"].astype(float)
    return dados[["data", "valor"]].drop_duplicates("data").sort_values("data")


def calcular_juro_real(selic, inflacao):
    return ((1 + selic / 100) / (1 + inflacao / 100) - 1) * 100


# Indicadores
st.title("Laboratório Macro")

dados_dolar = None
texto_dolar = "Cotação do dólar comercial indisponível no momento."

try:
    valor_dolar, hora_dolar = dolar_agora()
    st.metric("Dólar comercial (compra)", f"R$ {valor_dolar:.2f}")
    st.caption(f"Cotação de {hora_dolar}. Fonte: AwesomeAPI")
    texto_dolar = f"Dólar comercial hoje (compra): R$ {valor_dolar:.2f}, cotação de {hora_dolar}."

    # O último ponto do gráfico usa a mesma cotação mostrada no topo
    ponto = pd.DataFrame({"data": [pd.to_datetime(hora_dolar).normalize()], "valor": [valor_dolar]})
    dados_dolar = pd.concat([historico_dolar(), ponto]).drop_duplicates("data", keep="last")
    por_ano = dados_dolar.groupby(dados_dolar["data"].dt.year)["valor"].last().round(2).to_dict()
    texto_dolar += f" Dólar comercial no fim de cada ano (no ano atual, o mais recente): {por_ano}."
except Exception as erro:
    st.warning(f"Parte dos dados do dólar comercial está indisponível no momento. Motivo: {erro}")

escolha = st.selectbox("Escolha o indicador", OPCOES)
anos = st.radio("Período do gráfico (anos)", [1, 3, 5], index=2, horizontal=True)

try:
    selic_hoje = float(buscar_serie(432)["valor"].iloc[-1])
    ipca_12m = float(buscar_serie(13522)["valor"].iloc[-1])
    if escolha != DOLAR:
        dados = buscar_serie(CODIGOS[escolha], anos)
    elif dados_dolar is not None:
        corte = pd.Timestamp(date.today() - timedelta(days=365 * anos))
        dados = dados_dolar[dados_dolar["data"] >= corte]
    else:
        dados = None
except Exception:
    st.error("Não consegui buscar os dados no Banco Central. Tente novamente em instantes.")
    st.stop()

if dados is not None:
    st.line_chart(dados, x="data", y="valor", x_label="Data", y_label=escolha)

# Juro real
st.subheader("Juro real aproximado")
selic = st.number_input("Selic (% ao ano)", value=selic_hoje)
inflacao = st.number_input("IPCA acumulado em 12 meses (%)", value=ipca_12m)
st.metric("Juro real", f"{calcular_juro_real(selic, inflacao):.2f}%")

st.caption(
    "Fontes: Banco Central (Selic e IPCA, este calculado pelo IBGE) e AwesomeAPI (dólar). "
    "Elaboração: Eduardo França"
)

# Assistente de IA
st.subheader("Pergunte ao assistente")
st.caption("Conteúdo educativo, não é recomendação de investimento. A IA pode errar. Não informe dados pessoais.")

with st.form("assistente"):
    pergunta = st.text_input("Sua pergunta sobre Selic, IPCA, dólar ou juro real", max_chars=300)
    enviar = st.form_submit_button("Perguntar")

if enviar and pergunta:
    try:
        contexto = f"""
        Meta Selic: {selic_hoje}% ao ano.
        Meta Selic no fim de cada ano (no ano atual, a mais recente): {historico_selic()}.
        IPCA acumulado em 12 meses (último disponível): {ipca_12m}%.
        Juro real calculado: {calcular_juro_real(selic_hoje, ipca_12m):.2f}%.
        {texto_dolar}
        """
        instrucoes = (
            "Você é um assistente de educação econômica. Responda em português simples e curto. "
            "Para números, use somente os dados fornecidos. Se não souber, diga que não sabe. "
            "Não recomende investimentos. Dados: " + contexto
        )
        cliente = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
        with st.spinner("Pensando..."):
            resposta = cliente.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=pergunta,
                config=types.GenerateContentConfig(system_instruction=instrucoes),
            )
        st.write(resposta.text)
    except Exception:
        st.error("O assistente não conseguiu responder agora. Tente novamente em instantes.")
