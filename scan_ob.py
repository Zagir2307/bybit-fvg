import os, time, json, urllib.request, urllib.parse
from collections import defaultdict

BOT = os.environ["BOT_TOKEN"].strip().strip("<>")
if BOT.lower().startswith("bot"): BOT = BOT[3:].strip()
CID = os.environ["CHAT_ID"].strip().strip("<>")
TG = "https://api.telegram.org"
H = "https://"
BX = H + "open-api." + "bingx" + ".com"
HDR = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
FEE_PCT = 0.1
MIN_VOL = 400000.0
MONTHS = 3
MAX_SYMS = 250
CORR_SHORT = 7 * 6
CORR_MID = 30 * 6
CORR_THR_SHORT = 0.60
CORR_THR_MID = 0.45
IMPULSE_PCT = 1.5
IMPULSE_FOLLOW = 0.5
STAB_MIN = 0.60

def fj(u, r=3):
    for i in range(r):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=HDR), timeout=15) as w:
                return json.loads(w.read().decode())
        except Exception:
            time.sleep(0.3 + i * 0.4)
    return None

def gbx(path, params=None):
    u = BX + path + ("?" + urllib.parse.urlencode(params) if params else "")
    d = fj(u)
    return d.get("data") if isinstance(d, dict) and d.get("code") == 0 else None

def klines(sym, interval, limit=1000, start=None, end=None):
    p = {"symbol": sym, "interval": interval, "limit": limit}
    if start: p["startTime"] = int(start)
    if end: p["endTime"] = int(end)
    d = gbx("/openApi/swap/v3/quote/klines", p)
    return d if isinstance(d, list) else []

def get_history(sym, interval, months=MONTHS):
    now = int(time.time() * 1000)
    start = now - months * 30 * 24 * 3600 * 1000
    out, cur_end = [], now
    while cur_end > start:
        d = klines(sym, interval, 1000, start=start, end=cur_end)
        if not d: break
        d = sorted(d, key=lambda x: int(x["time"]))
        out = d + out
        first = int(d[0]["time"])
        if first <= start or len(d) < 2: break
        cur_end = first - 1
        time.sleep(0.1)
    seen, res = set(), []
    for c in sorted(out, key=lambda x: int(x["time"])):
        t = int(c["time"])
        if t not in seen:
            seen.add(t); res.append(c)
    return res

def ret(c):
    o, cl = float(c["open"]), float(c["close"])
    return (cl - o) / o * 100 if o > 0 else 0.0

