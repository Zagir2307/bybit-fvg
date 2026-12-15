import os,re,time,json,datetime,urllib.request,urllib.parse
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
    if wd>=5:
        return "⏸ <b>Выходные</b> (биржи закрыты, торги 24/7 внутри BingX)"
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

def fvg_b(cs,pr,atr):
    cl=cs[:-1]
    min_gap=max(atr*0.18,pr*0.0005) if atr>0 else pr*0.001
    for j in range(len(cl)-3,max(0,len(cl)-35),-1):
        c1h,c3l=float(cl[j]["high"]),float(cl[j+2]["low"])
        if c3l>c1h and (c3l-c1h)>=min_gap and min(float(c["low"]) for c in cl[j+3:]+[cs[-1]])>c1h+(c3l-c1h)*0.25 and pr>c3l*0.995:
            return fmt(c1h),fmt(c3l)

def b_fvgs(ks,pr,atr):
    gs=list()
    tol=atr*0.4 if atr>0 else pr*0.003
    for j in range(2,len(ks)-1):
        c1l,c3h=float(ks[j-2]["low"]),float(ks[j]["high"])
        if c1l>c3h:
            mx=max(float(c["high"]) for c in ks[j+1:-1]) if j+1<len(ks)-1 else 0.0
            if mx<c1l and c1l>=(pr-tol):gs.append((max(c3h,mx),c1l))
    return gs

def has_mir(ks,lo,hi,atr):
    tl=max((hi-lo)*0.25,atr*0.3)
    return any((lo-tl)<=v<=(hi+tl) for c in ks[2:-3] for v in (float(c["open"]),float(c["close"])))

def senior_ctx(csw,csd,obl,obh,pr,atrw,atrd):
    gw=b_fvgs(csw,pr,atrw) if csw else list()
    gd=b_fvgs(csd,pr,atrd) if csd else list()
    bw=max(atrw*0.3,obh*0.002)
    bd=max(atrd*0.3,obh*0.002)
    abw=[(gl,gh) for gl,gh in gw if gl>obh+bw]
    abd=[(gl,gh) for gl,gh in gd if gl>obh+bd]
    cw=any(abs(gh-obh)<=bw or (gl-bw<=obh<=gh+bw) for gl,gh in gw) or (has_mir(csw,obl,obh,atrw) if csw else False)
    cd=any(abs(gh-obh)<=bd or (gl-bd<=obh<=gh+bd) for gl,gh in gd) or (has_mir(csd,obl,obh,atrd) if csd else False)
    tg=["1W"] if cw else list();tg+=["1D"] if cd else list();ls=list()
    if tg:ls.append(f"🔥 <b>МАКСИМАЛЬНОЕ СОВПАДЕНИЕ [{'/'.join(tg)}]</b> — перекрытие имбаланса/зеркального уровня!")
    if abw:gl,gh=min(abw,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1W] выше: <code>{fmt(gl)}–{fmt(gh)}</code> (риск сквиза туда)")
    if abd:gl,gh=min(abd,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1D] выше: <code>{fmt(gl)}–{fmt(gh)}</code> (риск сквиза туда)")
    return "\n  ".join(ls) if ls else "✅ Старших имбалансов выше нет — зона чистая"

def calc_atr(cs,n=20):
    sub=cs[-n-1:-1] if len(cs)>n+1 else cs[:-1]
    if len(sub)<2:return 0.0
    trs=sorted(float(c["high"])-float(c["low"]) for c in sub if float(c["high"])>float(c["low"]))
    if not trs:return 0.0
    mid=len(trs)//2
    return trs[mid] if len(trs)%2==1 else (trs[mid-1]+trs[mid])/2.0
def is_uptrend(cs,atr):
    if len(cs)<35 or atr<=0:return False
    prev_seg=cs[-40:-15] if len(cs)>=40 else cs[:-15]
    rec_seg=cs[-15:-1]
    if not prev_seg or not rec_seg:return False
    lo_old=min(float(c["low"]) for c in prev_seg)
    lo_new=min(float(c["low"]) for c in rec_seg)
    hi_old=max(float(c["high"]) for c in prev_seg)
    hi_new=max(float(c["high"]) for c in rec_seg)
    greens=sum(1 for c in cs[-6:-1] if float(c["close"])>float(c["open"]))
    if lo_new>lo_old+atr*1.2 and hi_new>hi_old+atr*0.8:return True
    if lo_new>lo_old+atr*1.5 and greens>=4:return True
    return False

