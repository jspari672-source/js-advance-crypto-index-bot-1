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
# ULTIMATE 76-INDICATOR FULL-CONFLUENCE CRYPTO BOT (15m + 5m)
# + STRICT FILTERS (VOL/MOM/BANDS/VOTE)
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
STATE_FILE = BASE_DIR / "coinpulse_state.json"

# --- TELEGRAM CREDENTIALS (waise hi) ---
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "9019385803:AAGViyUCiSHR5QhRHzGYbfIZEkMucVkL4vo").strip()
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "8614440597").strip()

IST = timezone(timedelta(hours=5, minutes=30))

# --- TIMEFRAMES ---
TIMEFRAME_ENTRY = "5m"
TIMEFRAME_CONF = "15m"

# --- STRICT CONFLUENCE SETTINGS (UPDATED) ---
VOTE_MIN = 0.78            # 78% (60/76) — pehle 0.70 tha
OPP_MAX = 0.15
FRESH_CANDLES = True
ADX_MIN = 18.0

# --- NAYE STRICT FILTERS ---
VOL_MIN = 1.0              # Volume 1.0x se kam ho to signal skip
MOM_MIN = 16               # Momentum 16/24 se kam ho to skip
BANDS_MAX = 7              # Bands 7/8 se zyada ho to skip (overbought)

MAX_DAILY_SIGNALS = 15
MAX_OPEN_TRADES = 3
COOLDOWN_MINUTES = 90
MAX_DAILY_LOSSES = 3
SCAN_INTERVAL = 60

GROUPS = {
    "Trend": [
        "ema9_21", "ema21_50", "sma20_50", "ema200", "supertrend", "psar",
        "ichimoku", "di", "linreg", "hma", "vwma", "vortex", "aroon"
    ],
    "Momentum": [
        "macd", "macd_hist", "rsi", "stoch", "cci", "willr",
        "roc", "ao", "stoch_rsi", "tsi", "cmo", "fisher"
    ],
    "VolumeFlow": ["vol_spike", "obv", "vwap", "mfi", "cmf"],
    "Bands": ["bb", "keltner", "donchian", "chandelier"],
    "PriceAction": ["ha", "three_candles", "structure", "pivot"],
}

PAIRS = list(dict.fromkeys([
    "BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "XRP/USDT", "ADA/USDT", "AVAX/USDT",
    "DOGE/USDT", "DOT/USDT", "LINK/USDT", "MATIC/USDT", "TON/USDT", "SHIB/USDT", "LTC/USDT",
    "BCH/USDT", "UNI/USDT", "ATOM/USDT", "ETC/USDT", "XLM/USDT", "FIL/USDT", "APT/USDT",
    "ARB/USDT", "OP/USDT", "SUI/USDT", "NEAR/USDT", "INJ/USDT", "TIA/USDT", "SEI/USDT",
    "RUNE/USDT", "AAVE/USDT", "MKR/USDT", "LDO/USDT", "FET/USDT", "RNDR/USDT", "AR/USDT",
    "PEPE/USDT", "WIF/USDT", "BONK/USDT", "FLOKI/USDT", "ORDI/USDT", "1000SATS/USDT",
    "FTM/USDT", "GALA/USDT", "SAND/USDT", "MANA/USDT", "AXS/USDT", "IMX/USDT", "STX/USDT",
    "ALGO/USDT", "VET/USDT", "GRT/USDT", "EGLD/USDT", "THETA/USDT", "RPL/USDT", "FLOW/USDT",
    "CHZ/USDT", "APE/USDT", "CRV/USDT", "SNX/USDT", "COMP/USDT", "DYDX/USDT", "ENS/USDT",
    "1INCH/USDT", "CAKE/USDT", "SUSHI/USDT", "YFI/USDT", "BAL/USDT", "KNC/USDT", "ZRX/USDT",
    "BAT/USDT", "OMG/USDT", "REN/USDT", "KSM/USDT", "WAVES/USDT", "ZEC/USDT", "DASH/USDT",
    "XMR/USDT", "NEO/USDT", "IOTA/USDT", "QTUM/USDT", "ONT/USDT", "ICX/USDT", "ZIL/USDT",
    "HBAR/USDT", "ONE/USDT", "CELO/USDT", "KAVA/USDT", "BAND/USDT", "OCEAN/USDT", "ANKR/USDT",
    "STORJ/USDT", "SKL/USDT", "CTSI/USDT", "AUDIO/USDT", "MASK/USDT", "DENT/USDT", "HOT/USDT",
    "IOST/USDT", "IOTX/USDT", "CKB/USDT", "ARPA/USDT", "COTI/USDT", "RSR/USDT", "NKN/USDT",
    "OGN/USDT", "REQ/USDT", "LRC/USDT", "SXP/USDT", "MTL/USDT", "DUSK/USDT", "POWR/USDT",
    "TRB/USDT", "UMA/USDT", "NMR/USDT", "API3/USDT", "ALPHA/USDT", "BADGER/USDT", "FARM/USDT",
    "BEL/USDT", "QUICK/USDT", "POLS/USDT", "CHR/USDT", "TLM/USDT", "ALICE/USDT", "SUPER/USDT",
    "SFP/USDT", "C98/USDT", "HIGH/USDT", "DAR/USDT", "VOXEL/USDT", "RARE/USDT", "PEOPLE/USDT",
    "JASMY/USDT", "GMT/USDT", "MAGIC/USDT", "SANTOS/USDT", "PORTO/USDT", "ALPINE/USDT",
    "LAZIO/USDT", "BAR/USDT", "CITY/USDT", "PSG/USDT", "JUV/USDT", "ACM/USDT", "INTER/USDT",
    "ASR/USDT", "ATM/USDT", "NAP/USDT"
]))

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")

