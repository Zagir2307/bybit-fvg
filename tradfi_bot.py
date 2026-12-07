import os, re, time, json, urllib.request, urllib.parse, urllib.error
from concurrent.futures import ThreadPoolExecutor

BOT = os.environ["BOT_TOKEN"].strip().strip("<>")
if BOT.lower().startswith("bot"):
    BOT = BOT[3:].strip()
CID = os.environ["CHAT_ID"].strip().strip("<>")
REL = os.environ.get("RELAY_URL", "").strip().rstrip("/")
MIN_VOL = 500000.0

H = "https://"
BX = H + "open-api." + "bingx" + ".com"
TG = H + "api." + "telegram" + ".org"
HDR = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
TF_PREF = ("NCCO", "NCSK", "NCSI", "NCFX", "NCET")
ERR = []

fmt = lambda v: f"{v:.6g}" if v >= 1 else f"{v:.8g}"

def is_tradfi(sym):
    return any(sym.startswith(p) for p in TF_PREF)

def disp_name(sym):
    raw = sym.replace("-", "")
    cat_map = {"NCCO": "Сырьё", "NCSK": "Акция", "NCSI": "Индекс", "NCFX": "Валюта", "NCET": "ETF"}
    cat = next((v for k, v in cat_map.items() if sym.startswith(k)), "TradFi")
    m = re.match(r"^NC(?:CO|SK|SI|FX|ET)([A-Z0-9]+?)2USD", sym)
    name = m.group(1) if m else raw
    return f"{name} [{cat}] ({raw})"

def fj(u, r=2):
    for i in range(r):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers=HDR), timeout=8) as w:
                return json.loads(w.read().decode())
        except Exception as e:
            ERR.append(f"{u[:45]} -> {e}")
            time.sleep(0.25 + i * 0.3)

def cf(u):
    d = fj(f"{REL}?url={urllib.parse.quote(u, safe='')}", 2) if REL else None
    return d if d else fj(u, 2)

def gbx(p, pr=None):
    d = cf(f"{BX}{p}" + (f"?{urllib.parse.urlencode(pr)}" if pr else ""))
    return d["data"] if isinstance(d, dict) and d.get("code") == 0 else None

def calc_atr(cs, n=14):
    sub = cs[-n-1:-1] if len(cs) > n + 1 else cs[:-1]
    trs = [
        max(
            float(sub[k]["high"]) - float(sub[k]["low"]),
            abs(float(sub[k]["high"]) - float(sub[k-1]["close"])),
            abs(float(sub[k]["low"]) - float(sub[k-1]["close"]))
        )
        for k in range(1, len(sub))
    ]
    return sum(trs) / len(trs) if trs else 0.0

def get_1h_trend(cs1h):
    cl = cs1h[:-1]
    if len(cl) < 30:
        return "FLAT"
    closes = [float(c["close"]) for c in cl]
    ema20 = sum(closes[-20:]) / 20.0
    ema50 = sum(closes[-50:]) / min(50, len(closes))
    pr = closes[-1]
    if pr > ema20 > ema50:
        return "UP"
    if pr < ema20 < ema50:
        return "DOWN"
    return "FLAT"

def calc_dist_pct(pr, lo, hi):
    if lo <= pr <= hi:
        return 0.0
    if pr < lo:
        return round(((lo - pr) / pr) * 100, 2)
    return round(((pr - hi) / pr) * 100, 2)

