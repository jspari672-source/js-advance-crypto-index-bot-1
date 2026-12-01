import os
import json
import datetime as dt
import numpy as np
import pandas as pd
import requests
import yfinance as yf

# ==========================================================
# 1. TELEGRAM & STRATEGY CONFIGURATION (JS MASTER CRYPTO & INDEX)
# ==========================================================
CFG = {
    "telegram_token": "9019385803:AAGViyUCiSHR5QhRHzGYbfIZEkMucVkL4vo",  # <-- Yahan apna JS Master Crypto & Index ka poora token daalein
    "telegram_chat_id": "8614440597",
    "timeframe": "15m",          # 15-minute accurate candle confirmation
    "ema_fast": 9,               # EMA 9
    "ema_slow": 15,              # EMA 15
    "ema_trend": 50,             # 50 EMA Major Trend Filter
    "min_adx": 18.0,             # Sideways market filter (Fake signal rokne ke liye)
    "atr_sl_mult": 1.4,          # Dynamic Stop-Loss
    "rr_targets": (1.5, 2.5, 4.0),
    "cooldown_minutes": 45,      # Ek coin par 45 min tak duplicate signal nahi aayega
    "state_file": "bot_state.json",
}

# ==========================================================
# 2. COMPLETE CRYPTO & GLOBAL INDEX UNIVERSE (28 ASSETS)
# ==========================================================
ASSETS = {
    # --- TOP CRYPTO COINS (24/7) ---
    "BTCUSD":  {"yf": "BTC-USD",  "type": "CRYPTO", "dec": 2},
    "ETHUSD":  {"yf": "ETH-USD",  "type": "CRYPTO", "dec": 2},
    "SOLUSD":  {"yf": "SOL-USD",  "type": "CRYPTO", "dec": 2},
    "XRPUSD":  {"yf": "XRP-USD",  "type": "CRYPTO", "dec": 4},
    "BNBUSD":  {"yf": "BNB-USD",  "type": "CRYPTO", "dec": 2},
    "DOGEUSD": {"yf": "DOGE-USD", "type": "CRYPTO", "dec": 5},
    "ADAUSD":  {"yf": "ADA-USD",  "type": "CRYPTO", "dec": 4},
    "AVAXUSD": {"yf": "AVAX-USD", "type": "CRYPTO", "dec": 2},
    "LINKUSD": {"yf": "LINK-USD", "type": "CRYPTO", "dec": 3},
    "DOTUSD":  {"yf": "DOT-USD",  "type": "CRYPTO", "dec": 3},
    "TRXUSD":  {"yf": "TRX-USD",  "type": "CRYPTO", "dec": 5},
    "LTCUSD":  {"yf": "LTC-USD",  "type": "CRYPTO", "dec": 2},
    "BCHUSD":  {"yf": "BCH-USD",  "type": "CRYPTO", "dec": 2},
    "UNIUSD":  {"yf": "UNI7083-USD", "type": "CRYPTO", "dec": 3},
    "NEARUSD": {"yf": "NEAR-USD", "type": "CRYPTO", "dec": 3},
    "APTUSD":  {"yf": "APT21794-USD", "type": "CRYPTO", "dec": 3},
    "SUIUSD":  {"yf": "SUI20947-USD", "type": "CRYPTO", "dec": 4},
    "ARBUSD":  {"yf": "ARB11841-USD", "type": "CRYPTO", "dec": 4},
    "OPUSD":   {"yf": "OP-USD",   "type": "CRYPTO", "dec": 4},
    "INJUSD":  {"yf": "INJ-USD",  "type": "CRYPTO", "dec": 3},
    "ATOMUSD": {"yf": "ATOM-USD", "type": "CRYPTO", "dec": 3},
    "FILUSD":  {"yf": "FIL-USD",  "type": "CRYPTO", "dec": 3},

    # --- GLOBAL INDICES & COMMODITIES ---
    "NASDAQ100": {"yf": "NQ=F",   "type": "INDEX",  "dec": 2},
    "SP500":     {"yf": "ES=F",   "type": "INDEX",  "dec": 2},
    "DOWJONES":  {"yf": "YM=F",   "type": "INDEX",  "dec": 2},
    "GOLD":      {"yf": "GC=F",   "type": "METAL",  "dec": 2},
    "SILVER":    {"yf": "SI=F",   "type": "METAL",  "dec": 3},
    "DXY_INDEX": {"yf": "DX-Y.NYB","type": "INDEX", "dec": 3},
}

