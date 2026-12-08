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

st.line_chart(dados, x="data", y="valor", x_label="Data", y_label=escolha)
st.caption("Fonte: Banco Central (IPCA calculado pelo IBGE). Elaboração: Eduardo França")
st.subheader("Juro real aproximado")

def ultimo_valor(codigo_serie):
    endereco = f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo_serie}/dados?formato=json&dataInicial={inicio:%d/%m/%Y}&dataFinal={hoje:%d/%m/%Y}"
    tabela = pd.read_json(endereco)
    return float(tabela["valor"].iloc[-1])

selic_atual = st.number_input("Selic (% ao ano)", value=ultimo_valor(432))
inflacao = st.number_input("IPCA acumulado em 12 meses (%)", value=ultimo_valor(13522))

juro_real = ((1 + selic_atual / 100) / (1 + inflacao / 100) - 1) * 100

st.metric("Juro real", f"{juro_real:.2f}%")
