import datetime as dt
import json
import os
import numpy as np
import pandas as pd
import requests
import yfinance as yf

CFG = {
    "timeframe": "15m",
    "min_adx": 18.0,
    "swing_lookback": 12,        # Pichhli 12 candles ke SL zones check karega
    "hunt_buffer_atr": 0.85,     # Sabke SL zone se 0.85x ATR aur safe doori
    "min_sl_atr": 1.4,           # Minimum safe SL distance
    "rr_targets": (1.5, 2.5, 4.0),
    "cooldown_minutes": 45,
    "telegram_token": "9019385803:AAGViyUCiSHR5QhRHzGYbfIZEkMucVkL4vo",
    "telegram_chat_id": "8614440597",
    "state_file": "bot_state.json",
}

ASSETS = {
    # --- TOP 22 CRYPTO COINS (24x7) ---
    "BTCUSD":   {"yf": "BTC-USD",   "type": "CRYPTO", "dec": 2},
    "ETHUSD":   {"yf": "ETH-USD",   "type": "CRYPTO", "dec": 2},
    "SOLUSD":   {"yf": "SOL-USD",   "type": "CRYPTO", "dec": 2},
    "XRPUSD":   {"yf": "XRP-USD",   "type": "CRYPTO", "dec": 4},
    "BNBUSD":   {"yf": "BNB-USD",   "type": "CRYPTO", "dec": 2},
    "DOGEUSD":  {"yf": "DOGE-USD",  "type": "CRYPTO", "dec": 5},
    "ADAUSD":   {"yf": "ADA-USD",   "type": "CRYPTO", "dec": 4},
    "AVAXUSD":  {"yf": "AVAX-USD",  "type": "CRYPTO", "dec": 2},
    "LINKUSD":  {"yf": "LINK-USD",  "type": "CRYPTO", "dec": 3},
    "DOTUSD":   {"yf": "DOT-USD",   "type": "CRYPTO", "dec": 3},
    "TRXUSD":   {"yf": "TRX-USD",   "type": "CRYPTO", "dec": 5},
    "MATICUSD": {"yf": "POL-USD",   "type": "CRYPTO", "dec": 4},
    "LTCUSD":   {"yf": "LTC-USD",   "type": "CRYPTO", "dec": 2},
    "BCHUSD":   {"yf": "BCH-USD",   "type": "CRYPTO", "dec": 2},
    "ATOMUSD":  {"yf": "ATOM-USD",  "type": "CRYPTO", "dec": 3},
    "NEARUSD":  {"yf": "NEAR-USD",  "type": "CRYPTO", "dec": 3},
    "APTUSD":   {"yf": "APT-USD",   "type": "CRYPTO", "dec": 3},
    "ARBUSD":   {"yf": "ARB-USD",   "type": "CRYPTO", "dec": 4},
    "OPUSD":    {"yf": "OP-USD",    "type": "CRYPTO", "dec": 4},
    "SUIUSD":   {"yf": "SUI-USD",   "type": "CRYPTO", "dec": 4},
    "INJUSD":   {"yf": "INJ-USD",   "type": "CRYPTO", "dec": 3},
    "TONUSD":   {"yf": "TON11419-USD", "type": "CRYPTO", "dec": 3},

    # --- GLOBAL INDICES & METALS ---
    "NASDAQ100": {"yf": "NQ=F",     "type": "INDEX",  "dec": 2},
    "SP500":     {"yf": "ES=F",     "type": "INDEX",  "dec": 2},
    "DOWJONES":  {"yf": "YM=F",     "type": "INDEX",  "dec": 2},
    "GOLD":      {"yf": "GC=F",     "type": "METAL",  "dec": 2},
    "SILVER":    {"yf": "SI=F",     "type": "METAL",  "dec": 3},
    "DXY":       {"yf": "DX-Y.NYB", "type": "INDEX",  "dec": 3},
}

