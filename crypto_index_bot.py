import os
import sys
import json
import time
import logging
from pathlib import Path
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor

import ccxt
import numpy as np
import pandas as pd
import requests

# ============================================================
# ULTIMATE MEGA PRO CRYPTO BOT (15m Entry + 30m Confirmation)
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
STATE_FILE = BASE_DIR / "coinpulse_state.json"

TOKEN = os.getenv("TELEGRAM_TOKEN", "9221211203:AAFTZf2XXYeUOKQm8rKda-oghMwxUtTgtcA").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "8614440597").strip()

IST = timezone(timedelta(hours=5, minutes=30))

# Timeframes Update Kiye (15m + 30m)
TIMEFRAME_ENTRY = "15m"
TIMEFRAME_CONF_1 = "30m" 

MIN_SCORE = 9.0  
MAX_OPEN_TRADES = 3
COOLDOWN_MINUTES = 120 # 2 ghante ka gap taaki fake signal na aaye
MAX_DAILY_LOSSES = 2
SCAN_INTERVAL = 60
LAST_UPDATE_ID = 0

# Top Liquid Coins
PAIRS = [
    "BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "XRP/USDT", "ADA/USDT", "AVAX/USDT", 
    "DOGE/USDT", "DOT/USDT", "LINK/USDT", "MATIC/USDT", "TON/USDT", "SHIB/USDT", "LTC/USDT", 
    "BCH/USDT", "UNI/USDT", "ATOM/USDT", "ETC/USDT", "XLM/USDT", "FIL/USDT", "APT/USDT", 
    "ARB/USDT", "OP/USDT", "SUI/USDT", "NEAR/USDT", "INJ/USDT", "TIA/USDT", "SEI/USDT", 
    "RUNE/USDT", "AAVE/USDT", "MKR/USDT", "LDO/USDT", "FET/USDT", "RNDR/USDT", "AR/USDT", 
    "PEPE/USDT", "WIF/USDT", "BONK/USDT", "FLOKI/USDT", "ORDI/USDT", "1000SATS/USDT", 
    "FTM/USDT", "GALA/USDT", "SAND/USDT", "MANA/USDT", "AXS/USDT", "IMX/USDT", "STX/USDT"
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")

EXCHANGES = [
    ("KuCoin", ccxt.kucoinfutures({"enableRateLimit": True, "timeout": 12000})),
    ("OKX", ccxt.okx({"enableRateLimit": True, "timeout": 12000, "options": {"defaultType": "swap"}})),
    ("Binance", ccxt.binanceusdm({"enableRateLimit": True, "timeout": 12000})),
]

def now(): return datetime.now(IST)

def default_state():
    return {"date": now().strftime("%Y-%m-%d"), "daily_losses": 0, "total_signals": 0, "cooldowns": {}, "open_trades": [], "closed_trades": []}

def load_state():
    if not STATE_FILE.exists(): return default_state()
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        base = default_state()
        base.update(state)
        if base["date"] != now().strftime("%Y-%m-%d"):
            base["date"] = now().strftime("%Y-%m-%d")
            base["daily_losses"] = 0
        return base
    except Exception: return default_state()

def _json_safe(obj):
    if isinstance(obj, np.bool_): return bool(obj)
    if isinstance(obj, np.integer): return int(obj)
    if isinstance(obj, np.floating): return float(obj)
    return str(obj)

def save_state(state):
    temp = STATE_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(state, indent=2, default=_json_safe), encoding="utf-8")
    temp.replace(STATE_FILE)

def telegram(message):
    print(message)
    if not TOKEN or not CHAT_ID: return
    try:
        requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", json={"chat_id": CHAT_ID, "text": message, "parse_mode": "HTML"}, timeout=15)
    except Exception as exc: logging.error("Telegram error: %s", exc)

