# Laboratório Macro

Site em Python para acompanhar e entender indicadores econômicos do Brasil.

**Acesse:** https://laboratorio-macro-384zd9xc8travrfpxqecw8.streamlit.app/

## Funcionalidades
- Gráficos de IPCA, Selic e dólar comercial, com escolha de período
- Calculadora de juro real (equação de Fisher)
- Assistente de IA que responde com base nos dados enviados pelo código
- Consulta à última ata do Copom, com citação dos trechos usados (RAG com busca por palavras-chave)
## Como funciona
O Python busca os dados, faz os cálculos e envia um resumo ao modelo Gemini, que redige a resposta.

## Tecnologias
Python, pandas, Streamlit, Google Gemini e yfinance

## Fontes
Banco Central (Selic e IPCA, este calculado pelo IBGE) e Yahoo Finance (dólar)

## Limitações
- O yfinance não é oficial, e o dólar pode diferir de outras fontes.
- A IA pode errar. Conteúdo educativo, sem recomendação de investimento.
- A busca de trechos é simples e pode deixar de fora partes importantes da ata.
## Autor
Eduardo França, estudante de Ciências Econômicas na UFF.
Projeto desenvolvido com apoio de IA.
