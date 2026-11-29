import streamlit as st
from src.pages import live_page, backtest_page, institutional_page, fii_options_page

st.set_page_config(page_title="India Smart Money Pro", page_icon="📊", layout="wide")
st.markdown("""
<style>
.block-container {padding-top: 1.2rem; padding-bottom: 2rem;}
[data-testid="stMetric"] {background: rgba(120,120,120,.07); padding: 12px; border-radius: 10px;}
</style>
""", unsafe_allow_html=True)
st.title("🇮🇳 India Smart Money Pro")
st.caption("NIFTY 50 • BANKNIFTY | Live market workspace + historical research & backtesting")
with st.sidebar:
    st.header("Navigation")
    section = st.radio("Choose workspace", ["Live Market", "Backtest & Replay", "FII Options Intelligence", "FII / DII History"])
    st.divider()
    st.caption("Live quotes are broker snapshots. Institutional reports are only as current as the uploaded/published source.")
if section == "Live Market":
    live_page()
elif section == "Backtest & Replay":
    backtest_page()
elif section == "FII Options Intelligence":
    fii_options_page()
else:
    institutional_page()