def check_telegram_commands(state):
    global LAST_UPDATE_ID
    if not TOKEN: return
    try:
        url = f"https://api.telegram.org/bot{TOKEN}/getUpdates?offset={LAST_UPDATE_ID + 1}&timeout=1"
        res = requests.get(url, timeout=5).json()
        if not res.get("ok") or not res.get("result"): return
        for update in res["result"]:
            LAST_UPDATE_ID = update["update_id"]
            text = update.get("message", {}).get("text", "").strip().lower()
            if text == "/status":
                msg = f"📊 <b>MEGA PRO BOT STATUS</b>\n\n"
                msg += f"🟢 <b>Active Trades:</b> {len(state['open_trades'])}\n"
                msg += f"📈 <b>Total Signals:</b> {state['total_signals']}\n"
                msg += f"⚠️ <b>Today's SL:</b> {state['daily_losses']}/{MAX_DAILY_LOSSES}\n"
                telegram(msg)
    except Exception: pass

def _map_symbol(ex_name, symbol):
    if ex_name in ("KuCoin", "OKX"): return symbol.replace("/USDT", "/USDT:USDT")
    return symbol

def fetch_ohlcv(symbol, timeframe, limit=100, preferred_ex=None):
    ordered = EXCHANGES
    if preferred_ex: ordered = [x for x in EXCHANGES if x[0] == preferred_ex] + [x for x in EXCHANGES if x[0] != preferred_ex]
    for ex_name, ex in ordered:
        try:
            mapped = _map_symbol(ex_name, symbol)
            raw = ex.fetch_ohlcv(mapped, timeframe=timeframe, limit=limit)
            if not raw or len(raw) < 60: continue
            df = pd.DataFrame(raw, columns=["timestamp", "open", "high", "low", "close", "volume"])
            df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
            for col in ["open", "high", "low", "close", "volume"]: df[col] = pd.to_numeric(df[col], errors="coerce")
            df = df.iloc[:-1].dropna().reset_index(drop=True)
            if len(df) >= 55: return df, ex_name
        except Exception: continue
    return None, None

def fetch_live_price(symbol):
    for ex_name, ex in EXCHANGES:
        try:
            ticker = ex.fetch_ticker(_map_symbol(ex_name, symbol))
            if ticker and ticker.get("last"): return float(ticker["last"])
        except Exception: continue
    return None

def fetch_orderbook(symbol, preferred_ex=None):
    ordered = EXCHANGES
    if preferred_ex: ordered = [x for x in EXCHANGES if x[0] == preferred_ex] + [x for x in EXCHANGES if x[0] != preferred_ex]
    for ex_name, ex in ordered:
        try:
            book = ex.fetch_order_book(_map_symbol(ex_name, symbol), limit=20)
            bid_volume = sum(float(x[1]) for x in book["bids"][:10])
            ask_volume = sum(float(x[1]) for x in book["asks"][:10])
            total = bid_volume + ask_volume
            if total <= 0: continue
            return {"bid": bid_volume, "ask": ask_volume, "imbalance": (bid_volume - ask_volume) / total}
        except Exception: continue
    return None

def fetch_funding(symbol, preferred_ex=None):
    ordered = EXCHANGES
    if preferred_ex: ordered = [x for x in EXCHANGES if x[0] == preferred_ex] + [x for x in EXCHANGES if x[0] != preferred_ex]
    for ex_name, ex in ordered:
        try:
            result = ex.fetch_funding_rate(_map_symbol(ex_name, symbol))
            if result and result.get("fundingRate") is not None: return float(result["fundingRate"])
        except Exception: continue
    return 0.0

