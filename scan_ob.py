import os,re,time,json,urllib.request,urllib.parse
from concurrent.futures import ThreadPoolExecutor

BOT=os.environ["BOT_TOKEN"].strip().strip("<>")
if BOT.lower().startswith("bot"):BOT=BOT[3:].strip()
CID=os.environ["CHAT_ID"].strip().strip("<>")
REL=os.environ.get("RELAY_URL","").strip().rstrip("/")
MIN_VOL=150000.0
H="https://"
BX=H+"open-api."+"bingx"+".com"
BN=[H+f"fapi{i}."+"binance"+".com" for i in ("","1","2","3","4")]
BY=[H+"api."+"bybit"+".com",H+"api."+"bytick"+".com"]
OKX,BG,GT,TG=H+"www."+"okx"+".com",H+"api."+"bitget"+".com",H+"api."+"gateio"+".ws",H+"api."+"telegram"+".org"
fmt=lambda v:f"{v:.8g}"
ERR,BTC_4H,GT_MULT=list(),list(),dict()
HDR={"User-Agent":"Mozilla/5.0","Accept":"application/json"}

def disp_name(sym):return sym.replace("-","")

def fj(u,r=1):
    for i in range(r):
        try:
            with urllib.request.urlopen(urllib.request.Request(u,headers=HDR),timeout=3.5) as w:return json.loads(w.read().decode())
        except Exception as e:ERR.append(f"{u[:40]} -> {e}");time.sleep(0.15)

def cf(u):
    d=fj(f"{REL}?url={urllib.parse.quote(u,safe='')}",1) if REL else None
    return d if d else fj(u,1)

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
        gs=sym.replace("-","_");m=GT_MULT.get(gs,1.0)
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
    if not rt:return None
    fr,nxt,ex=min(rt)
    if fr<=-0.10:return None
    nw=time.time()*1000;nx=[max(0,int((t-nw)/60000)) for _,t,_ in rt if t>nw]
    ml=min(nx) if nx else (max(0,int((nxt-nw)/60000)) if nxt>0 else 0);ts=f" (через {ml} мин)" if nx or nxt>0 else ""
    return f"✅ Фандинг [{ex}] +{round(fr,3)}%{ts}" if fr>=0.02 else f"💰 Фандинг [{ex}] {round(fr,3)}%{ts}"
def btc_corr(cs):
    if len(BTC_4H)<25 or len(cs)<25:return None
    bm={int(c["time"]):(float(c["close"])-float(c["open"]))/float(c["open"])*100 for c in BTC_4H[-30:] if float(c["open"])>0}
    pr=[(bm[int(c["time"])],(float(c["close"])-float(c["open"]))/float(c["open"])*100) for c in cs[-30:] if int(c["time"]) in bm and float(c["open"])>0]
    if len(pr)<15:return None
    mx,my=sum(x for x,_ in pr)/len(pr),sum(y for _,y in pr)/len(pr)
    dx,dy=sum((x-mx)**2 for x,_ in pr),sum((y-my)**2 for _,y in pr)
    return sum((x-mx)*(y-my) for x,y in pr)/((dx*dy)**0.5) if dx>0 and dy>0 else 0.0

def vol_1h(s1,cs4):
    qv=lambda c:float(c.get("quoteVolume",0)) or float(c.get("volume",0))*float(c["close"])
    if not s1 or len(s1)<6:return qv(cs4[-2])/240.0,1.0,"📊 1H объём: нет данных"
    cl=s1[:-1];base=cl[:-3] if len(cl)>=6 else cl[:-1]
    ab=max(1.0,sum(qv(c) for c in base)/len(base) if base else 1.0);rec3=cl[-3:];ar=sum(qv(c) for c in rec3)/len(rec3)
    cp=qv(s1[-1])*(60.0/max(5,int((time.time()%3600)/60)))
    bv=[qv(c) for c in rec3+[s1[-1]] if float(c["close"])>float(c["open"])]
    mb=max(bv)/ab if bv else 0.0;rt=round(max(ar,cp,mb*ab)/ab,2);um=max(ar,ab)/60.0
    if rt>=1.6 or mb>=1.8:return um,rt,None
    if rt>=1.2:return um,rt,f"⚡ 1H объём x{rt} — умеренный"
    return um,rt,f"🛡 1H объём x{rt} — покупатели выдыхаются"