EXCHANGES = [
    ("KuCoin", ccxt.kucoinfutures({"enableRateLimit": True, "timeout": 12000})),
    ("OKX", ccxt.okx({"enableRateLimit": True, "timeout": 12000, "options": {"defaultType": "swap"}})),
    ("Binance", ccxt.binanceusdm({"enableRateLimit": True, "timeout": 12000})),
]


def now():
    return datetime.now(IST)


def default_state():
    return {
        "date": now().strftime("%Y-%m-%d"),
        "daily_signals": 0,
        "daily_losses": 0,
        "total_signals": 0,
        "cooldowns": {},
        "open_trades": [],
        "closed_trades": []
    }


def load_state():
    if not STATE_FILE.exists():
        return default_state()
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        base = default_state()
        base.update(state)
        if base["date"] != now().strftime("%Y-%m-%d"):
            base["date"] = now().strftime("%Y-%m-%d")
            base["daily_signals"] = 0
            base["daily_losses"] = 0
        return base
    except Exception:
        return default_state()


def _json_safe(obj):
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        return float(obj)
    return str(obj)


def save_state(state):
    temp = STATE_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(state, indent=2, default=_json_safe), encoding="utf-8")
    temp.replace(STATE_FILE)


def telegram(message):
    print(message)
    if not TOKEN or not CHAT_ID:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{TOKEN}/sendMessage",
            json={"chat_id": CHAT_ID, "text": message, "parse_mode": "HTML"},
            timeout=15
        )
    except Exception as exc:
        logging.error("Telegram error: %s", exc)


def _map_symbol(ex_name, symbol):
    if ex_name in ("KuCoin", "OKX"):
        return symbol.replace("/USDT", "/USDT:USDT")
    return symbol


def fetch_ohlcv(symbol, timeframe, limit=250, preferred_ex=None):
    ordered = EXCHANGES
    if preferred_ex:
        ordered = [x for x in EXCHANGES if x[0] == preferred_ex] + [x for x in EXCHANGES if x[0] != preferred_ex]
    for ex_name, ex in ordered:
        try:
            mapped = _map_symbol(ex_name, symbol)
            raw = ex.fetch_ohlcv(mapped, timeframe=timeframe, limit=limit)
            if not raw or len(raw) < 210:
                continue
            df = pd.DataFrame(raw, columns=["timestamp", "open", "high", "low", "close", "volume"])
            df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
            for col in ["open", "high", "low", "close", "volume"]:
                df[col] = pd.to_numeric(df[col], errors="coerce")
            df = df.set_index("timestamp").iloc[:-1].dropna()
            if len(df) >= 205:
                return df, ex_name
        except Exception:
            continue
    return None, None


def fetch_live_price(symbol):
    for ex_name, ex in EXCHANGES:
        try:
            ticker = ex.fetch_ticker(_map_symbol(ex_name, symbol))
            if ticker and ticker.get("last"):
                return float(ticker["last"])
        except Exception:
            continue
    return None


