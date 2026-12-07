#!/usr/bin/env python3
"""1H candles for ALL liquid Binance USDT coins -> candles.json (closed bars only).
Tries Binance USD-M Futures first; if blocked (GitHub servers are in the US), uses Binance spot
public data mirror (data-api.binance.vision). Env: MIN_QUOTE_VOL (default 2,000,000), LIMIT (default 150)."""
import json, os, sys, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

MIN_QV = float(os.environ.get("MIN_QUOTE_VOL", "2000000"))
LIMIT = int(os.environ.get("LIMIT", "150"))
FAPI = "https://fapi.binance.com"
SPOT = "https://data-api.binance.vision"
STABLES = {"USDC","FDUSD","TUSD","USDP","DAI","BUSD","USDE","EUR","EURI","AEUR","UST","USD1","XUSD","BFUSD","PAXG","XAUT"}

def get(url, tries=3):
    for a in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "candle-fetch/3.0"})
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError, ValueError):
            time.sleep(1.5 * (a + 1))
    return None

mode, syms, qv = None, [], {}
info = get(FAPI + "/fapi/v1/exchangeInfo", tries=1)
tick = get(FAPI + "/fapi/v1/ticker/24hr", tries=1) if info else None
if info and tick:
    mode = "futures"
    qv = {t["symbol"]: float(t["quoteVolume"]) for t in tick}
    syms = [s["symbol"] for s in info["symbols"]
            if s.get("contractType") == "PERPETUAL" and s.get("quoteAsset") == "USDT"
            and s.get("status") == "TRADING" and s.get("underlyingType", "COIN") == "COIN"]
else:
    info = get(SPOT + "/api/v3/exchangeInfo")
    tick = get(SPOT + "/api/v3/ticker/24hr")
    if not info or not tick:
        print("both futures and spot endpoints unreachable", file=sys.stderr); sys.exit(1)
    mode = "spot"
    qv = {t["symbol"]: float(t["quoteVolume"]) for t in tick}
    for s in info["symbols"]:
        b = s["baseAsset"]
        if (s.get("quoteAsset") == "USDT" and s.get("status") == "TRADING"
                and s.get("isSpotTradingAllowed", True) and b not in STABLES
                and not b.endswith(("UP", "DOWN", "BULL", "BEAR"))):
            syms.append(s["symbol"])

syms = sorted([s for s in syms if qv.get(s, 0) >= MIN_QV], key=lambda x: -qv[x])
now_ms = int(time.time() * 1000)
BASE = FAPI + "/fapi/v1/klines" if mode == "futures" else SPOT + "/api/v3/klines"

def one(s):
    raw = get(f"{BASE}?symbol={s}&interval=1h&limit={LIMIT}")
    if isinstance(raw, list) and raw:
        bars = [[int(k[0]), float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5])]
                for k in raw if int(k[0]) + 3600_000 <= now_ms]   # drop forming bar
        if bars:
            return s, {"qv24h": round(qv[s]), "c": bars}
    return s, None

out = {"generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
       "source": mode, "tf": "1h", "fmt": "[openTime_ms,o,h,l,c,v]", "min_quote_vol": MIN_QV,
       "symbols": {}, "errors": []}
with ThreadPoolExecutor(max_workers=8) as ex:
    for s, d in ex.map(one, syms):
        if d: out["symbols"][s] = d
        else: out["errors"].append(s)

if not out["symbols"]:
    print("no data", file=sys.stderr); sys.exit(1)
json.dump(out, open("candles.json", "w"), separators=(",", ":"))
print(f"ok source={mode} {len(out['symbols'])} symbols (of {len(syms)}), errors {len(out['errors'])}, "
      f"size {os.path.getsize('candles.json')/1e6:.1f} MB")
