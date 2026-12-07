import streamlit as st
from valuation_engine import analyze_stock

st.set_page_config(page_title="台股合理價與配息分析系統", layout="wide")
st.title("📈 台股合理進場價 & 歷年配息分析系統")

# 側邊欄參數設定
with st.sidebar:
    st.header("⚙️ 估價參數設定")
    stock_code = st.text_input("輸入台股代號", value="6213", help="例如：6213 聯茂、8021 尖點、2455 全新、4571 鈞興-KY")
    safety_margin = st.slider("安全邊際折數（目標進場價）", 0.75, 1.00, 0.90, 0.05)
    pe_low = st.number_input("便宜本益比 (倍)", value=12, min_value=5, max_value=40)
    pe_fair = st.number_input("合理本益比 (倍)", value=16, min_value=8, max_value=50)
    pe_high = st.number_input("昂貴本益比 (倍)", value=22, min_value=10, max_value=60)
    run_btn = st.button("🔍 開始分析", type="primary", use_container_width=True)

if stock_code:
    try:
        with st.spinner("正在抓取最新股價與配息資料..."):
            data = analyze_stock(stock_code, safety_margin, pe_low, pe_fair, pe_high)

        st.subheader(f"{data['name']} ({data['ticker']})")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("最新收盤價", f"{data['price']} 元")
        c2.metric("建議進場價 (含安全邊際)", f"{data['valuation']['target_entry'] or 'N/A'} 元")
        c3.metric("近 5 年平均股利", f"{data['avg_div_5y']} 元")
        c4.metric("最新換算殖利率", f"{data['current_yield']}%")

        # 狀態判定燈號
        target = data["valuation"]["target_entry"]
        if target:
            if data["price"] <= target:
                st.success(f"🟢 目前現價 ({data['price']}) 已低於安全邊際進場價 ({target})，進入可分批評估區間！")
            else:
                gap = round((data["price"] - target) / data["price"] * 100, 1)
                st.warning(f"🟡 目前高於建議進場價約 {gap}%，建議耐心等待拉回。")

        st.divider()
        col_left, col_right = st.columns([1, 1])

        with col_left:
            st.markdown("### 🎯 三大估價模型區間（元）")
            y_c, y_f, y_e = data["valuation"]["yield"]
            p_c, p_f, p_e = data["valuation"]["pe"]
            b_c, b_f = data["valuation"]["pbr"]
            st.table({
                "估價模型": ["本益比法 (成長股)", "殖利率法 (存股)", "股價淨值比法 (轉機股)"],
                "便宜價": [p_c, y_c, b_c],
                "合理價": [p_f, y_f, b_f],
                "昂貴價": [p_e, y_e, "—"],
            })
            st.caption(f"參考基準：前瞻/近四季 EPS = {data['forward_eps']} 元 ｜ 每股淨值 = {data['book_value']} 元")

        with col_right:
            st.markdown("### 💰 歷年配息紀錄")
            if not data["div_table"].empty:
                st.bar_chart(data["div_table"].set_index("年度")["現金股利(元)"])
                st.dataframe(data["div_table"], use_container_width=True, hide_index=True)
            else:
                st.info("查無近期現金配息紀錄。")

    except Exception as e:
        st.error(f"分析失敗：{e}")