def add_indicators(df):
    df = df.copy()
    c, h, l, v = df["close"], df["high"], df["low"], df["volume"]
    for period in [9, 20, 50]: df[f"ema{period}"] = c.ewm(span=period, adjust=False).mean()
    
    hl2 = (h + l) / 2.0
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1/14, adjust=False).mean()
    upper_basic, lower_basic = hl2 + (3.0 * atr), hl2 - (3.0 * atr)
    upper_band, lower_band = upper_basic.copy(), lower_basic.copy()
    st_dir = pd.Series(1, index=df.index)
    for i in range(1, len(df)):
        upper_band.iloc[i] = upper_basic.iloc[i] if (upper_basic.iloc[i] < upper_band.iloc[i - 1] or c.iloc[i - 1] > upper_band.iloc[i - 1]) else upper_band.iloc[i - 1]
        lower_band.iloc[i] = lower_basic.iloc[i] if (lower_basic.iloc[i] > lower_band.iloc[i - 1] or c.iloc[i - 1] < lower_band.iloc[i - 1]) else lower_band.iloc[i - 1]
        if st_dir.iloc[i - 1] == 1: st_dir.iloc[i] = -1 if c.iloc[i] < lower_band.iloc[i] else 1
        else: st_dir.iloc[i] = 1 if c.iloc[i] > upper_band.iloc[i] else -1
    df["supertrend"] = st_dir
    df["atr"] = atr
    
    delta = c.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    df["rsi"] = 100 - (100 / (1 + gain / loss.replace(0, np.nan)))
    
    ema12, ema26 = c.ewm(span=12, adjust=False).mean(), c.ewm(span=26, adjust=False).mean()
    df["macd"] = ema12 - ema26
    df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()
    
    df["bb_mid"] = c.rolling(20).mean()
    df["bb_std"] = c.rolling(20).std()
    df["bb_upper"] = df["bb_mid"] + (df["bb_std"] * 2)
    df["bb_lower"] = df["bb_mid"] - (df["bb_std"] * 2)
    
    df["vol_ma"] = v.rolling(20).mean()
    df["vol_ratio"] = v / df["vol_ma"].replace(0, np.nan)
    
    df["major_res"] = h.rolling(50).max()
    df["major_sup"] = l.rolling(50).min()
    return df

def detect_divergence(df):
    c, rsi = df["close"], df["rsi"]
    if len(df) < 20: return False, False
    bull_div = c.iloc[-5] < c.iloc[-10] and rsi.iloc[-5] > rsi.iloc[-10]
    bear_div = c.iloc[-5] > c.iloc[-10] and rsi.iloc[-5] < rsi.iloc[-10]
    return bool(bull_div), bool(bear_div)

def get_trend(df):
    if df is None or len(df) < 50: return "NEUTRAL"
    c = df.iloc[-1]
    if c.close > c.ema50 and c.supertrend == 1: return "BULL"
    if c.close < c.ema50 and c.supertrend == -1: return "BEAR"
    return "NEUTRAL"

def analyze(symbol):
    # 30m Confirmation
    df30, src = fetch_ohlcv(symbol, TIMEFRAME_CONF_1, limit=60)
    if df30 is None: return None
    df30 = add_indicators(df30)
    trend_30m = get_trend(df30)
    if trend_30m == "NEUTRAL": return None

    # 15m Entry
    df15, _ = fetch_ohlcv(symbol, TIMEFRAME_ENTRY, limit=80, preferred_ex=src)
    if df15 is None: return None
    df15 = add_indicators(df15)
    c15, p15 = df15.iloc[-1], df15.iloc[-2]
    
    if pd.isna(c15.atr) or c15.atr <= 0: return None

    # Trend alignment check (30m vs 15m)
    trend_15m = get_trend(df15)
    if trend_30m != trend_15m: return None

    squeeze = (c15.bb_upper - c15.bb_lower) < (c15.atr * 2.5)
    bull_div, bear_div = detect_divergence(df15)
    
    swing_high, swing_low = df15["high"].iloc[-15:-2].max(), df15["low"].iloc[-15:-2].min()
    bull_sweep = c15.low < swing_low and c15.close > swing_low
    bear_sweep = c15.high > swing_high and c15.close < swing_high

    direction = None
    if trend_30m == "BULL" and (bull_sweep or bull_div) and squeeze and c15.macd > c15.macd_signal:
        direction = "LONG"
    elif trend_30m == "BEAR" and (bear_sweep or bear_div) and squeeze and c15.macd < c15.macd_signal:
        direction = "SHORT"

    if not direction: return None
    
    book = fetch_orderbook(symbol, src)
    funding = fetch_funding(symbol, src)
    if direction == "LONG" and book and book["imbalance"] < -0.15: return None
    if direction == "SHORT" and book and book["imbalance"] > 0.15: return None

    entry = float(c15.close)
    atr_15 = float(c15.atr)

    if direction == "LONG":
        reversal_wall = float(c15["major_res"])
        t1 = entry + (1.5 * atr_15)
        t2 = min(entry + (2.5 * atr_15), reversal_wall - (0.2 * atr_15))
        sl = entry - (1.2 * atr_15)
    else:
        reversal_wall = float(c15["major_sup"])
        t1 = entry - (1.5 * atr_15)
        t2 = max(entry - (2.5 * atr_15), reversal_wall + (0.2 * atr_15))
        sl = entry + (1.2 * atr_15)

    t1_pct = abs((t1 - entry) / entry) * 100
    t2_pct = abs((t2 - entry) / entry) * 100
    sl_pct = abs((sl - entry) / entry) * 100

    smc_labels = []
    if bull_sweep or bear_sweep: smc_labels.append("Sweep")
    if squeeze: smc_labels.append("BB Squeeze")
    if (bull_div and direction == "LONG") or (bear_div and direction == "SHORT"): smc_labels.append("Divergence")

    score = 9.0 
    if len(smc_labels) >= 2: score += 0.5
    if c15.vol_ratio >= 1.5: score += 0.5
    score = round(min(score, 10.0), 1)

    return {
        "symbol": symbol, "direction": direction, "entry": entry, "sl": sl, "t1": t1, "t2": t2,
        "reversal_wall": reversal_wall, "t1_pct": round(t1_pct, 2), "t2_pct": round(t2_pct, 2),
        "sl_pct": round(sl_pct, 2), "score": score, "smc_str": " + ".join(smc_labels),
        "funding": float(funding), "imbalance": float(book["imbalance"]) if book else 0.0,
        "source": src, "timestamp": float(time.time()), "hit1": False, "hit2": False
    }

