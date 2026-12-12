import os,re,time,json,urllib.request,urllib.parse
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

TF_PREF={
    "NCSK":"Акции",
    "NCFX":"Форекс",
    "NCSI":"Индексы",
    "NCCO":"Сырьё",
    "NCET":"ETF"
}
GOLD_SYMS={"XAUT-USDT","PAXG-USDT"}

def is_tradfi(sym):
    return sym in GOLD_SYMS or any(sym.startswith(p) for p in TF_PREF)

def disp_name(sym):
    base=sym.replace("-USDT","").replace("-","")
    for p,cat in TF_PREF.items():
        if base.startswith(p):
            return f"{base[len(p):]} [{cat}]"
    if sym in GOLD_SYMS:
        return f"{base} [Сырьё]"
    return base

def esc(s):
    return str(s).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")

def fj(u,r=3):
    for i in range(r):
        try:
            with urllib.request.urlopen(urllib.request.Request(u,headers=HDR),timeout=10) as w:
                return json.loads(w.read().decode())
        except Exception as e:
            ERR.append(f"{u[:45]} -> {e}")
            time.sleep(0.3+i*0.35)

def cf(u):
    d=fj(f"{REL}?url={urllib.parse.quote(u,safe='')}",2) if REL else None
    return d if d else fj(u,2)

def gbx(p,pr=None):
    d=cf(f"{BX}{p}"+(f"?{urllib.parse.urlencode(pr)}" if pr else ""))
    return d["data"] if isinstance(d,dict) and d.get("code")==0 else None

def vol_1h(s1):
    qv=lambda c:float(c.get("quoteVolume",0)) or float(c.get("volume",0))*float(c["close"])
    if not s1 or len(s1)<6:
        return "📊 1H объём: нет данных"
    cl=s1[:-1]
    base=cl[:-3] if len(cl)>=6 else cl[:-1]
    ab=max(1.0,sum(qv(c) for c in base)/len(base) if base else 1.0)
    rec3=cl[-3:]
    ar=sum(qv(c) for c in rec3)/len(rec3)
    mins_passed=int((time.time()%3600)/60)
    cp=qv(s1[-1])*(60.0/max(15,mins_passed)) if mins_passed>=10 else ar
    bv=[qv(c) for c in rec3+[s1[-1]] if float(c["close"])>float(c["open"])]
    mb=max(bv)/ab if bv else 0.0
    rt=round(max(ar,cp,mb*ab)/ab,2)
    if rt>=2.0 or mb>=2.2:
        return f"🚨 <b>1H объём x{rt} — повышенный напор покупателей</b>"
    if rt>=1.35:
        return f"⚡ 1H объём x{rt} — активность выше средней"
    return f"🛡 1H объём x{rt} — спокойный рынок"

def fvg_b(cs,pr,atr):
    cl=cs[:-1]
    min_gap=atr*0.18 if atr>0 else pr*0.0008
    for j in range(len(cl)-3,max(0,len(cl)-45),-1):
        c1h,c3l=float(cl[j]["high"]),float(cl[j+2]["low"])
        if c3l>c1h and (c3l-c1h)>=min_gap:
            lowest_after=min(float(c["low"]) for c in cl[j+3:]+[cs[-1]])
            if lowest_after>c1h+(c3l-c1h)*0.15 and pr>c1h:
                return fmt(c1h),fmt(c3l)
    return None

def b_fvgs(ks,pr,atr):
    gs=list()
    tol=atr*0.5 if atr>0 else pr*0.003
    for j in range(2,len(ks)-1):
        c1l,c3h=float(ks[j-2]["low"]),float(ks[j]["high"])
        if c1l>c3h:
            mx=max(float(c["high"]) for c in ks[j+1:-1]) if j+1<len(ks)-1 else 0.0
            if mx<c1l and c1l>=(pr-tol):
                gs.append((max(c3h,mx),c1l))
    return gs

def has_mir(ks,lo,hi,atr):
    tl=max((hi-lo)*0.3,atr*0.35)
    return any((lo-tl)<=v<=(hi+tl) for c in ks[2:-3] for v in (float(c["open"]),float(c["close"])))

