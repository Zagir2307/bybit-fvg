import os, time, json, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor

BOT = os.environ["BOT_TOKEN"].strip().strip("<>")
if BOT.lower().startswith("bot"):
    BOT = BOT[3:].strip()
CID = os.environ["CHAT_ID"].strip().strip("<>")
REL = os.environ.get("RELAY_URL", "").strip().rstrip("/")

MIN_VOL = 300000.0
FEE_PCT = 0.1
MAX_BTC_CORR = 0.35
MAX_DIST_PCT = 4.5

H = "https://"
BX = H + "open-api." + "bingx" + ".com"
BN = [H + f"fapi{i}." + "binance" + ".com" for i in ("", "1", "2", "3", "4")]
BY = [H + "api." + "bybit" + ".com", H + "api." + "bytick" + ".com"]
OKX = H + "www." + "okx" + ".com"
BG = H + "api." + "bitget" + ".com"
GT = H + "api." + "gateio" + ".ws"
TG = H + "api." + "telegram" + ".org"

fmt = lambda v: f"{v:.8g}"
ERR, BTC_4H = [], []
HDR = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}

def fj(u, r=2):
    for i in range(r):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=HDR), timeout=8) as w:
                return json.loads(w.read().decode())
        except Exception as e:
            ERR.append(f"{u[:40]} -> {e}")
            time.sleep(0.25 + i * 0.3)

def cf(u):
    d = fj(f"{REL}?url={urllib.parse.quote(u, safe='')}", 2) if REL else None
    return d if d else fj(u, 2)

def cfm(hs, p):
    for h in hs:
        d = cf(f"{h}{p}")
        if (isinstance(d, list) and d) or (isinstance(d, dict) and (d.get("asks") or d.get("bids") or d.get("retCode") == 0 or "lastFundingRate" in d)):
            return d

def gbx(p, pr=None):
    d = cf(f"{BX}{p}" + (f"?{urllib.parse.urlencode(pr)}" if pr else ""))
    return d["data"] if isinstance(d, dict) and d.get("code") == 0 else None

def pa(rows, m=1.0):
    out = []
    for x in rows or []:
        if isinstance(x, dict):
            p, q = float(x["p"]), float(x["s"])
        else:
            it = iter(x)
            p, q = float(next(it)), float(next(it))
        if p > 0 and q > 0:
            out.append((p, p * q * m))
    return out
def book_ex(ex, sym, cl, side="asks"):
    bk = "a" if side == "asks" else "b"
    if ex == "Binance":
        d = cfm(BN, f"/fapi/v1/depth?symbol={cl}&limit=500")
        return pa(d.get(side) if isinstance(d, dict) else None)
    if ex == "Bybit":
        d = cfm(BY, f"/v5/market/orderbook?category=linear&symbol={cl}&limit=500")
        return pa(d.get("result", {}).get(bk) if isinstance(d, dict) and d.get("retCode") == 0 else None)
    if ex == "OKX":
        d = cf(f"{OKX}/api/v5/market/books?instId={sym}-SWAP&sz=400")
        return pa(next(iter(d["data"]), {}).get(side) if isinstance(d, dict) and d.get("code") == "0" and d.get("data") else None)
    if ex == "Bitget":
        d = cf(f"{BG}/api/v2/mix/market/merge-depth?productType=USDT-FUTURES&symbol={cl}&limit=150")
        return pa(d.get("data", {}).get(side) if isinstance(d, dict) and d.get("code") == "00000" else None)
    if ex == "Gate":
        gs = sym.replace("-", "_")
        c = cf(f"{GT}/api/v4/futures/usdt/contracts/{gs}")
        m = float(c.get("quanto_multiplier", 1)) if isinstance(c, dict) and c.get("quanto_multiplier") else 1.0
        d = cf(f"{GT}/api/v4/futures/usdt/order_book?contract={gs}&limit=100")
        return pa(d.get(side) if isinstance(d, dict) else None, m)
    d = gbx("/openApi/swap/v2/quote/depth", {"symbol": sym, "limit": 100})
    return pa(d.get(side) if isinstance(d, dict) else None)

