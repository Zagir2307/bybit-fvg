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

def fvg_b(cs,pr,atr):
    cl=cs[:-1]
    min_gap=max(atr*0.18,pr*0.0005) if atr>0 else pr*0.001
    for j in range(len(cl)-3,max(0,len(cl)-45),-1):
        c1h,c3l=float(cl[j]["high"]),float(cl[j+2]["low"])
        if c3l>c1h and (c3l-c1h)>=min_gap and min(float(c["low"]) for c in cl[j+3:]+[cs[-1]])>c1h+(c3l-c1h)*0.25 and pr>c3l*0.995:
            return fmt(c1h),fmt(c3l)

def ssl_target(cs,pr,atr):
    if not cs or len(cs)<8:return None
    cl=cs[:-1]
    min_dist=max(atr*0.6,pr*0.002) if atr>0 else pr*0.003
    for idx in range(len(cl)-2,max(2,len(cl)-60),-1):
        lo=float(cl[idx]["low"])
        if lo<(pr-min_dist) and lo<=min(float(cl[idx-1]["low"]),float(cl[idx+1]["low"])):
            if min(float(c["low"]) for c in cl[idx+1:]+[cs[-1]])>=lo*0.9995:
                return fmt(lo)
    return None

def b_fvgs(ks,pr,atr):
    gs=list()
    tol=atr*0.4 if atr>0 else pr*0.003
    for j in range(2,len(ks)-1):
        c1l,c3h=float(ks[j-2]["low"]),float(ks[j]["high"])
        if c1l>c3h:
            mx=max(float(c["high"]) for c in ks[j+1:-1]) if j+1<len(ks)-1 else 0.0
            mid_fvg=c3h+(c1l-c3h)*0.5
            if mx<mid_fvg and c1l>=(pr-tol):gs.append((max(c3h,mx),c1l))
    return gs

def has_mir(ks,lo,hi,atr):
    tl=max((hi-lo)*0.25,atr*0.3)
    return any((lo-tl)<=v<=(hi+tl) for c in ks[2:-3] for v in (float(c["open"]),float(c["close"])))

def unmit_highs(ks,obh,max_pct=0.10):
    out=list()
    if not ks or len(ks)<5:return out
    for idx in range(1,len(ks)-1):
        h=float(ks[idx]["high"])
        if obh*1.0015<h<=obh*(1.0+max_pct):
            if h>=max(float(ks[idx-1]["high"]),float(ks[idx+1]["high"])):
                if not any(float(c["high"])>=h*0.9995 for c in ks[idx+1:-1]):out.append(h)
    return out

def is_weekly_bottom_pump(csw):
    if not csw or len(csw)<8:return False
    cur=csw[-1]
    o,c,h,l=float(cur["open"]),float(cur["close"]),float(cur["high"]),float(cur["low"])
    if c<=o or h<=l:return False
    body=c-o;rng=h-l;top_wick=h-c
    w_low=min(float(x["low"]) for x in csw[-16:])
    near_bottom=min(l,float(csw[-2]["low"]))<=w_low*1.02
    strong_close=(body/rng)>=0.65 and (top_wick/rng)<=0.22
    return near_bottom and strong_close

def senior_ctx(csw,csd,obl,obh,pr,atrw,atrd,idm=None):
    gw=b_fvgs(csw,pr,atrw) if csw else list()
    gd=b_fvgs(csd,pr,atrd) if csd else list()
    bw=max(atrw*0.3,obh*0.002);bd=max(atrd*0.3,obh*0.002)
    abw=[(gl,gh) for gl,gh in gw if gl>obh+bw];abd=[(gl,gh) for gl,gh in gd if gl>obh+bd]
    uhw=unmit_highs(csw,obh,0.06);uhd=unmit_highs(csd,obh,0.05)
    cw=any(abs(gh-obh)<=bw or (gl-bw<=obh<=gh+bw) for gl,gh in gw) or (has_mir(csw,obl,obh,atrw) if csw else False)
    cd=any(abs(gh-obh)<=bd or (gl-bd<=obh<=gh+bd) for gl,gh in gd) or (has_mir(csd,obl,obh,atrd) if csd else False)
    tg=["1W"] if cw else list();tg+=["1D"] if cd else list();ls=list()
    if idm:ls.append(f"🧲 <b>Ликвидность перед OB (IDM):</b> <code>{fmt(idm)}</code> (топливо для входа)")
    if tg:ls.append(f"🔥 <b>МАКСИМАЛЬНОЕ СОВПАДЕНИЕ [{'/'.join(tg)}]</b> — перекрытие имбаланса/зеркального уровня!")
    if uhw:ls.append(f"⚠️ Неснятый хай [1W] выше: <code>{fmt(min(uhw))}</code> (магнит)")
    if uhd:ls.append(f"⚠️ Неснятый хай [1D] выше: <code>{fmt(min(uhd))}</code> (магнит)")
    if abw:gl,gh=min(abw,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1W] выше: <code>{fmt(gl)}–{fmt(gh)}</code>")
    if abd:gl,gh=min(abd,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1D] выше: <code>{fmt(gl)}–{fmt(gh)}</code>")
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
    return lo_new>lo_old+atr*1.5 and hi_new>hi_old+atr*1.2