def senior_ctx(csw,csd,obl,obh,pr,atrw,atrd):
    gw=b_fvgs(csw,pr,atrw) if csw else list()
    gd=b_fvgs(csd,pr,atrd) if csd else list()
    bufw=max(atrw*0.3,obh*0.002)
    bufd=max(atrd*0.3,obh*0.002)
    abw=[(gl,gh) for gl,gh in gw if gl>obh+bufw]
    abd=[(gl,gh) for gl,gh in gd if gl>obh+bufd]
    cw=any(abs(gh-obh)<=bufw or (gl-bufw<=obh<=gh+bufw) for gl,gh in gw) or (has_mir(csw,obl,obh,atrw) if csw else False)
    cd=any(abs(gh-obh)<=bufd or (gl-bufd<=obh<=gh+bufd) for gl,gh in gd) or (has_mir(csd,obl,obh,atrd) if csd else False)
    tg=["1W"] if cw else list()
    tg+=["1D"] if cd else list()
    ls=list()
    if tg:
        ls.append(f"🔥 <b>МАКСИМАЛЬНОЕ СОВПАДЕНИЕ [{'/'.join(tg)}]</b> — перекрытие имбаланса/зеркального уровня!")
    if abw:
        gl,gh=min(abw,key=lambda x:x)
        ls.append(f"⚠️ Имбаланс [1W] выше: <code>{fmt(gl)}–{fmt(gh)}</code> (риск сквиза туда)")
    if abd:
        gl,gh=min(abd,key=lambda x:x)
        ls.append(f"⚠️ Имбаланс [1D] выше: <code>{fmt(gl)}–{fmt(gh)}</code> (риск сквиза туда)")
    return "\n  ".join(ls) if ls else "✅ Старших имбалансов выше нет — зона чистая"
def calc_atr(cs,n=20):
    sub=cs[-n-1:-1] if len(cs)>n+1 else cs[:-1]
    if len(sub)<2:return 0.0
    trs=sorted(float(c["high"])-float(c["low"]) for c in sub if float(c["high"])>float(c["low"]))
    if not trs:return 0.0
    mid=len(trs)//2
    return trs[mid] if len(trs)%2==1 else (trs[mid-1]+trs[mid])/2.0

def scan_tf(cs,pr,depth,gap,strict=True,tf_name="4H"):
    if len(cs)<10 or pr<=0:return None
    atr=calc_atr(cs)
    if atr<=0:return None
    min_drop=atr*1.2 if strict else atr*0.7
    max_app=atr*3.0
    min_bars=2 if strict else 1
    win=3 if tf_name=="4H" else 2
    recent=cs[-win:]
    hi=max(float(c["high"]) for c in recent)
    best=None
    for i in range(len(cs)-gap,max(3,len(cs)-depth),-1):
        if float(cs[i]["high"])<=float(cs[i]["low"]) or i+min_bars+win>=len(cs):continue
        sh=float(cs[i]["high"])
        if pr>sh+atr*0.35:continue
        swp=hi>=sh and pr<=sh+atr*0.15
        is_fvg=(not strict) and sh<float(cs[i-1]["high"]) and float(cs[i+1]["high"])<float(cs[i-1]["low"])
        if not is_fvg and sh<float(cs[i-1]["high"])*0.9995:continue
        mid_bars=cs[i+1:-win]
        if len(mid_bars)<min_bars:continue
        if any(float(c["high"])>sh+atr*0.6 for c in mid_bars):continue
        drop=sh-min(float(c["low"]) for c in mid_bars)
        if drop<min_drop:continue
        has_fvg=is_fvg or any(
            float(cs[k+2]["high"])<float(cs[k]["low"]) or float(cs[k+1]["open"])<float(cs[k]["close"])-atr*0.2
            for k in range(i,min(i+6,len(cs)-2))
        )
        if strict and not has_fvg and drop<atr*1.8:continue
        dist=((sh-pr)/sh)*100
        if not swp and (sh-pr)>max_app:continue
        if swp and ((hi-sh)>atr*1.8 or (sh-pr)>atr*3.5):continue
        eqh=any(abs(float(c["high"])-sh)<=atr*0.35 for idx,c in enumerate(cs[max(0,i-35):-win],start=max(0,i-35)) if abs(idx-i)>=3 and float(c["high"])>=sh-atr*0.35)
        lh=max((float(c["high"]) for c in cs[max(0,i-45):max(0,i-3)]),default=0.0)>sh+atr*0.5
        md=f"🧲 <b>ПЕРЕКРЫТИЕ FVG + OB [{tf_name}]</b>" if is_fvg else ("⚖️ <b>EQH (Равные хаи) + OB</b>" if eqh else ("📉 <b>ПАДАЮЩИЙ РЫНОК (LH)</b>" if lh else "⚖️ <b>ДИАПАЗОН / ТЕСТ ХАЯ</b>"))
        body_lo=min(float(cs[i]["open"]),float(cs[i]["close"]))
        candle_lo=float(cs[i]["low"])
        obl_v=max(float(cs[i+1]["high"]),body_lo) if is_fvg else (body_lo if (sh-candle_lo)>atr*1.5 else candle_lo)
        if obl_v>=sh:obl_v=sh-atr*0.25
        st=f"🔥 <b>СВИП</b> хай <code>{fmt(sh)}</code> (<b>+{round(max(0.0,((hi-sh)/sh)*100),2)}%</b>)" if swp else f"⏳ <b>ПОДХОД</b> к хаю <code>{fmt(sh)}</code> (до пика <b>{round(max(0.0,dist),2)}%</b>)"
        score=(2 if swp else 1)+(1 if has_fvg else 0)
        cand=(score,-abs(sh-pr),st,round(max(0.0,dist),2),obl_v,sh,md)
        if best is None or cand[:2]>best[:2]:
            best=cand
    if not best:return None
    return best[2],best[3],best[4],best[5],best[6],(best[0]>=2)

