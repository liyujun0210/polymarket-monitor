# app.py —— Polymarket 区间市场 永不报错终极版（2025-11-27）—— 全区间显示 + Top N 控制
import streamlit as st
import requests
import json
import time
from datetime import datetime
import sqlite3
import pandas as pd
import plotly.graph_objects as go

st.set_page_config(page_title="Poly区间狙击", layout="centered", page_icon="rocket")

BASE_URL = "https://gamma-api.polymarket.com/events/slug"
DB_FILE = "poly.db"

# ==================== 数据库 ====================
conn = sqlite3.connect(DB_FILE, check_same_thread=False)
c = conn.cursor()
c.execute('''CREATE TABLE IF NOT EXISTS events 
             (slug TEXT PRIMARY KEY, name TEXT, history TEXT, alert_sent INTEGER DEFAULT 0)''')
conn.commit()

# ==================== 核心函数：完美获取全部区间 ====================
def get_scalar_market(slug):
    url = f"{BASE_URL}/{slug}"
    try:
        r = requests.get(url, timeout=15)
        if r.status_code != 200:
            return None, []
        data = r.json()

        title = data.get("title") or data.get("question") or slug
        markets = data.get("markets") or []
        if not markets:
            return title, []

        market = markets[0]
        prices_str = market.get("outcomePrices", "[]")
        labels_str = market.get("outcomes", "[]")

        prices = json.loads(prices_str) if isinstance(prices_str, str) else prices_str
        labels = json.loads(labels_str) if isinstance(labels_str, str) else labels_str

        outcomes = []
        for i, p in enumerate(prices):
            label = labels[i] if i < len(labels) else f"Outcome {i}"
            try:
                price = float(p)
            except:
                price = 0.0
            outcomes.append({"label": str(label).strip(), "price": price})

        outcomes.sort(key=lambda x: x["price"], reverse=True)
        return title, outcomes
    except Exception as e:
        print("API错误:", e)
        return None, []

# ==================== 其余函数不变 ====================
def add_event(slug):
    slug = slug.strip().lower().replace(" ", "-").split("?")[0]
    title, outcomes = get_scalar_market(slug)
    if not outcomes:
        return False, "找不到这个区间市场"
    c.execute("INSERT OR REPLACE INTO events (slug, name, history, alert_sent) VALUES (?, ?, ?, 0)",
              (slug, title, json.dumps({"data": [], "labels": [o["label"] for o in outcomes]})))
    conn.commit()
    return True, f"成功添加：{title}（{len(outcomes)}个区间）"

def check_and_alert():
    c.execute("SELECT slug, name, history FROM events")
    rows = c.fetchall()
    alerts = []
    for slug, name, hist_json in rows:
        _, outcomes = get_scalar_market(slug)
        if not outcomes:
            continue
        history = json.loads(hist_json) if hist_json else {"data": []}
        data = history.get("data", [])
        curr = {o["label"]: o["price"] for o in outcomes}
        prev = data[-1]["prices"] if data else {}

        for o in outcomes:
            label, price = o["label"], o["price"]
            old = prev.get(label, price)
            if old > 0.0001 and abs(price - old) / old >= 0.10:
                alerts.append((name, label, old, price))
                c.execute("UPDATE events SET alert_sent=1 WHERE slug=?", (slug,))

        data.append({"time": datetime.now().strftime("%H:%M"), "prices": curr})
        history["data"] = data[-100:]
        c.execute("UPDATE events SET history=? WHERE slug=?", (json.dumps(history), slug))
    conn.commit()
    return alerts

# ==================== 界面 ====================
st.title("Polymarket 区间市场监控神器")
st.caption("出现乱码  刷新页面")

# ==================== 新增：Top N 控制滑块 ====================
st.markdown("### 显示设置")
col1, col2 = st.columns([1, 3])
with col1:
    top_n = st.slider("显示 Top 几个最热区间", min_value=1, max_value=10, value=8, step=1)
with col2:
    st.info(f"当前只显示概率最高的 {top_n} 个区间（可拖动调整）")

st.sidebar.header("添加市场")
slug_input = st.sidebar.text_input("输入slug（去掉?tid）", placeholder="what-price-will-solana-hit-before-2026")
if st.sidebar.button("添加事件"):
    if slug_input:
        ok, msg = add_event(slug_input)
        st.sidebar.success("添加成功！") if ok else st.sidebar.error(msg)