def find_approach_fvg(cs15, pr, atr15, trend):
    cl = cs15[:-1]
    if len(cl) < 15:
        return None
    for j in range(len(cl) - 3, max(0, len(cl) - 20), -1):
        c1_h, c1_l = float(cl[j]["high"]), float(cl[j]["low"])
        c3_h, c3_l = float(cl[j+2]["high"]), float(cl[j+2]["low"])
        if trend == "UP" and c3_l > c1_h:
            gap = c3_l - c1_h
            if gap < atr15 * 0.25:
                continue
            after = cl[j+3:] + [cs15[-1]]
            if min(float(c["low"]) for c in after) <= c1_h + gap * 0.35:
                continue
            if c1_h <= pr <= c3_l + atr15 * 1.6:
                sl = c1_h - atr15 * 0.45
                risk = c3_l - sl
                if risk <= 0:
                    continue
                return {
                    "side": "LONG",
                    "setup": "Подход к FVG [15m]",
                    "dist_pct": calc_dist_pct(pr, c1_h, c3_l),
                    "entry": f"{fmt(c1_h)} – {fmt(c3_l)}",
                    "sl": fmt(sl),
                    "tp1": fmt(c3_l + risk * 2.0),
                    "tp2": fmt(c3_l + risk * 3.0)
                }
        if trend == "DOWN" and c1_l > c3_h:
            gap = c1_l - c3_h
            if gap < atr15 * 0.25:
                continue
            after = cl[j+3:] + [cs15[-1]]
            if max(float(c["high"]) for c in after) >= c1_l - gap * 0.35:
                continue
            if c3_h - atr15 * 1.6 <= pr <= c1_l:
                sl = c1_l + atr15 * 0.45
                risk = sl - c3_h
                if risk <= 0:
                    continue
                return {
                    "side": "SHORT",
                    "setup": "Подход к FVG [15m]",
                    "dist_pct": calc_dist_pct(pr, c3_h, c1_l),
                    "entry": f"{fmt(c3_h)} – {fmt(c1_l)}",
                    "sl": fmt(sl),
                    "tp1": fmt(c3_h - risk * 2.0),
                    "tp2": fmt(c3_h - risk * 3.0)
                }
    return None
def find_approach_retest_or_sweep(cs1h, cs15, pr, atr15, trend):
    cl1h = cs1h[:-1]
    if len(cl1h) < 25:
        return None
    recent_1h = cl1h[-24:-2]
    swing_hi = max(float(c["high"]) for c in recent_1h)
    swing_lo = min(float(c["low"]) for c in recent_1h)

    if trend == "UP" and pr >= swing_hi - atr15 * 1.5 and pr <= swing_hi + atr15 * 1.2:
        if any(float(c["close"]) > swing_hi for c in cl1h[-3:]):
            entry_hi = swing_hi + atr15 * 0.2
            entry_lo = swing_hi - atr15 * 0.3
            sl = swing_hi - atr15 * 1.1
            risk = entry_hi - sl
            return {
                "side": "LONG",
                "setup": "Ретест пробитого уровня [1H]",
                "dist_pct": calc_dist_pct(pr, entry_lo, entry_hi),
                "entry": f"{fmt(entry_lo)} – {fmt(entry_hi)}",
                "sl": fmt(sl),
                "tp1": fmt(entry_hi + risk * 2.0),
                "tp2": fmt(entry_hi + risk * 3.0)
            }

    if trend == "DOWN" and pr <= swing_lo + atr15 * 1.5 and pr >= swing_lo - atr15 * 1.2:
        if any(float(c["close"]) < swing_lo for c in cl1h[-3:]):
            entry_lo = swing_lo - atr15 * 0.2
            entry_hi = swing_lo + atr15 * 0.3
            sl = swing_lo + atr15 * 1.1
            risk = sl - entry_lo
            return {
                "side": "SHORT",
                "setup": "Ретест пробитого уровня [1H]",
                "dist_pct": calc_dist_pct(pr, entry_lo, entry_hi),
                "entry": f"{fmt(entry_lo)} – {fmt(entry_hi)}",
                "sl": fmt(sl),
                "tp1": fmt(entry_lo - risk * 2.0),
                "tp2": fmt(entry_lo - risk * 3.0)
            }

    can_sweep_hi = (trend in ("DOWN", "FLAT")) and (swing_hi - atr15 * 1.5 <= pr <= swing_hi + atr15 * 0.35)
    can_sweep_lo = (trend in ("UP", "FLAT")) and (swing_lo - atr15 * 0.35 <= pr <= swing_lo + atr15 * 1.5)

    if can_sweep_hi:
        entry_lo = swing_hi
        entry_hi = swing_hi + atr15 * 0.4
        sl = swing_hi + atr15 * 1.25
        risk = sl - entry_lo
        return {
            "side": "SHORT",
            "setup": "Подход к снятию ликвидности (Свип хая [1H])",
            "dist_pct": calc_dist_pct(pr, entry_lo, entry_hi),
            "entry": f"{fmt(entry_lo)} – {fmt(entry_hi)}",
            "sl": fmt(sl),
            "tp1": fmt(entry_lo - risk * 2.0),
            "tp2": fmt(entry_lo - risk * 3.0)
        }

    if can_sweep_lo:
        entry_hi = swing_lo
        entry_lo = swing_lo - atr15 * 0.4
        sl = swing_lo - atr15 * 1.25
        risk = entry_hi - sl
        return {
            "side": "LONG",
            "setup": "Подход к снятию ликвидности (Свип лоя [1H])",
            "dist_pct": calc_dist_pct(pr, entry_lo, entry_hi),
            "entry": f"{fmt(entry_lo)} – {fmt(entry_hi)}",
            "sl": fmt(sl),
            "tp1": fmt(entry_hi + risk * 2.0),
            "tp2": fmt(entry_hi + risk * 3.0)
        }

    return None

