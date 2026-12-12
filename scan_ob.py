import os,re,time,json,urllib.request,urllib.parse
from concurrent.futures import ThreadPoolExecutor

BOT=os.environ["BOT_TOKEN"].strip().strip("<>")
if BOT.lower().startswith("bot"):BOT=BOT[3:].strip()
CID=os.environ["CHAT_ID"].strip().strip("<>")
REL=os.environ.get("RELAY_URL","").strip().rstrip("/")
MIN_VOL=800000.0
H="https://"
BX=H+"open-api."+"bingx"+".com"
BN=[H+f"fapi{i}."+"binance"+".com" for i in ("","1","2","3","4")]
BY=[H+"api."+"bybit"+".com",H+"api."+"bytick"+".com"]
OKX,BG,GT,TG=H+"www."+"okx"+".com",H+"api."+"bitget"+".com",H+"api."+"gateio"+".ws",H+"api."+"telegram"+".org"
fmt=lambda v:f"{v:.8g}"
ERR,BTC_4H=list(),list()
HDR={"User-Agent":"Mozilla/5.0","Accept":"application/json"}

TRADFI_PREFS=("NCCO","NCSK","NCSI","NCFX","NCET")
GOLD_SYMS={"XAUT-USDT","PAXG-USDT"}

def is_crypto(sym):
    return sym not in GOLD_SYMS and not any(sym.startswith(p) for p in TRADFI_PREFS)

def disp_name(sym):
    return sym.replace("-","")

def esc(s):
    return str(s).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")

def fj(u,r=2):
    for i in range(r):
        try:
            with urllib.request.urlopen(urllib.request.Request(u,headers=HDR),timeout=8) as w:return json.loads(w.read().decode())
        except Exception as e:ERR.append(f"{u[:40]} -> {e}");time.sleep(0.25+i*0.3)

def cf(u):
    d=fj(f"{REL}?url={urllib.parse.quote(u,safe='')}",2) if REL else None
    return d if d else fj(u,2)

def cfm(hs,p):
    for h in hs:
        d=cf(f"{h}{p}")
        if (isinstance(d,list) and d) or (isinstance(d,dict) and (d.get("asks") or d.get("retCode")==0 or "lastFundingRate" in d)):return d

def gbx(p,pr=None):
    d=cf(f"{BX}{p}"+(f"?{urllib.parse.urlencode(pr)}" if pr else ""))
    return d["data"] if isinstance(d,dict) and d.get("code")==0 else None

def pa(rows,m=1.0):
    out=list()
    for x in rows or list():
        if isinstance(x,dict):p,q=float(x["p"]),float(x["s"])
        else:it=iter(x);p,q=float(next(it)),float(next(it))
        if p>0 and q>0:out.append((p,p*q*m))
    return out

def asks_ex(ex,sym,cl):
    if ex=="Binance":d=cfm(BN,f"/fapi/v1/depth?symbol={cl}&limit=500");return pa(d.get("asks") if isinstance(d,dict) else None)
    if ex=="Bybit":d=cfm(BY,f"/v5/market/orderbook?category=linear&symbol={cl}&limit=500");return pa(d.get("result",{}).get("a") if isinstance(d,dict) and d.get("retCode")==0 else None)
    if ex=="OKX":d=cf(f"{OKX}/api/v5/market/books?instId={sym}-SWAP&sz=400");return pa(next(iter(d["data"]),{}).get("asks") if isinstance(d,dict) and d.get("code")=="0" and d.get("data") else None)
    if ex=="Bitget":d=cf(f"{BG}/api/v2/mix/market/merge-depth?productType=USDT-FUTURES&symbol={cl}&limit=150");return pa(d.get("data",{}).get("asks") if isinstance(d,dict) and d.get("code")=="00000" else None)
    if ex=="Gate":
        gs=sym.replace("-","_");c=cf(f"{GT}/api/v4/futures/usdt/contracts/{gs}")
        m=float(c.get("quanto_multiplier",1)) if isinstance(c,dict) and c.get("quanto_multiplier") else 1.0
        d=cf(f"{GT}/api/v4/futures/usdt/order_book?contract={gs}&limit=100");return pa(d.get("asks") if isinstance(d,dict) else None,m)
    d=gbx("/openApi/swap/v2/quote/depth",{"symbol":sym,"limit":100});return pa(d.get("asks") if isinstance(d,dict) else None)
