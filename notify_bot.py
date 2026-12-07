import os
import requests
from valuation_engine import analyze_stock

# 自選股清單：{代號: (名稱, 自訂目標進場上限價; 若填 None 則自動套用系統安全邊際價)}
WATCHLIST = {
    "6213": ("聯茂", 590),
    "8021": ("尖點", 295),
    "2455": ("全新", 348),
    "6531": ("愛普*", 555),
    "4576": ("大銀微系統", 215),
    "4571": ("鈞興-KY", 155),
}

def send_telegram(message: str):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    requests.post(url, json={"chat_id": chat_id, "text": message, "parse_mode": "Markdown"}, timeout=15)

def main():
    alerts = []
    summaries = []

    for code, (label, custom_target) in WATCHLIST.items():
        try:
            res = analyze_stock(code, safety_margin=0.90)
            price = res["price"]
            target = custom_target or res["valuation"]["target_entry"]
            yld = res["current_yield"]
            avg_div = res["avg_div_5y"]

            if target and price <= target:
                alerts.append(f"🟢 *{label} ({code})* 現價 `{price}` ≤ 目標 `{target}` | 近5年均息 {avg_div}元 ({yld}%)")
            else:
                summaries.append(f"⚪ {label} ({code}) 現價 `{price}` (目標 `{target}`) | 殖利率 {yld}%")
        except Exception as e:
            summaries.append(f"⚠️ {label} ({code}) 抓取失敗: {e}")

    header = "📊 *台股盤後合理進場價掃描報告*\n\n"
    body_alert = "*【🔥 觸及合理進場價】*\n" + ("\n".join(alerts) if alerts else "今日無標的跌入目標區間") + "\n\n"
    body_watch = "*【👀 持續觀察清單】*\n" + "\n".join(summaries)
    send_telegram(header + body_alert + body_watch)

if __name__ == "__main__":
    main()