def fund_tag(sym, direction="SHORT"):
    cl, rt = sym.replace("-", ""), []
    bd = cfm(BN, f"/fapi/v1/premiumIndex?symbol={cl}")
    by = cfm(BY, f"/v5/market/tickers?category=linear&symbol={cl}")
    bx = gbx("/openApi/swap/v2/quote/premiumIndex", {"symbol": sym})
    if isinstance(bd, dict) and "lastFundingRate" in bd:
        rt.append((float(bd["lastFundingRate"]) * 100, int(bd.get("nextFundingTime", 0)), "Binance"))
    if isinstance(by, dict) and by.get("retCode") == 0 and by.get("result", {}).get("list"):
        it = next(iter(by["result"]["list"]), {})
        if it.get("fundingRate"):
            rt.append((float(it["fundingRate"]) * 100, int(it.get("nextFundingTime", 0)), "Bybit"))
    if isinstance(bx, dict) and "lastFundingRate" in bx:
        rt.append((float(bx["lastFundingRate"]) * 100, int(bx.get("nextFundingTime", 0)), "BingX"))
    if not rt:
        return ""
    fr, nxt, ex = min(rt) if direction == "SHORT" else max(rt)
    nw = time.time() * 1000
    nx = [max(0, int((t - nw) / 60000)) for _, t, _ in rt if t > nw]
    ml = min(nx) if nx else (max(0, int((nxt - nw) / 60000)) if nxt > 0 else 0)
    ts = f" (через {ml} мин)" if nx or nxt > 0 else ""
    if direction == "SHORT":
        return f"🚨 <b>Фандинг [{ex}] {round(fr, 2)}%{ts} — риск сквиза!</b>" if fr <= -0.15 else (f"✅ Фандинг [{ex}] +{round(fr, 3)}%{ts}" if fr >= 0.03 else f"💰 Фандинг [{ex}] {round(fr, 3)}%{ts}")
    return f"🚨 <b>Фандинг [{ex}] +{round(fr, 2)}%{ts} — перегретый лонг!</b>" if fr >= 0.15 else (f"✅ Фандинг [{ex}] {round(fr, 3)}%{ts}" if fr <= -0.03 else f"💰 Фандинг [{ex}] {round(fr, 3)}%{ts}")

def vol_1h(s1, cs4, direction="SHORT"):
    qv = lambda c: float(c.get("quoteVolume", 0)) or float(c.get("volume", 0)) * float(c["close"])
    if not s1 or len(s1) < 6:
        return qv(cs4[-2]) / 240.0, "📊 1H объём: нет данных"
    cl = s1[:-1]
    base = cl[:-3] if len(cl) >= 6 else cl[:-1]
    ab = max(1.0, sum(qv(c) for c in base) / len(base) if base else 1.0)
    rec3 = cl[-3:]
    ar = sum(qv(c) for c in rec3) / len(rec3)
    cp = qv(s1[-1]) * (60.0 / max(5, int((time.time() % 3600) / 60)))
    bv = [qv(c) for c in rec3 + [s1[-1]] if (float(c["close"]) > float(c["open"]) if direction == "SHORT" else float(c["close"]) < float(c["open"]))]
    mb = max(bv) / ab if bv else 0.0
    rt = round(max(ar, cp, mb * ab) / ab, 2)
    um = max(ar, ab) / 60.0
    if rt >= 1.8 or mb >= 2.0:
        return um, f"🚨 <b>1H объём x{rt} — ВЫСОКИЙ РИСК ПРОБОЯ OB!</b>"
    if rt >= 1.25:
        return um, f"⚡ 1H объём x{rt} — напор на зону повышен"
    return um, f"🛡 1H объём x{rt} — напор слабый (пробой маловероятен)"

