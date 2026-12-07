import os
import datetime
import requests
import yfinance as yf
import pandas as pd

def fetch_tw_stock(code: str):
    """自動嘗試上市 (.TW) 與上櫃 (.TWO) 代號，並抓 6 個月歷史 K 線"""
    code = str(code).strip().upper().replace(".TW", "").replace(".TWO", "")
    for suffix in [".TW", ".TWO"]:
        ticker_id = f"{code}{suffix}"
        stock = yf.Ticker(ticker_id)
        hist = stock.history(period="6mo")
        if not hist.empty and len(hist) >= 20:
            return stock, ticker_id, hist
    raise ValueError(f"找不到足夠資料的台股代號：{code}")

def calc_technicals(hist: pd.DataFrame):
    """計算均線支撐與標準台股 KD(9,3,3)"""
    df = hist.copy()
    df["MA5"] = df["Close"].rolling(5).mean()
    df["MA10"] = df["Close"].rolling(10).mean()
    df["MA20"] = df["Close"].rolling(20).mean()
    df["MA60"] = df["Close"].rolling(60).mean()

    # 計算 9 日 KD (台股標準 1/3 平滑法)
    low_9 = df["Low"].rolling(9).min()
    high_9 = df["High"].rolling(9).max()
    denom = (high_9 - low_9).replace(0, pd.NA)
    rsv = ((df["Close"] - low_9) / denom * 100).fillna(50.0)

    k_vals, d_vals = [50.0], [50.0]
    for r in rsv.iloc[1:]:
        k = (2 / 3) * k_vals[-1] + (1 / 3) * float(r)
        d = (2 / 3) * d_vals[-1] + (1 / 3) * k
        k_vals.append(k)
        d_vals.append(d)

    df["K"], df["D"] = k_vals, d_vals
    last, prev = df.iloc[-1], df.iloc[-2]
    price = float(last["Close"])
    ma10 = float(last["MA10"]) if pd.notna(last["MA10"]) else 0
    ma20 = float(last["MA20"]) if pd.notna(last["MA20"]) else 0
    ma60 = float(last["MA60"]) if pd.notna(last["MA60"]) else 0

    # 技術訊號判定
    kd_golden = (last["K"] > last["D"]) and (prev["K"] <= prev["D"]) and (last["K"] < 40)
    kd_oversold = last["K"] < 25
    ma20_support = ma20 > 0 and (0 <= (price - ma20) / ma20 <= 0.03)
    ma60_support = ma60 > 0 and (0 <= (price - ma60) / ma60 <= 0.03)

    tags = []
    if kd_golden:
        tags.append(f"KD低檔金叉(K={last['K']:.1f})")
    elif kd_oversold:
        tags.append(f"KD超賣區(K={last['K']:.1f})")
    if ma20_support:
        tags.append(f"回測月線支撐({ma20:.1f})")
    if ma60_support:
        tags.append(f"回測季線支撐({ma60:.1f})")

    return {
        "k": round(float(last["K"]), 1),
        "d": round(float(last["D"]), 1),
        "ma10": round(ma10, 1),
        "ma20": round(ma20, 1),
        "ma60": round(ma60, 1),
        "kd_signal": kd_golden or kd_oversold,
        "ma_support": ma20_support or ma60_support,
        "tech_tags": tags,
    }

def fetch_chips(code: str):
    """透過免費 FinMind API 抓近 15 日投信與外資連買天數"""
    start_date = (datetime.date.today() - datetime.timedelta(days=25)).strftime("%Y-%m-%d")
    params = {
        "dataset": "TaiwanStockInstitutionalInvestorsBuySell",
        "data_id": code,
        "start_date": start_date,
    }
    token = os.environ.get("FINMIND_TOKEN")
    if token:
        params["token"] = token

    try:
        resp = requests.get("https://api.finmindtrade.com/api/v4/data", params=params, timeout=15).json()
        rows = resp.get("data", [])
        if not rows:
            return {"trust_streak": 0, "foreign_streak": 0, "trust_today": 0, "foreign_today": 0, "chip_tags": []}

        df = pd.DataFrame(rows)
        df["net"] = (df["buy"] - df["sell"]) / 1000.0  # 換算為「張」

        def calc_streak(investor_name: str):
            sub = df[df["name"] == investor_name].groupby("date")["net"].sum().sort_index(ascending=False)
            if sub.empty:
                return 0, 0
            today_net = int(round(sub.iloc[0]))
            streak = 0
            for val in sub:
                if val > 0:
                    streak += 1
                else:
                    break
            return streak, today_net

        trust_streak, trust_today = calc_streak("Investment_Trust")
        foreign_streak, foreign_today = calc_streak("Foreign_Investor")

        tags = []
        if trust_streak >= 2:
            tags.append(f"投信連買{trust_streak}日(今{trust_today:+}張)")
        elif trust_today > 0:
            tags.append(f"投信買超({trust_today:+}張)")
        if foreign_streak >= 2:
            tags.append(f"外資連買{foreign_streak}日(今{foreign_today:+}張)")

        return {
            "trust_streak": trust_streak,
            "foreign_streak": foreign_streak,
            "trust_today": trust_today,
            "foreign_today": foreign_today,
            "chip_tags": tags,
        }
    except Exception:
        return {"trust_streak": 0, "foreign_streak": 0, "trust_today": 0, "foreign_today": 0, "chip_tags": []}