TIPS = [
    "Smart SL: Retail traders ke swing low/high ke paas liquidity sweep hota hai, isliye SL hamesha wick zone ke bahar rakhein.",
    "Jab DXY (US Dollar Index) girta hai, tab BTC, ETH aur NASDAQ mein strong bullish rally aane ke chances badh jate hain.",
    "Target 1 hit hote hi 50% profit book karke SL ko Entry price par shift kar dein — trade 100% risk-free ho jayega.",
    "High Volume ke saath EMA 9/15 crossover sabse zyada accurate hota hai; low volume breakout se bachein.",
]

def load_state():
    if os.path.exists(CFG["state_file"]):
        try:
            with open(CFG["state_file"], "r") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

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
        requests.post(url, json={"chat_id": CFG["telegram_chat_id"], "text": msg, "parse_mode": "HTML"}, timeout=10)
    except Exception as e:
        print("Telegram Error:", e)

def fetch_data(yf_symbol, interval="15m", period="5d"):
    try:
        df = yf.download(yf_symbol, period=period, interval=interval, progress=False, auto_adjust=True)
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        cols = [c for c in ["open", "high", "low", "close", "volume"] if c in [col.lower() for col in df.columns]]
        df = df.rename(columns=str.lower)[cols].dropna()
        if "volume" not in df.columns:
            df["volume"] = 1.0
        if df.index.tz is not None:
            df.index = df.index.tz_convert("UTC").tz_localize(None)
        return df.iloc[:-1].copy()
    except Exception:
        return None

def add_indicators(df):
    c = df["close"]
    df["ema9"] = c.ewm(span=9, adjust=False).mean()
    df["ema15"] = c.ewm(span=15, adjust=False).mean()
    df["ema50"] = c.ewm(span=50, adjust=False).mean()

    delta = c.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    df["rsi"] = 100 - (100 / (1 + gain / loss.replace(0, np.nan)))

    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - c.shift()).abs(),
        (df["low"] - c.shift()).abs()
    ], axis=1).max(axis=1)
    df["atr"] = tr.ewm(alpha=1/14, adjust=False).mean()

    up = df["high"].diff()
    dn = -df["low"].diff()
    pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    mdm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    pdi = 100 * pdm.ewm(alpha=1/14, adjust=False).mean() / df["atr"]
    mdi = 100 * mdm.ewm(alpha=1/14, adjust=False).mean() / df["atr"]
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    df["adx"] = dx.ewm(alpha=1/14, adjust=False).mean()

    df["vol_ma"] = df["volume"].rolling(20).mean()
    return df

def avoid_round_number(price, dec, direction):
    """Exact .00 round number SL hunting se bachne ke liye slight shift."""
    rounded = round(price, dec)
    if dec >= 2 and abs(rounded - round(rounded)) < (10 ** (-dec + 1)):
        shift = round(0.17 * (10 ** (-dec + 2)), dec)
        return round(rounded - shift, dec) if direction == "BUY" else round(rounded + shift, dec)
    return rounded