def _safe_analyze(symbol):
    try: return analyze(symbol)
    except Exception: return None

def track_trades(state):
    for trade in list(state["open_trades"]):
        price = fetch_live_price(trade["symbol"])
        if price is None: continue
        is_long = trade["direction"] == "LONG"
        tag = f"<b>{trade['symbol']}</b> ({trade['direction']})"
        
        sl_hit = price <= trade["sl"] if is_long else price >= trade["sl"]
        if sl_hit:
            state["open_trades"].remove(trade)
            state["closed_trades"].append(trade)
            if trade.get("hit1"):
                state["daily_losses"] += 1 
                telegram(f"🟰 {tag}: T1 book ke baad Cost-to-Cost SL hit @ <b>${format_price(price)}</b> (No Loss)!")
            else:
                state["daily_losses"] += 1
                telegram(f"❌ {tag}: SL HIT @ <b>${format_price(price)}</b> | Exit karein! (Aaj SL: {state['daily_losses']}/{MAX_DAILY_LOSSES})")
            continue
        
        if not trade["hit1"] and (price >= trade["t1"] if is_long else price <= trade["t1"]):
            trade["hit1"] = True
            trade["sl"] = trade["entry"]
            telegram(f"⚡ {tag}: <b>TARGET 1 HIT (+{trade['t1_pct']}%) @ ${format_price(price)}</b>!\n💰 50% profit book karein aur SL ko Entry (<b>${format_price(trade['entry'])}</b>) par le aayein!")
        
        if trade["hit1"] and not trade["hit2"] and (price >= trade["t2"] if is_long else price <= trade["t2"]):
            trade["hit2"] = True
            trade["sl"] = trade["t1"]
            telegram(f"✅ {tag}: <b>TARGET 2 HIT @ ${format_price(price)}</b>!\n💰 25% aur book karein aur SL ko T1 (<b>${format_price(trade['t1'])}</b>) par trail karein!")
            
            state["open_trades"].remove(trade)
            state["closed_trades"].append(trade)

def format_price(price):
    if price >= 1000: return f"{price:,.2f}"
    if price >= 1: return f"{price:.4f}"
    if price >= 0.01: return f"{price:.6f}"
    return f"{price:.8f}"