# ---------------- 76-INDICATOR FULL CONFLUENCE ENGINE ----------------
def psar(high, low, af0=0.02, afmax=0.2):
    n = len(high)
    ps = np.zeros(n)
    ps[0] = low[0]
    bull, af, ep = True, af0, high[0]
    for i in range(1, n):
        ps[i] = ps[i - 1] + af * (ep - ps[i - 1])
        if bull:
            ps[i] = min(ps[i], low[i - 1], low[i - 2] if i >= 2 else low[i - 1])
            if low[i] < ps[i]:
                bull, ps[i], ep, af = False, ep, low[i], af0
            elif high[i] > ep:
                ep, af = high[i], min(af + af0, afmax)
        else:
            ps[i] = max(ps[i], high[i - 1], high[i - 2] if i >= 2 else high[i - 1])
            if high[i] > ps[i]:
                bull, ps[i], ep, af = True, ep, high[i], af0
            elif low[i] < ep:
                ep, af = low[i], min(af + af0, afmax)
    return ps


def _wma(series, period):
    weights = np.arange(1, period + 1, dtype=float)
    return series.rolling(period).apply(lambda y: np.dot(y, weights) / weights.sum(), raw=True)


def add_all_indicators(df):
    df = df.copy()
    o, h, l, c, v = df["open"], df["high"], df["low"], df["close"], df["volume"]

    # 1. Trend Moving Averages
    df["ema9"] = c.ewm(span=9, adjust=False).mean()
    df["ema20"] = c.ewm(span=20, adjust=False).mean()
    df["ema21"] = c.ewm(span=21, adjust=False).mean()
    df["ema50"] = c.ewm(span=50, adjust=False).mean()
    df["ema200"] = c.ewm(span=200, adjust=False).mean()
    df["sma20"] = c.rolling(20).mean()
    df["sma50"] = c.rolling(50).mean()

    wma_half = _wma(c, 8)
    wma_full = _wma(c, 16)
    df["hma"] = _wma(2 * wma_half - wma_full, 4)

    df["vwma"] = (c * v).rolling(20).sum() / v.rolling(20).sum().replace(0, np.nan)

    # 2. MACD & TSI
    ema12 = c.ewm(span=12, adjust=False).mean()
    ema26 = c.ewm(span=26, adjust=False).mean()
    df["macd"] = ema12 - ema26
    df["macd_sig"] = df["macd"].ewm(span=9, adjust=False).mean()

    pc_diff = c.diff()
    double_smooth_pc = pc_diff.ewm(span=25, adjust=False).mean().ewm(span=13, adjust=False).mean()
    double_smooth_abs = pc_diff.abs().ewm(span=25, adjust=False).mean().ewm(span=13, adjust=False).mean().replace(0, np.nan)
    df["tsi"] = 100 * (double_smooth_pc / double_smooth_abs)

    # 3. RSI, Stochastic RSI & CMO
    up_r, dn_r = pc_diff.clip(lower=0), -pc_diff.clip(upper=0)
    rs = up_r.ewm(alpha=1 / 14, adjust=False).mean() / dn_r.ewm(alpha=1 / 14, adjust=False).mean().replace(0, np.nan)
    df["rsi"] = 100 - 100 / (1 + rs)

    rsi_min = df["rsi"].rolling(14).min()
    rsi_max = df["rsi"].rolling(14).max()
    df["stoch_rsi"] = 100 * (df["rsi"] - rsi_min) / (rsi_max - rsi_min).replace(0, np.nan)

    sum_up = up_r.rolling(14).sum()
    sum_dn = dn_r.rolling(14).sum()
    df["cmo"] = 100 * (sum_up - sum_dn) / (sum_up + sum_dn).replace(0, np.nan)

    # 4. ATR, ADX, Vortex & Aroon
    pc = c.shift(1)
    tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)
    df["atr"] = tr.ewm(alpha=1 / 14, adjust=False).mean()
    atr_safe = df["atr"].replace(0, np.nan)

    up_m, dn_m = h.diff(), -l.diff()
    df["pdi"] = 100 * pd.Series(np.where((up_m > dn_m) & (up_m > 0), up_m, 0.0), index=df.index).ewm(alpha=1 / 14, adjust=False).mean() / atr_safe
    df["mdi"] = 100 * pd.Series(np.where((dn_m > up_m) & (dn_m > 0), dn_m, 0.0), index=df.index).ewm(alpha=1 / 14, adjust=False).mean() / atr_safe
    dx = 100 * (df["pdi"] - df["mdi"]).abs() / (df["pdi"] + df["mdi"]).replace(0, np.nan)
    df["adx"] = dx.ewm(alpha=1 / 14, adjust=False).mean()

    tr14 = tr.rolling(14).sum().replace(0, np.nan)
    df["vip"] = (h - l.shift(1)).abs().rolling(14).sum() / tr14
    df["vim"] = (l - h.shift(1)).abs().rolling(14).sum() / tr14

    df["aroon_up"] = 100 * h.rolling(15).apply(lambda y: np.argmax(y) / 14.0, raw=True)
    df["aroon_dn"] = 100 * l.rolling(15).apply(lambda y: np.argmin(y) / 14.0, raw=True)

    # 5. Supertrend, PSAR, Ichimoku & Linreg
    hl2 = (h + l) / 2.0
    atr10 = tr.ewm(alpha=1 / 10, adjust=False).mean()
    ub = (hl2 + 3.0 * atr10).values
    lb = (hl2 - 3.0 * atr10).values
    cv = c.values
    st_dir = np.ones(len(df), dtype=int)
    fub, flb = ub.copy(), lb.copy()
    for i in range(1, len(df)):
        fub[i] = ub[i] if (ub[i] < fub[i - 1] or cv[i - 1] > fub[i - 1]) else fub[i - 1]
        flb[i] = lb[i] if (lb[i] > flb[i - 1] or cv[i - 1] < flb[i - 1]) else flb[i - 1]
        if st_dir[i - 1] == 1:
            st_dir[i] = -1 if cv[i] < flb[i] else 1
        else:
            st_dir[i] = 1 if cv[i] > fub[i] else -1
    df["st_dir"] = st_dir

    df["psar"] = psar(h.values, l.values)
    tenkan = (h.rolling(9).max() + l.rolling(9).min()) / 2
    kijun = (h.rolling(26).max() + l.rolling(26).min()) / 2
    df["spanA"] = ((tenkan + kijun) / 2).shift(26)
    df["spanB"] = ((h.rolling(52).max() + l.rolling(52).min()) / 2).shift(26)

    x = np.arange(20) - 9.5
    df["linreg"] = c.rolling(20).apply(lambda y: (x * y).sum() / (x ** 2).sum(), raw=True)

    # 6. Oscillators
    ll14, hh14 = l.rolling(14).min(), h.rolling(14).max()
    rngs = (hh14 - ll14).replace(0, np.nan)
    df["stk"] = 100 * (c - ll14) / rngs
    df["std"] = df["stk"].rolling(3).mean()

    tp = (h + l + c) / 3
    mad = tp.rolling(20).apply(lambda y: np.abs(y - y.mean()).mean(), raw=True).replace(0, np.nan)
    df["cci"] = (tp - tp.rolling(20).mean()) / (0.015 * mad)
    df["willr"] = -100 * (hh14 - c) / rngs
    df["roc"] = c.pct_change(10)
    df["ao"] = hl2.rolling(5).mean() - hl2.rolling(34).mean()

    ll10, hh10_f = l.rolling(10).min(), h.rolling(10).max()
    val = (2 * ((hl2 - ll10) / (hh10_f - ll10).replace(0, np.nan) - 0.5)).clip(-0.99, 0.99).fillna(0)
    val_smooth = val.ewm(span=3, adjust=False).mean().clip(-0.99, 0.99)
    df["fisher"] = 0.5 * np.log((1 + val_smooth) / (1 - val_smooth))

    # 7. Volume & Money Flow
    df["vol_ratio"] = v / v.rolling(20).mean().replace(0, np.nan)
    df["obv"] = (np.sign(c.diff()).fillna(0) * v).cumsum()
    df["obv_ema"] = df["obv"].ewm(span=20, adjust=False).mean()

    df["vwap"] = (tp * v).rolling(48).sum() / v.rolling(48).sum().replace(0, np.nan)

    raw_mf = tp * v
    pos_mf = pd.Series(np.where(tp > tp.shift(1), raw_mf, 0.0), index=df.index).rolling(14).sum()
    neg_mf = pd.Series(np.where(tp < tp.shift(1), raw_mf, 0.0), index=df.index).rolling(14).sum().replace(0, np.nan)
    df["mfi"] = 100 - (100 / (1 + pos_mf / neg_mf))

    mf_mult = ((c - l) - (h - c)) / (h - l).replace(0, np.nan)
    df["cmf"] = (mf_mult * v).rolling(20).sum() / v.rolling(20).sum().replace(0, np.nan)

    # 8. Bands, Channels & Chandelier
    mid, sd = c.rolling(20).mean(), c.rolling(20).std().replace(0, np.nan)
    df["pctb"] = (c - (mid - 2 * sd)) / (4 * sd)
    df["don_mid"] = (h.rolling(20).max() + l.rolling(20).min()) / 2
    df["chand_long"] = h.rolling(22).max() - 3.0 * df["atr"]
    df["chand_short"] = l.rolling(22).min() + 3.0 * df["atr"]

    # 9. Price Action
    hac = ((o + h + l + c) / 4).values
    hao = np.zeros(len(df))
    hao[0] = (o.iloc[0] + c.iloc[0]) / 2
    for i in range(1, len(df)):
        hao[i] = (hao[i - 1] + hac[i - 1]) / 2
    df["ha_c"], df["ha_o"] = hac, hao
    df["hh10"], df["ll10"] = h.rolling(10).max(), l.rolling(10).min()

    daily = df.resample("1D").agg({"high": "max", "low": "min", "close": "last"}).dropna()
    piv = ((daily["high"] + daily["low"] + daily["close"]) / 3).shift(1)
    df["pivot"] = piv.reindex(df.index, method="ffill").fillna(df["ema50"])

    return df