MARKET_INSIGHTS = [
    "💡 *Pro Rule:* EMA 9/15 crossover jab 50 EMA ke direction mein hota hai, toh win-rate sabse high rehta hai. T1 hit hote hi SL ko Entry (Cost) par shift kar dein.",
    "💡 *Market Knowledge:* Jab DXY (US Dollar Index) girta hai, tab BTC, ETH aur NASDAQ mein strong bullish rally aane ke chances badh jate hain.",
    "💡 *Risk Control:* Ek trade mein apni total capital ka sirf 1%–2% risk lein. Revenge trading se bachein, sirf confirmed close candle par entry lein.",
    "💡 *Volatility Tip:* US Market opening (7:00 PM – 9:30 PM IST) ke dauran Crypto aur NASDAQ mein sabse tez momentum milta hai.",
    "💡 *Trailing Profit:* T1 (1:1.5 RR) par 50% quantity book karein aur baaki 50% ko T2 aur T3 ke liye trail karein.",
]

def load_state():
    if os.path.exists(CFG["state_file"]):
        try:
            with open(CFG["state_file"], "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {"last_signals": {}, "tip_idx": 0}

def save_state(state):
    try:
        with open(CFG["state_file"], "w") as f:
            json.dump(state, f, indent=2)
    except Exception as e:
        print("State save error:", e)

def send_telegram(msg):
    print(msg)
    url = f"https://api.telegram.org/bot{CFG['telegram_token']}/sendMessage"
    try:
        r = requests.post(
            url,
            json={"chat_id": CFG["telegram_chat_id"], "text": msg, "parse_mode": "Markdown"},
            timeout=15,
        )
        if r.status_code != 200:
            print("Telegram API Response:", r.text)
    except Exception as e:
        print("Telegram Error:", e)

def fetch_candles(yf_symbol, interval="15m", period="5d"):
    try:
        df = yf.download(yf_symbol, period=period, interval=interval, progress=False, auto_adjust=True)
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna()
        if len(df) < 60:
            return None
        if df.index.tz is not None:
            df.index = df.index.tz_convert("UTC").tz_localize(None)
        # Sirf Closed Candle return karein taaki fake intra-candle signal na aaye
        return df.iloc[:-1].copy()
    except Exception:
        return None

def compute_indicators(df):
    c = df["close"]
    df["ema9"] = c.ewm(span=CFG["ema_fast"], adjust=False).mean()
    df["ema15"] = c.ewm(span=CFG["ema_slow"], adjust=False).mean()
    df["ema50"] = c.ewm(span=CFG["ema_trend"], adjust=False).mean()

    # RSI (14)
    delta = c.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    df["rsi"] = 100 - (100 / (1 + gain / loss.replace(0, np.nan)))

    # MACD Histogram
    ema12 = c.ewm(span=12, adjust=False).mean()
    ema26 = c.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    df["macd_hist"] = macd - macd.ewm(span=9, adjust=False).mean()

    # ATR (14)
    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - c.shift()).abs(),
        (df["low"] - c.shift()).abs(),
    ], axis=1).max(axis=1)
    df["atr"] = tr.ewm(alpha=1/14, adjust=False).mean()

    # ADX (14)
    up = df["high"].diff()
    dn = -df["low"].diff()
    pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    mdm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    pdi = 100 * pdm.ewm(alpha=1/14, adjust=False).mean() / df["atr"]
    mdi = 100 * mdm.ewm(alpha=1/14, adjust=False).mean() / df["atr"]
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    df["adx"] = dx.ewm(alpha=1/14, adjust=False).mean()

    # Volume Moving Average
    df["vol_ma"] = df["volume"].rolling(20).mean()
    return df

