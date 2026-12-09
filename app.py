from datetime import date, timedelta

import pandas as pd
import streamlit as st

SERIES = {"IPCA mensal (%)": 433, "Meta Selic (% ao ano)": 432, "Dólar (R$)": 1}


@st.cache_data(ttl=3600)
def buscar_serie(codigo):
    hoje = date.today()
    inicio = hoje - timedelta(days=365)
    url = (
        f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json"
        f"&dataInicial={inicio:%d/%m/%Y}&dataFinal={hoje:%d/%m/%Y}"
    )
    dados = pd.read_json(url)
    dados["data"] = pd.to_datetime(dados["data"], format="%d/%m/%Y")
    return dados


def calcular_juro_real(selic, inflacao):
    return ((1 + selic / 100) / (1 + inflacao / 100) - 1) * 100


st.title("Laboratório Macro")
escolha = st.selectbox("Escolha o indicador", list(SERIES))

try:
    dados = buscar_serie(SERIES[escolha])
    selic_hoje = float(buscar_serie(432)["valor"].iloc[-1])
    ipca_12m = float(buscar_serie(13522)["valor"].iloc[-1])
except Exception:
    st.error("Não consegui buscar os dados no Banco Central. Tente novamente em instantes.")
    st.stop()

st.line_chart(dados, x="data", y="valor", x_label="Data", y_label=escolha)

st.subheader("Juro real aproximado")
selic = st.number_input("Selic (% ao ano)", value=selic_hoje)
inflacao = st.number_input("IPCA acumulado em 12 meses (%)", value=ipca_12m)
st.metric("Juro real", f"{calcular_juro_real(selic, inflacao):.2f}%")

st.caption("Fonte: Banco Central (IPCA calculado pelo IBGE). Elaboração: Eduardo França")