def _sg(up, dn):
    return pd.Series(np.where(up, 1, np.where(dn, -1, 0)), index=up.index)


def compute_38_votes(d):
    c = d["close"]
    hist = d["macd"] - d["macd_sig"]
    v = pd.DataFrame(index=d.index)

    # Trend (13)
    v["ema9_21"] = _sg(d["ema9"] > d["ema21"], d["ema9"] < d["ema21"])
    v["ema21_50"] = _sg(d["ema21"] > d["ema50"], d["ema21"] < d["ema50"])
    v["sma20_50"] = _sg(d["sma20"] > d["sma50"], d["sma20"] < d["sma50"])
    v["ema200"] = _sg(c > d["ema200"], c < d["ema200"])
    v["supertrend"] = _sg(d["st_dir"] == 1, d["st_dir"] == -1)
    v["psar"] = _sg(c > d["psar"], c < d["psar"])
    top, bot = d[["spanA", "spanB"]].max(axis=1), d[["spanA", "spanB"]].min(axis=1)
    v["ichimoku"] = _sg((c > top) & top.notna(), (c < bot) & bot.notna())
    v["di"] = _sg(d["pdi"] > d["mdi"], d["pdi"] < d["mdi"])
    v["linreg"] = _sg(d["linreg"] > 0, d["linreg"] < 0)
    v["hma"] = _sg(c > d["hma"], c < d["hma"])
    v["vwma"] = _sg(c > d["vwma"], c < d["vwma"])
    v["vortex"] = _sg(d["vip"] > d["vim"], d["vip"] < d["vim"])
    v["aroon"] = _sg(d["aroon_up"] > d["aroon_dn"], d["aroon_up"] < d["aroon_dn"])

    # Momentum (12)
    v["macd"] = _sg(d["macd"] > d["macd_sig"], d["macd"] < d["macd_sig"])
    v["macd_hist"] = _sg((hist > 0) & (hist > hist.shift(1)), (hist < 0) & (hist < hist.shift(1)))
    v["rsi"] = _sg((d["rsi"] > 55) & (d["rsi"] < 75), (d["rsi"] < 45) & (d["rsi"] > 25))
    v["stoch"] = _sg((d["stk"] > d["std"]) & (d["stk"] < 85), (d["stk"] < d["std"]) & (d["stk"] > 15))
    v["cci"] = _sg(d["cci"] > 0, d["cci"] < 0)
    v["willr"] = _sg(d["willr"] > -50, d["willr"] < -50)
    v["roc"] = _sg(d["roc"] > 0, d["roc"] < 0)
    v["ao"] = _sg((d["ao"] > 0) & (d["ao"] > d["ao"].shift(1)), (d["ao"] < 0) & (d["ao"] < d["ao"].shift(1)))
    v["stoch_rsi"] = _sg((d["stoch_rsi"] > 55) & (d["stoch_rsi"] < 90), (d["stoch_rsi"] < 45) & (d["stoch_rsi"] > 10))
    v["tsi"] = _sg(d["tsi"] > 0, d["tsi"] < 0)
    v["cmo"] = _sg(d["cmo"] > 10, d["cmo"] < -10)
    v["fisher"] = _sg(d["fisher"] > d["fisher"].shift(1), d["fisher"] < d["fisher"].shift(1))

    # Volume & Money Flow (5)
    v["vol_spike"] = _sg((d["vol_ratio"] >= 1.1) & (c > d["open"]), (d["vol_ratio"] >= 1.1) & (c < d["open"]))
    v["obv"] = _sg(d["obv"] > d["obv_ema"], d["obv"] < d["obv_ema"])
    v["vwap"] = _sg(c > d["vwap"], c < d["vwap"])
    v["mfi"] = _sg((d["mfi"] > 52) & (d["mfi"] < 80), (d["mfi"] < 48) & (d["mfi"] > 20))
    v["cmf"] = _sg(d["cmf"] > 0.02, d["cmf"] < -0.02)

    # Bands & Volatility (4)
    v["bb"] = _sg((d["pctb"] > 0.5) & (d["pctb"] < 1.0), (d["pctb"] < 0.5) & (d["pctb"] > 0))
    v["keltner"] = _sg(c > d["ema20"], c < d["ema20"])
    v["donchian"] = _sg(c > d["don_mid"], c < d["don_mid"])
    v["chandelier"] = _sg(c > d["chand_long"], c < d["chand_short"])

    # Price Action (4)
    v["ha"] = _sg(d["ha_c"] > d["ha_o"], d["ha_c"] < d["ha_o"])
    v["three_candles"] = _sg((c > c.shift(1)) & (c.shift(1) > c.shift(2)), (c < c.shift(1)) & (c.shift(1) < c.shift(2)))
    v["structure"] = _sg((d["hh10"] > d["hh10"].shift(10)) & (d["ll10"] > d["ll10"].shift(10)),
                         (d["hh10"] < d["hh10"].shift(10)) & (d["ll10"] < d["ll10"].shift(10)))
    v["pivot"] = _sg(c > d["pivot"], c < d["pivot"])

    return v