def analyze_pair(symbol, meta):
    df = fetch_data(meta["yf"], interval=CFG["timeframe"], period="5d")
    if df is None or len(df) < 60:
        return None
    df = add_indicators(df)
    curr, prev = df.iloc[-1], df.iloc[-2]

    if pd.isna(curr["adx"]) or curr["adx"] < CFG["min_adx"]:
        return None

    bull_cross = prev["ema9"] <= prev["ema15"] and curr["ema9"] > curr["ema15"]
    bear_cross = prev["ema9"] >= prev["ema15"] and curr["ema9"] < curr["ema15"]

    direction = None
    if bull_cross and curr["close"] > curr["ema50"] and 50 <= curr["rsi"] <= 72 and curr["close"] > curr["open"]:
        direction = "BUY"
    elif bear_cross and curr["close"] < curr["ema50"] and 28 <= curr["rsi"] <= 50 and curr["close"] < curr["open"]:
        direction = "SELL"

    if not direction:
        return None

    dec = meta["dec"]
    entry = round(float(curr["close"]), dec)
    atr = float(curr["atr"])
    lookback = df.iloc[-CFG["swing_lookback"]:]
    r1, r2, r3 = CFG["rr_targets"]

    # --- SMART ANTI-HUNT STOP-LOSS CALCULATION ---
    if direction == "BUY":
        retail_sl_zone = float(lookback["low"].min())  # Jahan sabke BUY SL lage hain
        raw_sl = min(retail_sl_zone - (atr * CFG["hunt_buffer_atr"]), entry - (atr * CFG["min_sl_atr"]))
        sl = avoid_round_number(raw_sl, dec, "BUY")
        sl_dist = entry - sl
        t1 = round(entry + sl_dist * r1, dec)
        t2 = round(entry + sl_dist * r2, dec)
        t3 = round(entry + sl_dist * r3, dec)
        sl_note = f"Below Swing Low ({round(retail_sl_zone, dec)}) + Buffer"
    else:
        retail_sl_zone = float(lookback["high"].max()) # Jahan sabke SELL SL lage hain
        raw_sl = max(retail_sl_zone + (atr * CFG["hunt_buffer_atr"]), entry + (atr * CFG["min_sl_atr"]))
        sl = avoid_round_number(raw_sl, dec, "SELL")
        sl_dist = sl - entry
        t1 = round(entry - sl_dist * r1, dec)
        t2 = round(entry - sl_dist * r2, dec)
        t3 = round(entry - sl_dist * r3, dec)
        sl_note = f"Above Swing High ({round(retail_sl_zone, dec)}) + Buffer"

    vol_status = "High Surge 🔥" if curr["volume"] > curr["vol_ma"] else "Normal ✅"
    time_ist = (curr.name + pd.Timedelta(hours=5, minutes=30)).strftime("%d-%b %I:%M %p IST")
    emoji = "🟢🚀" if direction == "BUY" else "🔴🔻"
    tip = TIPS[int(dt.datetime.now().timestamp()) % len(TIPS)]

    return (
        f"{emoji} <b>CONFIRMED {direction}: {symbol}</b> ({meta['type']})\n"
        f"⏰ <b>Time:</b> {time_ist} (15m Closed)\n"
        f"📌 <b>Setup:</b> EMA 9/15 {direction} Cross + 50 EMA Trend\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🎯 <b>Entry:</b> {entry}\n"
        f"🛡️ <b>Smart {direction} SL:</b> {sl}\n"
        f"   <i>({sl_note})</i>\n"
        f"✅ <b>Target 1:</b> {t1} (1:1.5)\n"
        f"✅ <b>Target 2:</b> {t2} (1:2.5)\n"
        f"✅ <b>Target 3:</b> {t3} (1:4.0)\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📊 <b>ADX:</b> {curr['adx']:.1f} | <b>RSI:</b> {curr['rsi']:.1f} | <b>Vol:</b> {vol_status}\n\n"
        f"💡 <i>{tip}</i>"
    )

def is_market_open(asset_type):
    if asset_type == "CRYPTO":
        return True
    now_utc = dt.datetime.now(dt.timezone.utc)
    if now_utc.weekday() == 5 or (now_utc.weekday() == 6 and now_utc.hour < 22):
        return False
    return True

def run_scanner():
    state = load_state()
    now_ts = dt.datetime.now(dt.timezone.utc).timestamp()
    found = 0

    for sym, meta in ASSETS.items():
        if not is_market_open(meta["type"]):
            continue
        last_sent = state.get(sym, 0)
        if (now_ts - last_sent) < (CFG["cooldown_minutes"] * 60):
            continue

        msg = analyze_pair(sym, meta)
        if msg:
            send_telegram(msg)
            state[sym] = now_ts
            found += 1

    save_state(state)
    print(f"Smart Anti-Hunt scan complete. Signals sent: {found}")

if __name__ == "__main__":
    run_scanner()