def check_tradfi(sym):
    r1h = gbx("/openApi/swap/v3/quote/klines", {"symbol": sym, "interval": "1h", "limit": 65})
    if not r1h or len(r1h) < 55:
        return None
    cs1h = sorted(r1h, key=lambda x: int(x["time"]))

    r15 = gbx("/openApi/swap/v3/quote/klines", {"symbol": sym, "interval": "15m", "limit": 45})
    if not r15 or len(r15) < 25:
        return None
    cs15 = sorted(r15, key=lambda x: int(x["time"]))

    last_ts = int(cs15[-1]["time"]) / 1000.0
    if time.time() - last_ts > 2700:
        return None

    pr = float(cs15[-1]["close"])
    atr15 = calc_atr(cs15, 14)
    if pr <= 0 or atr15 <= 0:
        return None

    trend = get_1h_trend(cs1h)
    sig = find_approach_fvg(cs15, pr, atr15, trend)
    if not sig:
        sig = find_approach_retest_or_sweep(cs1h, cs15, pr, atr15, trend)
    if not sig:
        return None

    sig["name"] = disp_name(sym)
    sig["pr"] = fmt(pr)
    sig["trend"] = trend
    return sig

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
                urllib.request.Request(
                    u,
                    data=urllib.parse.urlencode({"chat_id": CID, "text": part, "parse_mode": "HTML"}).encode()
                ),
                timeout=10
            )
        except urllib.error.HTTPError as e:
            print("TG error:", e.read().decode())
        except Exception as e:
            print("TG error:", e)
def main():
    cs = gbx("/openApi/swap/v2/quote/contracts")
    if not cs:
        err_txt = ERR[-1] if ERR else "пустой ответ API"
        tg(f"⚠️ Не удалось получить список TradFi контрактов BingX.\n<code>{err_txt}</code>")
        return

    tk = gbx("/openApi/swap/v2/quote/ticker")
    tk_list = tk if isinstance(tk, list) else []
    vm = {
        t.get("symbol", ""): (float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0) * float(t.get("lastPrice") or 0))
        for t in tk_list
    }

    syms = [
        c["symbol"] for c in cs
        if c.get("status") == 1 and is_tradfi(c["symbol"]) and (not vm or c["symbol"] not in vm or vm[c["symbol"]] >= MIN_VOL)
    ]

    res = [r for r in ThreadPoolExecutor(max_workers=6).map(check_tradfi, syms) if r]
    if not res:
        tg(f"ℹ️ [TRADFI] Проверка завершена ({len(syms)} пар). Подходящих сетапов на подходе сейчас нет.")
        return

    res.sort(key=lambda x: x["dist_pct"])

    lines = [f"🏛 <b>[TRADFI 1H/15m] Подход к точке входа</b> (проверено {len(syms)} пар):\n"]
    for r in res:
        icon = "🟢 <b>ЛОНГ</b>" if r["side"] == "LONG" else "🔴 <b>ШОРТ</b>"
        dist_txt = "в зоне входа" if r["dist_pct"] == 0 else f"до зоны <b>{r['dist_pct']}%</b>"
        lines.append(
            f"• <b>{r['name']}</b> — {icon} ({dist_txt})\n"
            f"  📌 Сетап: <b>{r['setup']}</b> (Тренд 1H: {r['trend']})\n"
            f"  💵 Текущая цена: <code>{r['pr']}</code>\n"
            f"  🎯 <b>Вход (зона):</b> <code>{r['entry']}</code>\n"
            f"  🛑 <b>Стоп-лосс:</b> <code>{r['sl']}</code>\n"
            f"  ✅ <b>TP1 (1:2):</b> <code>{r['tp1']}</code> | <b>TP2 (1:3):</b> <code>{r['tp2']}</code>\n"
            f"────────────────────"
        )

    tg("\n".join(lines))

if __name__ == "__main__":
    main()