def get_btc_bias():
    df_btc, _ = fetch_ohlcv("BTC/USDT", TIMEFRAME_CONF, limit=220)
    if df_btc is None:
        return "BOTH"
    d_btc = add_all_indicators(df_btc)
    last = d_btc.iloc[-1]
    if last["close"] > last["ema50"] and last["st_dir"] == 1:
        return "LONG"
    if last["close"] < last["ema50"] and last["st_dir"] == -1:
        return "SHORT"
    return "NEUTRAL"


def analyze(symbol, btc_bias="BOTH"):
    # 15m Master Chart
    df15_raw, src = fetch_ohlcv(symbol, TIMEFRAME_CONF, limit=250)
    if df15_raw is None:
        return None
    d15 = add_all_indicators(df15_raw)
    h15 = d15.iloc[-1]
    if pd.isna(h15["adx"]) or h15["adx"] < ADX_MIN:
        return None

    bull_15m = (h15["close"] > h15["ema50"]) and (h15["st_dir"] == 1)
    bear_15m = (h15["close"] < h15["ema50"]) and (h15["st_dir"] == -1)
    if not (bull_15m or bear_15m):
        return None

    if symbol != "BTC/USDT":
        if bull_15m and btc_bias == "SHORT":
            return None
        if bear_15m and btc_bias == "LONG":
            return None

    # 5m Entry Chart
    df5_raw, _ = fetch_ohlcv(symbol, TIMEFRAME_ENTRY, limit=250, preferred_ex=src)
    if df5_raw is None:
        return None
    d5 = add_all_indicators(df5_raw)
    c5 = d5.iloc[-1]
    if any(pd.isna(c5[k]) for k in ["atr", "rsi", "adx"]) or c5["atr"] <= 0:
        return None

    v5 = compute_38_votes(d5)
    v15 = compute_38_votes(d15).shift(1).reindex(d5.index, method="ffill").add_prefix("h_")
    vall = pd.concat([v5, v15], axis=1).fillna(0)
    total = vall.shape[1]

    buy_pct = (vall == 1).sum(axis=1) / total
    sell_pct = (vall == -1).sum(axis=1) / total
    b, s = float(buy_pct.iloc[-1]), float(sell_pct.iloc[-1])

    if bull_15m and b >= VOTE_MIN and s <= OPP_MAX:
        is_long = True
    elif bear_15m and s >= VOTE_MIN and b <= OPP_MAX:
        is_long = False
    else:
        return None

    # Fresh Entry Filter
    ser = buy_pct if is_long else sell_pct
    if FRESH_CANDLES and not (ser.iloc[-4:-1] < VOTE_MIN).any():
        return None

    # 5m Candle Confirmation
    rng = c5["high"] - c5["low"]
    body = abs(c5["close"] - c5["open"])
    if rng <= 0 or (body / rng) < 0.30 or rng > 2.8 * c5["atr"]:
        return None
    if (is_long and c5["close"] <= c5["open"]) or ((not is_long) and c5["close"] >= c5["open"]):
        return None
    if (is_long and c5["rsi"] > 75) or ((not is_long) and c5["rsi"] < 25):
        return None

    # ========================================================
    # --- STRICT FILTERS ADD KIYE GAYE HAIN (DASH/SNX BLOCK) ---
    # ========================================================
    # 1. Volume Filter (0.1x wale signal block)
    vol_ratio = float(c5["vol_ratio"]) if not pd.isna(c5["vol_ratio"]) else 0.0
    if vol_ratio < VOL_MIN:
        return None

    # 2. Bands Filter (8/8 overbought block)
    want = 1 if is_long else -1
    last = vall.iloc[-1]
    bands_cols = [n for n in GROUPS["Bands"]] + ["h_" + n for n in GROUPS["Bands"]]
    bands_score = int((last[bands_cols] == want).sum())
    if bands_score > BANDS_MAX:
        return None

    # 3. Momentum Filter (weak momentum block)
    mom_cols = [n for n in GROUPS["Momentum"]] + ["h_" + n for n in GROUPS["Momentum"]]
    mom_score = int((last[mom_cols] == want).sum())
    if mom_score < MOM_MIN:
        return None
    # ========================================================

    agree = b if is_long else s
    n_agree = int((last == want).sum())

    gtxt = []
    for g, names in GROUPS.items():
        cols = [n for n in names] + ["h_" + n for n in names]
        gtxt.append(f"{g} {int((last[cols] == want).sum())}/{len(cols)}")

    vol_str = f"{vol_ratio:.1f}x 🔥" if vol_ratio >= 1.5 else (f"{vol_ratio:.1f}x ✅" if vol_ratio >= 1.0 else f"{vol_ratio:.1f}x ⚠️")

    direction = "LONG" if is_long else "SHORT"
    lock_status = "15m+5m BULLISH 🚀" if is_long else "15m+5m BEARISH 📉"

    entry = float(c5["close"])
    atr_5 = float(c5["atr"])
    swing = float(d5.iloc[-7:-1]["low"].min()) if is_long else float(d5.iloc[-7:-1]["high"].max())
    raw_risk = (entry - (swing - 0.2 * atr_5)) if is_long else ((swing + 0.2 * atr_5) - entry)
    risk = min(max(raw_risk, 1.0 * atr_5), 2.2 * atr_5)

    sgn = 1 if is_long else -1
    sl = entry - sgn * risk
    t1 = entry + sgn * (1.1 * risk)
    t2 = entry + sgn * (2.2 * risk)

    t1_pct = abs((t1 - entry) / entry) * 100
    t2_pct = abs((t2 - entry) / entry) * 100
    sl_pct = abs((sl - entry) / entry) * 100
    score = min(round(7.0 + agree * 3.0, 1), 9.9)

    return {
        "symbol": symbol,
        "direction": direction,
        "entry": entry,
        "sl": sl,
        "t1": t1,
        "t2": t2,
        "lock": lock_status,
        "vol": vol_str,
        "t1_pct": round(t1_pct, 2),
        "t2_pct": round(t2_pct, 2),
        "sl_pct": round(sl_pct, 2),
        "score": float(score),
        "agree_txt": f"{n_agree}/{total} indicators ({agree * 100:.0f}%)",
        "groups": " | ".join(gtxt),
        "source": src,
        "timestamp": float(time.time()),
        "hit1": False,
        "hit2": False
    }