def fund_tag(sym):
    cl,rt=sym.replace("-",""),list()
    bd,by,bx=cfm(BN,f"/fapi/v1/premiumIndex?symbol={cl}"),cfm(BY,f"/v5/market/tickers?category=linear&symbol={cl}"),gbx("/openApi/swap/v2/quote/premiumIndex",{"symbol":sym})
    if isinstance(bd,dict) and "lastFundingRate" in bd:rt.append((float(bd["lastFundingRate"])*100,int(bd.get("nextFundingTime",0)),"Binance"))
    if isinstance(by,dict) and by.get("retCode")==0 and by.get("result",{}).get("list"):
        it=next(iter(by["result"]["list"]),{})
        if it.get("fundingRate"):rt.append((float(it["fundingRate"])*100,int(it.get("nextFundingTime",0)),"Bybit"))
    if isinstance(bx,dict) and "lastFundingRate" in bx:rt.append((float(bx["lastFundingRate"])*100,int(bx.get("nextFundingTime",0)),"BingX"))
    if not rt:return ""
    fr,nxt,ex=min(rt);nw=time.time()*1000;nx=[max(0,int((t-nw)/60000)) for _,t,_ in rt if t>nw]
    ml=min(nx) if nx else (max(0,int((nxt-nw)/60000)) if nxt>0 else 0);ts=f" (через {ml} мин)" if nx or nxt>0 else ""
    return f"🚨 <b>Фандинг [{ex}] {round(fr,2)}%{ts} — риск сквиза!</b>" if fr<=-0.15 else (f"✅ Фандинг [{ex}] +{round(fr,3)}%{ts}" if fr>=0.03 else f"💰 Фандинг [{ex}] {round(fr,3)}%{ts}")

def btc_tag(cs):
    if len(BTC_4H)<25 or len(cs)<25:return "🔗 Связь с BTC: нет данных"
    bm={int(c["time"]):(float(c["close"])-float(c["open"]))/float(c["open"])*100 for c in BTC_4H[-25:] if float(c["open"])>0}
    pr=[(bm[int(c["time"])],(float(c["close"])-float(c["open"]))/float(c["open"])*100) for c in cs[-25:] if int(c["time"]) in bm and float(c["open"])>0]
    if len(pr)<12:return "🔗 Связь с BTC: мало данных"
    mx,my=sum(x for x,_ in pr)/len(pr),sum(y for _,y in pr)/len(pr)
    dx,dy=sum((x-mx)**2 for x,_ in pr),sum((y-my)**2 for _,y in pr)
    r=sum((x-mx)*(y-my) for x,y in pr)/((dx*dy)**0.5) if dx>0 and dy>0 else 0.0
    if r>=0.65:return "⚠️ <b>Ходит 1в1 за BTC</b> (опасно, если BTC пойдёт вверх)"
    if r>=0.35:return "⚡ <b>Средне зависит от BTC</b> (смотри на биткоин перед входом)"
    return "✅ <b>Живёт своей жизнью</b> (почти не зависит от BTC)"

def vol_1h(s1,cs4):
    qv=lambda c:float(c.get("quoteVolume",0)) or float(c.get("volume",0))*float(c["close"])
    if not s1 or len(s1)<6:return qv(cs4[-2])/240.0,"📊 1H объём: нет данных"
    cl=s1[:-1];base=cl[:-3] if len(cl)>=6 else cl[:-1]
    ab=max(1.0,sum(qv(c) for c in base)/len(base) if base else 1.0);rec3=cl[-3:];ar=sum(qv(c) for c in rec3)/len(rec3)
    cp=qv(s1[-1])*(60.0/max(10,int((time.time()%3600)/60)))
    bv=[qv(c) for c in rec3+[s1[-1]] if float(c["close"])>float(c["open"])]
    mb=max(bv)/ab if bv else 0.0;rt=round(max(ar,cp,mb*ab)/ab,2);um=max(ar,ab)/60.0
    if rt>=1.8 or mb>=2.0:return um,f"🚨 <b>1H объём x{rt} — ВЫСОКИЙ РИСК ПРОБОЯ OB!</b>"
    if rt>=1.25:return um,f"⚡ 1H объём x{rt} — напор покупателей повышен"
    return um,f"🛡 1H объём x{rt} — напор слабый (пробой маловероятен)"