def wall_sz(m):
    return "ОГРОМНАЯ" if m >= 10 else ("КРУПНАЯ" if m >= 3 else ("СРЕДНЯЯ" if m >= 1 else "МЕЛКАЯ"))

def depth_info(sym, ol, oh, pr, cs4, s1, direction="SHORT"):
    cl, tot, wl, ac = sym.replace("-", ""), 0.0, [], []
    side = "asks" if direction == "SHORT" else "bids"
    slbl = "продаж" if direction == "SHORT" else "покупок"
    exs = ("Binance", "Bybit", "OKX", "Bitget", "Gate", "BingX")
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {ex: pool.submit(book_ex, ex, sym, cl, side) for ex in exs}
        for ex, fut in futs.items():
            a = fut.result()
            if not a:
                continue
            ac.append(ex)
            av = sum(u for _, u in a) / len(a)
            io = [(p, u) for p, u in a if ol * 0.998 <= p <= oh * 1.005]
            if io:
                zs = sum(u for _, u in io)
                tot += zs
                wu, wp = max((u, p) for p, u in io)
                wl.append((wu, wp, wu / av if av > 0 else 0, wu / zs if zs > 0 else 0, ex))
    um, v1h = vol_1h(s1, cs4, direction)
    exl = "/".join(ac) or "нет связи"
    if not wl:
        return f"🧱 В OB стен нет\n  {v1h}\n  🌐 Биржи: {exl}", 0.0
    wl.sort(reverse=True)
    wu, wp, rt, sh, ex = next(iter(wl))
    em = round(tot / um, 1) if um > 0 else 0
    wm = round(wu / um, 1) if um > 0 else 0
    et = f"~{em} мин — <b>БЕТОН</b>" if em >= 5.0 else (f"~{em} мин" if em > 0 else "н/д")
    wt = f" (~{wm} мин торгов — <b>{wall_sz(wm)}</b>)" if wm > 0 else ""
    bx = [e for w_u, _, r_t, s_h, e in wl if w_u >= 5000 and (r_t >= 2.0 or s_h >= 0.2)]
    el = "+".join(bx) if len(bx) > 1 else ex
    if wu >= 5000 and (rt >= 2.0 or sh >= 0.2):
        time.sleep(15)
        rem_a = book_ex(ex, sym, cl, side)
        rem = sum(u for p, u in rem_a if abs(p - wp) / wp <= 0.0005)
        pct = min(100, int(rem / wu * 100)) if rem_a else 0
        if rem >= wu * 0.6:
            td = cfm(BN, f"/fapi/v1/aggTrades?symbol={cl}&limit=200") if abs(wp - pr) / pr <= 0.005 else None
            bv = sum(float(t["p"]) * float(t["q"]) for t in td if (not t.get("m") if direction == "SHORT" else t.get("m")) and abs(float(t["p"]) - wp) / wp <= 0.002) if isinstance(td, list) else 0
            tr = f" + 🔥 лента: <b>${int(bv):,}</b> в стену!" if bv >= 5000 else ""
            pf = "🔥 <b>ДВОЙНАЯ СТЕНА" if len(bx) > 1 else "🧱 <b>СТЕНА"
            return f"{pf} [{el}] ✅ 15с ({pct}% стоит)!</b>\n  📍 Цена стены: <code>{fmt(wp)}</code> | Размер: <b>${int(wu):,}</b>{wt}{tr}\n  🛡 Запас {slbl} в OB: <b>${int(tot):,}</b> ({et}) | Перекос: <b>x{round(rt, 1)}</b>\n  {v1h}\n  🌐 Биржи: {exl}", tot
        return f"⚠️ <b>СПУФ [{ex}] (сняли за 15с, осталось {pct}%)!</b>\n  📍 Была цена: <code>{fmt(wp)}</code> | Было: ${int(wu):,}\n  {v1h}\n  🌐 Биржи: {exl}", max(0.0, tot - wu)
    return f"🧱 [{ex}] Макс @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b>{wt}\n  🛡 Запас {slbl} в OB: <b>${int(tot):,}</b> ({et})\n  {v1h}\n  🌐 Биржи: {exl}", tot