def wall_sz(m):return "ОГРОМНАЯ" if m>=10 else ("КРУПНАЯ" if m>=3 else ("СРЕДНЯЯ" if m>=1 else "МЕЛКАЯ"))

def depth_info(sym,ol,oh,pr,cs4,s1):
    um,rt_v,v1h=vol_1h(s1,cs4)
    if v1h is None:return None,0.0
    cl,tot,wl,ac=sym.replace("-",""),0.0,list(),list()
    exs=("Binance","Bybit","OKX","Bitget","Gate","BingX")
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs={ex:pool.submit(asks_ex,ex,sym,cl) for ex in exs}
        for ex,fut in futs.items():
            a=fut.result()
            if not a:continue
            ac.append(ex);av=sum(u for _,u in a)/len(a);io=[(p,u) for p,u in a if ol*0.998<=p<=oh*1.005]
            if io:zs=sum(u for _,u in io);tot+=zs;wu,wp=max((u,p) for p,u in io);wl.append((wu,wp,wu/av if av>0 else 0,wu/zs if zs>0 else 0,ex))
    if not wl or tot<10000:return None,0.0
    exl="/".join(ac)
    wl.sort(reverse=True);wu,wp,rt,sh,ex=next(iter(wl));em=round(tot/um,1) if um>0 else 0;wm=round(wu/um,1) if um>0 else 0
    et=f"~{em} мин — <b>БЕТОН</b>" if em>=5.0 else (f"~{em} мин" if em>0 else "н/д")
    wt=f" (~{wm} мин торгов — <b>{wall_sz(wm)}</b>)" if wm>0 else ""
    bx=[e for w_u,_,r_t,s_h,e in wl if w_u>=5000 and (r_t>=2.0 or s_h>=0.2)];el="+".join(bx) if len(bx)>1 else ex
    if wu>=5000 and (rt>=2.0 or sh>=0.2):
        time.sleep(5)
        rem_a=asks_ex(ex,sym,cl)
        rem=sum(u for p,u in rem_a if abs(p-wp)/wp<=0.0005)
        pct=min(100,int(rem/wu*100)) if rem_a else 0
        if rem>=wu*0.6:
            pf="🔥 <b>ДВОЙНАЯ СТЕНА" if len(bx)>1 else "🧱 <b>СТЕНА"
            return f"{pf} [{el}] ✅ 5с ({pct}% стоит)!</b>\n  📍 Цена стены: <code>{fmt(wp)}</code> | Размер: <b>${int(wu):,}</b>{wt}\n  🛡 Запас продаж в OB: <b>${int(tot):,}</b> ({et}) | Перекос: <b>x{round(rt,1)}</b>\n  {v1h}\n  🌐 Биржи: {exl}",tot
        return None,0.0
    if tot<20000:return None,0.0
    return f"🧱 [{ex}] Макс @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b>{wt}\n  🛡 Запас продаж в OB: <b>${int(tot):,}</b> ({et})\n  {v1h}\n  🌐 Биржи: {exl}",tot

def find_low_tgt(cs,pr,atr):
    if not cs or len(cs)<10:return None
    cands=list()
    for idx in range(len(cs)-3,max(2,len(cs)-100),-1):
        l=float(cs[idx]["low"])
        if l<pr-atr*0.8 and l<=min(float(cs[idx-1]["low"]),float(cs[idx+1]["low"])):
            if not any(float(c["low"])<=l*1.001 for c in cs[idx+1:]):
                cands.append(l)
    if cands:return max(cands)
    mn=min(float(c["low"]) for c in cs[-60:])
    return mn if mn<pr-atr*0.8 else None

