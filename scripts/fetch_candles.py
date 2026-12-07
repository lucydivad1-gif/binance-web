#!/usr/bin/env python3
"""Fetch 1H candles for ALL Binance USD-M USDT perpetual coins (closed bars only) -> candles.json.
Env: MIN_QUOTE_VOL (24h USDT volume floor, default 2,000,000), LIMIT (bars, default 150)."""
import json, os, sys, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

MIN_QV = float(os.environ.get("MIN_QUOTE_VOL", "2000000"))
LIMIT = int(os.environ.get("LIMIT", "150"))
FAPI = "https://fapi.binance.com"
SPOT = "https://data-api.binance.vision"

def get(url):
    for a in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "candle-fetch/2.0"})
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError, ValueError):
            time.sleep(1.5 * (a + 1))
    return None

info = get(FAPI + "/fapi/v1/exchangeInfo")
tick = get(FAPI + "/fapi/v1/ticker/24hr")
if not info or not tick:
    print("futures exchangeInfo/ticker unreachable (region block?)", file=sys.stderr); sys.exit(1)

qv = {t["symbol"]: float(t["quoteVolume"]) for t in tick}
syms = [s["symbol"] for s in info["symbols"]
        if s.get("contractType") == "PERPETUAL" and s.get("quoteAsset") == "USDT"
        and s.get("status") == "TRADING" and s.get("underlyingType", "COIN") == "COIN"
        and qv.get(s["symbol"], 0) >= MIN_QV]
syms.sort(key=lambda x: -qv[x])
now_ms = int(time.time() * 1000)

def one(s):
    for name, url in (("futures", f"{FAPI}/fapi/v1/klines?symbol={s}&interval=1h&limit={LIMIT}"),
                      ("spot",    f"{SPOT}/api/v3/klines?symbol={s}&interval=1h&limit={LIMIT}")):
        raw = get(url)
        if isinstance(raw, list) and raw:
            bars = [[int(k[0]), float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5])]
                    for k in raw if int(k[0]) + 3600_000 <= now_ms]  # drop forming bar
            if bars:
                return s, {"src": name, "qv24h": round(qv[s]), "c": bars}
    return s, None

out = {"generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
       "tf": "1h", "fmt": "[openTime_ms,o,h,l,c,v]", "min_quote_vol": MIN_QV,
       "symbols": {}, "errors": []}
with ThreadPoolExecutor(max_workers=8) as ex:
    for s, d in ex.map(one, syms):
        if d: out["symbols"][s] = d
        else: out["errors"].append(s)

if not out["symbols"]:
    print("no data", file=sys.stderr); sys.exit(1)
json.dump(out, open("candles.json", "w"), separators=(",", ":"))
print(f"ok {len(out['symbols'])} symbols (of {len(syms)}), errors {len(out['errors'])}, "
      f"size {os.path.getsize('candles.json')/1e6:.1f} MB")