def calc_btc_corr(cs):
    if len(BTC_4H) < 25 or len(cs) < 25:
        return None
    bm = {int(c["time"]): (float(c["close"]) - float(c["open"])) / float(c["open"]) * 100 for c in BTC_4H[-25:] if float(c["open"]) > 0}
    pr = [(bm[int(c["time"])], (float(c["close"]) - float(c["open"])) / float(c["open"]) * 100) for c in cs[-25:] if int(c["time"]) in bm and float(c["open"]) > 0]
    if len(pr) < 12:
        return None
    mx = sum(x for x, _ in pr) / len(pr)
    my = sum(y for _, y in pr) / len(pr)
    dx = sum((x - mx) ** 2 for x, _ in pr)
    dy = sum((y - my) ** 2 for _, y in pr)
    return sum((x - mx) * (y - my) for x, y in pr) / ((dx * dy) ** 0.5) if dx > 0 and dy > 0 else 0.0

def calc_atr(cs, n=20):
    sub = cs[-n - 1:-1] if len(cs) > n + 1 else cs[:-1]
    trs = [
        max(
            float(sub[k]["high"]) - float(sub[k]["low"]),
            abs(float(sub[k]["high"]) - float(sub[k - 1]["close"])),
            abs(float(sub[k]["low"]) - float(sub[k - 1]["close"]))
        )
        for k in range(1, len(sub))
    ]
    return sum(trs) / len(trs) if trs else 0.0

def get_trend(cs, check_flat=False):
    if not cs or len(cs) < 30:
        return "NEUTRAL"
    cl = cs[:-1]
    closes = [float(c["close"]) for c in cl]
    last_c = closes[-1]
    ema20 = sum(closes[-20:]) / 20
    ema20_prev = sum(closes[-25:-5]) / 20
    ema50 = sum(closes[-50:]) / len(closes[-50:])

    # Анти-флэт фильтр: отсекаем плоский пилящий боковик (как было у FUSDT)
    if check_flat:
        hi20 = max(float(c["high"]) for c in cl[-20:])
        lo20 = min(float(c["low"]) for c in cl[-20:])
        rng_pct = ((hi20 - lo20) / lo20) * 100 if lo20 > 0 else 0.0
        slope_pct = abs((ema20 - ema20_prev) / ema20_prev) * 100 if ema20_prev > 0 else 0.0
        if rng_pct < 5.0 or slope_pct < 0.8:
            return "NEUTRAL"

    highs, lows = [], []
    for i in range(2, len(cl) - 2):
        h, l = float(cl[i]["high"]), float(cl[i]["low"])
        if h >= max(float(cl[i - 1]["high"]), float(cl[i - 2]["high"]), float(cl[i + 1]["high"]), float(cl[i + 2]["high"])):
            highs.append(h)
        if l <= min(float(cl[i - 1]["low"]), float(cl[i - 2]["low"]), float(cl[i + 1]["low"]), float(cl[i + 2]["low"])):
            lows.append(l)

    if len(highs) >= 2 and len(lows) >= 2:
        hh, hl = highs[-1] > highs[-2], lows[-1] > lows[-2]
        lh, ll = highs[-1] < highs[-2], lows[-1] < lows[-2]
        if hh and hl and last_c > ema20:
            return "UP"
        if lh and ll and last_c < ema20:
            return "DOWN"
    if last_c > ema20 > ema20_prev and ema20 >= ema50 * 0.995:
        return "UP"
    if last_c < ema20 < ema20_prev and ema20 <= ema50 * 1.005:
        return "DOWN"
    return "NEUTRAL"