def track_trades(state):
    for trade in list(state["open_trades"]):
        price = fetch_live_price(trade["symbol"])
        if price is None:
            continue
        is_long = trade["direction"] == "LONG"
        tag = f"<b>{trade['symbol']}</b> ({trade['direction']})"

        sl_hit = price <= trade["sl"] if is_long else price >= trade["sl"]
        if sl_hit:
            state["open_trades"].remove(trade)
            state["closed_trades"].append(trade)
            if trade.get("hit1"):
                telegram(f"🟰 {tag}: T1 book ke baad SL hit @ <b>${format_price(price)}</b> (Cost-to-Cost No Loss)!")
            else:
                state["daily_losses"] += 1
                telegram(f"❌ {tag}: SL HIT @ <b>${format_price(price)}</b> | Exit karein! (Aaj SL: {state['daily_losses']}/{MAX_DAILY_LOSSES})")
            continue

        if not trade["hit1"] and (price >= trade["t1"] if is_long else price <= trade["t1"]):
            trade["hit1"] = True
            trade["sl"] = trade["entry"]
            telegram(f"⚡ {tag}: <b>TARGET 1 HIT (+{trade['t1_pct']}%) @ ${format_price(price)}</b>!\n💰 50% profit book karein aur SL ko Entry par le aayein!")

        if trade["hit1"] and not trade["hit2"] and (price >= trade["t2"] if is_long else price <= trade["t2"]):
            trade["hit2"] = True
            telegram(f"✅ {tag}: <b>TARGET 2 HIT (+{trade['t2_pct']}%) @ ${format_price(price)}</b>!\n💰 Poora profit book karein!")
            state["open_trades"].remove(trade)
            state["closed_trades"].append(trade)