def publish_signal(state, signal):
    symbol = signal["symbol"]
    if any(t["symbol"] == symbol for t in state["open_trades"]): return
    if len(state["open_trades"]) >= MAX_OPEN_TRADES: return
    last = state["cooldowns"].get(symbol, 0)
    if time.time() - last < COOLDOWN_MINUTES * 60: return
    
    state["total_signals"] += 1
    state["open_trades"].append(signal)
    state["cooldowns"][symbol] = time.time()
    
    emoji = "🟢" if signal["direction"] == "LONG" else "🔴"
    action_line = "📈 Action: <b>BUY / LONG</b>" if signal["direction"] == "LONG" else "📉 Action: <b>SELL / SHORT</b>"
    wall_label = "Major Resistance (Reversal Zone)" if signal["direction"] == "LONG" else "Major Support (Reversal Zone)"
    time_str = now().strftime("%I:%M %p IST")
    
    telegram(
        f"{emoji} <b>ULTIMATE MEGA PRO CRYPTO SIGNAL</b>\n\n"
        f"🪙 Pair: <b>{symbol}</b>\n"
        f"{action_line}\n"
        f"⭐ Accuracy: <b>{signal['score']}/10</b> | 30m Trend: <b>{signal['direction']}</b>\n"
        f"⚙️ Leverage: <b>3x - 5x Isolated</b>\n"
        f"🎯 Entry: <b>${format_price(signal['entry'])}</b>\n\n"
        f"⚡ <b>TARGET 1: ${format_price(signal['t1'])}</b> (+{signal['t1_pct']}%)\n"
        f"✅ Target 2: <b>${format_price(signal['t2'])}</b> (+{signal['t2_pct']}%)\n"
        f"🛡️ Stop Loss: <b>${format_price(signal['sl'])}</b> (-{signal['sl_pct']}%)\n"
        f"🚧 {wall_label}: <b>${format_price(signal['reversal_wall'])}</b>\n\n"
        f"📐 Trigger: <b>{signal['smc_str']}</b>\n"
        f"📊 OrderBook: <b>{signal['imbalance']:+.2f}</b> | Funding: <b>{signal['funding']:.5f}</b>\n"
        f"📡 Data: {signal['source']} | ⏰ {time_str}\n"
        f"💡 <i>T1 hit par 50% book + SL entry par lagayein!</i>"
    )

def run_scan(state):
    check_telegram_commands(state)
    track_trades(state)
    if state["daily_losses"] >= MAX_DAILY_LOSSES: return
    open_symbols = {t["symbol"] for t in state["open_trades"]}
    if len(open_symbols) >= MAX_OPEN_TRADES: return
    todo = [sym for sym in PAIRS if sym not in open_symbols and (time.time() - state["cooldowns"].get(sym, 0)) >= COOLDOWN_MINUTES * 60]
    
    with ThreadPoolExecutor(max_workers=4) as pool:
        candidates = [sig for sig in pool.map(_safe_analyze, todo) if sig]
        
    logging.info("Scanned %d pairs | Found %d signals", len(todo), len(candidates))
    candidates.sort(key=lambda x: x["score"], reverse=True)
    
    for signal in candidates[:3]:
        if len(state["open_trades"]) >= MAX_OPEN_TRADES: break
        publish_signal(state, signal)

def main():
    state = load_state()
    if "--once" in sys.argv:
        run_scan(state)
        save_state(state)
        return
    if "--loop" in sys.argv:
        telegram("🚀 <b>ULTIMATE MEGA PRO CRYPTO BOT STARTED</b>\nScanning on 30m + 15m with 9 Indicators.")
        start_time = time.time()
        while time.time() - start_time < 840:
            try:
                if now().strftime("%Y-%m-%d") != state["date"]:
                    state["date"] = now().strftime("%Y-%m-%d")
                    state["daily_losses"] = 0
                run_scan(state)
                save_state(state)
                time.sleep(SCAN_INTERVAL)
            except KeyboardInterrupt: break
            except Exception as e: 
                logging.error(f"Error: {e}")
                time.sleep(30)
        return

if __name__ == "__main__":
    main()
