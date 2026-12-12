# fetch_intraday.py v1.0
# 簡述：盤中即時股價抓取器（yfinance），輸出 quotes/latest.json 供 GitHub Pages 前端讀取，取代已停用的 Cloud Run/GCS 路線。
import json
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from generate_nvidia_report import TICKER_MAP  # noqa: E402
import yfinance as yf  # noqa: E402

TW = ZoneInfo("Asia/Taipei")
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "quotes", "latest.json")


def fetch_one(symbol):
    t = yf.Ticker(symbol)
    price = None
    market_time = None
    # 盤中最新價：5 分鐘線最後一根
    intraday_volume = 0.0
    try:
        intraday = t.history(period="1d", interval="5m", auto_adjust=False)
        if intraday is not None and not intraday.empty:
            price = float(intraday["Close"].iloc[-1])
            market_time = intraday.index[-1]
            intraday_volume = float(intraday["Volume"].sum())
    except Exception:
        pass
    # 日線：昨收與市場日期
    prev_close = None
    market_date = None
    daily = t.history(period="5d", interval="1d", auto_adjust=False)
    if daily is None or daily.empty:
        raise RuntimeError("日線無資料")
    closes = daily["Close"]
    last_date = daily.index[-1].date()
    today_tw = datetime.now(TW).date()
    if price is None:
        price = float(closes.iloc[-1])
    if last_date < today_tw and len(closes) >= 2:
        prev_close = float(closes.iloc[-2])
        market_date = last_date
    elif last_date == today_tw and len(closes) >= 2:
        prev_close = float(closes.iloc[-2])
        market_date = last_date
    else:
        prev_close = float(closes.iloc[-1])
        market_date = last_date
    volume = 0.0
    try:
        fi = t.fast_info
        volume = intraday_volume or float(fi.get("last_volume") or fi.get("volume") or 0)
        if not prev_close:
            prev_close = float(fi.get("previous_close") or prev_close)
    except Exception:
        pass
    change = round(price - prev_close, 4) if prev_close else 0.0
    change_pct = round(change / prev_close * 100, 4) if prev_close else 0.0
    mtime = market_time.strftime("%Y-%m-%d %H:%M:%S") if market_time is not None else f"{market_date} 13:30:00"
    return {
        "price": round(price, 4),
        "previous_close": round(prev_close, 4) if prev_close else None,
        "change": change,
        "change_pct": change_pct,
        "volume": volume,
        "market_date": str(market_date),
        "market_time": mtime,
        "source": "Yahoo Finance (yfinance 5m + 1d)",
    }


def main():
    limit = int(os.environ.get("INTRADAY_LIMIT", "0") or 0)
    items = list(TICKER_MAP.items())
    if limit:
        items = items[:limit]
    quotes, by_code, errors = {}, {}, {}
    for name, symbol in items:
        try:
            q = fetch_one(symbol)
            q_full = {"symbol": symbol, "name": name, **q}
            quotes[symbol] = q_full
            by_code[symbol.split(".")[0]] = q_full
            print(f"  OK {name} ({symbol}): {q['price']}")
        except Exception as e:
            errors[symbol] = str(e)
            print(f"  FAIL {name} ({symbol}): {e}")
    now_tw = datetime.now(TW)
    payload = {
        "data_date": (quotes.get("2330.TW") or {}).get("market_date") or str(now_tw.date()),
        "updated_at_taipei": now_tw.strftime("%Y-%m-%d %H:%M:%S"),
        "updated_at_utc": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S+00:00"),
        "source": "GitHub Actions intraday (yfinance), replaces Cloud Run/GCS",
        "status": {"target_count": len(items), "updated_count": len(quotes), "failed_count": len(errors)},
        "quotes": quotes,
        "by_code": by_code,
        "errors": errors,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, sort_keys=True)
    print(f"Done: {len(quotes)}/{len(items)} -> {OUT}")
    if len(quotes) < len(items) * 0.5:
        print("Too many failures; payload written but exiting 1 for workflow visibility")
        sys.exit(1)


if __name__ == "__main__":
    main()