st.sidebar.markdown("### 热门区间（一键添加）")
hot = {
    "Solana 2026前": "what-price-will-solana-hit-before-2026",
    "Bitcoin 2025": "what-price-will-bitcoin-hit-in-2025",
    "Ethereum 2025": "what-price-will-ethereum-hit-in-2025",
    "Cardano 2026": "what-price-will-cardano-hit-before-2026",
    "XRP 2025": "what-price-will-xrp-hit-in-2025",
}
for name, slug in hot.items():
    if st.sidebar.button(name, key=slug):
        ok, _ = add_event(slug)
        st.sidebar.write("成功" if ok else "失败")

if st.button("立即检查所有变化"):
    with st.spinner("检查中..."):
        alerts = check_and_alert()
    if alerts:
        for n, l, o, p in alerts:
            st.error(f"报警 {n}\n【{l}】 {o:.1%} → {p:.1%}")
    else:
        st.success("无 ≥10% 波动")

# 自动刷新逻辑（你原来的）
if "last_check" not in st.session_state:
    st.session_state.last_check = time.time()
if time.time() - st.session_state.last_check > 480:
    st.session_state.last_check = time.time()
    with st.spinner("自动刷新..."):
        alerts = check_and_alert()
        if alerts:
            for n, l, o, p in alerts:
                st.error(f"警报 {n}　【{l}】 {o:.1%} → {p:.1%}")
        st.success("自动检查完成")
st.info(f"下次自动: {datetime.fromtimestamp(st.session_state.last_check + 480).strftime('%H:%M')}")

# ==================== 显示所有事件（关键修改：只显示 Top N） ====================
c.execute("SELECT slug, name, history FROM events")
rows = c.fetchall()

for slug, name, hist_json in rows:
    title, outcomes = get_scalar_market(slug)
    if not outcomes:
        st.warning(f"{name} 获取失败，稍后重试")
        continue

    history = json.loads(hist_json) if hist_json else {"data": []}
    data = history.get("data", [])

    # 关键：只取 Top N 个
    outcomes.sort(key=lambda x: x["price"], reverse=True)
    display_outcomes = outcomes[:top_n]
    top_labels = [o["label"] for o in display_outcomes]

    with st.expander(f"{title}　　共{len(outcomes)}个区间 → 显示 Top {top_n}", expanded=True):
        rows_list = []
        for o in display_outcomes:
            rows_list.append({
                "区间": o["label"],
                "概率": f"{o['price']*100:.2f}%"
            })
        df = pd.DataFrame(rows_list)

        # 涨跌计算
        if data:
            prev = data[-1]["prices"] if data else {}
            changes = []
            for _, row in df.iterrows():
                label = row["区间"]
                now_price = next((o["price"] for o in display_outcomes if o["label"] == label), 0)
                old_price = prev.get(label, now_price)
                if old_price > 0.0001:
                    pct = (now_price - old_price) / old_price
                    if abs(pct) >= 0.10:
                        changes.append(f"**{pct:+.1%}**")
                    elif abs(pct) >= 0.05:
                        changes.append(f"{pct:+.1%}")
                    else:
                        changes.append("—")
                else:
                    changes.append("—")
            df["涨跌"] = changes

        # 颜色高亮
        def color(val):
            if "+" in str(val):
                return "background-color: #d4edda; font-weight: bold"
            if "-" in str(val) and "—" not in str(val):
                return "background-color: #f8d7da; font-weight: bold"
            return ""
        styled = df.style.applymap(color, subset=["涨跌"]) if "涨跌" in df.columns else df.style
        st.dataframe(styled, use_container_width=True, hide_index=True)

        # 历史曲线只画 Top N
        if len(data) >= 2:
            fig = go.Figure()
            for label in top_labels:
                prices = [d["prices"].get(label, 0) for d in data]
                times = [d["time"] for d in data]
                fig.add_trace(go.Scatter(x=times, y=prices, mode="lines+markers", name=label))
            fig.update_layout(height=320, title=f"Top {top_n} 区间走势", yaxis_tickformat=".1%")
            st.plotly_chart(fig, use_container_width=True)

# ==================== 删除 ====================
st.markdown("---")
st.subheader("删除事件")
c.execute("SELECT slug, name FROM events")
for slug, name in c.fetchall():
    c1, c2 = st.columns([5,1])
    c1.write(name or slug)
    if c2.button("删除", key=f"del_{slug}"):
        c.execute("DELETE FROM events WHERE slug=?", (slug,))
        conn.commit()
        st.rerun()