def b_fvgs(ks,pr):
    gs=list()
    for j in range(2,len(ks)-1):
        c1l,c3h=float(ks[j-2]["low"]),float(ks[j]["high"])
        if c1l>c3h:
            mx=max(float(c["high"]) for c in ks[j+1:-1]) if j+1<len(ks)-1 else 0.0
            if mx<c1l and c1l>=pr*0.992:gs.append((max(c3h,mx),c1l))
    return gs

def has_mir(ks,lo,hi):
    tl=(hi-lo)*0.25+hi*0.005
    return any((lo-tl)<=v<=(hi+tl) for c in ks[2:-3] for v in (float(c["open"]),float(c["close"])))

def unmit_highs(ks,obh,max_pct=0.12):
    out=list()
    if not ks or len(ks)<5:return out
    for idx in range(1,len(ks)-1):
        h=float(ks[idx]["high"])
        if obh*1.003<h<=obh*(1.0+max_pct):
            if h>=max(float(ks[idx-1]["high"]),float(ks[idx+1]["high"])):
                if not any(float(c["high"])>=h*0.999 for c in ks[idx+1:-1]):out.append(h)
    return out

def senior_ctx(csw,csd,obl,obh,pr,extra_notes=None):
    gw,gd=b_fvgs(csw,pr) if csw else list(),b_fvgs(csd,pr) if csd else list()
    if any(gh>obh*1.008 for _,gh in gw) or any(gh>obh*1.008 for _,gh in gd):return None
    if unmit_highs(csw,obh,0.12) or unmit_highs(csd,obh,0.10):return None
    cw=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gw) or (has_mir(csw,obl,obh) if csw else False)
    cd=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gd) or (has_mir(csd,obl,obh) if csd else False)
    tg=["1W"] if cw else list();tg+=["1D"] if cd else list()
    ls=list(extra_notes) if extra_notes else list()
    if tg:ls.append(f"🔥 <b>МАКСИМАЛЬНОЕ СОВПАДЕНИЕ [{'/'.join(tg)}]</b> — перекрытие имбаланса/зеркального уровня!")
    ls.append("✅ Путь сверху чист — магнитов и FVG выше OB нет")
    return "\n  ".join(ls)

def calc_atr(cs,n=20):
    sub=cs[-n-1:-1] if len(cs)>n+1 else cs[:-1]
    trs=[max(float(sub[k]["high"])-float(sub[k]["low"]),abs(float(sub[k]["high"])-float(sub[k-1]["close"])),abs(float(sub[k]["low"])-float(sub[k-1]["close"]))) for k in range(1,len(sub))]
    return sum(trs)/len(trs) if trs else 0.0
def is_downtrend(cs,atr):
    if len(cs)<35 or atr<=0:return False
    prev_seg=cs[-60:-15] if len(cs)>=60 else cs[:-15]
    rec_seg=cs[-15:-1]
    if not prev_seg or not rec_seg:return False
    hi_old=max(float(c["high"]) for c in prev_seg)
    hi_new=max(float(c["high"]) for c in rec_seg)
    lo_old=min(float(c["low"]) for c in prev_seg)
    lo_new=min(float(c["low"]) for c in rec_seg)
    return hi_new<hi_old-atr*0.3 and lo_new<lo_old-atr*0.2