def wall_sz(m):return "ОГРОМНАЯ" if m>=10 else ("КРУПНАЯ" if m>=3 else ("СРЕДНЯЯ" if m>=1 else "МЕЛКАЯ"))

def depth_info(sym,ol,oh,pr,cs4,s1):
    cl,tot,wl,ac=sym.replace("-",""),0.0,list(),list()
    exs=("Binance","Bybit","OKX","Bitget","Gate","BingX")
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs={ex:pool.submit(asks_ex,ex,sym,cl) for ex in exs}
        for ex,fut in futs.items():
            a=fut.result()
            if not a:continue
            ac.append(ex);av=sum(u for _,u in a)/len(a);io=[(p,u) for p,u in a if ol*0.998<=p<=oh*1.005]
            if io:zs=sum(u for _,u in io);tot+=zs;wu,wp=max((u,p) for p,u in io);wl.append((wu,wp,wu/av if av>0 else 0,wu/zs if zs>0 else 0,ex))
    um,v1h=vol_1h(s1,cs4);exl="/".join(ac) or "нет связи"
    if not wl:return f"🧱 В OB стен нет\n  {v1h}\n  🌐 Биржи: {exl}",0.0
    wl.sort(reverse=True);wu,wp,rt,sh,ex=next(iter(wl));em=round(tot/um,1) if um>0 else 0;wm=round(wu/um,1) if um>0 else 0
    et=f"~{em} мин — <b>БЕТОН</b>" if em>=5.0 else (f"~{em} мин" if em>0 else "н/д")
    wt=f" (~{wm} мин торгов — <b>{wall_sz(wm)}</b>)" if wm>0 else ""
    bx=[e for w_u,_,r_t,s_h,e in wl if w_u>=5000 and (r_t>=2.0 or s_h>=0.2)];el="+".join(bx) if len(bx)>1 else ex
    if wu>=5000 and (rt>=2.0 or sh>=0.2):
        time.sleep(8);rem=sum(u for p,u in asks_ex(ex,sym,cl) if abs(p-wp)/wp<=0.002);pct=int(rem/wu*100)
        if rem>=wu*0.6:
            td=cfm(BN,f"/fapi/v1/aggTrades?symbol={cl}&limit=200") if abs(wp-pr)/pr<=0.005 else None
            bv=sum(float(t["p"])*float(t["q"]) for t in td if not t.get("m") and abs(float(t["p"])-wp)/wp<=0.002) if isinstance(td,list) else 0
            tr=f" + 🔥 лента: <b>${int(bv):,}</b> в стену!" if bv>=5000 else "";pf="🔥 <b>ДВОЙНАЯ СТЕНА" if len(bx)>1 else "🧱 <b>СТЕНА"
            return f"{pf} [{el}] ✅ 8с ({pct}% стоит)!</b>\n  📍 Цена стены: <code>{fmt(wp)}</code> | Размер: <b>${int(wu):,}</b>{wt}{tr}\n  🛡 Запас продаж в OB: <b>${int(tot):,}</b> ({et}) | Перекос: <b>x{round(rt,1)}</b>\n  {v1h}\n  🌐 Биржи: {exl}",tot
        return f"⚠️ <b>СПУФ [{ex}] (сняли за 8с, осталось {pct}%)!</b>\n  📍 Была цена: <code>{fmt(wp)}</code> | Было: ${int(wu):,}\n  {v1h}\n  🌐 Биржи: {exl}",max(0.0,tot-wu)
    return f"🧱 [{ex}] Макс @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b>{wt}\n  🛡 Запас продаж в OB: <b>${int(tot):,}</b> ({et})\n  {v1h}\n  🌐 Биржи: {exl}",tot