def check_ob(sym):
    res=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":300})
    if not res or len(res)<25:return None
    cs=sorted(res,key=lambda x:int(x["time"]))
    pr=float(cs[-1]["close"])
    rw=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1w","limit":80})
    csw=sorted(rw,key=lambda x:int(x["time"])) if rw and len(rw)>=6 else list()
    rd=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1d","limit":180})
    csd=sorted(rd,key=lambda x:int(x["time"])) if rd and len(rd)>=6 else list()

    cands=list()
    for tf_cs,depth,gap,strict,tf_n,prio in ((csw,65,2,False,"1W",3),(csd,150,3,False,"1D",2),(cs,280,3,True,"4H",1)):
        if tf_cs:
            r=scan_tf(tf_cs,pr,depth,gap,strict,tf_n)
            if r:cands.append((r[5],prio,tf_n,r))
    if not cands:return None
    cands.sort(key=lambda x:(x[0],x[1]),reverse=True)
    _,_,obtf,ob=cands[0]
    st,pbv,obl,obh,md,is_swp=ob

    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":60})
    s1=sorted(r1,key=lambda x:int(x["time"])) if r1 and len(r1)>=12 else list()
    atr4,atr1=calc_atr(cs),calc_atr(s1) if s1 else 0.0
    atrw,atrd=calc_atr(csw) if csw else 0.0,calc_atr(csd) if csd else 0.0

    ftf,fb="4H",fvg_b(cs,pr,atr4)
    if not fb and s1:
        fb=fvg_b(s1,pr,atr1)
        ftf="1H" if fb else "4H"

    fvg_txt=f"FVG цель [{ftf}]: <code>{fb[0]}–{fb[1]}</code>" if fb else "FVG цель: <i>нет свежих разрывов (ориентир — ближайший лой)</i>"

    return {
        "s":disp_name(sym),
        "tf":obtf,
        "st":st,
        "swp":1 if is_swp else 0,
        "pb":pbv,
        "obl":fmt(obl),
        "obh":fmt(obh),
        "fv":fvg_txt,
        "vl":vol_1h(s1),
        "pr":fmt(pr),
        "sc":senior_ctx(csw,csd,obl,obh,pr,atrw,atrd),
        "md":md
    }

def tg(txt):
    u=f"{TG}/bot{BOT}/sendMessage"
    ch,cur=list(),""
    for ln in txt.split("\n"):
        if len(cur)+len(ln)+1>3800:ch.append(cur);cur=ln
        else:cur=f"{cur}\n{ln}" if cur else ln
    if cur:ch.append(cur)
    for part in ch:
        try:
            urllib.request.urlopen(urllib.request.Request(u,data=urllib.parse.urlencode({"chat_id":CID,"text":part,"parse_mode":"HTML"}).encode()),timeout=10)
        except Exception:
            try:
                clean=re.sub(r"<[^>]+>","",part)
                urllib.request.urlopen(urllib.request.Request(u,data=urllib.parse.urlencode({"chat_id":CID,"text":clean}).encode()),timeout=10)
            except Exception as e:
                print("TG error:",e)

def main():
    cs=gbx("/openApi/swap/v2/quote/contracts")
    if not cs:
        err_t=esc(ERR[-1]) if ERR else "пустой ответ"
        tg(f"Не удалось получить список контрактов BingX.\n<code>{err_t}</code>")
        return
    tk=gbx("/openApi/swap/v2/quote/ticker")
    vm={t.get("symbol",""):(float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0)*float(t.get("lastPrice") or 0)) for t in (tk if isinstance(tk,list) else list())}
    syms=[c["symbol"] for c in cs if c.get("status")==1 and is_tradfi(c["symbol"]) and (not vm or vm.get(c["symbol"],0)>=MIN_VOL or vm.get(c["symbol"],0)==0)]
    if not syms:
        tg("На BingX сейчас не найдено доступных TradFi-контрактов.")
        return
    res=[r for r in ThreadPoolExecutor(max_workers=6).map(check_ob,syms) if r]
    if not res:
        tg(f"Проверено {len(syms)} TradFi-активов [1W+1D+4H]. Подходящих структурных хаёв сейчас нет.")
        return
    res.sort(key=lambda x:(x["swp"],-x["pb"]),reverse=True)
    header=f"🐻 <b>[TradFi / Не-крипта] 1W/1D/4H Bearish OB</b> (проверено {len(syms)} активов):\n"
    cards=[
        f"• <b>{esc(r['s'])} [{r['tf']}]</b> — {r['st']}\n"
        f"  {r['md']}\n"
        f"  OB: <code>{r['obl']}–{r['obh']}</code> | {r['fv']} (цена: <code>{r['pr']}</code>)\n"
        f"  {r['sc']}\n"
        f"  {r['vl']}\n"
        f"────────────────────"
        for r in res
    ]
    tg("\n".join([header]+cards))

if __name__=="__main__":
    main()
