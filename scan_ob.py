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
MAX_DIST_PCT = 3.0

BX = "https://open-api." + "bingx" + ".com"
TG = "https://api." + "telegram" + ".org"
HDR = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}

fmt = lambda v: f"{v:.8g}"
ERR, BTC_4H = [], []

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

def gbx(p, pr=None):
    d = cf(f"{BX}{p}" + (f"?{urllib.parse.urlencode(pr)}" if pr else ""))
    return d["data"] if isinstance(d, dict) and d.get("code") == 0 else None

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

def get_trend(cs):
    if not cs or len(cs) < 25:
        return "NEUTRAL"
    cl = cs[:-1]
    closes = [float(c["close"]) for c in cl]
    last_c = closes[-1]
    ema20 = sum(closes[-20:]) / 20
    ema50 = sum(closes[-50:]) / len(closes[-50:])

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
    if last_c > ema20 and ema20 >= ema50 * 0.995:
        return "UP"
    if last_c < ema20 and ema20 <= ema50 * 1.005:
        return "DOWN"
    return "NEUTRAL"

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
def scan_zone(cs, pr, direction, tf_name):
    if not cs or len(cs) < 30 or pr <= 0:
        return None
    atr = calc_atr(cs)
    if atr <= 0:
        return None
    cl = cs[:-1]
    hi = max(float(cs[-1]["high"]), float(cs[-2]["high"]))
    lo = min(float(cs[-1]["low"]), float(cs[-2]["low"]))
    max_sl = 4.5 if tf_name == "D" else 2.5

    for i in range(len(cl) - 4, max(5, len(cl) - 100), -1):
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
            if impulse < 1.6:
                continue
            obl_v = float(cl[fk]["low"]) if is_fvg else min(float(cl[i]["open"]), float(cl[i]["close"]))
            if ((sh - obl_v) / sh) > 0.03:
                obl_v = min(float(cl[i]["open"]), float(cl[i]["close"]))
            swp = hi > sh
            swp_pct = ((hi - sh) / sh) * 100 if swp else 0.0
            dist_pct = ((obl_v - pr) / pr) * 100
            if (swp and (swp_pct > 0.5 or pr > sh * 1.002)) or (not swp and (dist_pct > MAX_DIST_PCT or pr > sh * 1.001)):
                continue
            entry, stop = obl_v, sh * 1.002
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
            if impulse < 1.6:
                continue
            obh_v = float(cl[fk]["high"]) if is_fvg else max(float(cl[i]["open"]), float(cl[i]["close"]))
            if ((obh_v - sl) / sl) > 0.03:
                obh_v = max(float(cl[i]["open"]), float(cl[i]["close"]))
            swp = lo < sl
            swp_pct = ((sl - lo) / sl) * 100 if swp else 0.0
            dist_pct = ((pr - obh_v) / pr) * 100
            if (swp and (swp_pct > 0.5 or pr < sl * 0.998)) or (not swp and (dist_pct > MAX_DIST_PCT or pr < sl * 0.999)):
                continue
            entry, stop = obh_v, sl * 0.998
            target, t_type = find_target_zone(cs, entry, "LONG")
            if not target or target <= entry:
                continue
            risk, reward = (entry - stop) / entry, (target - entry) / entry

        sl_pct = round(risk * 100, 1)
        if risk <= 0 or reward <= 0 or sl_pct > max_sl:
            continue
        rrr = round((reward - FEE_PCT / 100) / risk, 2)
        if rrr < 2.0:
            continue

        if is_fvg and impulse >= 2.5:
            z_rank = "A+"
        elif is_fvg or impulse >= 2.1:
            z_rank = "A"
        else:
            z_rank = "B+"

        z_type = "ОБ + FVG" if is_fvg else "ОБ"
        dist_clean = 0.0 if swp else round(max(0.0, dist_pct), 1)
        return {
            "tf": tf_name,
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
    csw, csd, s30, s15, s5 = gk("1w", 80), gk("1d", 150), gk("30m", 70), gk("15m", 70), gk("5m", 70)

    w_trend = get_trend(csw)

    trends = {
        "D": get_trend(csd),
        "4H": get_trend(cs),
        "1H": get_trend(s1),
        "30M": get_trend(s30),
        "15M": get_trend(s15),
        "5M": get_trend(s5),
    }

    up_cnt = sum(1 for t in trends.values() if t == "UP")
    dn_cnt = sum(1 for t in trends.values() if t == "DOWN")

    if trends["D"] == "UP" and trends["4H"] == "UP" and w_trend != "DOWN":
        direction, aligned = "LONG", up_cnt
        h1_pullback = (trends["1H"] != "UP")
    elif trends["D"] == "DOWN" and trends["4H"] == "DOWN" and w_trend != "UP":
        direction, aligned = "SHORT", dn_cnt
        h1_pullback = (trends["1H"] != "DOWN")
    else:
        return None

    if h1_pullback:
        tf_list = (("4 часа", cs), ("D", csd))
    else:
        if aligned < 4:
            return None
        tf_list = (("1 час", s1), ("4 часа", cs), ("D", csd))

    pr = float(cs[-1]["close"])

    cands = []
    for tf_k, klines in tf_list:
        z = scan_zone(klines, pr, direction, tf_k)
        if z:
            cands.append(z)
    if not cands:
        return None

    cands.sort(key=lambda x: (x["dist_pct"] <= 1.0, x["rrr"]), reverse=True)
    best = cands[0]

    grade = "Оценка A" if (aligned >= 5 and best["z_rank"] in ("A+", "A") and best["rrr"] >= 2.2) else "Оценка B"

    return {
        "s": sym.replace("-", ""),
        "dir": direction,
        "grade": grade,
        "aligned": aligned,
        "w_trend": w_trend,
        "h1_pullback": h1_pullback,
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

    res = [r for r in ThreadPoolExecutor(max_workers=14).map(check_ob, syms) if r]
    if not res:
        tg(f"Проверено {len(syms)} пар (корр. с BTC &lt; {MAX_BTC_CORR}). Подходящих трендовых сетапов в пределах {MAX_DIST_PCT}% сейчас нет.")
        return

    res.sort(key=lambda x: (x["grade"] == "Оценка A", x["aligned"], x["rrr"]), reverse=True)

    lines = [f"📊 <b>ПОДБОРКА НАСТРОЕК (автономные от BTC, корр. &lt; {MAX_BTC_CORR})</b>\nПроверено {len(syms)} пар | Найдено: {len(res)}\n"]
    for r in res:
        d_badge = "🟢 <b>Длинный</b>" if r["dir"] == "LONG" else "🔴 <b>Короткий</b>"
        z_word = "спроса" if r["dir"] == "LONG" else "предложения"
        cat_word = "класса А" if r["grade"] == "Оценка A" else "категории В"
        if r["swp"]:
            entry_info = f"свип уровня ({r['swp_pct']}%)"
        elif r["dist_pct"] <= 0.2:
            entry_info = "вход по текущей цене"
        else:
            entry_info = f"вход {r['dist_pct']}% от цены"

        w_label = "📈 1W: Рост" if r["w_trend"] == "UP" else ("📉 1W: Падение" if r["w_trend"] == "DOWN" else "➡️ 1W: Флэт/Новая")
        mode_note = " | 🔄 <i>Откат к старшей зоне (1H в коррекции)</i>" if r["h1_pullback"] else ""

        lines.append(
            f"<b>{r['s']}</b> | {d_badge} | <b>{r['grade']}</b>\n"
            f"⏱ ТФ: <b>[{r['tf']}]</b> | Подтверждение: <b>{r['aligned']} из 6 ТФ</b> | {w_label} | 📏 Дистанция: <b>{r['dist_pct']}%</b>{mode_note}\n"
            f"📥 Запись: <code>{r['entry']}</code> | 🛑 Стоп: <code>{r['stop']}</code> | 🎯 Цель: <code>{r['target']}</code> | <b>RRR: {r['rrr']}</b>\n"
            f"📝 Зона {z_word} {cat_word} ({r['z_type']} [{r['z_rank']}]) по тренду D+4H ({r['aligned']}/6 ТФ), {entry_info}, стоп-лосс {r['sl_pct']}%, RRR {r['rrr']} после вычета комиссий.\n"
            f"🎯 Целевая зона: {r['t_type']} | 🔗 Корр. BTC: <b>{r['r_btc']}</b> (цена: <code>{r['pr']}</code>)\n"
            f"────────────────────"
        )
    tg("\n".join(lines))

if __name__ == "__main__":
    main()