def find_idm(cs,peak_idx,mi,sh):
    sub=cs[peak_idx+1+mi:-2]
    if len(sub)<3:return None
    hi_idm=0.0
    for k in range(1,len(sub)-1):
        h=float(sub[k]["high"])
        if h>=max(float(sub[k-1]["high"]),float(sub[k+1]["high"])) and h<sh*0.998:
            if h>hi_idm:hi_idm=h
    return hi_idm if hi_idm>0 else None

def scan_tf(cs,pr,hi,depth,gap,strict=True,tf_name="4H"):
    if len(cs)<20 or pr<=0:return None
    if strict and any(((float(c["high"])-float(c["low"]))/float(c["low"]))*100>25.0 for c in cs[-15:] if float(c["low"])>0):return None
    atr=calc_atr(cs)
    if atr<=0:return None
    min_drop=atr*2.0 if strict else atr*0.8
    max_app=atr*3.0
    min_bars=3 if strict else 2
    hl,hh=min(float(c["low"]) for c in cs),max(float(c["high"]) for c in cs)
    if (pr-hl)<min_drop or hh<=hl:return None
    for i in range(len(cs)-gap,max(10,len(cs)-depth),-1):
        if float(cs[i]["high"])<=float(cs[i]["low"]) or i+2>=len(cs):continue
        peak_idx=max((i,i-1,i-2),key=lambda idx:float(cs[idx]["high"]))
        sh=float(cs[peak_idx]["high"])
        lb=cs[max(0,peak_idx-18):peak_idx]
        if len(lb)<4:continue
        prev_hi=max(float(c["high"]) for c in lb)
        if sh<=prev_hi:continue
        if strict and float(cs[peak_idx]["close"])>prev_hi*1.0015:continue
        ob_pos=(sh-hl)/(hh-hl)
        if strict and ob_pos<0.50:continue
        if not strict and ob_pos<0.35:continue
        if unmit_highs(cs,sh,0.10):continue
        prev_lo_seg=cs[max(0,peak_idx-15):peak_idx]
        if not prev_lo_seg:continue
        prev_swing_low=min(float(c["low"]) for c in prev_lo_seg)
        if (sh-prev_swing_low)<atr*1.0:continue
        mid=cs[peak_idx+1:-2]
        if len(mid)<min_bars:continue
        if any(float(c["high"])>=sh*0.9995 for c in mid):continue
        min_l=min(float(c["low"]) for c in mid)
        if min_l>=prev_swing_low:continue
        if (sh-min_l)<min_drop:continue
        fk=next((k for k in range(peak_idx,min(peak_idx+7,len(cs)-2)) if float(cs[k+2]["high"])<float(cs[k]["low"])),None)
        if fk is None:continue
        mi=min(range(len(mid)),key=lambda k:float(mid[k]["low"]))
        if (strict and mi<1) or max(float(c["high"]) for c in mid[mi:])>=sh*0.9995:continue
        obl_v=float(cs[fk]["low"])
        if ((sh-obl_v)/sh)>0.035:obl_v=min(float(cs[peak_idx]["open"]),float(cs[peak_idx]["close"]))
        if len(mid[mi:])>1 and any(float(c["high"])>=obl_v for c in mid[mi+1:]):continue
        recent_hi=max(float(c["high"]) for c in cs[-2:])
        swp=recent_hi>sh
        eqh=any(abs(float(c["high"])-sh)/sh<=0.008 for idx,c in enumerate(cs[max(0,peak_idx-35):-1],start=max(0,peak_idx-35)) if abs(idx-peak_idx)>=3 and float(c["high"])>=sh*0.99)
        dist=((sh-pr)/sh)*100
        if not swp and ((sh-pr)>max_app or dist>3.5):continue
        if swp and (((recent_hi-sh)/sh)*100>2.0 or max(0.0,dist)>6.0):continue
        idm=find_idm(cs,peak_idx,mi,sh)
        prem_pct=int(round(ob_pos*100))
        lh=max((float(c["high"]) for c in cs[max(0,peak_idx-45):max(0,peak_idx-4)]),default=0.0)>sh*1.01
        md=f"⚖️ <b>EQH + BOS OB</b> (Premium {prem_pct}%)" if eqh else (f"📉 <b>LH + BOS OB</b> (Premium {prem_pct}%)" if lh else f"🎯 <b>СВИП + BOS OB</b> (Premium {prem_pct}%)")
        st=f"🔥 <b>СВИП</b> хай <code>{fmt(sh)}</code> (<b>+{round(((recent_hi-sh)/sh)*100,2)}%</b>)" if swp else f"⏳ <b>ПОДХОД</b> к хаю <code>{fmt(sh)}</code> (до пика <b>{round(max(0.0,dist),2)}%</b>)"
        score=(3 if swp else 0)+(2 if idm else 0)+(1 if eqh else 0)
        return st,round(max(0.0,dist),2),obl_v,sh,md,score,idm
    return None

