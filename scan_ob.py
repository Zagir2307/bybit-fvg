import os, time, json, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor

BOT = os.environ["BOT_TOKEN"].strip().strip("<>")
if BOT.lower().startswith("bot"):
    BOT = BOT[3:].strip()
CID = os.environ["CHAT_ID"].strip().strip("<>")
REL = os.environ.get("RELAY_URL", "").strip().rstrip("/")

MIN_VOL = 300000.0
MAX_BTC_CORR = 0.25
MAX_DIST_PCT = 3.0

H = "https://"
BX = H + "open-api." + "bingx" + ".com"
BN = [H + f"fapi{i}." + "binance" + ".com" for i in ("", "1", "2", "3", "4")]
BY = [H + "api." + "bybit" + ".com", H + "api." + "bytick" + ".com"]
OKX = H + "www." + "okx" + ".com"
BG = H + "api." + "bitget" + ".com"
GT = H + "api." + "gateio" + ".ws"
TG = H + "api." + "telegram" + ".org"

fmt = lambda v: f"{v:.8g}"
ERR, BTC_1D = [], []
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
        return um, f"🚨 <b>1H объём x{rt} — ВЫСОКИЙ РИСК ПРОБОЯ ЗОНЫ!</b>"
    if rt >= 1.25:
        return um, f"⚡ 1H объём x{rt} — напор на зону повышен"
    return um, f"🛡 1H объём x{rt} — напор слабый (отбой вероятнее)"

def wall_sz(m):
    return "ОГРОМНАЯ" if m >= 10 else ("КРУПНАЯ" if m >= 3 else ("СРЕДНЯЯ" if m >= 1 else "МЕЛКАЯ"))

def depth_info(sym, zl, zh, pr, cs4, s1, direction="SHORT"):
    cl, tot, wl, ac = sym.replace("-", ""), 0.0, [], []
    side = "asks" if direction == "SHORT" else "bids"
    slbl = "продаж" if direction == "SHORT" else "покупок"
    exs = ("Binance", "Bybit", "OKX", "Bitget", "Gate", "BingX")
    ol, oh = zl * 0.996, zh * 1.004
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = {ex: pool.submit(book_ex, ex, sym, cl, side) for ex in exs}
        for ex, fut in futs.items():
            a = fut.result()
            if not a:
                continue
            ac.append(ex)
            av = sum(u for _, u in a) / len(a)
            io = [(p, u) for p, u in a if ol <= p <= oh]
            if io:
                zs = sum(u for _, u in io)
                tot += zs
                wu, wp = max((u, p) for p, u in io)
                wl.append((wu, wp, wu / av if av > 0 else 0, wu / zs if zs > 0 else 0, ex))
    um, v1h = vol_1h(s1, cs4, direction)
    exl = "/".join(ac) or "нет связи"
    if not wl:
        return f"🧱 В зоне крупных стен нет\n  {v1h}\n  🌐 Биржи: {exl}", 0.0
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
            pf = "🔥 <b>ДВОЙНАЯ СТЕНА" if len(bx) > 1 else "🧱 <b>СТЕНА"
            return f"{pf} [{el}] ✅ 15с ({pct}% стоит)!</b>\n  📍 Цена стены: <code>{fmt(wp)}</code> | Размер: <b>${int(wu):,}</b>{wt}\n  🛡 Запас {slbl} у зоны: <b>${int(tot):,}</b> ({et}) | Перекос: <b>x{round(rt, 1)}</b>\n  {v1h}\n  🌐 Биржи: {exl}", tot
        return f"⚠️ <b>СПУФ [{ex}] (сняли за 15с, осталось {pct}%)!</b>\n  📍 Была цена: <code>{fmt(wp)}</code> | Было: ${int(wu):,}\n  {v1h}\n  🌐 Биржи: {exl}", max(0.0, tot - wu)
    return f"🧱 [{ex}] Макс @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b>{wt}\n  🛡 Запас {slbl} у зоны: <b>${int(tot):,}</b> ({et})\n  {v1h}\n  🌐 Биржи: {exl}", tot