def fvg_b(cs,pr,atr):
    cl=cs[:-1]
    min_gap=max(atr*0.18,pr*0.0015) if atr>0 else pr*0.002
    for j in range(len(cl)-3,max(0,len(cl)-35),-1):
        c1h,c3l=float(cl[j]["high"]),float(cl[j+2]["low"])
        if c3l>c1h and (c3l-c1h)>=min_gap and min(float(c["low"]) for c in cl[j+3:]+[cs[-1]])>c1h+(c3l-c1h)*0.25 and pr>c3l*0.995:
            return fmt(c1h),fmt(c3l)

def b_fvgs(ks,pr,atr):
    gs=list()
    tol=atr*0.4 if atr>0 else pr*0.005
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
    bw=max(atrw*0.3,obh*0.004)
    bd=max(atrd*0.3,obh*0.004)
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
    atr=calc_atr(cs)
    if atr<=0 or is_uptrend(cs,atr):return None
    min_drop=atr*1.5 if strict else atr*0.75
    min_bars=2 if strict else 1
    hl,hh=min(float(c["low"]) for c in cs),max(float(c["high"]) for c in cs)
    pos=(pr-hl)/(hh-hl) if hh>hl else 0
    if (pr-hl)<min_drop or pos<0.08:return None
    best=None
    for i in range(len(cs)-gap,max(3,len(cs)-depth),-1):
        if float(cs[i]["high"])<=float(cs[i]["low"]) or i+2>=len(cs):continue
        sh=float(cs[i]["high"])
        is_fvg=(not strict) and sh<float(cs[i-1]["high"]) and float(cs[i+1]["high"])<float(cs[i-1]["low"])
        if not is_fvg and sh<float(cs[i-1]["high"])*0.9998:continue
        if not is_fvg and strict and (sh-min(float(c["low"]) for c in cs[:i]))<atr*0.8:continue
        mid=cs[i+1:-2]
        if len(mid)<min_bars:continue
        if any(float(c["high"])>sh+atr*0.4 for c in mid):continue
        if any(sh+atr*0.4<float(c["high"])<=sh+atr*1.4 and not any(float(x["high"])>float(c["high"]) for x in cs[k+1:-1]) for k,c in enumerate(cs[max(0,i-25):i],start=max(0,i-25))):continue
        fk=i if is_fvg else next((k for k in range(i,min(i+7,len(cs)-2)) if float(cs[k+2]["high"])<float(cs[k]["low"])),None)
        if fk is None:continue
        if (sh-min(float(c["low"]) for c in mid))<min_drop:continue
        mi=min(range(len(mid)),key=lambda k:float(mid[k]["low"]))
        body_lo=min(float(cs[i]["open"]),float(cs[i]["close"]))
        candle_lo=float(cs[i]["low"])
        obl_v=max(float(cs[i+1]["high"]),body_lo) if is_fvg else (body_lo if (sh-candle_lo)>atr*1.2 else candle_lo)
        if obl_v>=sh:obl_v=sh-atr*0.2
        if (sh-obl_v)>atr*2.5:continue
        if any(float(c["high"])>=obl_v for c in mid[mi+1:]):continue
        eqh_list=[]
        for idx in range(max(1,i-40),i-2):
            ch_val=float(cs[idx]["high"])
            if abs(ch_val-sh)<=atr*0.4 and ch_val>=float(cs[idx-1]["high"]) and ch_val>=float(cs[idx+1]["high"]):
                if not any(float(x["high"])>ch_val for x in cs[idx+1:i]):
                    eqh_list.append(ch_val)
        eqh=len(eqh_list)>0
        top_liq=max([sh]+eqh_list)
        if pr>top_liq:continue
        swp=hi>top_liq
        dist=((top_liq-pr)/top_liq)*100
        if not swp and ((top_liq-pr)>atr*2.2 or dist>6.0):continue
        if swp and (((hi-top_liq)/top_liq)*100>4.5 or (hi-top_liq)>atr*2.0 or dist>10.0):continue
        lh=max((float(c["high"]) for c in cs[max(0,i-45):max(0,i-4)]),default=0.0)>sh+atr*0.5
        if eqh:
            md=f"🧲 <b>ПУЛ ЛИКВИДНОСТИ EQH ({len(eqh_list)+1} хая) + OB</b>"
        elif is_fvg:
            md=f"🧲 <b>ПЕРЕКРЫТИЕ FVG + OB [{tf_name}] (1-й тест)</b>"
        elif lh:
            md="📉 <b>ПАДАЮЩИЙ РЫНОК (LH) (1-й тест)</b>"
        else:
            md="⚖️ <b>ВЕРХ БОКОВИКА / ЛИКВИДНОСТЬ (1-й тест)</b>"
        st=f"🔥 <b>СВИП</b> пула <code>{fmt(top_liq)}</code> (<b>+{round(((hi-top_liq)/top_liq)*100,2)}%</b>, цена под уровнем)" if swp else f"⏳ <b>ПОДХОД</b> к ликвидности <code>{fmt(top_liq)}</code> (до пика <b>{round(max(0.0,dist),2)}%</b>)"
        score=(2 if swp else 0)+(1 if eqh else 0)
        cand=(score,-abs(top_liq-pr),st,round(max(0.0,dist),2),obl_v,top_liq,md)
        if best is None or cand[:2]>best[:2]:best=cand
    if not best:return None
    return best[2],best[3],best[4],best[5],best[6],best[0]