def scan_tf(cs,pr,hi,depth,gap,strict=True,tf_name="4H"):
    if len(cs)<25 or pr<=0:return None
    atr=calc_atr(cs)
    if atr<=0 or not is_downtrend(cs,atr):return None
    hl,hh=min(float(c["low"]) for c in cs[-120:]),max(float(c["high"]) for c in cs[-120:])
    pos=(pr-hl)/(hh-hl) if hh>hl else 1.0
    if pos>0.75:return None
    min_drop=atr*1.2 if strict else atr*0.8;min_bars=2
    for i in range(len(cs)-gap,max(5,len(cs)-depth),-1):
        if float(cs[i]["high"])<=float(cs[i]["low"]) or i+2>=len(cs):continue
        sh=float(cs[i]["high"]);swp=hi>sh
        is_fvg=sh<float(cs[i-1]["high"]) and float(cs[i+1]["high"])<float(cs[i-1]["low"])
        if is_fvg:
            fvg_top=float(cs[i-1]["low"])
            if any(float(c["high"])>=fvg_top for c in cs[i+2:-1]):continue
        else:
            sw_hi=max(float(cs[i]["high"]),float(cs[i-1]["high"]),float(cs[i-2]["high"]))
            lb=cs[max(0,i-8):i-2]
            if len(lb)<3 or sw_hi<=max(float(c["high"]) for c in lb):continue
            sh=sw_hi;swp=hi>sh
        if any(max(float(c["open"]),float(c["close"]))>sh for c in cs[i+1:]):continue
        if any(float(c["high"])>=sh*0.999 for c in cs[i+1:-2]):continue
        fk=i if is_fvg else next((k for k in range(i,min(i+7,len(cs)-2)) if float(cs[k+2]["high"])<float(cs[k]["low"])),None)
        if len(cs[i+1:-2])<min_bars:continue
        min_l=min(float(c["low"]) for c in cs[i+1:-2])
        if (sh-min_l)<min_drop:continue
        mi=min(range(len(cs[i+1:-2])),key=lambda k:float(cs[i+1:-2][k]["low"]))
        if max(float(c["high"]) for c in cs[i+1:-2][mi:])>=sh*0.999:continue
        obl_v=max(float(cs[i+1]["high"]),min(float(cs[i]["open"]),float(cs[i]["close"]))) if is_fvg else (float(cs[fk]["low"]) if fk is not None else min(float(cs[i]["open"]),float(cs[i]["close"])))
        if ((sh-obl_v)/sh)>0.06:obl_v=min(float(cs[i]["open"]),float(cs[i]["close"]))
        if pr<obl_v*0.975 or pr>sh*1.003:continue
        if swp and ((hi-sh)/sh)*100>2.5:continue
        md=f"🧲 <b>ВХОД В FVG + OB [{tf_name}]</b>" if is_fvg else f"📉 <b>ПАДАЮЩИЙ ТРЕНД (LH) + OB [{tf_name}]</b>"
        st=f"🔥 <b>СВИП + ВОЗВРАТ</b> под <code>{fmt(sh)}</code>" if swp else f"🎯 <b>ЦЕНА В ЗОНЕ OB</b>"
        return {"st":st,"pb":round(max(0.0,((sh-pr)/sh)*100),1),"obl":obl_v,"obh":sh,"md":md,"tf":tf_name}
    return None

def confirm_1h_rejection(s1,obl,obh):
    if not s1 or len(s1)<5:return False
    c1=s1[-2]
    o,h,l,cl=float(c1["open"]),float(c1["high"]),float(c1["low"]),float(c1["close"])
    if h<obl*0.998:return False
    if cl>obh:return False
    upper_wick=h-max(o,cl)
    full_range=h-l
    is_bear=cl<o
    is_pinbar=full_range>0 and (upper_wick/full_range)>=0.45 and cl<=obh
    return is_bear or is_pinbar

