import os, time, json, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor

BOT = os.environ.get("BOT_TOKEN", "").strip()
CID = os.environ.get("CHAT_ID", "").strip()
REL = os.environ.get("RELAY_URL", "").strip().rstrip("/")

BX = "https://bingx.com"
BN = "https://binance.com"
BB = "https://bybit.com"
OK = "https://okx.com"
BG = "https://bitget.com"
GT = "https://gateio.ws"

HDR = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}

MIN_VOL_24H = 800_000
DROP_1D_PCT = 5.0
DROP_4H_PCT = 4.0
MIN_WALL_USD = 5_000


def fj(url, use_rel=False, timeout=15):
    try:
        u = f"{REL}/?url={urllib.parse.quote(url, safe='')}" if (use_rel and REL) else url
        req = urllib.request.Request(u, headers=HDR)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except Exception:
        return None


def get_symbols():
    d = fj(f"{BX}/openApi/swap/v2/quote/ticker")
    if not d or d.get("code") != 0:
        return []
    res = []
    for x in d.get("data", []):
        s = x.get("symbol", "")
        if not s.endswith("-USDT"):
            continue
        try:
            qv = float(x.get("quoteVolume", 0))
            if qv >= MIN_VOL_24H:
                res.append((s, qv))
        except Exception:
            continue
    res.sort(key=lambda i: i[1], reverse=True)
    return res[:180]


def get_klines(sym, interval, limit=160):
    d = fj(f"{BX}/openApi/swap/v3/quote/klines?symbol={sym}&interval={interval}&limit={limit}")
    if not d or d.get("code") != 0:
        return []
    ks = d.get("data", [])
    ks.sort(key=lambda c: int(c["time"]))
    return ks


def find_fvg_below(ks, price, min_gap_pct=0.3):
    for i in range(len(ks) - 3, 2, -1):
        c1_h = float(ks[i - 2]["high"])
        c3_l = float(ks[i]["low"])
        if c3_l > c1_h and c3_l < price:
            gap_pct = (c3_l - c1_h) / c1_h * 100
            if gap_pct >= min_gap_pct:
                filled = any(float(ks[j]["low"]) <= c1_h for j in range(i + 1, len(ks)))
                if not filled:
                    return (c1_h, c3_l)
    return None


def find_bearish_fvgs_senior(ks, price):
    gaps = []
    for i in range(2, len(ks) - 1):
        c1_l = float(ks[i - 2]["low"])
        c3_h = float(ks[i]["high"])
        if c1_l > c3_h:
            max_after = max(float(ks[j]["high"]) for j in range(i + 1, len(ks) - 1)) if i + 1 < len(ks) - 1 else 0
            if max_after < c1_l and c1_l >= price * 0.992:
                low_edge = max(c3_h, max_after)
                gaps.append((low_edge, c1_l))
    return gaps


def check_mirror_level(ks, low_p, high_p):
    tol = (high_p - low_p) * 0.25 + high_p * 0.005
    for i in range(2, len(ks) - 3):
        for lvl in (float(ks[i]["open"]), float(ks[i]["close"])):
            if (low_p - tol) <= lvl <= (high_p + tol):
                return True
    return False


def find_strong_ob(ks, min_drop_pct):
    if len(ks) < 20:
        return None
    cur = ks[-1]
    prev = ks[-2]
    price = float(cur["close"])

    for i in range(len(ks) - 4, 2, -1):
        o = float(ks[i]["open"])
        c = float(ks[i]["close"])
        h = float(ks[i]["high"])
        l = float(ks[i]["low"])

        if c <= o:
            continue

        if float(ks[i - 1]["close"]) > float(ks[i - 1]["open"]):
            h = max(h, float(ks[i - 1]["high"]))
            l = min(l, float(ks[i - 1]["low"]))

        drop_low = min(float(ks[j]["low"]) for j in range(i + 1, min(i + 6, len(ks))))
        drop_pct = (h - drop_low) / h * 100
        if drop_pct < min_drop_pct:
            continue

        if i + 2 >= len(ks) or float(ks[i + 2]["high"]) >= l:
            continue

        mid_ob = l + (h - l) * 0.5
        already_used = any(
            float(ks[j]["close"]) > h or float(ks[j]["high"]) > mid_ob
            for j in range(i + 2, len(ks) - 2)
        )
        if already_used:
            continue

        max_recent = max(float(cur["high"]), float(prev["high"]))
        if max_recent >= l and price <= h * 1.006:
            status = "внутри зоны OB" if float(cur["low"]) <= h and price >= l else "тест OB"
            if max_recent > h:
                sweep_pct = (max_recent - h) / h * 100
                status = f"тест OB + свип +{sweep_pct:.1f}%"
            return (l, h, status)

    return None