def calc_btc_corr(csd):
    if len(BTC_1D) < 25 or len(csd) < 25:
        return None
    bm = {int(c["time"]): (float(c["close"]) - float(c["open"])) / float(c["open"]) * 100 for c in BTC_1D[-30:] if float(c["open"]) > 0}
    pr = [(bm[int(c["time"])], (float(c["close"]) - float(c["open"])) / float(c["open"]) * 100) for c in csd[-30:] if int(c["time"]) in bm and float(c["open"]) > 0]
    if len(pr) < 15:
        return None
    mx = sum(x for x, _ in pr) / len(pr)
    my = sum(y for _, y in pr) / len(pr)
    dx = sum((x - mx) ** 2 for x, _ in pr)
    dy = sum((y - my) ** 2 for _, y in pr)
    return sum((x - mx) * (y - my) for x, y in pr) / ((dx * dy) ** 0.5) if dx > 0 and dy > 0 else 0.0

def calc_atr(cs, n=14):
    sub = cs[-n - 1:-1] if len(cs) > n + 1 else cs[:-1]
    trs = [max(float(sub[k]["high"]) - float(sub[k]["low"]), abs(float(sub[k]["high"]) - float(sub[k - 1]["close"])), abs(float(sub[k]["low"]) - float(sub[k - 1]["close"]))) for k in range(1, len(sub))]
    return sum(trs) / len(trs) if trs else 0.0

def get_htf_bias(cs):
    if not cs or len(cs) < 25:
        return "NEUTRAL"
    closes = [float(c["close"]) for c in cs[:-1]]
    ema20 = sum(closes[-20:]) / 20
    ema50 = sum(closes[-50:]) / len(closes[-50:])
    if closes[-1] > ema20 and ema20 >= ema50 * 0.99:
        return "UP"
    if closes[-1] < ema20 and ema20 <= ema50 * 1.01:
        return "DOWN"
    return "NEUTRAL"
def find_sr_flip(cs, pr, tf_name, swing_len=4, max_dist=3.0):
    if not cs or len(cs) < swing_len * 3 + 5 or pr <= 0:
        return None
    cands = []
    for i in range(swing_len, len(cs) - swing_len - 3):
        hi_i, lo_i = float(cs[i]["high"]), float(cs[i]["low"])

        is_swing_low = all(lo_i <= float(cs[i - j]["low"]) for j in range(1, swing_len + 1)) and \
                       all(lo_i <= float(cs[i + j]["low"]) for j in range(1, swing_len + 1))
        if is_swing_low and pr < lo_i:
            dist_pct = ((lo_i - pr) / pr) * 100
            if 0.15 <= dist_pct <= max_dist:
                break_idx = next((k for k in range(i + swing_len, len(cs) - 2) if float(cs[k]["close"]) < lo_i * 0.995), None)
                if break_idx is not None:
                    post_break = cs[break_idx + 1:-1]
                    if len(post_break) >= 2:
                        drop_pct = ((lo_i - min(float(c["low"]) for c in post_break)) / lo_i) * 100
                        never_touched = all(float(c["high"]) < lo_i * 0.992 for c in post_break)
                        if drop_pct >= 2.5 and never_touched:
                            cands.append({
                                "setup_type": "ЗЕРКАЛЬНЫЙ УРОВЕНЬ",
                                "tf": tf_name,
                                "dir": "SHORT",
                                "zl": lo_i,
                                "zh": lo_i,
                                "entry": lo_i,
                                "dist_pct": round(dist_pct, 2),
                                "desc": "Первый чистый ретест пробитой поддержки (снизу)"
                            })

        is_swing_high = all(hi_i >= float(cs[i - j]["high"]) for j in range(1, swing_len + 1)) and \
                        all(hi_i >= float(cs[i + j]["high"]) for j in range(1, swing_len + 1))
        if is_swing_high and pr > hi_i:
            dist_pct = ((pr - hi_i) / pr) * 100
            if 0.15 <= dist_pct <= max_dist:
                break_idx = next((k for k in range(i + swing_len, len(cs) - 2) if float(cs[k]["close"]) > hi_i * 1.005), None)
                if break_idx is not None:
                    post_break = cs[break_idx + 1:-1]
                    if len(post_break) >= 2:
                        pump_pct = ((max(float(c["high"]) for c in post_break) - hi_i) / hi_i) * 100
                        never_touched = all(float(c["low"]) > hi_i * 1.008 for c in post_break)
                        if pump_pct >= 2.5 and never_touched:
                            cands.append({
                                "setup_type": "ЗЕРКАЛЬНЫЙ УРОВЕНЬ",
                                "tf": tf_name,
                                "dir": "LONG",
                                "zl": hi_i,
                                "zh": hi_i,
                                "entry": hi_i,
                                "dist_pct": round(dist_pct, 2),
                                "desc": "Первый чистый ретест пробитого сопротивления (сверху)"
                            })

    if not cands:
        return None
    cands.sort(key=lambda x: x["dist_pct"])
    return cands[0]