def check_signal(symbol, meta):
    df = fetch_candles(meta["yf"], interval=CFG["timeframe"], period="5d")
    if df is None:
        return None
    df = compute_indicators(df)
    curr = df.iloc[-1]
    prev = df.iloc[-2]
    prev2 = df.iloc[-3]

    if pd.isna(curr["adx"]) or curr["adx"] < CFG["min_adx"]:
        return None

    # Fresh EMA 9 & 15 Crossover (Current ya Pichhli 1 candle mein cross hua ho)
    bull_cross = (prev["ema9"] <= prev["ema15"] and curr["ema9"] > curr["ema15"]) or \
                 (prev2["ema9"] <= prev2["ema15"] and prev["ema9"] > prev["ema15"] and curr["ema9"] > curr["ema15"])

    bear_cross = (prev["ema9"] >= prev["ema15"] and curr["ema9"] < curr["ema15"]) or \
                 (prev2["ema9"] >= prev2["ema15"] and prev["ema9"] < prev["ema15"] and curr["ema9"] < curr["ema15"])

    direction = None
    reason = ""

    # STRICT BUY CONFIRMATION (Fake Signal Filter)
    if (
        bull_cross
        and curr["close"] > curr["ema15"]
        and curr["close"] > curr["ema50"]          # Major Trend Bullish
        and 50 <= curr["rsi"] <= 72                # Strong Bullish Momentum (Overbought nahi)
        and curr["macd_hist"] > 0                  # MACD Positive
        and curr["close"] > curr["open"]           # Green Candle Close
    ):
        direction = "BUY"
        reason = "EMA 9/15 Bullish Cross + Above 50 EMA + Green Candle"

    # STRICT SELL CONFIRMATION (Fake Signal Filter)
    elif (
        bear_cross
        and curr["close"] < curr["ema15"]
        and curr["close"] < curr["ema50"]          # Major Trend Bearish
        and 28 <= curr["rsi"] <= 50                # Strong Bearish Momentum (Oversold nahi)
        and curr["macd_hist"] < 0                  # MACD Negative
        and curr["close"] < curr["open"]           # Red Candle Close
    ):
        direction = "SELL"
        reason = "EMA 9/15 Bearish Cross + Below 50 EMA + Red Candle"

    if not direction:
        return None

    dec = meta["dec"]
    entry = round(float(curr["close"]), dec)
    sl_dist = float(curr["atr"]) * CFG["atr_sl_mult"]
    r1, r2, r3 = CFG["rr_targets"]

    if direction == "BUY":
        sl = round(entry - sl_dist, dec)
        t1 = round(entry + sl_dist * r1, dec)
        t2 = round(entry + sl_dist * r2, dec)
        t3 = round(entry + sl_dist * r3, dec)
    else:
        sl = round(entry + sl_dist, dec)
        t1 = round(entry - sl_dist * r1, dec)
        t2 = round(entry - sl_dist * r2, dec)
        t3 = round(entry - sl_dist * r3, dec)

    vol_status = "High Surge 🔥" if (curr["vol_ma"] > 0 and curr["volume"] > curr["vol_ma"]) else "Normal ✅"
    time_ist = (curr.name + pd.Timedelta(hours=5, minutes=30)).strftime("%d-%b %I:%M %p IST")
    emoji = "🟢🚀" if direction == "BUY" else "🔴📉"

    return {
        "direction": direction,
        "candle_time": str(curr.name),
        "text": (
            f"{emoji} *CONFIRMED {direction}: {symbol}* ({meta['type']})\n"
            f"⏰ *Time:* {time_ist} (15m Closed)\n"
            f"📌 *Setup:* {reason}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🎯 *Entry:* `{entry}`\n"
            f"🛑 *Stop-Loss:* `{sl}`\n"
            f"✅ *Target 1:* `{t1}` (1:1.5)\n"
            f"✅ *Target 2:* `{t2}` (1:2.5)\n"
            f"✅ *Target 3:* `{t3}` (1:4.0)\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📊 *ADX:* {curr['adx']:.1f} | *RSI:* {curr['rsi']:.1f} | *Vol:* {vol_status}"
        ),
    }

def is_market_open(asset_type):
    if asset_type == "CRYPTO":
        return True
    now_utc = dt.datetime.now(dt.timezone.utc)
    if now_utc.weekday() == 5 or (now_utc.weekday() == 6 and now_utc.hour < 22):
        return False
    return True

def main():
    state = load_state()
    now_utc = dt.datetime.now(dt.timezone.utc)
    signals_sent = 0

    for sym, meta in ASSETS.items():
        if not is_market_open(meta["type"]):
            continue

        # Cooldown Check (Taaki ek hi coin par baar-baar repeat message na aaye)
        last_info = state["last_signals"].get(sym)
        if last_info:
            last_ts = dt.datetime.fromisoformat(last_info["ts"])
            mins_passed = (now_utc - last_ts).total_seconds() / 60.0
            if mins_passed < CFG["cooldown_minutes"]:
                continue

        sig = check_signal(sym, meta)
        if sig:
            tip = MARKET_INSIGHTS[state["tip_idx"] % len(MARKET_INSIGHTS)]
            state["tip_idx"] += 1
            full_msg = f"{sig['text']}\n\n{tip}"
            send_telegram(full_msg)

            state["last_signals"][sym] = {
                "ts": now_utc.isoformat(),
                "dir": sig["direction"],
                "candle": sig["candle_time"],
            }
            signals_sent += 1

    save_state(state)
    print(f"Scan complete. Confirmed signals sent: {signals_sent}")

if __name__ == "__main__":
    main()