def format_price(price):
    if price >= 1000:
        return f"{price:,.2f}"
    if price >= 1:
        return f"{price:.4f}"
    if price >= 0.01:
        return f"{price:.6f}"
    return f"{price:.8f}"


def publish_signal(state, signal):
    if state["daily_signals"] >= MAX_DAILY_SIGNALS:
        return
    symbol = signal["symbol"]
    if any(t["symbol"] == symbol for t in state["open_trades"]):
        return
    if len(state["open_trades"]) >= MAX_OPEN_TRADES:
        return
    last = state["cooldowns"].get(symbol, 0)
    if time.time() - last < COOLDOWN_MINUTES * 60:
        return

    state["daily_signals"] += 1
    state["total_signals"] += 1
    state["open_trades"].append(signal)
    state["cooldowns"][symbol] = time.time()

    emoji = "🟢" if signal["direction"] == "LONG" else "🔴"
    action_line = "📈 Action: <b>BUY / LONG</b>" if signal["direction"] == "LONG" else "📉 Action: <b>SELL / SHORT</b>"
    time_str = now().strftime("%I:%M %p IST")

    telegram(
        f"{emoji} <b>76-INDICATOR FULL CONFLUENCE ({state['daily_signals']}/{MAX_DAILY_SIGNALS})</b>\n\n"
        f"🪙 Pair: <b>{symbol}</b>\n"
        f"{action_line}\n"
        f"🗳️ Agreement: <b>{signal['agree_txt']}</b>\n"
        f"⭐ Score: <b>{signal['score']}/10</b>\n"
        f"🔒 <b>Direction Lock:</b> <b>{signal['lock']}</b>\n"
        f"📊 <b>Volume:</b> <b>{signal['vol']}</b>\n"
        f"🎯 Entry (5m): <b>${format_price(signal['entry'])}</b>\n\n"
        f"⚡ <b>TARGET 1: ${format_price(signal['t1'])}</b> (+{signal['t1_pct']}%)\n"
        f"✅ Target 2: <b>${format_price(signal['t2'])}</b> (+{signal['t2_pct']}%)\n"
        f"🛡️ Stop Loss: <b>${format_price(signal['sl'])}</b> (-{signal['sl_pct']}%)\n\n"
        f"📐 {signal['groups']}\n"
        f"📡 Data: {signal['source']} | ⏰ {time_str}\n"
        f"💡 <i>76 me se {signal['agree_txt']} match. 15m + 5m ek hi direction lock!</i>"
    )