def scan_tf(cs,pr,hi,depth,gap,strict=True,tf_name="4H"):
    if len(cs)<15 or pr<=0:return None
    if strict and any(((float(c["high"])-float(c["low"]))/float(c["low"]))*100>25.0 for c in cs[-15:] if float(c["low"])>0):return None
    atr=calc_atr(cs)
    if atr<=0 or is_uptrend(cs,atr):return None
    min_drop=atr*2.0 if strict else atr*0.75
    max_app=atr*2.8
    min_bars=3 if strict else 2
    hl,hh=min(float(c["low"]) for c in cs),max(float(c["high"]) for c in cs)
    pos=(pr-hl)/(hh-hl) if hh>hl else 0
    if (pr-hl)<min_drop or pos<0.08:return None
    for i in range(len(cs)-gap,max(5,len(cs)-depth),-1):
        if float(cs[i]["high"])<=float(cs[i]["low"]) or i+2>=len(cs):continue
        sh=float(cs[i]["high"]);swp=hi>sh
        is_fvg=(not strict) and sh<float(cs[i-1]["high"]) and float(cs[i+1]["high"])<float(cs[i-1]["low"])
        if is_fvg:
            fvg_top=float(cs[i-1]["low"])
            if any(float(c["high"])>=fvg_top for c in cs[i+2:-1]):continue
        else:
            sw_hi=max(float(cs[i]["high"]),float(cs[i-1]["high"]),float(cs[i-2]["high"]))
            lb=cs[max(0,i-12):i-2]
            if len(lb)<3 or sw_hi<=max(float(c["high"]) for c in lb):continue
            sh=sw_hi;swp=hi>sh
        if not is_fvg and strict and (sh-min(float(c["low"]) for c in cs[:i-2]))<atr*1.0:continue
        if any(float(c["high"])>=sh*0.9995 for c in cs[i+1:-2]):continue
        if not swp and not is_fvg and any(float(c["high"])>sh*1.01 and not any(float(x["high"])>float(c["high"]) for x in cs[k+1:-1]) for k,c in enumerate(cs[max(0,i-25):i-2],start=max(0,i-25))):continue
        fk=i if is_fvg else next((k for k in range(i,min(i+7,len(cs)-2)) if float(cs[k+2]["high"])<float(cs[k]["low"])),None)
        if fk is None or len(cs[i+1:-2])<min_bars:continue
        min_l=min(float(c["low"]) for c in cs[i+1:-2])
        if (sh-min_l)<min_drop:continue
        if strict and (len(cs)-1-i)>18 and ((sh-min_l)/sh)*100<2.5:continue
        if not strict and tf_name=="1D" and (len(cs)-1-i)>5 and ((sh-min_l)/sh)*100<3.5:continue
        mi=min(range(len(cs[i+1:-2])),key=lambda k:float(cs[i+1:-2][k]["low"]))
        if (strict and mi<1) or max(float(c["high"]) for c in cs[i+1:-2][mi:])>=sh*0.9995:continue
        obl_v=max(float(cs[i+1]["high"]),min(float(cs[i]["open"]),float(cs[i]["close"]))) if is_fvg else float(cs[fk]["low"])
        if not is_fvg and ((sh-obl_v)/sh)>0.035:obl_v=min(float(cs[i]["open"]),float(cs[i]["close"]))
        retest_lvl=obl_v+(sh-obl_v)*0.75
        if len(cs[i+1:-2][mi:])>1 and any(float(c["high"])>=retest_lvl for c in cs[i+1:-2][mi+1:]):continue
        eqh=any(abs(float(c["high"])-sh)/sh<=0.008 for idx,c in enumerate(cs[max(0,i-35):-1],start=max(0,i-35)) if abs(idx-i)>=3 and float(c["high"])>=sh*0.99)
        dist=((sh-pr)/sh)*100
        if not swp and ((sh-pr)>max_app or dist>3.5):continue
        if swp and (((hi-sh)/sh)*100>2.5 or max(0.0,dist)>8.0):continue
        lh=max((float(c["high"]) for c in cs[max(0,i-45):max(0,i-4)]),default=0.0)>sh*1.01
        md=f"🧲 <b>ПЕРЕКРЫТИЕ FVG + OB [{tf_name}]</b>" if is_fvg else ("⚖️ <b>EQH (Равные хаи) + OB</b>" if eqh else ("📉 <b>ПАДАЮЩИЙ РЫНОК (LH)</b>" if lh else "⚖️ <b>ДИАПАЗОН / ТЕСТ ХАЯ</b>"))
        st=f"🔥 <b>СВИП</b> хай <code>{fmt(sh)}</code> (<b>+{round(((hi-sh)/sh)*100,2)}%</b>)" if swp else f"⏳ <b>ПОДХОД</b> к хаю <code>{fmt(sh)}</code> (до пика <b>{round(max(0.0,dist),2)}%</b>)"
        score=(2 if swp else 0)+(1 if eqh else 0)
        return st,round(max(0.0,dist),2),obl_v,sh,md,score
    return None

