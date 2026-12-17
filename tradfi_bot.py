import os,time,json,datetime,urllib.request,urllib.parse
from concurrent.futures import ThreadPoolExecutor

BOT=os.environ["BOT_TOKEN"].strip().strip("<>")
if BOT.lower().startswith("bot"):BOT=BOT[3:].strip()
CID=os.environ["CHAT_ID"].strip().strip("<>")
REL=os.environ.get("RELAY_URL","").strip().rstrip("/")
MIN_VOL=5000.0
H="https://"
BX=H+"open-api."+"bingx"+".com"
TG=H+"api."+"telegram"+".org"
fmt=lambda v:f"{v:.8g}"
ERR=list()
HDR={"User-Agent":"Mozilla/5.0","Accept":"application/json"}

TF_PREF={"NCSK":"Акции","NCFX":"Форекс","NCSI":"Индексы","NCCO":"Сырьё","NCET":"ETF"}
GOLD_SYMS={"XAUT-USDT","PAXG-USDT"}

def is_tradfi(sym):
    return sym in GOLD_SYMS or any(sym.startswith(p) for p in TF_PREF)

def disp_name(sym):
    base=sym.replace("-USDT","").replace("-","")
    for p,cat in TF_PREF.items():
        if base.startswith(p):return f"{base[len(p):]} [{cat}]"
    if sym in GOLD_SYMS:return f"{base} [Сырьё]"
    return base

def esc(s):
    return str(s).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")

def session_tag():
    wd=datetime.datetime.now(datetime.timezone.utc).weekday()
    if wd>=5:return "⏸ <b>Выходные</b> (биржи закрыты, торги 24/7 внутри BingX)"
    return "🟢 <b>Будни</b> (основная торговая сессия)"

def fj(u,r=2):
    for i in range(r):
        try:
            with urllib.request.urlopen(urllib.request.Request(u,headers=HDR),timeout=8) as w:return json.loads(w.read().decode())
        except Exception as e:ERR.append(f"{u[:40]} -> {e}");time.sleep(0.25+i*0.3)

def cf(u):
    d=fj(f"{REL}?url={urllib.parse.quote(u,safe='')}",2) if REL else None
    return d if d else fj(u,2)

def gbx(p,pr=None):
    d=cf(f"{BX}{p}"+(f"?{urllib.parse.urlencode(pr)}" if pr else ""))
    return d["data"] if isinstance(d,dict) and d.get("code")==0 else None

def calc_atr(cs,n=20):
    sub=cs[-n-1:-1] if len(cs)>n+1 else cs[:-1]
    if len(sub)<2:return 0.0
    trs=sorted(float(c["high"])-float(c["low"]) for c in sub if float(c["high"])>float(c["low"]))
    if not trs:return 0.0
    mid=len(trs)//2
    return trs[mid] if len(trs)%2==1 else (trs[mid-1]+trs[mid])/2.0

def unmit_bear_zones(ks,pr,atr):
    zones=list()
    if not ks or len(ks)<8:return zones
    tol=atr*0.3 if atr>0 else pr*0.002
    for j in range(2,len(ks)-2):
        c1l,c3h=float(ks[j-2]["low"]),float(ks[j]["high"])
        if c1l>c3h:
            ob_hi=max(float(ks[j-2]["high"]),float(ks[j-1]["high"]))
            ob_lo=min(float(ks[j-2]["open"]),float(ks[j-2]["close"]),c1l)
            if ob_hi<pr-tol:continue
            post=ks[j+1:-1]
            if post and max(float(c["high"]) for c in post)>=ob_lo+(ob_hi-ob_lo)*0.35:continue
            zones.append((ob_lo,ob_hi))
    return zones

def find_target(cs,entry,stop,atr):
    cl=cs[:-1]
    min_reward=(stop-entry)*1.8
    cands=list()
    for j in range(len(cl)-3,max(0,len(cl)-65),-1):
        c1h,c3l=float(cl[j]["high"]),float(cl[j+2]["low"])
        if c3l>c1h and (c3l-c1h)>=atr*0.15:
            mid_gap=c1h+(c3l-c1h)*0.5
            if mid_gap<=(entry-min_reward):
                if min(float(c["low"]) for c in cl[j+3:]+[cs[-1]])>mid_gap:
                    cands.append((mid_gap,f"FVG [{fmt(c1h)}–{fmt(c3l)}]"))
    for idx in range(len(cl)-3,max(2,len(cl)-65),-1):
        lo=float(cl[idx]["low"])
        if lo<=(entry-min_reward) and lo<=min(float(cl[idx-1]["low"]),float(cl[idx+1]["low"])):
            if min(float(c["low"]) for c in cl[idx+1:]+[cs[-1]])>=lo*0.999:
                cands.append((lo,f"SSL ликв. [{fmt(lo)}]"))
    if not cands:return None
    cands.sort(key=lambda x:x[0],reverse=True)
    return cands[0]
