# Laboratório Macro

Site em Python que reúne indicadores da economia brasileira, simulações financeiras e um assistente com inteligência artificial.

**Acesse:** https://laboratorio-macro-384zd9xc8travrfpxqecw8.streamlit.app/

![Tela do Laboratório Macro](print.png)

## Funcionalidades
- Cartões com Selic, IPCA de 12 meses, juro real e dólar
- Gráficos de IPCA mensal e anual, meta Selic e dólar comercial, com zoom e escolha de período
- Calculadora de juro real (equação de Fisher)
- Planejamento de metas, com cálculo do valor a guardar por mês e perguntas à IA
- Assistente que responde sobre os indicadores e consulta a última ata do Copom, mostrando os trechos usados

## Como funciona
1. O Python busca os dados nas fontes e faz os cálculos.
2. Para a ata do Copom, o código separa o texto em trechos e escolhe os mais relacionados à pergunta (RAG com busca por palavras-chave).
3. O modelo Gemini recebe os dados e os trechos e escreve a resposta.

## Tecnologias
Python, pandas, Streamlit, Altair, ECharts, Google Gemini e yfinance

## Fontes
- Banco Central do Brasil: Selic, IPCA (calculado pelo IBGE) e atas do Copom
- Yahoo Finance: dólar comercial

## Como rodar no computador
```
pip install -r requirements.txt
streamlit run app.py
```
O assistente precisa de uma chave do Gemini em `.streamlit/secrets.toml` (`GEMINI_API_KEY`). Esse arquivo não deve ser enviado ao GitHub.

## Limitações
- Conteúdo educativo, sem recomendação de investimento. A IA pode errar.
- A busca de trechos da ata é simples e pode deixar partes importantes de fora.
- O yfinance não é oficial, e o dólar pode diferir de outras fontes.
- As perguntas à IA no planejamento enviam os valores da simulação ao Google Gemini.
- As simulações supõem taxas constantes e não consideram impostos.

## Próximos passos
- Histórico do juro real
- Expectativas do boletim Focus
- Simulador IS-LM

## Autor
Eduardo França, estudante de Ciências Econômicas na UFF.
Projeto desenvolvido com apoio de IA.
