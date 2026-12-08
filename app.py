import pandas as pd
import streamlit as st
from datetime import date, timedelta
st.title("Laboratório Macro")

series = {"IPCA mensal (%)": 433, "Meta Selic (% ao ano)": 432, "Dólar (R$)": 1}
escolha = st.selectbox("Escolha o indicador", list(series))

codigo = series[escolha]
hoje = date.today()
inicio = hoje - timedelta(days=365)
url = f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json&dataInicial={inicio:%d/%m/%Y}&dataFinal={hoje:%d/%m/%Y}"
dados = pd.read_json(url)
dados["data"] = pd.to_datetime(dados["data"], format="%d/%m/%Y")

st.line_chart(dados, x="data", y="valor")
st.caption("Fonte: Banco Central (IPCA calculado pelo IBGE). Elaboração: Eduardo França")