def check_ob(sym):
    res=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":350})
    if not res or len(res)<45:return None
    cs=sorted(res,key=lambda x:int(x["time"]))
    r_btc=btc_corr(cs)
    if r_btc is None or r_btc>=0.35:return None
    pr=float(cs[-1]["close"]);hi=max(float(cs[-1]["high"]),float(cs[-2]["high"]))
    atr4=calc_atr(cs)
    ob4=scan_tf(cs,pr,hi,160,3,True,"4H")
    rw=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1w","limit":80})
    csw=sorted(rw,key=lambda x:int(x["time"])) if rw and len(rw)>=7 else list()
    rd=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1d","limit":180})
    csd=sorted(rd,key=lambda x:int(x["time"])) if rd and len(rd)>=7 else list()
    obd=scan_tf(csd,pr,max(float(csd[-1]["high"]),float(csd[-2]["high"])),100,2,False,"1D") if csd else None
    obw=scan_tf(csw,pr,float(csw[-1]["high"]),60,2,False,"1W") if csw else None
    cands=[x for x in (ob4,obd,obw) if x]
    if not cands:return None
    base=ob4 if ob4 else (obd if obd else obw)
    obh,obl=base["obh"],base["obl"]
    sc=senior_ctx(csw,csd,obl,obh,pr)
    if sc is None:return None

    low_t=find_low_tgt(cs,pr,atr4)
    if not low_t:return None

    synced=[x["tf"] for x in cands if abs(x["obh"]-obh)/obh<=0.015]
    obtf="+".join(synced) if synced else base["tf"]
    wait_reasons=list()

    if pr<obl*0.995:
        dist_p=round(((obl-pr)/pr)*100,2)
        wait_reasons.append(f"⏳ подходит к OB (осталось +{dist_p}%)")

    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":45})
    s1=sorted(r1,key=lambda x:int(x["time"])) if r1 and len(r1)>=12 else list()
    if not confirm_1h_rejection(s1,obl,obh):
        wait_reasons.append("🕯 нет отбоя по закрытию 1H")

    fr=fund_tag(sym)
    if fr is None:
        wait_reasons.append("⚠️ отрицательный фандинг")

    dp,tot=depth_info(sym,obl,obh,pr,cs,s1)
    if dp is None:
        wait_reasons.append("🧱 слабый стакан / высокий 1H объём")

    entry_p=pr
    sw_hi_1h=max(float(s1[-2]["high"]),float(s1[-1]["high"])) if s1 and len(s1)>=2 else obh
    sl_lvl=max(obh,sw_hi_1h)*1.005
    sl_pct=round(((sl_lvl-entry_p)/entry_p)*100,2)
    tp_pct=round(((entry_p-low_t)/entry_p)*100,2)
    if sl_pct<=0 or tp_pct<4.0:return None
    rr=round(tp_pct/sl_pct,1)
    if rr<1.5:
        wait_reasons.append(f"⚖️ низкий R:R (1:{rr})")

    if wait_reasons:
        return {
            "ready":False,"s":disp_name(sym),"tf":obtf,"pr":fmt(pr),
            "obl":fmt(obl),"obh":fmt(obh),"tp":fmt(low_t),"tp_pct":tp_pct,
            "why":", ".join(wait_reasons),"vol":tot,"pb":base["pb"]
        }

    extra=[f"🔥 <b>СИНХРОН ТФ [{obtf}]</b>"] if len(synced)>1 else list()
    sc_full=senior_ctx(csw,csd,obl,obh,pr,extra)
    trade_box=(
        f"📥 <b>Вход (Шорт):</b> <code>{fmt(entry_p)}</code> (зона OB: <code>{fmt(obl)}–{fmt(obh)}</code>)\n"
        f"  🛑 <b>Стоп-лосс:</b> <code>{fmt(sl_lvl)}</code> (<b>+{sl_pct}%</b>)\n"
        f"  🎯 <b>Тейк-профит:</b> <code>{fmt(low_t)}</code> (<b>-{tp_pct}%</b>) | <b>R:R = 1:{rr}</b>"
    )
    bt_str=f"✅ <b>Независима от BTC</b> (корр.: <b>{round(r_btc,2)}</b>)"
    return {"ready":True,"s":disp_name(sym),"tf":obtf,"st":base["st"],"pb":base["pb"],"trade":trade_box,"dp":dp,"vol":tot,"fr":fr,"sc":sc_full,"bt":bt_str,"md":base["md"]}

