import pandas as pd
import streamlit as st

st.title("Laboratório Macro")

series = {"IPCA mensal (%)": 433, "Meta Selic (% ao ano)": 432, "Dólar (R$)": 1}
escolha = st.selectbox("Escolha o indicador", list(series))

codigo = series[escolha]
url = f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json&dataInicial=01/12/2025&dataFinal=08/12/2026"
dados = pd.read_json(url)
dados["data"] = pd.to_datetime(dados["data"], format="%d/%m/%Y")

st.line_chart(dados, x="data", y="valor")
st.caption("Fonte: Banco Central (IPCA calculado pelo IBGE). Elaboração: Eduardo França")