def analyze_stock(code: str, safety_margin: float = 0.90, pe_low=12, pe_fair=16, pe_high=22):
    """整合估價、配息、技術面與法人籌碼"""
    stock, ticker_id, hist = fetch_tw_stock(code)
    price = float(hist["Close"].iloc[-1])
    info = stock.info or {}

    name = info.get("shortName") or info.get("longName") or ticker_id
    trailing_eps = info.get("trailingEps") or 0
    forward_eps = info.get("forwardEps") or trailing_eps
    book_value = info.get("bookValue") or 0

    # 歷年配息
    divs = stock.dividends
    div_table = pd.DataFrame(columns=["年度", "現金股利(元)", "以現價換算殖利率(%)"])
    avg_div_5y, latest_div = 0.0, 0.0
    if divs is not None and not divs.empty:
        divs_df = divs.reset_index()
        divs_df["年度"] = pd.to_datetime(divs_df["Date"]).dt.year
        annual = divs_df.groupby("年度")["Dividends"].sum().reset_index()
        annual.columns = ["年度", "現金股利(元)"]
        annual = annual.sort_values("年度", ascending=False).head(10)
        annual["現金股利(元)"] = annual["現金股利(元)"].round(2)
        annual["以現價換算殖利率(%)"] = (annual["現金股利(元)"] / price * 100).round(2)
        div_table = annual.reset_index(drop=True)
        avg_div_5y = float(annual.head(5)["現金股利(元)"].mean())
        latest_div = float(annual.iloc[0]["現金股利(元)"])

    # 三大估價模型
    yield_cheap = round(avg_div_5y / 0.06, 1) if avg_div_5y > 0 else None
    yield_fair = round(avg_div_5y / 0.05, 1) if avg_div_5y > 0 else None
    yield_expensive = round(avg_div_5y / 0.04, 1) if avg_div_5y > 0 else None

    eps_base = forward_eps if forward_eps and forward_eps > 0 else trailing_eps
    pe_cheap = round(eps_base * pe_low, 1) if eps_base > 0 else None
    pe_fair_p = round(eps_base * pe_fair, 1) if eps_base > 0 else None
    pe_expensive = round(eps_base * pe_high, 1) if eps_base > 0 else None

    pbr_cheap = round(book_value * 1.5, 1) if book_value > 0 else None
    pbr_fair = round(book_value * 2.5, 1) if book_value > 0 else None

    base_fair = pe_fair_p or yield_fair or pbr_fair
    target_entry = round(base_fair * safety_margin, 1) if base_fair else None

    return {
        "code": code,
        "ticker": ticker_id,
        "name": name,
        "price": round(price, 2),
        "trailing_eps": round(trailing_eps, 2),
        "forward_eps": round(forward_eps, 2),
        "book_value": round(book_value, 2),
        "avg_div_5y": round(avg_div_5y, 2),
        "latest_div": round(latest_div, 2),
        "current_yield": round(latest_div / price * 100, 2) if price > 0 else 0.0,
        "valuation": {
            "yield": (yield_cheap, yield_fair, yield_expensive),
            "pe": (pe_cheap, pe_fair_p, pe_expensive),
            "pbr": (pbr_cheap, pbr_fair),
            "target_entry": target_entry,
        },
        "technicals": calc_technicals(hist),
        "chips": fetch_chips(code),
        "div_table": div_table,
    }