def run_scan(state):
    track_trades(state)
    if state["daily_signals"] >= MAX_DAILY_SIGNALS:
        logging.info("Daily signal limit (%d/%d) poori ho gayi hai.", state["daily_signals"], MAX_DAILY_SIGNALS)
        return
    if state["daily_losses"] >= MAX_DAILY_LOSSES:
        return
    open_symbols = {t["symbol"] for t in state["open_trades"]}
    if len(open_symbols) >= MAX_OPEN_TRADES:
        return

    btc_bias = get_btc_bias()
    todo = [
        sym for sym in PAIRS
        if sym not in open_symbols and (time.time() - state["cooldowns"].get(sym, 0)) >= COOLDOWN_MINUTES * 60
    ]

    def _worker(sym):
        try:
            return analyze(sym, btc_bias=btc_bias)
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=6) as pool:
        candidates = [sig for sig in pool.map(_worker, todo) if sig]

    candidates.sort(key=lambda x: x["score"], reverse=True)

    for signal in candidates[:3]:
        if len(state["open_trades"]) >= MAX_OPEN_TRADES or state["daily_signals"] >= MAX_DAILY_SIGNALS:
            break
        publish_signal(state, signal)


def main():
    state = load_state()
    if "--once" in sys.argv:
        run_scan(state)
        save_state(state)
        return
    if "--loop" in sys.argv:
        telegram("🚀 <b>76-INDICATOR STRICT PRO BOT STARTED</b>\nVOTE 78% | VOL 1.0x | MOM 16/24 | BANDS <=7/8\nMax 15 Signals/Day!")
        start_time = time.time()
        while time.time() - start_time < 840:
            try:
                if now().strftime("%Y-%m-%d") != state["date"]:
                    state["date"] = now().strftime("%Y-%m-%d")
                    state["daily_signals"] = 0
                    state["daily_losses"] = 0
                run_scan(state)
                save_state(state)
                time.sleep(SCAN_INTERVAL)
            except KeyboardInterrupt:
                break
            except Exception as e:
                logging.error(f"Error: {e}")
                time.sleep(30)
        return


if __name__ == "__main__":
    main()
