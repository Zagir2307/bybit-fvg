import os, re, time, json, html, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor

BOT = os.environ["BOT_TOKEN"].strip().strip("<>")
if BOT.lower().startswith("bot"):
    BOT = BOT[3:].strip()
CID = os.environ["CHAT_ID"].strip().strip("<>")
REL = os.environ.get("RELAY_URL", "").strip().rstrip("/")

MIN_VOL = 500000.0
BX = "https://" + "open-api." + "bingx.com"
TG = "https://" + "api." + "telegram.org"
HDR = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
TF_PREF = ("NCCO", "NCSK", "NCSI", "NCFX", "NCET")
ERR = []

fmt = lambda v: f"{v:.6g}" if v >= 1 else f"{v:.6f}".rstrip("0").rstrip(".")

def is_tradfi(sym):
    return any(sym.startswith(p) for p in TF_PREF)

def disp_name(sym):
    raw = sym.replace("-", "")
    cat_map = {"NCCO": "Сырьё", "NCSK": "Акция", "NCSI": "Индекс", "NCFX": "Форекс", "NCET": "ETF"}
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
            abs(float(sub[k]["high"]) - float(sub[k - 1]["close"])),
            abs(float(sub[k]["low"]) - float(sub[k - 1]["close"]))
        )
        for k in range(1, len(sub))
    ]
    return sum(trs) / len(trs) if trs else 0.0

def calc_ema(closes, period=50):
    if len(closes) < period:
        return sum(closes) / len(closes) if closes else 0.0
    k = 2.0 / (period + 1)
    ema = sum(closes[:period]) / period
    for price in closes[period:]:
        ema = price * k + ema * (1 - k)
    return ema

def get_1h_trend(cs1h):
    closes = [float(c["close"]) for c in cs1h[:-1]]
    if len(closes) < 20:
        return "FLAT"
    ema50 = calc_ema(closes, 50)
    ema20 = calc_ema(closes, 20)
    pr = closes[-1]
    if pr > ema50 and ema20 > ema50:
        return "UP"
    if pr < ema50 and ema20 < ema50:
        return "DOWN"
    return "FLAT"

def calc_dist_pct(pr, entry_lo, entry_hi):
    if entry_lo <= pr <= entry_hi:
        return 0.0
    dist = min(abs(pr - entry_lo), abs(pr - entry_hi))
    return round((dist / pr) * 100, 2)

def find_approach_fvg(cs15, pr, atr15, trend):
    cl = cs15[:-1]
    for j in range(len(cl) - 3, max(0, len(cl) - 18), -1):
        c1_h, c1_l = float(cl[j]["high"]), float(cl[j]["low"])
        c3_h, c3_l = float(cl[j + 2]["high"]), float(cl[j + 2]["low"])

        if trend == "UP" and c3_l > c1_h and (c3_l - c1_h) >= atr15 * 0.35:
            min_after = min(float(c["low"]) for c in cl[j + 3:] + [cs15[-1]])
            mid_fvg = c1_h + (c3_l - c1_h) * 0.5
            if min_after > mid_fvg and pr >= mid_fvg:
                dist = max(0.0, pr - c3_l)
                if dist <= atr15 * 1.6:
                    entry_hi, entry_lo = c3_l, mid_fvg
                    sl = c1_h - atr15 * 0.45
                    risk = entry_hi - sl
                    if risk > 0:
                        return {
                            "side": "LONG",
                            "setup": "Возврат в 15m FVG по тренду [1H UP]",
                            "dist_pct": calc_dist_pct(pr, entry_lo, entry_hi),
                            "entry": f"{fmt(entry_lo)} – {fmt(entry_hi)}",
                            "sl": fmt(sl),
                            "tp1": fmt(entry_hi + risk * 2.0),
                            "tp2": fmt(entry_hi + risk * 3.0),
                        }

        if trend == "DOWN" and c1_l > c3_h and (c1_l - c3_h) >= atr15 * 0.35:
            max_after = max(float(c["high"]) for c in cl[j + 3:] + [cs15[-1]])
            mid_fvg = c3_h + (c1_l - c3_h) * 0.5
            if max_after < mid_fvg and pr <= mid_fvg:
                dist = max(0.0, c3_h - pr)
                if dist <= atr15 * 1.6:
                    entry_lo, entry_hi = c3_h, mid_fvg
                    sl = c1_l + atr15 * 0.45
                    risk = sl - entry_lo
                    if risk > 0:
                        return {
                            "side": "SHORT",
                            "setup": "Возврат в 15m FVG по тренду [1H DOWN]",
                            "dist_pct": calc_dist_pct(pr, entry_lo, entry_hi),
                            "entry": f"{fmt(entry_lo)} – {fmt(entry_hi)}",
                            "sl": fmt(sl),
                            "tp1": fmt(entry_lo - risk * 2.0),
                            "tp2": fmt(entry_lo - risk * 3.0),
                        }
    return None