def check_ob(sym):
    res=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":350})
    if not res or len(res)<30:return None
    cs=sorted(res,key=lambda x:int(x["time"]));pr=float(cs[-1]["close"]);hi=max(float(cs[-1]["high"]),float(cs[-2]["high"]))
    rw=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1w","limit":80})
    csw=sorted(rw,key=lambda x:int(x["time"])) if rw and len(rw)>=7 else list()
    rd=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1d","limit":180})
    csd=sorted(rd,key=lambda x:int(x["time"])) if rd and len(rd)>=7 else list()
    if csd and is_uptrend(csd,calc_atr(csd)):return None
    cands=list()
    if csw:
        hiw=max(float(csw[-1]["high"]),float(csw[-2]["high"]))
        r=scan_tf(csw,pr,hiw,70,2,False,"1W")
        if r:cands.append((r[5],3,"1W",r))
    if csd:
        hid=max(float(csd[-1]["high"]),float(csd[-2]["high"]))
        r=scan_tf(csd,pr,hid,160,3,False,"1D")
        if r:cands.append((r[5],2,"1D",r))
    r4=scan_tf(cs,pr,hi,320,7,True,"4H")
    if r4:cands.append((r4[5],1,"4H",r4))
    if not cands:return None
    cands.sort(key=lambda x:(x[0],x[1]),reverse=True)
    _,_,obtf,ob=cands[0]
    st,pbv,obl,obh,md,sc_val=ob
    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":45})
    s1=sorted(r1,key=lambda x:int(x["time"])) if r1 and len(r1)>=12 else list()
    ftf,fb="4H",fvg_b(cs,pr,calc_atr(cs))
    if not fb and s1:fb=fvg_b(s1,pr,calc_atr(s1));ftf="1H" if fb else "4H"
    if not fb:return None
    fl,fh=fb
    atrw=calc_atr(csw) if csw else 0.0
    atrd=calc_atr(csd) if csd else 0.0
    return {"s":disp_name(sym),"tf":obtf,"st":st,"swp":sc_val,"pb":pbv,"obl":fmt(obl),"obh":fmt(obh),"ftf":ftf,"fl":fl,"fh":fh,"pr":fmt(pr),"sc":senior_ctx(csw,csd,obl,obh,pr,atrw,atrd),"md":md}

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
    if not res:tg(f"Проверено {len(syms)} TradFi-активов [1W+1D+4H]. Свежих пулов ликвидности у Bearish OB сейчас нет.\n{sess}");return
    res.sort(key=lambda x:(x["swp"],-x["pb"]),reverse=True)
    tg("\n".join([f"🐻 <b>[TradFi / Не-крипта] Bearish OB + Ликвидность (1-й тест)</b>\n{sess} | Проверено {len(syms)} активов:\n"]+[f"• <b>{esc(r['s'])} [{r['tf']}]</b> — {r['st']}\n  {r['md']}\n  OB: <code>{r['obl']}–{r['obh']}</code> | FVG цель [{r['ftf']}]: <code>{r['fl']}–{r['fh']}</code> (цена: <code>{r['pr']}</code>)\n  {r['sc']}\n────────────────────" for r in res]))

if __name__=="__main__":main()