def get_orderbooks(sym_bx, low_p, high_p):
    base = sym_bx.replace("-USDT", "")
    s_std = f"{base}USDT"
    s_okx = f"{base}-USDT-SWAP"
    s_gt = f"{base}_USDT"

    urls = {
        "Binance": (f"{BN}/fapi/v1/depth?symbol={s_std}&limit=50", True),
        "Bybit": (f"{BB}/v5/market/orderbook?category=linear&symbol={s_std}&limit=50", True),
        "OKX": (f"{OK}/api/v5/market/books?instId={s_okx}&sz=50", False),
        "Bitget": (f"{BG}/api/v2/mix/market/merge-depth?productType=USDT-FUTURES&symbol={s_std}&limit=50", False),
        "Gate": (f"{GT}/api/v4/futures/usdt/order_book?contract={s_gt}&limit=50", False),
        "BingX": (f"{BX}/openApi/swap/v2/quote/depth?symbol={sym_bx}&limit=50", False),
    }

    asks_all = []
    bids_near = 0.0
    asks_near = 0.0
    ex_ok = []

    def fetch_one(name, u, r):
        d = fj(u, use_rel=r, timeout=10)
        if not d:
            return name, [], 0.0, 0.0
        raw_a, raw_b = [], []
        try:
            if name == "Binance":
                raw_a, raw_b = d.get("asks", []), d.get("bids", [])
            elif name == "Bybit":
                res_d = d.get("result", {})
                raw_a, raw_b = res_d.get("a", []), res_d.get("b", [])
            elif name == "OKX":
                res_d = d.get("data", [{}])[0]
                raw_a, raw_b = res_d.get("asks", []), res_d.get("bids", [])
            elif name == "Bitget":
                res_d = d.get("data", {})
                raw_a, raw_b = res_d.get("asks", []), res_d.get("bids", [])
            elif name == "Gate":
                raw_a = [[x["p"], x["s"]] for x in d.get("asks", [])]
                raw_b = [[x["p"], x["s"]] for x in d.get("bids", [])]
            elif name == "BingX":
                res_d = d.get("data", {})
                raw_a, raw_b = res_d.get("asks", []), res_d.get("bids", [])
        except Exception:
            return name, [], 0.0, 0.0

        res_a = []
        a_sum = sum(float(x[0]) * float(x[1]) for x in raw_a[:25])
        b_sum = sum(float(x[0]) * float(x[1]) for x in raw_b[:25])

        for item in raw_a:
            p, q = float(item[0]), float(item[1])
            usd = p * q
            if low_p * 0.995 <= p <= high_p * 1.01 and usd > 100:
                res_a.append((name, p, usd))
        return name, res_a, a_sum, b_sum

    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(fetch_one, k, v[0], v[1]) for k, v in urls.items()]
        for f in futs:
            name, rows, a_s, b_s = f.result()
            if a_s > 0 or b_s > 0:
                ex_ok.append(name)
                asks_all.extend(rows)
                asks_near += a_s
                bids_near += b_s

    skew = (asks_near / bids_near) if bids_near > 0 else 1.0
    return asks_all, ex_ok, skew
def get_min_funding(sym_bx):
    base = sym_bx.replace("-USDT", "")
    s_std = f"{base}USDT"
    rates = []

    d_bx = fj(f"{BX}/openApi/swap/v2/quote/premiumIndex?symbol={sym_bx}")
    if d_bx and d_bx.get("code") == 0:
        data = d_bx.get("data", {})
        nf = int(data.get("nextFundingTime", 0))
        mins = max(0, int((nf - time.time() * 1000) / 60000)) if nf else 0
        rates.append(("BingX", float(data.get("lastFundingRate", 0)), mins))

    d_bn = fj(f"{BN}/fapi/v1/premiumIndex?symbol={s_std}", use_rel=True)
    if d_bn and "lastFundingRate" in d_bn:
        nf = int(d_bn.get("nextFundingTime", 0))
        mins = max(0, int((nf - time.time() * 1000) / 60000)) if nf else 0
        rates.append(("Binance", float(d_bn["lastFundingRate"]), mins))

    d_bb = fj(f"{BB}/v5/market/tickers?category=linear&symbol={s_std}", use_rel=True)
    if d_bb and d_bb.get("retCode") == 0:
        lst = d_bb.get("result", {}).get("list", [])
        if lst:
            nf = int(lst[0].get("nextFundingTime", 0))
            mins = max(0, int((nf - time.time() * 1000) / 60000)) if nf else 0
            rates.append(("Bybit", float(lst[0].get("fundingRate", 0)), mins))

    if not rates:
        return "N/A", 0.0, 0
    return min(rates, key=lambda x: x[1])