def detect_pump_dump(s1, cs4):
    # Определяем резкий памп или дамп для контртрендового входа от старшего OB (как BMTUSDT)
    if not s1 or len(s1) < 15:
        return None
    pr = float(s1[-1]["close"])
    lo12 = min(float(c["low"]) for c in s1[-12:])
    hi12 = max(float(c["high"]) for c in s1[-12:])
    pump_pct = ((pr - lo12) / lo12) * 100 if lo12 > 0 else 0.0
    dump_pct = ((hi12 - pr) / hi12) * 100 if hi12 > 0 else 0.0
    if pump_pct >= 8.0:
        return "SHORT"
    if dump_pct >= 8.0:
        return "LONG"
    return None

def find_target_zone(cs, entry, direction):
    if not cs or len(cs) < 20:
        return None, "ОБ"
    cl = cs[:-1]
    if direction == "SHORT":
        cands = [
            max(float(cl[i]["open"]), float(cl[i]["close"]))
            for i in range(len(cl) - 4, max(2, len(cl) - 120), -1)
            if float(cl[i]["low"]) < entry * 0.975
            and float(cl[i]["low"]) <= min(float(cl[i - 1]["low"]), float(cl[i + 1]["low"]))
            and not any(float(c["low"]) < float(cl[i]["low"]) * 0.998 for c in cl[i + 1:])
        ]
        if cands:
            return min(cands) if len(cands) == 1 else sorted(cands)[len(cands) // 2], "ОБ"
        return min(float(c["low"]) for c in cl[-50:]), "Ликвидность"
    else:
        cands = [
            min(float(cl[i]["open"]), float(cl[i]["close"]))
            for i in range(len(cl) - 4, max(2, len(cl) - 120), -1)
            if float(cl[i]["high"]) > entry * 1.025
            and float(cl[i]["high"]) >= max(float(cl[i - 1]["high"]), float(cl[i + 1]["high"]))
            and not any(float(c["high"]) > float(cl[i]["high"]) * 1.002 for c in cl[i + 1:])
        ]
        if cands:
            return max(cands) if len(cands) == 1 else sorted(cands)[len(cands) // 2], "ОБ"
        return max(float(c["high"]) for c in cl[-50:]), "Ликвидность"

def scan_zone(cs, pr, direction, tf_name, mode="TREND"):
    if not cs or len(cs) < 30 or pr <= 0:
        return None
    atr = calc_atr(cs)
    if atr <= 0:
        return None
    cl = cs[:-1]
    hi = max(float(cs[-1]["high"]), float(cs[-2]["high"]))
    lo = min(float(cs[-1]["low"]), float(cs[-2]["low"]))
    max_sl = 4.5 if tf_name == "D" else 3.0
    min_imp = 2.0 if mode == "REVERSAL" else 1.8

    for i in range(len(cl) - 4, max(5, len(cl) - 120), -1):
        if float(cl[i]["high"]) <= float(cl[i]["low"]) or i + 2 >= len(cl):
            continue
        lb = cl[max(0, i - 12):i - 2]
        if len(lb) < 3:
            continue

        if direction == "SHORT":
            sh = float(cl[i]["high"])
            if sh <= max(float(c["high"]) for c in lb) or any(float(c["high"]) >= sh * 0.999 for c in cl[i + 1:-2]):
                continue
            fk = next((k for k in range(i, min(i + 7, len(cl) - 2)) if float(cl[k + 2]["high"]) < float(cl[k]["low"])), None)
            is_fvg = fk is not None
            impulse = (sh - min(float(c["low"]) for c in cl[i + 1:-2])) / atr
            if impulse < min_imp:
                continue
            obl_v = float(cl[fk]["low"]) if is_fvg else min(float(cl[i]["open"]), float(cl[i]["close"]))
            if ((sh - obl_v) / sh) > 0.035:
                obl_v = min(float(cl[i]["open"]), float(cl[i]["close"]))
            swp = hi > sh
            swp_pct = ((hi - sh) / sh) * 100 if swp else 0.0
            dist_pct = ((obl_v - pr) / pr) * 100
            if (swp and (swp_pct > 0.6 or pr > sh * 1.003)) or (not swp and (dist_pct > MAX_DIST_PCT or pr > sh * 1.001)):
                continue
            entry, stop = obl_v, sh * 1.003
            zl, zh = obl_v, sh
            target, t_type = find_target_zone(cs, entry, "SHORT")
            if not target or target >= entry:
                continue
            risk, reward = (stop - entry) / entry, (entry - target) / entry
        else:
            sl = float(cl[i]["low"])
            if sl >= min(float(c["low"]) for c in lb) or any(float(c["low"]) <= sl * 1.001 for c in cl[i + 1:-2]):
                continue
            fk = next((k for k in range(i, min(i + 7, len(cl) - 2)) if float(cl[k + 2]["low"]) > float(cl[k]["high"])), None)
            is_fvg = fk is not None
            impulse = (max(float(c["high"]) for c in cl[i + 1:-2]) - sl) / atr
            if impulse < min_imp:
                continue
            obh_v = float(cl[fk]["high"]) if is_fvg else max(float(cl[i]["open"]), float(cl[i]["close"]))
            if ((obh_v - sl) / sl) > 0.035:
                obh_v = max(float(cl[i]["open"]), float(cl[i]["close"]))
            swp = lo < sl
            swp_pct = ((sl - lo) / sl) * 100 if swp else 0.0
            dist_pct = ((pr - obh_v) / pr) * 100
            if (swp and (swp_pct > 0.6 or pr < sl * 0.997)) or (not swp and (dist_pct > MAX_DIST_PCT or pr < sl * 0.999)):
                continue
            entry, stop = obh_v, sl * 0.997
            zl, zh = sl, obh_v
            target, t_type = find_target_zone(cs, entry, "LONG")
            if not target or target <= entry:
                continue
            risk, reward = (entry - stop) / entry, (target - entry) / entry

        sl_pct = round(risk * 100, 1)
        if risk <= 0 or reward <= 0 or sl_pct > max_sl:
            continue
        rrr = round((reward - FEE_PCT / 100) / risk, 2)
        if rrr < 1.6:
            continue

        if is_fvg and impulse >= 2.6:
            z_rank = "A+"
        elif is_fvg or impulse >= 2.2:
            z_rank = "A"
        else:
            z_rank = "B+"

        z_type = "ОБ + FVG" if is_fvg else "ОБ"
        dist_clean = 0.0 if swp else round(max(0.0, dist_pct), 1)
        return {
            "mode": mode,
            "tf": tf_name,
            "zl": zl,
            "zh": zh,
            "entry": entry,
            "stop": stop,
            "target": target,
            "rrr": rrr,
            "dist_pct": dist_clean,
            "sl_pct": sl_pct,
            "tp_pct": round(reward * 100, 1),
            "z_type": z_type,
            "z_rank": z_rank,
            "t_type": t_type,
            "swp": swp,
            "swp_pct": round(swp_pct, 2),
        }
    return None
def check_ob(sym):
    res = gbx("/openApi/swap/v3/quote/klines", {"symbol": sym, "interval": "4h", "limit": 200})
    if not res or len(res) < 50:
        return None
    cs = sorted(res, key=lambda x: int(x["time"]))

    r_btc = calc_btc_corr(cs)
    if r_btc is None or round(r_btc, 2) >= MAX_BTC_CORR:
        return None

    r1 = gbx("/openApi/swap/v3/quote/klines", {"symbol": sym, "interval": "1h", "limit": 150})
    if not r1 or len(r1) < 50:
        return None
    s1 = sorted(r1, key=lambda x: int(x["time"]))

    gk = lambda iv, lm: sorted(d, key=lambda x: int(x["time"])) if (d := gbx("/openApi/swap/v3/quote/klines", {"symbol": sym, "interval": iv, "limit": lm})) and len(d) >= 25 else []
    csd, s30, s15, s5 = gk("1d", 150), gk("30m", 70), gk("15m", 70), gk("5m", 70)

    pr = float(cs[-1]["close"])
    cands = []
    aligned = 0

    # 1. Режим РАЗВОРОТ (памп/дамп >= 8% к старшему нетронутому OB, как на BMTUSDT)
    rev_dir = detect_pump_dump(s1, cs)
    if rev_dir:
        for tf_k, klines in (("1 час", s1), ("4 часа", cs)):
            z = scan_zone(klines, pr, rev_dir, tf_k, mode="REVERSAL")
            if z:
                cands.append(z)

    # 2. Режим ПО ТРЕНДУ (с анти-флэт фильтром, отсекающим вялые боковики)
    trends = {
        "D": get_trend(csd, check_flat=False),
        "4H": get_trend(cs, check_flat=True),
        "1H": get_trend(s1, check_flat=True),
        "30M": get_trend(s30, check_flat=False),
        "15M": get_trend(s15, check_flat=False),
        "5M": get_trend(s5, check_flat=False),
    }

    up_cnt = sum(1 for t in trends.values() if t == "UP")
    dn_cnt = sum(1 for t in trends.values() if t == "DOWN")

    tr_dir = None
    if up_cnt >= 4 and trends["D"] != "DOWN" and trends["4H"] == "UP":
        tr_dir, aligned = "LONG", up_cnt
    elif dn_cnt >= 4 and trends["D"] != "UP" and trends["4H"] == "DOWN":
        tr_dir, aligned = "SHORT", dn_cnt

    if tr_dir:
        tf_list = (("4 часа", cs), ("D", csd)) if trends["1H"] != trends["4H"] else (("1 час", s1), ("4 часа", cs), ("D", csd))
        for tf_k, klines in tf_list:
            z = scan_zone(klines, pr, tr_dir, tf_k, mode="TREND")
            if z:
                cands.append(z)

    if not cands:
        return None

    cands.sort(key=lambda x: (x["dist_pct"] <= 1.5, x["rrr"]), reverse=True)
    best = cands[0]
    direction = rev_dir if best["mode"] == "REVERSAL" else tr_dir
    if best["mode"] == "REVERSAL":
        aligned = sum(1 for t in trends.values() if t == ("UP" if direction == "LONG" else "DOWN"))

    dp, tot = depth_info(sym, best["zl"], best["zh"], pr, cs, s1, direction)
    fr = fund_tag(sym, direction)

    grade = "Оценка A" if (best["z_rank"] in ("A+", "A") and best["rrr"] >= 2.2) else "Оценка B"

    return {
        "s": sym.replace("-", ""),
        "mode": best["mode"],
        "dir": direction,
        "grade": grade,
        "aligned": aligned,
        "tf": best["tf"],
        "entry": fmt(best["entry"]),
        "stop": fmt(best["stop"]),
        "target": fmt(best["target"]),
        "rrr": best["rrr"],
        "dist_pct": best["dist_pct"],
        "sl_pct": best["sl_pct"],
        "tp_pct": best["tp_pct"],
        "z_type": best["z_type"],
        "z_rank": best["z_rank"],
        "t_type": best["t_type"],
        "swp": best["swp"],
        "swp_pct": best["swp_pct"],
        "r_btc": round(r_btc, 2),
        "pr": fmt(pr),
        "dp": dp,
        "vol": tot,
        "fr": fr,
    }

def tg(txt):
    u = f"{TG}/bot{BOT}/sendMessage"
    ch, cur = [], ""
    for ln in txt.split("\n"):
        if len(cur) + len(ln) + 1 > 3800:
            ch.append(cur)
            cur = ln
        else:
            cur = f"{cur}\n{ln}" if cur else ln
    if cur:
        ch.append(cur)
    for part in ch:
        try:
            urllib.request.urlopen(
                urllib.request.Request(u, data=urllib.parse.urlencode({"chat_id": CID, "text": part, "parse_mode": "HTML"}).encode()),
                timeout=10,
            )
        except Exception as e:
            print("TG error:", e)

def main():
    global BTC_4H
    ERR.clear()
    rb = gbx("/openApi/swap/v3/quote/klines", {"symbol": "BTC-USDT", "interval": "4h", "limit": 30})
    BTC_4H = sorted(rb, key=lambda x: int(x["time"])) if rb else []
    cs = gbx("/openApi/swap/v2/quote/contracts")
    if not cs:
        err_t = ERR[-1].replace("<", "&lt;").replace(">", "&gt;") if ERR else "пустой ответ"
        tg(f"Не удалось получить список фьючерсов BingX.\n<code>{err_t}</code>")
        return

    tk = gbx("/openApi/swap/v2/quote/ticker")
    vm = {
        t.get("symbol", ""): (float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0) * float(t.get("lastPrice") or 0))
        for t in (tk if isinstance(tk, list) else [])
    }
    syms = [
        c["symbol"]
        for c in cs
        if c.get("status") == 1
        and c.get("currency") == "USDT"
        and not any(c["symbol"].startswith(p) for p in ("NCCO", "NCSK", "NCSI", "NCFX", "NCET"))
        and (not vm or vm.get(c["symbol"], 0) >= MIN_VOL)
    ]

    res = [r for r in ThreadPoolExecutor(max_workers=12).map(check_ob, syms) if r]
    if not res:
        tg(f"Проверено {len(syms)} пар (корр. с BTC &lt; {MAX_BTC_CORR}). Активных трендовых или разворотных сетапов (в пределах {MAX_DIST_PCT}%) сейчас нет.")
        return

    res.sort(key=lambda x: (x["grade"] == "Оценка A", x["vol"] > 0, x["rrr"]), reverse=True)

    lines = [f"📊 <b>ПОДБОРКА НАСТРОЕК (автономные от BTC, корр. &lt; {MAX_BTC_CORR})</b>\nПроверено {len(syms)} пар | Найдено: {len(res)}\n"]
    for r in res:
        d_badge = "🟢 <b>Длинный</b>" if r["dir"] == "LONG" else "🔴 <b>Короткий</b>"
        m_badge = "🔄 <b>РАЗВОРОТ (Памп/Дамп)</b>" if r["mode"] == "REVERSAL" else "📈 <b>ПО ТРЕНДУ</b>"
        z_word = "спроса" if r["dir"] == "LONG" else "предложения"
        cat_word = "класса А" if r["grade"] == "Оценка A" else "категории В"
        if r["swp"]:
            entry_info = f"свип уровня ({r['swp_pct']}%)"
        elif r["dist_pct"] <= 0.2:
            entry_info = "вход по текущей цене"
        else:
            entry_info = f"вход {r['dist_pct']}% от цены"

        fr_line = f"\n  {r['fr']}" if r["fr"] else ""

        lines.append(
            f"<b>{r['s']}</b> | {d_badge} | {m_badge} | <b>{r['grade']}</b>\n"
            f"⏱ ТФ: <b>[{r['tf']}]</b> | Совпадение ТФ: <b>{r['aligned']}/6</b> | 📏 Дистанция: <b>{r['dist_pct']}%</b>\n"
            f"📥 Запись: <code>{r['entry']}</code> | 🛑 Стоп: <code>{r['stop']}</code> | 🎯 Цель: <code>{r['target']}</code> | <b>RRR: {r['rrr']}</b>\n"
            f"📝 Зона {z_word} {cat_word} ({r['z_type']} [{r['z_rank']}]), {entry_info}, стоп-лосс {r['sl_pct']}%, RRR {r['rrr']} после вычета комиссий.\n"
            f"🎯 Целевая зона: {r['t_type']} | 🔗 Корр. BTC: <b>{r['r_btc']}</b> (цена: <code>{r['pr']}</code>)\n"
            f"  {r['dp']}{fr_line}\n"
            f"────────────────────"
        )
    tg("\n".join(lines))

if __name__ == "__main__":
    main()