def find_valid_ob(cs, pr, tf_name, htf_bias="NEUTRAL", max_dist=3.0, lookback_bars=140):
    if not cs or len(cs) < 35 or pr <= 0:
        return None
    atr = calc_atr(cs)
    if atr <= 0:
        return None
    cl = cs[:-1]
    cands = []

    for i in range(len(cl) - 5, max(6, len(cl) - lookback_bars), -1):
        hi_i, lo_i = float(cl[i]["high"]), float(cl[i]["low"])
        op_i, cl_i = float(cl[i]["open"]), float(cl[i]["close"])
        rng_i = hi_i - lo_i
        if rng_i <= 0:
            continue
        if abs(cl_i - op_i) / rng_i < 0.25:
            continue

        lb = cl[max(0, i - 6):i]
        if len(lb) < 3:
            continue

        if htf_bias != "UP" and pr < hi_i:
            fvg_k = next((k for k in range(2) if i + k + 2 < len(cl) and float(cl[i + k + 2]["high"]) < float(cl[i + k]["low"])), None)
            if fvg_k is None:
                continue
            ob_low = min(op_i, cl_i)
            if ((hi_i - ob_low) / hi_i) > 0.055:
                continue
            after_fvg = cl[i + fvg_k + 2:]
            if len(after_fvg) < 2:
                continue
            min_after = min(float(c["low"]) for c in after_fvg)
            impulse_atr = (hi_i - min_after) / atr
            move_pct = ((ob_low - min_after) / ob_low) * 100
            untested = all(float(c["high"]) < ob_low * 0.998 for c in after_fvg)
            dist_pct = ((ob_low - pr) / pr) * 100

            if impulse_atr >= 2.0 and move_pct >= 2.5 and untested and (0.0 <= dist_pct <= max_dist or ob_low <= pr <= hi_i):
                swept = hi_i >= max(float(c["high"]) for c in lb)
                tag = "со свипом" if swept else "база пробоя"
                cands.append({
                    "setup_type": "ВАЛИДНЫЙ ОБ + FVG",
                    "tf": tf_name,
                    "dir": "SHORT",
                    "zl": ob_low,
                    "zh": hi_i,
                    "entry": ob_low,
                    "dist_pct": round(max(0.0, dist_pct), 2),
                    "desc": f"Нетестированный медвежий ОБ + FVG ({tag}, {round(impulse_atr, 1)} ATR)"
                })

        if htf_bias != "DOWN" and pr > lo_i:
            fvg_k = next((k for k in range(2) if i + k + 2 < len(cl) and float(cl[i + k + 2]["low"]) > float(cl[i + k]["high"])), None)
            if fvg_k is None:
                continue
            ob_high = max(op_i, cl_i)
            if ((ob_high - lo_i) / lo_i) > 0.055:
                continue
            after_fvg = cl[i + fvg_k + 2:]
            if len(after_fvg) < 2:
                continue
            max_after = max(float(c["high"]) for c in after_fvg)
            impulse_atr = (max_after - lo_i) / atr
            move_pct = ((max_after - ob_high) / ob_high) * 100
            untested = all(float(c["low"]) > ob_high * 1.002 for c in after_fvg)
            dist_pct = ((pr - ob_high) / pr) * 100

            if impulse_atr >= 2.0 and move_pct >= 2.5 and untested and (0.0 <= dist_pct <= max_dist or lo_i <= pr <= ob_high):
                swept = lo_i <= min(float(c["low"]) for c in lb)
                tag = "со свипом" if swept else "база пробоя"
                cands.append({
                    "setup_type": "ВАЛИДНЫЙ ОБ + FVG",
                    "tf": tf_name,
                    "dir": "LONG",
                    "zl": lo_i,
                    "zh": ob_high,
                    "entry": ob_high,
                    "dist_pct": round(max(0.0, dist_pct), 2),
                    "desc": f"Нетестированный бычий ОБ + FVG ({tag}, {round(impulse_atr, 1)} ATR)"
                })

    if not cands:
        return None
    cands.sort(key=lambda x: x["dist_pct"])
    return cands[0]
