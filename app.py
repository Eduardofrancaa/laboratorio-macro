from datetime import date, timedelta

import pandas as pd
import streamlit as st
from google import genai
from google.genai import types

SERIES = {"IPCA mensal (%)": 433, "Meta Selic (% ao ano)": 432, "Dólar (R$)": 1}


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


def calcular_juro_real(selic, inflacao):
    return ((1 + selic / 100) / (1 + inflacao / 100) - 1) * 100


# Indicadores
st.title("Laboratório Macro")
escolha = st.selectbox("Escolha o indicador", list(SERIES))
anos = st.radio("Período do gráfico (anos)", [1, 3, 5], index=2, horizontal=True)
try:
   try:
    dados = buscar_serie(SERIES[escolha], anos)
    selic_hoje = float(buscar_serie(432)["valor"].iloc[-1])
    ipca_12m = float(buscar_serie(13522)["valor"].iloc[-1])
except Exception:
    st.error("Não consegui buscar os dados no Banco Central. Tente novamente em instantes.")
    st.stop()

st.line_chart(dados, x="data", y="valor", x_label="Data", y_label=escolha)

# Juro real
st.subheader("Juro real aproximado")
selic = st.number_input("Selic (% ao ano)", value=selic_hoje)
inflacao = st.number_input("IPCA acumulado em 12 meses (%)", value=ipca_12m)
st.metric("Juro real", f"{calcular_juro_real(selic, inflacao):.2f}%")

st.caption("Fonte: Banco Central (IPCA calculado pelo IBGE). Elaboração: Eduardo França")

# Assistente de IA
st.subheader("Pergunte ao assistente")
st.caption("Conteúdo educativo, não é recomendação de investimento. A IA pode errar. Não informe dados pessoais.")

with st.form("assistente"):
    pergunta = st.text_input("Sua pergunta sobre Selic, IPCA, dólar ou juro real", max_chars=300)
    enviar = st.form_submit_button("Perguntar")

if enviar and pergunta:
    try:
        dolar = buscar_serie(1).iloc[-1]
        contexto = f"""
        Meta Selic: {selic_hoje}% ao ano.
        Meta Selic no fim de cada ano (no ano atual, a mais recente): {historico_selic()}.
        IPCA acumulado em 12 meses (último disponível): {ipca_12m}%.
        Juro real calculado: {calcular_juro_real(selic_hoje, ipca_12m):.2f}%.
        Dólar venda: R$ {dolar["valor"]} em {dolar["data"]:%d/%m/%Y}.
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