def check_ob(sym):
    res=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":350})
    if not res or len(res)<30:return None
    cs=sorted(res,key=lambda x:int(x["time"]));pr=float(cs[-1]["close"]);hi=max(float(cs[-1]["high"]),float(cs[-2]["high"]))
    if any(((float(c["high"])-float(c["low"]))/float(c["low"]))*100>65.0 for c in cs[-15:]):return None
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
    r4=scan_tf(cs,pr,hi,320,3,True,"4H")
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
    fl,fh=fb;dp,tot=depth_info(sym,obl,obh,pr,cs,s1)
    atrw=calc_atr(csw) if csw else 0.0
    atrd=calc_atr(csd) if csd else 0.0
    return {"s":disp_name(sym),"tf":obtf,"st":st,"swp":sc_val,"pb":pbv,"obl":fmt(obl),"obh":fmt(obh),"ftf":ftf,"fl":fl,"fh":fh,"dp":dp,"vol":tot,"fr":fund_tag(sym),"pr":fmt(pr),"sc":senior_ctx(csw,csd,obl,obh,pr,atrw,atrd),"bt":btc_tag(cs),"md":md}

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
    global BTC_4H
    rb=gbx("/openApi/swap/v3/quote/klines",{"symbol":"BTC-USDT","interval":"4h","limit":30})
    BTC_4H=sorted(rb,key=lambda x:int(x["time"])) if rb else list()
    cs=gbx("/openApi/swap/v2/quote/contracts")
    if not cs:err_t=esc(ERR[-1]) if ERR else "пустой ответ";tg(f"Не удалось получить список фьючерсов BingX.\n<code>{err_t}</code>");return
    tk=gbx("/openApi/swap/v2/quote/ticker");vm={t.get("symbol",""):(float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0)*float(t.get("lastPrice") or 0)) for t in (tk if isinstance(tk,list) else list())}
    syms=[c["symbol"] for c in cs if c.get("status")==1 and c.get("currency")=="USDT" and is_crypto(c["symbol"]) and (not vm or vm.get(c["symbol"],0)>=MIN_VOL)]
    res=[r for r in ThreadPoolExecutor(max_workers=8).map(check_ob,syms) if r]
    if not res:tg(f"Проверено {len(syms)} крипто-пар [1W+1D+4H] (объём ≥{int(MIN_VOL):,}). Свежих пулов ликвидности у Bearish OB сейчас нет.");return
    res.sort(key=lambda x:(x["swp"],x["vol"],-x["pb"]),reverse=True)
    tg("\n".join([f"🐻 <b>[КРИПТА] Bearish OB + Ликвидность (1-й тест)</b> (проверено {len(syms)} пар):\n"]+[f"• <b>{esc(r['s'])} [{r['tf']}]</b> — {r['st']}\n  {r['md']}\n  OB: <code>{r['obl']}–{r['obh']}</code> | FVG цель [{r['ftf']}]: <code>{r['fl']}–{r['fh']}</code> (цена: <code>{r['pr']}</code>)\n  {r['bt']}\n  {r['sc']}\n  {r['dp']}\n  {r['fr']}\n────────────────────" for r in res]))

if __name__=="__main__":main()