def check_symbol(sym):
    gk = lambda iv, lm: sorted(d, key=lambda x: int(x["time"])) if (d := gbx("/openApi/swap/v3/quote/klines", {"symbol": sym, "interval": iv, "limit": lm})) and len(d) >= 20 else []
    csd = gk("1d", 120)
    if not csd or len(csd) < 30:
        return None

    r_btc = calc_btc_corr(csd)
    if r_btc is None or abs(round(r_btc, 2)) > MAX_BTC_CORR:
        return None

    cs4 = gk("4h", 180)
    if not cs4 or len(cs4) < 50:
        return None
    s1 = gk("1h", 200)
    csw = gk("1w", 60)

    pr = float(cs4[-1]["close"])
    bias_1d = get_htf_bias(csd)
    bias_1w = get_htf_bias(csw) if csw else "NEUTRAL"
    setups = []

    if csw:
        for fn in (lambda: find_sr_flip(csw, pr, "1W", 3, 3.5), lambda: find_valid_ob(csw, pr, "1W", "NEUTRAL", 3.5, 45)):
            if (s := fn()):
                setups.append((4, s))
    for fn in (lambda: find_sr_flip(csd, pr, "1D", 4, 3.0), lambda: find_valid_ob(csd, pr, "1D", bias_1w, 3.0, 90)):
        if (s := fn()):
            setups.append((3, s))
    for fn in (lambda: find_sr_flip(cs4, pr, "4H", 5, 2.8), lambda: find_valid_ob(cs4, pr, "4H", bias_1d, 2.8, 150)):
        if (s := fn()):
            setups.append((2, s))
    if s1:
        s_1h = find_valid_ob(s1, pr, "1H", bias_1d, 2.5, 180)
        if s_1h:
            setups.append((1, s_1h))

    if not setups:
        return None

    setups.sort(key=lambda x: (x[0], -x[1]["dist_pct"]), reverse=True)
    tf_w, best = setups[0]

    dp, tot = depth_info(sym, best["zl"], best["zh"], pr, cs4, s1, best["dir"])
    fr = fund_tag(sym, best["dir"])

    z_str = f"<code>{fmt(best['zl'])}</code>" if best["zl"] == best["zh"] else f"<code>{fmt(best['zl'])}</code> – <code>{fmt(best['zh'])}</code>"

    return {
        "s": sym.replace("-", ""),
        "dir": best["dir"],
        "stype": best["setup_type"],
        "tf": best["tf"],
        "z_str": z_str,
        "dist_pct": best["dist_pct"],
        "desc": best["desc"],
        "r_btc": round(r_btc, 2),
        "pr": fmt(pr),
        "dp": dp,
        "vol": tot,
        "fr": fr,
        "tf_weight": tf_w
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
    global BTC_1D
    ERR.clear()
    rb = gbx("/openApi/swap/v3/quote/klines", {"symbol": "BTC-USDT", "interval": "1d", "limit": 35})
    BTC_1D = sorted(rb, key=lambda x: int(x["time"])) if rb else []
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

    res = [r for r in ThreadPoolExecutor(max_workers=12).map(check_symbol, syms) if r]
    if not res:
        tg(f"Проверено {len(syms)} пар (1D корр. BTC ±{MAX_BTC_CORR}). Чистых зеркальных уровней и валидных ОБ+FVG сейчас нет.")
        return

    res.sort(key=lambda x: (x["tf_weight"], x["vol"] > 0, -x["dist_pct"]), reverse=True)

    lines = [f"🎯 <b>СТАРШИЕ ЗОНЫ [1H / 4H / 1D / 1W]</b>\n<i>Автономные от BTC (1D корр. ±{MAX_BTC_CORR}) | Проверено: {len(syms)} | Найдено: {len(res)}</i>\n"]
    for r in res:
        d_badge = "🟢 <b>ПОДХОД К ЛОНГУ</b>" if r["dir"] == "LONG" else "🔴 <b>ПОДХОД К ШОРТУ</b>"
        fr_line = f"\n  {r['fr']}" if r["fr"] else ""

        lines.append(
            f"<b>{r['s']}</b> | {d_badge}\n"
            f"📌 Сетап: <b>{r['stype']} [{r['tf']}]</b> | 📏 Дистанция: <b>{r['dist_pct']}%</b>\n"
            f"📍 Зона: {r['z_str']} (текущая: <code>{r['pr']}</code>)\n"
            f"📝 {r['desc']} | 🔗 1D корр. BTC: <b>{r['r_btc']}</b>\n"
            f"  {r['dp']}{fr_line}\n"
            f"────────────────────"
        )
    tg("\n".join(lines))

if __name__ == "__main__":
    main()