def tg(txt):
    u=f"{TG}/bot{BOT}/sendMessage";ch,cur=list(),""
    for ln in txt.split("\n"):
        if len(cur)+len(ln)+1>3800:ch.append(cur);cur=ln
        else:cur=f"{cur}\n{ln}" if cur else ln
    if cur:ch.append(cur)
    for idx,part in enumerate(ch):
        if idx>0:time.sleep(2.5)
        try:urllib.request.urlopen(urllib.request.Request(u,data=urllib.parse.urlencode({"chat_id":CID,"text":part,"parse_mode":"HTML"}).encode()),timeout=10)
        except Exception as e:print("TG error:",e)

def main():
    global BTC_4H,GT_MULT
    ERR.clear()
    gc=cf(f"{GT}/api/v4/futures/usdt/contracts")
    if isinstance(gc,list):GT_MULT={c.get("name",""):float(c.get("quanto_multiplier") or 1) for c in gc if c.get("name")}
    rb=gbx("/openApi/swap/v3/quote/klines",{"symbol":"BTC-USDT","interval":"4h","limit":35})
    BTC_4H=sorted(rb,key=lambda x:int(x["time"])) if rb else list()
    cs=gbx("/openApi/swap/v2/quote/contracts")
    if not cs:err_t=ERR[-1].replace("<","&lt;").replace(">","&gt;") if ERR else "пустой ответ";tg(f"Не удалось получить список фьючерсов BingX.\n<code>{err_t}</code>");return
    tk=gbx("/openApi/swap/v2/quote/ticker");vm={t.get("symbol",""):(float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0)*float(t.get("lastPrice") or 0)) for t in (tk if isinstance(tk,list) else list())}
    syms=[c["symbol"] for c in cs if c.get("status")==1 and c.get("currency")=="USDT" and not any(c["symbol"].startswith(p) for p in ("NCCO","NCSK","NCSI","NCFX","NCET")) and (not vm or vm.get(c["symbol"],0)>=MIN_VOL)]
    all_res=[r for r in ThreadPoolExecutor(max_workers=20).map(check_ob,syms) if r]
    ready=[r for r in all_res if r["ready"]]
    watch=[r for r in all_res if not r["ready"]]

    if not ready and not watch:
        tg(f"Проверено {len(syms)} пар. Ни готовых шортов, ни чистых кандидатов в OB сейчас нет.")
        return

    out=list()
    if ready:
        ready.sort(key=lambda x:(x["vol"],-x["pb"]),reverse=True)
        out.append(f"🎯 <b>[ГОТОВЫЕ ШОРТЫ • ОТБОЙ ОТ OB ПО ЗАКРЫТИЮ 1H]</b> ({len(ready)} из {len(syms)}):\n")
        for r in ready:
            out.append(f"• <b>{r['s']} [{r['tf']}]</b> — {r['st']}\n  {r['md']}\n  {r['trade']}\n  {r['bt']}\n  {r['sc']}\n  {r['dp']}\n  {r['fr']}\n────────────────────")
    else:
        out.append(f"🎯 <b>Готовых входов сейчас нет</b> (проверено {len(syms)} пар).")

    if watch:
        watch.sort(key=lambda x:x["pb"])
        out.append(f"\n👀 <b>НА КАРАНДАШЕ (чистый OB без магнитов сверху — {len(watch)} шт.):</b>")
        for w in watch[:10]:
            out.append(f"• <b>{w['s']} [{w['tf']}]</b> | Цена: <code>{w['pr']}</code> → OB: <code>{w['obl']}–{w['obh']}</code> (цель <code>{w['tp']}</code>, -{w['tp_pct']}%)\n  Причина ожидания: <i>{w['why']}</i>")

    tg("\n".join(out))

if __name__=="__main__":main()