def find_supply_ob(cs,pr,depth,gap,tf_name):
    if len(cs)<20 or pr<=0:return None
    atr=calc_atr(cs)
    if atr<=0:return None
    hl,hh=min(float(c["low"]) for c in cs),max(float(c["high"]) for c in cs)
    if hh<=hl:return None
    for i in range(len(cs)-gap,max(5,len(cs)-depth),-1):
        if i+2>=len(cs):continue
        peak_idx=max((i,i-1,i-2),key=lambda idx:float(cs[idx]["high"]))
        sh=float(cs[peak_idx]["high"])
        pos=(sh-hl)/(hh-hl)
        if pos<0.38:continue
        if any(float(c["high"])>sh*1.001 for c in cs[max(0,peak_idx-30):peak_idx]):continue
        mid=cs[peak_idx+1:-1]
        if len(mid)<2:continue
        if any(float(c["high"])>=sh*0.9995 for c in mid):continue
        fk=next((k for k in range(peak_idx,min(peak_idx+6,len(cs)-2)) if float(cs[k+2]["high"])<float(cs[k]["low"])),None)
        if fk is None:continue
        min_l=min(float(c["low"]) for c in mid)
        if (sh-min_l)<atr*1.3:continue
        obl=min(float(cs[peak_idx]["open"]),float(cs[peak_idx]["close"]),float(cs[fk]["low"]))
        if ((sh-obl)/sh)>0.04:obl=min(float(cs[peak_idx]["open"]),float(cs[peak_idx]["close"]))
        mi=min(range(len(mid)),key=lambda k:float(mid[k]["low"]))
        if len(mid[mi:])>1 and any(float(c["high"])>=obl+(sh-obl)*0.30 for c in mid[mi+1:]):continue
        recent_hi=max(float(c["high"]) for c in cs[-2:])
        swp=recent_hi>sh
        if swp and ((recent_hi-sh)/sh)*100>2.0:continue
        dist_pct=((obl-pr)/pr)*100 if pr<obl else 0.0
        if dist_pct>1.8 or pr>sh*1.015:continue
        eqh=any(abs(float(c["high"])-sh)/sh<=0.008 for idx,c in enumerate(cs[max(0,peak_idx-35):peak_idx-2]) if float(c["high"])>=sh*0.99)
        return {"tf":tf_name,"obl":obl,"obh":sh,"dist":round(dist_pct,2),"swp":swp,"eqh":eqh,"rhi":recent_hi}
    return None