def find_approach_retest_or_sweep(cs1h, pr, atr15, trend):
    cl1h = cs1h[:-1]
    if len(cl1h) < 25:
        return None

    recent_1h = cl1h[-24:-2]
    swing_hi = max(float(c["high"]) for c in recent_1h)
    swing_lo = min(float(c["low"]) for c in recent_1h)

    if trend == "UP" and pr >= swing_hi - atr15 * 0.25 and (pr - swing_hi) <= atr15 * 1.5:
        if any(float(c["close"]) > swing_hi for c in cl1h[-5:]):
            entry_hi = swing_hi + atr15 * 0.15
            entry_lo = swing_hi - atr15 * 0.25
            sl = swing_hi - atr15 * 1.1
            risk = entry_hi - sl
            return {
                "side": "LONG",
                "setup": "Ретест пробитого уровня [1H Break & Retest]",
                "dist_pct": calc_dist_pct(pr, entry_lo, entry_hi),
                "entry": f"{fmt(entry_lo)} – {fmt(entry_hi)}",
                "sl": fmt(sl),
                "tp1": fmt(entry_hi + risk * 2.0),
                "tp2": fmt(entry_hi + risk * 3.0),
            }

    if trend == "DOWN" and pr <= swing_lo + atr15 * 0.25 and (swing_lo - pr) <= atr15 * 1.5:
        if any(float(c["close"]) < swing_lo for c in cl1h[-5:]):
            entry_lo = swing_lo - atr15 * 0.15
            entry_hi = swing_lo + atr15 * 0.25
            sl = swing_lo + atr15 * 1.1
            risk = sl - entry_lo
            return {
                "side": "SHORT",
                "setup": "Ретест пробитого уровня [1H Break & Retest]",
                "dist_pct": calc_dist_pct(pr, entry_lo, entry_hi),
                "entry": f"{fmt(entry_lo)} – {fmt(entry_hi)}",
                "sl": fmt(sl),
                "tp1": fmt(entry_lo - risk * 2.0),
                "tp2": fmt(entry_lo - risk * 3.0),
            }

    dist_hi = swing_hi - pr
    dist_lo = pr - swing_lo
    can_sweep_hi = trend in ("DOWN", "FLAT") and pr <= swing_hi + atr15 * 0.45 and dist_hi <= atr15 * 1.4
    can_sweep_lo = trend in ("UP", "FLAT") and pr >= swing_lo - atr15 * 0.45 and dist_lo <= atr15 * 1.4

    if can_sweep_hi and (not can_sweep_lo or abs(dist_hi) <= abs(dist_lo)):
        entry_lo = swing_hi
        entry_hi = swing_hi + atr15 * 0.45
        sl = swing_hi + atr15 * 1.25
        risk = sl - entry_lo
        return {
            "side": "SHORT",
            "setup": "Подход к снятию ликвидности над хаем [1H Sweep]",
            "dist_pct": calc_dist_pct(pr, entry_lo, entry_hi),
            "entry": f"{fmt(entry_lo)} – {fmt(entry_hi)}",
            "sl": fmt(sl),
            "tp1": fmt(entry_lo - risk * 2.0),
            "tp2": fmt(entry_lo - risk * 3.0),
        }

    if can_sweep_lo:
        entry_hi = swing_lo
        entry_lo = swing_lo - atr15 * 0.45
        sl = swing_lo - atr15 * 1.25
        risk = entry_hi - sl
        return {
            "side": "LONG",
            "setup": "Подход к снятию ликвидности под лоем [1H Sweep]",
            "dist_pct": calc_dist_pct(pr, entry_lo, entry_hi),
            "entry": f"{fmt(entry_lo)} – {fmt(entry_hi)}",
            "sl": fmt(sl),
            "tp1": fmt(entry_hi + risk * 2.0),
            "tp2": fmt(entry_hi + risk * 3.0),
        }

    return None

def check_tradfi(sym):
    r1h = gbx("/openApi/swap/v3/quote/klines", {"symbol": sym, "interval": "1h", "limit": 80})
    if not r1h or len(r1h) < 55:
        return None
    cs1h = sorted(r1h, key=lambda x: int(x["time"]))

    r15 = gbx("/openApi/swap/v3/quote/klines", {"symbol": sym, "interval": "15m", "limit": 60})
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
        sig = find_approach_retest_or_sweep(cs1h, pr, atr15, trend)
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
        except Exception as e:
            print("TG error:", e)

def main():
    cs = gbx("/openApi/swap/v2/quote/contracts")
    if not cs:
        err_msg = html.escape(ERR[-1]) if ERR else "пустой ответ"
        tg(f"Ошибка получения контрактов BingX (TradFi).\n<code>{err_msg}</code>")
        return

    tk = gbx("/openApi/swap/v2/quote/ticker")
    tk_list = tk if isinstance(tk, list) else list()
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
        tg(f"ℹ️ [TRADFI] Проверка завершена. Найдено активов: <b>{len(syms)}</b>. Подходящих сетапов нет.")
        return

    res.sort(key=lambda x: x["dist_pct"])

    lines = [f"🏛 <b>[TRADFI 1H/15m] Подход к точке входа</b> (проверено {len(syms)} активов):\n"]
    for r in res:
        icon = "🟢 <b>ЛОНГ</b>" if r["side"] == "LONG" else "🔴 <b>ШОРТ</b>"
        dist_txt = "в зоне входа" if r["dist_pct"] == 0 else f"до зоны <b>{r['dist_pct']}%</b>"
        lines.append(
            f"• <b>{r['name']}</b> — {icon} ({dist_txt})\n"
            f"  📌 Сетап: <b>{r['setup']}</b>\n"
            f"  💵 Текущая цена: <code>{r['pr']}</code>\n"
            f"  🎯 <b>Вход (зона):</b> <code>{r['entry']}</code>\n"
            f"  🛑 <b>Стоп-лосс:</b> <code>{r['sl']}</code>\n"
            f"  ✅ <b>TP1 (1:2):</b> <code>{r['tp1']}</code> | <b>TP2 (1:3):</b> <code>{r['tp2']}</code>\n"
            f"────────────────────"
        )

    tg("\n".join(lines))

if __name__ == "__main__":
    main()