def check_ob(sym):
    res=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":350})
    if not res or len(res)<30:return None
    cs=sorted(res,key=lambda x:int(x["time"]));pr=float(cs[-1]["close"]);hi=max(float(cs[-1]["high"]),float(cs[-2]["high"]))
    rw=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1w","limit":80})
    csw=sorted(rw,key=lambda x:int(x["time"])) if rw and len(rw)>=7 else list()
    if csw and is_weekly_bottom_pump(csw):return None
    rd=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1d","limit":180})
    csd=sorted(rd,key=lambda x:int(x["time"])) if rd and len(rd)>=7 else list()
    if csd and is_uptrend(csd,calc_atr(csd)):return None
    cands=list()
    if csw:
        hiw=max(float(csw[-1]["high"]),float(csw[-2]["high"]))
        r=scan_tf(csw,pr,hiw,70,3,False,"1W")
        if r:cands.append((r[5],3,"1W",r))
    if csd:
        hid=max(float(csd[-1]["high"]),float(csd[-2]["high"]))
        r=scan_tf(csd,pr,hid,160,4,False,"1D")
        if r:cands.append((r[5],2,"1D",r))
    r4=scan_tf(cs,pr,hi,320,7,True,"4H")
    if r4:cands.append((r4[5],1,"4H",r4))
    if not cands:return None
    cands.sort(key=lambda x:(x[0],x[1]),reverse=True)
    _,_,obtf,ob=cands[0]
    st,pbv,obl,obh,md,sc_val,idm=ob
    if unmit_highs(csd,obh,0.03) or unmit_highs(csw,obh,0.03):return None
    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":45})
    s1=sorted(r1,key=lambda x:int(x["time"])) if r1 and len(r1)>=12 else list()
    atr4=calc_atr(cs)
    ftf,fb="4H",fvg_b(cs,pr,atr4)
    if not fb and s1:fb=fvg_b(s1,pr,calc_atr(s1));ftf="1H" if fb else "4H"
    if not fb:return None
    fl,fh=fb
    ssl=ssl_target(cs,pr,atr4) or (ssl_target(csd,pr,calc_atr(csd)) if csd else None)
    ssl_txt=f" | SSL ликв.: <code>{ssl}</code>" if ssl else ""
    atrw=calc_atr(csw) if csw else 0.0
    atrd=calc_atr(csd) if csd else 0.0
    return {"s":disp_name(sym),"tf":obtf,"st":st,"swp":sc_val,"pb":pbv,"obl":fmt(obl),"obh":fmt(obh),"ftf":ftf,"fl":fl,"fh":fh,"ssl":ssl_txt,"pr":fmt(pr),"sc":senior_ctx(csw,csd,obl,obh,pr,atrw,atrd,idm),"md":md}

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
    if not res:tg(f"Проверено {len(syms)} TradFi-активов [1W+1D+4H]. Реально рабочих Bearish OB (BOS + Свип + Premium) сейчас нет.\n{sess}");return
    res.sort(key=lambda x:(x["swp"],-x["pb"]),reverse=True)
    tg("\n".join([f"🐻 <b>[TradFi] Рабочие Bearish OB (BOS + Свип + Premium)</b>\n{sess} | Проверено {len(syms)} активов:\n"]+[f"• <b>{esc(r['s'])} [{r['tf']}]</b> — {r['st']}\n  {r['md']}\n  OB: <code>{r['obl']}–{r['obh']}</code> | Цели: FVG [{r['ftf']}] <code>{r['fl']}–{r['fh']}</code>{r['ssl']} (цена: <code>{r['pr']}</code>)\n  {r['sc']}\n────────────────────" for r in res]))

if __name__=="__main__":main()