def corr_on(btc_map, cs, n):
    sub = cs[-n:] if len(cs) >= n else cs
    pairs = [(btc_map[int(c["time"])], ret(c)) for c in sub if int(c["time"]) in btc_map]
    if len(pairs) < max(8, n // 4): return None
    mx = sum(x for x, _ in pairs) / len(pairs)
    my = sum(y for _, y in pairs) / len(pairs)
    dx = sum((x - mx) ** 2 for x, _ in pairs)
    dy = sum((y - my) ** 2 for _, y in pairs)
    if dx <= 0 or dy <= 0: return 0.0
    return sum((x - mx) * (y - my) for x, y in pairs) / ((dx * dy) ** 0.5)

def btc_impulse_stability(btc_map, btc_cs, cs):
    """Доля импульсов BTC (|ход| > IMPULSE_PCT), на которых монета НЕ пошла за BTC."""
    total, ignore = 0, 0
    coin_map = {int(c["time"]): ret(c) for c in cs}
    for bc in btc_cs:
        t = int(bc["time"])
        if t not in coin_map: continue
        bm = ret(bc)
        if abs(bm) < IMPULSE_PCT: continue
        cm = coin_map[t]
        total += 1
        # пошла ли за BTC: тот же знак и амплитуда > IMPULSE_FOLLOW * |bm|
        follow = (bm > 0 and cm > IMPULSE_FOLLOW * bm) or (bm < 0 and cm < IMPULSE_FOLLOW * bm)
        if not follow:
            ignore += 1
    return ignore, total

def autonomy(btc_map, btc_cs, cs):
    r7 = corr_on(btc_map, cs, CORR_SHORT)
    r30 = corr_on(btc_map, cs, CORR_MID)
    if r7 is None or r30 is None: return None
    ig, tot = btc_impulse_stability(btc_map, btc_cs, cs)
    stab = ig / tot if tot else None
    return {"r7": r7, "r30": r30, "stab_ig": ig, "stab_tot": tot, "stab": stab}

def is_autonomous(a):
    if a is None: return False
    if not (a["r7"] < CORR_THR_SHORT and a["r30"] < CORR_THR_MID): return False
    if a["stab"] is None: return False
    return a["stab"] >= STAB_MIN

def atr(cs, n=20):
    sub = cs[-n-1:-1] if len(cs) > n+1 else cs[:-1]
    trs = []
    for k in range(1, len(sub)):
        h, l, pc = float(sub[k]["high"]), float(sub[k]["low"]), float(sub[k-1]["close"])
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    return sum(trs) / len(trs) if trs else 0.0

def trend_1d(csd):
    if not csd or len(csd) < 25: return "NEUTRAL"
    cl = csd[:-1]
    closes = [float(c["close"]) for c in cl[-20:]]
    ema = sum(closes) / len(closes)
    last = closes[-1]
    return "UP" if last > ema * 1.005 else ("DOWN" if last < ema * 0.995 else "NEUTRAL")

def find_obs(cs, tf, pr, hi, lo):
    if not cs or len(cs) < 30 or pr <= 0: return []
    a = atr(cs)
    if a <= 0: return []
    cl = cs[:-1]
    out = []
    for i in range(len(cl) - 5, max(5, len(cl) - 200), -1):
        if i + 2 >= len(cl): continue
        lb = cl[max(0, i - 12):i - 2]
        if len(lb) < 3: continue
        sh = max(float(cl[i]["high"]), float(cl[i-1]["high"]), float(cl[i-2]["high"]))
        prev_h = max(float(c["high"]) for c in lb)
        if sh > prev_h:
            eq = sum(1 for c in cl[max(0, i-40):i-2] if abs(float(c["high"]) - prev_h) / prev_h <= 0.003)
            swp_pct = (hi - sh) / sh * 100 if hi > sh else 0.0
            fvg = any(float(cl[k+2]["high"]) < float(cl[k]["low"]) for k in range(i, min(i+7, len(cl)-2)))
            ret_speed = None
            for k in range(i+1, min(i+15, len(cl))):
                if float(cl[k]["close"]) < sh:
                    ret_speed = k - i; break
            vols = [float(c.get("volume", 0)) for c in cl[max(0, i-20):i]]
            avg_v = sum(vols) / len(vols) if vols else 0.0
            v_i = float(cl[i].get("volume", 0))
            vol_ratio = v_i / avg_v if avg_v > 0 else 0.0
            obl = min(float(cl[i]["open"]), float(cl[i]["close"]))
            obh = max(float(cl[i]["open"]), float(cl[i]["close"]))
            target = min(float(c["low"]) for c in cl[max(0, i-30):i]) if i > 30 else min(float(c["low"]) for c in cl)
            entry, stop = obl, sh * 1.004
            if stop > entry and target < entry:
                out.append({"tf": tf, "dir": "SHORT", "zl": obl, "zh": obh,
                            "entry": entry, "stop": stop, "target": target,
                            "swp": True, "swp_pct": swp_pct, "fvg": fvg, "eq": eq,
                            "ret_speed": ret_speed, "vol_ratio": vol_ratio, "idx": i})
        sl = min(float(cl[i]["low"]), float(cl[i-1]["low"]), float(cl[i-2]["low"]))
        prev_l = min(float(c["low"]) for c in lb)
        if sl < prev_l:
            eq = sum(1 for c in cl[max(0, i-40):i-2] if abs(float(c["low"]) - prev_l) / prev_l <= 0.003)
            swp_pct = (sl - lo) / sl * 100 if lo < sl else 0.0
            fvg = any(float(cl[k+2]["low"]) > float(cl[k]["high"]) for k in range(i, min(i+7, len(cl)-2)))
            ret_speed = None
            for k in range(i+1, min(i+15, len(cl))):
                if float(cl[k]["close"]) > sl:
                    ret_speed = k - i; break
            vols = [float(c.get("volume", 0)) for c in cl[max(0, i-20):i]]
            avg_v = sum(vols) / len(vols) if vols else 0.0
            v_i = float(cl[i].get("volume", 0))
            vol_ratio = v_i / avg_v if avg_v > 0 else 0.0
            obl = min(float(cl[i]["open"]), float(cl[i]["close"]))
            obh = max(float(cl[i]["open"]), float(cl[i]["close"]))
            target = max(float(c["high"]) for c in cl[max(0, i-30):i]) if i > 30 else max(float(c["high"]) for c in cl)
            entry, stop = obh, sl * 0.996
            if stop < entry and target > entry:
                out.append({"tf": tf, "dir": "LONG", "zl": obl, "zh": obh,
                            "entry": entry, "stop": stop, "target": target,
                            "swp": True, "swp_pct": swp_pct, "fvg": fvg, "eq": eq,
                            "ret_speed": ret_speed, "vol_ratio": vol_ratio, "idx": i})
    return out

def eval_trade(s1, ob):
    entry, stop, target = ob["entry"], ob["stop"], ob["target"]
    if entry == stop: return "open", 0.0
    risk = abs(entry - stop)
    t0 = ob.get("t_entry")
    if not t0: return "open", 0.0
    for c in s1:
        if int(c["time"]) < t0: continue
        h, l = float(c["high"]), float(c["low"])
        if ob["dir"] == "SHORT":
            if h >= stop: return "stop", -1.0
            if l <= target: return "target", (entry - target) / risk - FEE_PCT / 100
        else:
            if l <= stop: return "stop", -1.0
            if h >= target: return "target", (target - entry) / risk - FEE_PCT / 100
    return "open", 0.0

def tg(txt):
    u = f"{TG}/bot{BOT}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": CID,
        "text": txt[:4000],
    }).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(u, data=data), timeout=10)
        print("TG OK")
    except Exception as e:
        print("TG error:", e)