def wall_grade(mins):
    if mins >= 10.0:
        return "ОГРОМНАЯ"
    if mins >= 3.0:
        return "КРУПНАЯ"
    if mins >= 1.0:
        return "СРЕДНЯЯ"
    return "МЕЛКАЯ"


def analyze_symbol(item):
    sym, qv = item
    k1d = get_klines(sym, "1d", 160)
    k4h = get_klines(sym, "4h", 160)
    k1h = get_klines(sym, "1h", 35)
    if len(k1d) < 15 or len(k4h) < 15 or len(k1h) < 15:
        return None

    k1w = get_klines(sym, "1w", 50)
    price = float(k1h[-1]["close"])
    max_recent_1h = max(float(k1h[-1]["high"]), float(k1h[-2]["high"]))

    tf_zone = "1D"
    ob = find_strong_ob(k1d, DROP_1D_PCT)
    if not ob:
        tf_zone = "4H"
        ob = find_strong_ob(k4h, DROP_4H_PCT)

    gaps_1w = find_bearish_fvgs_senior(k1w, price) if k1w else []
    gaps_1d = find_bearish_fvgs_senior(k1d, price)

    zone_low, zone_high, status = (0.0, 0.0, "")
    is_pure_fvg_fill = False

    if ob:
        zone_low, zone_high, status = ob
    else:
        for tf_g, g_list in (("1W", gaps_1w), ("1D", gaps_1d)):
            for gl, gh in g_list:
                fill_75 = gl + (gh - gl) * 0.75
                if max_recent_1h >= fill_75 and price <= gh * 1.006:
                    tf_zone = tf_g
                    zone_low, zone_high = fill_75, gh
                    status = f"перекрытие имбаланса [{tf_g}]"
                    is_pure_fvg_fill = True
                    break
            if is_pure_fvg_fill:
                break

    if zone_high == 0.0:
        return None

    tf_fvg = "4H"
    fvg = find_fvg_below(k4h, price)
    if not fvg:
        tf_fvg = "1H"
        fvg = find_fvg_below(k1h, price)
    if not fvg:
        return None
    fvg_low, fvg_high = fvg

    imb_lines = []
    confluence_1w = any(abs(gh - zone_high) / zone_high <= 0.012 or (gl <= zone_high <= gh * 1.005) for gl, gh in gaps_1w)
    confluence_1d = any(abs(gh - zone_high) / zone_high <= 0.012 or (gl <= zone_high <= gh * 1.005) for gl, gh in gaps_1d)

    above_1w = [g for g in gaps_1w if g[1] > zone_high * 1.012]
    above_1d = [g for g in gaps_1d if g[1] > zone_high * 1.012]

    if above_1w:
        top_w = max(above_1w, key=lambda g: g[1])
        imb_lines.append(f"⚠️ Имбаланс [1W] выше: <code>{top_w[0]} – {top_w[1]}</code> (возможен протяг до <code>{top_w[1]}</code>!)")
    if above_1d:
        top_d = max(above_1d, key=lambda g: g[1])
        imb_lines.append(f"⚠️ Имбаланс [1D] выше: <code>{top_d[0]} – {top_d[1]}</code> (возможен протяг до <code>{top_d[1]}</code>!)")

    mirror_1w = check_mirror_level(k1w, zone_low, zone_high) if k1w else False
    mirror_1d = check_mirror_level(k1d, zone_low, zone_high)

    if not imb_lines:
        tags = []
        if confluence_1w or mirror_1w:
            tags.append("1W")
        if confluence_1d or mirror_1d:
            tags.append("1D")
        if tags:
            imb_lines.append(f"🔥 <b>МАКСИМАЛЬНОЕ СОВПАДЕНИЕ [{'/'.join(tags)}]</b> — перекрытие имбаланса/зеркального уровня!")
        else:
            imb_lines.append("✅ Старших имбалансов выше нет — зона чистая")

    asks1, ex_ok, skew = get_orderbooks(sym, zone_low, zone_high)
    if not asks1:
        return None

    min_turnover = qv / 1440.0
    if min_turnover <= 0:
        return None

    clusters = []
    for ex_n, p, usd in asks1:
        placed = False
        for c in clusters:
            if abs(p - c["p"]) / c["p"] <= 0.0015:
                c["usd"] += usd
                if ex_n not in c["exs"]:
                    c["exs"].append(ex_n)
                placed = True
                break
        if not placed:
            clusters.append({"p": p, "usd": usd, "exs": [ex_n]})

    best_wall = max(clusters, key=lambda c: c["usd"])
    if best_wall["usd"] >= MIN_WALL_USD:
        time.sleep(15)
        asks2, _, _ = get_orderbooks(sym, zone_low, zone_high)
        usd2 = sum(u for _, p, u in asks2 if abs(p - best_wall["p"]) / best_wall["p"] <= 0.0015)
        pct_hold = int(usd2 / best_wall["usd"] * 100)
        w_mins = usd2 / min_turnover
        w_label = wall_grade(w_mins)
        w_title = "ДВОЙНАЯ СТЕНА" if len(best_wall["exs"]) >= 2 else "СТЕНА"
        exs_str = "+".join(best_wall["exs"])

        if pct_hold >= 60:
            wall_block = (
                f"🧱 <b>{w_title} [{exs_str}]</b> ✅ 15с ({pct_hold}% стоит!)\n"
                f"📍 Цена стены: <code>{best_wall['p']}</code> | Размер: <b>${int(usd2):,}</b> (~{w_mins:.1f} мин торгов — <b>{w_label}</b>)\n"
            )
        else:
            wall_block = (
                f"🧱 <b>{w_title} [{exs_str}]</b> ⚠️ СПУФ (осталось {pct_hold}%)\n"
                f"📍 Была цена: <code>{best_wall['p']}</code> | Было: ${int(best_wall['usd']):,}\n"
            )
    else:
        wall_block = "🧱 Крупных стен от $5,000 не обнаружено\n"

    total_ob_usd = sum(u for _, _, u in asks1)
    ob_mins = total_ob_usd / min_turnover
    beton_tag = f"~{ob_mins:.1f} мин — <b>БЕТОН</b>" if ob_mins >= 5.0 else f"~{ob_mins:.1f} мин"

    cur_v = float(k1h[-1]["volume"])
    avg_v = sum(float(x["volume"]) for x in k1h[-13:-1]) / 12.0
    vol_ratio = (cur_v / avg_v) if avg_v > 0 else 1.0
    if vol_ratio >= 1.8:
        vol_line = f"🚨 <b>1Н объём x{vol_ratio:.2f} — ВЫСОКИЙ РИСК ПРОБОЯ ЗОНЫ!</b>"
    else:
        vol_line = f"🛡 1Н объём <b>x{vol_ratio:.2f}</b> — напор слабый (пробой маловероятен)"

    f_ex, f_rate, f_mins = get_min_funding(sym)
    f_warn = " — <b>риск сквиза!</b>" if f_rate <= -0.0015 else ""
    clean_sym = sym.replace("-", "")
    imb_text = "\n".join(imb_lines)
    zone_label = "Зона имбаланса" if is_pure_fvg_fill else "Зона OB"

    return (
        f"🏛 <b>{clean_sym} [{tf_zone}]</b> — {status}\n"
        f"💰 Цена: <code>{price}</code>\n"
        f"🧱 {zone_label} [{tf_zone}]: <code>{zone_low} – {zone_high}</code>\n"
        f"{imb_text}\n"
        f"🎯 Цель FVG [{tf_fvg}]: <code>{fvg_low} – {fvg_high}</code>\n\n"
        f"{wall_block}"
        f"🛡 Запас продаж в зоне: <b>${int(total_ob_usd):,}</b> ({beton_tag}) | Перекос продавцов: <b>x{skew:.1f}</b>\n"
        f"{vol_line}\n"
        f"💰 Фандинг [{f_ex}]: <code>{f_rate*100:.3f}%</code> (через {f_mins} мин){f_warn}\n"
        f"🌐 Биржи: {'/'.join(ex_ok)}\n"
        f"────────────────────"
    )


def send_tg(text):
    if not BOT or not CID:
        return
    url = f"https://telegram.org{BOT}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": CID, "text": text, "parse_mode": "HTML"}).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=15)
    except Exception:
        pass


def main():
    if REL:
        fj(f"{BX}/openApi/swap/v2/quote/contracts", use_rel=True, timeout=35)

    symbols = get_symbols()
    signals = []
    for item in symbols:
        sig = analyze_symbol(item)
        if sig:
            signals.append(sig)
        if len(signals) >= 6:
            break

    if signals:
        for i in range(0, len(signals), 2):
            send_tg("\n\n".join(signals[i:i + 2]))


if __name__ == "__main__":
    main()