def check_ob(sym):
    r4=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":300})
    if not r4 or len(r4)<30:return None
    cs4=sorted(r4,key=lambda x:int(x["time"]));pr=float(cs4[-1]["close"])
    rd=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1d","limit":150})
    csd=sorted(rd,key=lambda x:int(x["time"])) if rd and len(rd)>=20 else list()
    rw=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1w","limit":70})
    csw=sorted(rw,key=lambda x:int(x["time"])) if rw and len(rw)>=10 else list()
    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":80})
    cs1=sorted(r1,key=lambda x:int(x["time"])) if r1 and len(r1)>=20 else list()
    ob=(find_supply_ob(csd,pr,120,3,"1D") if csd else None) or find_supply_ob(cs4,pr,250,5,"4H")
    if not ob:return None
    obl,obh=ob["obl"],ob["obh"]
    tfs=[ob["tf"]]
    if csw and ob["tf"]!="1W" and any(zl<=obh and zh>=obl for zl,zh in unmit_bear_zones(csw,pr,calc_atr(csw))):tfs.append("1W")
    if csd and ob["tf"]!="1D" and any(zl<=obh and zh>=obl for zl,zh in unmit_bear_zones(csd,pr,calc_atr(csd))):tfs.append("1D")
    if ob["tf"]!="4H" and any(zl<=obh and zh>=obl for zl,zh in unmit_bear_zones(cs4,pr,calc_atr(cs4))):tfs.append("4H")
    if cs1 and any(zl<=obh and zh>=obl for zl,zh in unmit_bear_zones(cs1,pr,calc_atr(cs1))):tfs.append("1H")
    if len(tfs)<2:return None
    entry=obl
    stop=(ob["rhi"] if ob["swp"] else obh)*1.0015
    if stop<=entry:return None
    tgt=find_target(cs4,entry,stop,calc_atr(cs4)) or (find_target(csd,entry,stop,calc_atr(csd)) if csd else None)
    if not tgt:return None
    tp_val,tp_lbl=tgt
    rrr=round((entry-tp_val)/(stop-entry),2)
    if rrr<1.8:return None
    stop_pct=round(((stop-entry)/entry)*100,2)
    grade="Оценка A" if (len(tfs)>=3 or (len(tfs)>=2 and (ob["swp"] or ob["eqh"]))) else "Оценка B"
    st=f"🔥 <b>СВИП</b> <code>{fmt(obh)}</code>" if ob["swp"] else f"⏳ Вход в <b>{ob['dist']}%</b> от цены"
    tags=(" + EQH" if ob["eqh"] else "")
    return {"s":disp_name(sym),"tf":ob["tf"],"tfs":"/".join(tfs),"cnt":len(tfs),"grade":grade,"st":st,"tags":tags,"entry":fmt(entry),"stop":fmt(stop),"spct":stop_pct,"tp":fmt(tp_val),"tpl":tp_lbl,"rrr":rrr,"pr":fmt(pr),"dist":ob["dist"]}

def tg(txt):
    u=f"{TG}/bot{BOT}/sendMessage";ch,cur=list(),""
    for ln in txt.split("\n"):
        if len(cur)+len(ln)+1>3800:ch.append(cur);cur=ln
        else:cur=f"{cur}\n{ln}" if cur else ln
    if cur:ch.append(cur)
    for idx,part in enumerate(ch):
        if idx>0:time.sleep(3.2)
        try:urllib.request.urlopen(urllib.request.Request(u,data=urllib.parse.urlencode({"chat_id":CID,"text":part,"parse_mode":"HTML"}).encode()),timeout=10)
        except Exception as e:print("TG error:",e)

def main():
    cs=gbx("/openApi/swap/v2/quote/contracts")
    if not cs:err_t=esc(ERR[-1]) if ERR else "пустой ответ";tg(f"Не удалось получить список контрактов BingX.\n<code>{err_t}</code>");return
    tk=gbx("/openApi/swap/v2/quote/ticker");vm={t.get("symbol",""):(float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0)*float(t.get("lastPrice") or 0)) for t in (tk if isinstance(tk,list) else list())}
    syms=[c["symbol"] for c in cs if c.get("status")==1 and is_tradfi(c["symbol"]) and (not vm or vm.get(c["symbol"],0)>=MIN_VOL or vm.get(c["symbol"],0)==0)]
    res=[r for r in ThreadPoolExecutor(max_workers=14).map(check_ob,syms) if r]
    sess=session_tag()
    if not res:tg(f"Проверено {len(syms)} TradFi-активов [1W+1D+4H+1H]. В последнем запуске ни одна конфигурация не прошла проверку (MTF + RRR ≥ 1.8).\n{sess}");return
    res.sort(key=lambda x:(x["grade"]=="Оценка A",x["cnt"],x["rrr"],-x["dist"]),reverse=True)
    res=res[:6]
    tg("\n".join([f"🐻 <b>[TradFi] Зоны предложения (Шорт) — {len(res)} сетапов</b>\n{sess} | Проверено {len(syms)} активов:\n"]+[f"• <b>{esc(r['s'])} [{r['tf']}]</b> | <b>{r['grade']}</b> ({r['cnt']} ТФ: {r['tfs']}{r['tags']})\n  {r['st']} (цена: <code>{r['pr']}</code>)\n  Запись: <code>{r['entry']}</code> | Стоп: <code>{r['stop']}</code> (<b>{r['spct']}%</b>) | Цель: <code>{r['tp']}</code> | <b>RRR {r['rrr']}</b>\n  Ориентир цели: {r['tpl']}\n────────────────────" for r in res]))

if __name__=="__main__":main()