def main():
    btc = get_history("BTC-USDT", "4h")
    btc_map = {int(c["time"]): ret(c) for c in btc}
    cs = gbx("/openApi/swap/v2/quote/contracts")
    if not cs:
        tg("Не удалось получить список контрактов BingX"); return
    tk = gbx("/openApi/swap/v2/quote/ticker")
    vm = {t.get("symbol", ""): (float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0) * float(t.get("lastPrice") or 0)) for t in (tk if isinstance(tk, list) else [])}
    syms = [c["symbol"] for c in cs if c.get("status") == 1 and c.get("currency") == "USDT"
            and not any(c["symbol"].startswith(p) for p in ("NCCO","NCSK","NCSI","NCFX","NCET"))
            and (not vm or vm.get(c["symbol"], 0) >= MIN_VOL)]
    syms.sort(key=lambda s: vm.get(s, 0), reverse=True)
    syms = syms[:MAX_SYMS]

    rows, auto_list = [], []
    for sym in syms:
        cs4 = get_history(sym, "4h")
        if len(cs4) < 80: continue
        a = autonomy(btc_map, btc, cs4)
        if not is_autonomous(a): continue
        auto_list.append((sym, a))
        s1 = get_history(sym, "1h")
        csd = get_history(sym, "1d")
        t1d = trend_1d(csd)
        pr = float(cs4[-1]["close"])
        hi = max(float(cs4[-1]["high"]), float(cs4[-2]["high"]))
        lo = min(float(cs4[-1]["low"]), float(cs4[-2]["low"]))
        for tf, data in (("4H", cs4), ("1H", s1)):
            if len(data) < 40: continue
            obs = find_obs(data, tf, pr, hi, lo)
            for ob in obs:
                t_entry = int(data[ob["idx"]]["time"])
                ob["t_entry"] = t_entry
                btc_before = [c for c in btc if int(c["time"]) <= t_entry][-2:]
                btc_move = ret(btc_before[-1]) if len(btc_before) >= 2 else 0.0
                ctx = "UP" if btc_move > 0.3 else ("DOWN" if btc_move < -0.3 else "FLAT")
                res, r = eval_trade(s1, ob)
                rows.append({"sym": sym, "tf": tf, "dir": ob["dir"], "fvg": ob["fvg"],
                             "eq": ob["eq"], "ret": ob["ret_speed"], "vol": ob["vol_ratio"],
                             "btc": ctx, "t1d": t1d, "res": res, "r": r})
        time.sleep(0.1)

    lines = ["Диагностика OB (3 мес, >=400K, автономные от BTC + устойчивость к импульсам)",
             f"Проверено пар: {len(syms)} | Автономных: {len(auto_list)}"]
    if auto_list:
        parts = []
        for s, a in auto_list[:50]:
            st = f"{a['stab_ig']}/{a['stab_tot']}={int(a['stab']*100)}%" if a["stab"] is not None else "n/a"
            parts.append(f"{s.replace('-USDT','')}(r7={a['r7']:.2f},r30={a['r30']:.2f},уст={st})")
        lines.append("Автономные: " + ", ".join(parts) + ("..." if len(auto_list) > 50 else ""))
    if not rows:
        lines.append("Сигналов нет.")
        tg("\n".join(lines)); return

    days = MONTHS * 30
    closed = [r for r in rows if r["res"] in ("target", "stop")]
    lines.append(f"Всего OB: {len(rows)} | Закрытых: {len(closed)} | В день: {len(rows)/days:.2f}")

    def agg(key_fn, label):
        g = defaultdict(list)
        for r in closed:
            g[key_fn(r)].append(r["r"])
        out = [f"{label}"]
        for k, v in sorted(g.items(), key=lambda x: -sum(x[1])/len(x[1])):
            wins = sum(1 for x in v if x > 0)
            out.append(f"  {k}: n={len(v)} win={wins/len(v)*100:.0f}% avgR={sum(v)/len(v):+.2f}")
        return "\n".join(out)

    lines.append(agg(lambda r: r["tf"], "По ТФ"))
    lines.append(agg(lambda r: (r["tf"], "FVG" if r["fvg"] else "noFVG"), "По FVG"))
    lines.append(agg(lambda r: (r["tf"], "eq>=2" if r["eq"] >= 2 else "eq<2"), "По равным хаям"))
    lines.append(agg(lambda r: (r["tf"], "vol>=1.5" if r["vol"] >= 1.5 else "vol<1.5"), "По объёму"))
    lines.append(agg(lambda r: (r["tf"], r["btc"]), "По BTC-контексту"))
    tg("\n".join(lines))

if __name__ == "__main__":
    main()
