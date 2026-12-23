import os,re,time,json,urllib.request,urllib.parse
from concurrent.futures import ThreadPoolExecutor

BOT=os.environ["BOT_TOKEN"].strip().strip("<>")
if BOT.lower().startswith("bot"):BOT=BOT[3:].strip()
CID=os.environ["CHAT_ID"].strip().strip("<>")
REL=os.environ.get("RELAY_URL","").strip().rstrip("/")
MIN_VOL=150000.0
FEE_PCT=0.1
H="https://"
BX=H+"open-api."+"bingx"+".com"
BN=[H+f"fapi{i}."+"binance"+".com" for i in ("","1","2","3","4")]
BY=[H+"api."+"bybit"+".com",H+"api."+"bytick"+".com"]
OKX,BG,GT,TG=H+"www."+"okx"+".com",H+"api."+"bitget"+".com",H+"api."+"gateio"+".ws",H+"api."+"telegram"+".org"
fmt=lambda v:f"{v:.8g}"
ERR,BTC_4H=list(),list()
HDR={"User-Agent":"Mozilla/5.0","Accept":"application/json"}

def is_tradfi(sym):return False
def disp_name(sym):return sym.replace("-","")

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
        if (isinstance(d,list) and d) or (isinstance(d,dict) and (d.get("asks") or d.get("bids") or d.get("retCode")==0 or "lastFundingRate" in d)):return d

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

def book_ex(ex,sym,cl,side="asks"):
    bk="a" if side=="asks" else "b"
    if ex=="Binance":d=cfm(BN,f"/fapi/v1/depth?symbol={cl}&limit=500");return pa(d.get(side) if isinstance(d,dict) else None)
    if ex=="Bybit":d=cfm(BY,f"/v5/market/orderbook?category=linear&symbol={cl}&limit=500");return pa(d.get("result",{}).get(bk) if isinstance(d,dict) and d.get("retCode")==0 else None)
    if ex=="OKX":d=cf(f"{OKX}/api/v5/market/books?instId={sym}-SWAP&sz=400");return pa(next(iter(d["data"]),{}).get(side) if isinstance(d,dict) and d.get("code")=="0" and d.get("data") else None)
    if ex=="Bitget":d=cf(f"{BG}/api/v2/mix/market/merge-depth?productType=USDT-FUTURES&symbol={cl}&limit=150");return pa(d.get("data",{}).get(side) if isinstance(d,dict) and d.get("code")=="00000" else None)
    if ex=="Gate":
        gs=sym.replace("-","_");c=cf(f"{GT}/api/v4/futures/usdt/contracts/{gs}")
        m=float(c.get("quanto_multiplier",1)) if isinstance(c,dict) and c.get("quanto_multiplier") else 1.0
        d=cf(f"{GT}/api/v4/futures/usdt/order_book?contract={gs}&limit=100");return pa(d.get(side) if isinstance(d,dict) else None,m)
    d=gbx("/openApi/swap/v2/quote/depth",{"symbol":sym,"limit":100});return pa(d.get(side) if isinstance(d,dict) else None)

def fund_tag(sym,direction="SHORT"):
    cl,rt=sym.replace("-",""),list()
    bd,by,bx=cfm(BN,f"/fapi/v1/premiumIndex?symbol={cl}"),cfm(BY,f"/v5/market/tickers?category=linear&symbol={cl}"),gbx("/openApi/swap/v2/quote/premiumIndex",{"symbol":sym})
    if isinstance(bd,dict) and "lastFundingRate" in bd:rt.append((float(bd["lastFundingRate"])*100,int(bd.get("nextFundingTime",0)),"Binance"))
    if isinstance(by,dict) and by.get("retCode")==0 and by.get("result",{}).get("list"):
        it=next(iter(by["result"]["list"]),{})
        if it.get("fundingRate"):rt.append((float(it["fundingRate"])*100,int(it.get("nextFundingTime",0)),"Bybit"))
    if isinstance(bx,dict) and "lastFundingRate" in bx:rt.append((float(bx["lastFundingRate"])*100,int(bx.get("nextFundingTime",0)),"BingX"))
    if not rt:return ""
    fr,nxt,ex=min(rt) if direction=="SHORT" else max(rt);nw=time.time()*1000;nx=[max(0,int((t-nw)/60000)) for _,t,_ in rt if t>nw]
    ml=min(nx) if nx else (max(0,int((nxt-nw)/60000)) if nxt>0 else 0);ts=f" (через {ml} мин)" if nx or nxt>0 else ""
    if direction=="SHORT":
        return f"🚨 <b>Фандинг [{ex}] {round(fr,2)}%{ts} — риск сквиза!</b>" if fr<=-0.15 else (f"✅ Фандинг [{ex}] +{round(fr,3)}%{ts}" if fr>=0.03 else f"💰 Фандинг [{ex}] {round(fr,3)}%{ts}")
    return f"🚨 <b>Фандинг [{ex}] +{round(fr,2)}%{ts} — перегретый лонг!</b>" if fr>=0.15 else (f"✅ Фандинг [{ex}] {round(fr,3)}%{ts}" if fr<=-0.03 else f"💰 Фандинг [{ex}] {round(fr,3)}%{ts}")
def calc_btc_corr(cs):
    if len(BTC_4H)<25 or len(cs)<25:return None
    bm={int(c["time"]):(float(c["close"])-float(c["open"]))/float(c["open"])*100 for c in BTC_4H[-25:] if float(c["open"])>0}
    pr=[(bm[int(c["time"])],(float(c["close"])-float(c["open"]))/float(c["open"])*100) for c in cs[-25:] if int(c["time"]) in bm and float(c["open"])>0]
    if len(pr)<12:return None
    mx,my=sum(x for x,_ in pr)/len(pr),sum(y for _,y in pr)/len(pr)
    dx,dy=sum((x-mx)**2 for x,_ in pr),sum((y-my)**2 for _,y in pr)
    return sum((x-mx)*(y-my) for x,y in pr)/((dx*dy)**0.5) if dx>0 and dy>0 else 0.0

def btc_tag(cs):
    r=calc_btc_corr(cs)
    if r is None:return "🔗 Связь с BTC: нет данных"
    return f"✅ <b>Живёт своей жизнью</b> (корр. BTC: <b>{round(r,2)}</b>)"

def vol_1h(s1,cs4,direction="SHORT"):
    qv=lambda c:float(c.get("quoteVolume",0)) or float(c.get("volume",0))*float(c["close"])
    if not s1 or len(s1)<6:return qv(cs4[-2])/240.0,"📊 1H объём: нет данных"
    cl=s1[:-1];base=cl[:-3] if len(cl)>=6 else cl[:-1]
    ab=max(1.0,sum(qv(c) for c in base)/len(base) if base else 1.0);rec3=cl[-3:];ar=sum(qv(c) for c in rec3)/len(rec3)
    cp=qv(s1[-1])*(60.0/max(5,int((time.time()%3600)/60)))
    bv=[qv(c) for c in rec3+[s1[-1]] if (float(c["close"])>float(c["open"]) if direction=="SHORT" else float(c["close"])<float(c["open"]))]
    mb=max(bv)/ab if bv else 0.0;rt=round(max(ar,cp,mb*ab)/ab,2);um=max(ar,ab)/60.0
    if rt>=1.8 or mb>=2.0:return um,f"🚨 <b>1H объём x{rt} — ВЫСОКИЙ РИСК ПРОБОЯ OB!</b>"
    if rt>=1.25:return um,f"⚡ 1H объём x{rt} — напор на зону повышен"
    return um,f"🛡 1H объём x{rt} — напор слабый (пробой маловероятен)"

def wall_sz(m):return "ОГРОМНАЯ" if m>=10 else ("КРУПНАЯ" if m>=3 else ("СРЕДНЯЯ" if m>=1 else "МЕЛКАЯ"))

def depth_info(sym,ol,oh,pr,cs4,s1,direction="SHORT"):
    cl,tot,wl,ac=sym.replace("-",""),0.0,list(),list()
    side="asks" if direction=="SHORT" else "bids"
    slbl="продаж" if direction=="SHORT" else "покупок"
    exs=("Binance","Bybit","OKX","Bitget","Gate","BingX")
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs={ex:pool.submit(book_ex,ex,sym,cl,side) for ex in exs}
        for ex,fut in futs.items():
            a=fut.result()
            if not a:continue
            ac.append(ex);av=sum(u for _,u in a)/len(a);io=[(p,u) for p,u in a if ol*0.998<=p<=oh*1.005]
            if io:zs=sum(u for _,u in io);tot+=zs;wu,wp=max((u,p) for p,u in io);wl.append((wu,wp,wu/av if av>0 else 0,wu/zs if zs>0 else 0,ex))
    um,v1h=vol_1h(s1,cs4,direction);exl="/".join(ac) or "нет связи"
    if not wl:return f"🧱 В OB стен нет\n  {v1h}\n  🌐 Биржи: {exl}",0.0
    wl.sort(reverse=True);wu,wp,rt,sh,ex=next(iter(wl));em=round(tot/um,1) if um>0 else 0;wm=round(wu/um,1) if um>0 else 0
    et=f"~{em} мин — <b>БЕТОН</b>" if em>=5.0 else (f"~{em} мин" if em>0 else "н/д")
    wt=f" (~{wm} мин торгов — <b>{wall_sz(wm)}</b>)" if wm>0 else ""
    bx=[e for w_u,_,r_t,s_h,e in wl if w_u>=5000 and (r_t>=2.0 or s_h>=0.2)];el="+".join(bx) if len(bx)>1 else ex
    if wu>=5000 and (rt>=2.0 or sh>=0.2):
        time.sleep(15)
        rem_a=book_ex(ex,sym,cl,side)
        rem=sum(u for p,u in rem_a if abs(p-wp)/wp<=0.0005)
        pct=min(100,int(rem/wu*100)) if rem_a else 0
        if rem>=wu*0.6:
            td=cfm(BN,f"/fapi/v1/aggTrades?symbol={cl}&limit=200") if abs(wp-pr)/pr<=0.005 else None
            bv=sum(float(t["p"])*float(t["q"]) for t in td if (not t.get("m") if direction=="SHORT" else t.get("m")) and abs(float(t["p"])-wp)/wp<=0.002) if isinstance(td,list) else 0
            tr=f" + 🔥 лента: <b>${int(bv):,}</b> в стену!" if bv>=5000 else "";pf="🔥 <b>ДВОЙНАЯ СТЕНА" if len(bx)>1 else "🧱 <b>СТЕНА"
            return f"{pf} [{el}] ✅ 15с ({pct}% стоит)!</b>\n  📍 Цена стены: <code>{fmt(wp)}</code> | Размер: <b>${int(wu):,}</b>{wt}{tr}\n  🛡 Запас {slbl} в OB: <b>${int(tot):,}</b> ({et}) | Перекос: <b>x{round(rt,1)}</b>\n  {v1h}\n  🌐 Биржи: {exl}",tot
        return f"⚠️ <b>СПУФ [{ex}] (сняли за 15с, осталось {pct}%)!</b>\n  📍 Была цена: <code>{fmt(wp)}</code> | Было: ${int(wu):,}\n  {v1h}\n  🌐 Биржи: {exl}",max(0.0,tot-wu)
    return f"🧱 [{ex}] Макс @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b>{wt}\n  🛡 Запас {slbl} в OB: <b>${int(tot):,}</b> ({et})\n  {v1h}\n  🌐 Биржи: {exl}",tot

def fvg_b(cs,pr,lookback=150):
    if not cs or len(cs)<5:return None
    cl=cs[:-1]
    for j in range(len(cl)-3,max(0,len(cl)-lookback),-1):
        c1h,c3l=float(cl[j]["high"]),float(cl[j+2]["low"])
        if c3l>c1h and ((c3l-c1h)/c1h)*100>=0.25 and min(float(c["low"]) for c in cl[j+3:]+[cs[-1]])>c1h+(c3l-c1h)*0.25 and pr>c3l*0.995:return fmt(c1h),fmt(c3l)

def b_fvgs(ks,pr,direction="SHORT"):
    gs=list()
    for j in range(2,len(ks)-1):
        if direction=="SHORT":
            c1l,c3h=float(ks[j-2]["low"]),float(ks[j]["high"])
            if c1l>c3h:
                mx=max(float(c["high"]) for c in ks[j+1:-1]) if j+1<len(ks)-1 else 0.0
                if mx<c1l and c1l>=pr*0.992:gs.append((max(c3h,mx),c1l))
        else:
            c1h,c3l=float(ks[j-2]["high"]),float(ks[j]["low"])
            if c3l>c1h:
                mn=min(float(c["low"]) for c in ks[j+1:-1]) if j+1<len(ks)-1 else 1e18
                if mn>c1h and c1h<=pr*1.008:gs.append((c1h,min(c3l,mn)))
    return gs

def has_mir(ks,lo,hi):
    tl=(hi-lo)*0.25+hi*0.005
    return any((lo-tl)<=v<=(hi+tl) for c in ks[2:-3] for v in (float(c["open"]),float(c["close"])))

def unmit_levels(ks,zl,zh,direction="SHORT",max_pct=0.03):
    out=list()
    if not ks or len(ks)<5:return out
    for idx in range(1,len(ks)-1):
        if direction=="SHORT":
            h=float(ks[idx]["high"])
            if zh*1.001<h<=zh*(1.0+max_pct):
                if h>=max(float(ks[idx-1]["high"]),float(ks[idx+1]["high"])):
                    if not any(float(c["high"])>=h*0.999 for c in ks[idx+1:-1]):out.append(h)
        else:
            l=float(ks[idx]["low"])
            if zl*(1.0-max_pct)<=l<zl*0.999:
                if l<=min(float(ks[idx-1]["low"]),float(ks[idx+1]["low"])):
                    if not any(float(c["low"])<=l*1.001 for c in ks[idx+1:-1]):out.append(l)
    return out
def senior_ctx(sym,csw,csd,obl,obh,pr,direction="SHORT",extra_notes=None):
    gw,gd=b_fvgs(csw,pr,direction) if csw else list(),b_fvgs(csd,pr,direction) if csd else list()
    if direction=="SHORT":
        abw=[(gl,gh) for gl,gh in gw if gh>obh*1.012];abd=[(gl,gh) for gl,gh in gd if gh>obh*1.012]
        cw=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gw) or (has_mir(csw,obl,obh) if csw else False)
        cd=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gd) or (has_mir(csd,obl,obh) if csd else False)
        sw_w=len(csw)>=2 and any(float(c["high"])<obh and (obh-float(c["high"]))/float(c["high"])<=0.05 for c in csw[-3:-1])
        sw_d=len(csd)>=2 and any(float(c["high"])<obh and (obh-float(c["high"]))/float(c["high"])<=0.04 for c in csd[-4:-1])
        uhw=unmit_levels(csw,obl,obh,"SHORT",0.08);uhd=unmit_levels(csd,obl,obh,"SHORT",0.06)
    else:
        abw=[(gl,gh) for gl,gh in gw if gl<obl*0.988];abd=[(gl,gh) for gl,gh in gd if gl<obl*0.988]
        cw=any(abs(gl-obl)/obl<=0.012 or (gl*0.995<=obl<=gh) for gl,gh in gw) or (has_mir(csw,obl,obh) if csw else False)
        cd=any(abs(gl-obl)/obl<=0.012 or (gl*0.995<=obl<=gh) for gl,gh in gd) or (has_mir(csd,obl,obh) if csd else False)
        sw_w=len(csw)>=2 and any(float(c["low"])>obl and (float(c["low"])-obl)/obl<=0.05 for c in csw[-3:-1])
        sw_d=len(csd)>=2 and any(float(c["low"])>obl and (float(c["low"])-obl)/obl<=0.04 for c in csd[-4:-1])
        uhw=unmit_levels(csw,obl,obh,"LONG",0.08);uhd=unmit_levels(csd,obl,obh,"LONG",0.06)
    tg=["1W"] if cw else list();tg+=["1D"] if cd else list()
    lt=["1W"] if sw_w else list();lt+=["1D"] if sw_d else list()
    ls=list(extra_notes) if extra_notes else list()
    if lt:ls.append(f"🔥 <b>СНЯТИЕ ЛИКВИДНОСТИ [{'/'.join(lt)}]</b> — OB стоит сразу за прошлым уровнем!")
    if tg:ls.append(f"🔥 <b>МАКСИМАЛЬНОЕ СОВПАДЕНИЕ [{'/'.join(tg)}]</b> — перекрытие имбаланса/зеркального уровня!")
    if direction=="SHORT":
        if uhw:ls.append(f"⚠️ Неснятый хай [1W] выше: <code>{fmt(min(uhw))}</code> (магнит ликвидности)")
        if uhd:ls.append(f"⚠️ Неснятый хай [1D] выше: <code>{fmt(min(uhd))}</code> (магнит ликвидности)")
        if abw:gl,gh=min(abw,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1W] выше: <code>{fmt(gl)}–{fmt(gh)}</code> (риск сквиза туда)")
        if abd:gl,gh=min(abd,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1D] выше: <code>{fmt(gl)}–{fmt(gh)}</code> (риск сквиза туда)")
    else:
        if uhw:ls.append(f"⚠️ Неснятый лой [1W] ниже: <code>{fmt(max(uhw))}</code> (магнит ликвидности)")
        if uhd:ls.append(f"⚠️ Неснятый лой [1D] ниже: <code>{fmt(max(uhd))}</code> (магнит ликвидности)")
        if abw:gl,gh=max(abw,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1W] ниже: <code>{fmt(gl)}–{fmt(gh)}</code> (риск пролива туда)")
        if abd:gl,gh=max(abd,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1D] ниже: <code>{fmt(gl)}–{fmt(gh)}</code> (риск пролива туда)")
    return "\n  ".join(ls) if ls else "✅ Старших имбалансов против зоны нет — зона чистая"

def calc_atr(cs,n=20):
    sub=cs[-n-1:-1] if len(cs)>n+1 else cs[:-1]
    trs=[max(float(sub[k]["high"])-float(sub[k]["low"]),abs(float(sub[k]["high"])-float(sub[k-1]["close"])),abs(float(sub[k]["low"])-float(sub[k-1]["close"]))) for k in range(1,len(sub))]
    return sum(trs)/len(trs) if trs else 0.0

def get_trend(cs):
    if not cs or len(cs)<25:return "NEUTRAL"
    cl=cs[:-1]
    highs,lows=list(),list()
    for i in range(2,len(cl)-2):
        h,l=float(cl[i]["high"]),float(cl[i]["low"])
        if h>=max(float(cl[i-1]["high"]),float(cl[i-2]["high"]),float(cl[i+1]["high"]),float(cl[i+2]["high"])):highs.append(h)
        if l<=min(float(cl[i-1]["low"]),float(cl[i-2]["low"]),float(cl[i+1]["low"]),float(cl[i+2]["low"])):lows.append(l)
    closes=[float(c["close"]) for c in cl[-20:]]
    ema20=sum(closes)/len(closes)
    last_c=closes[-1]
    if len(highs)>=2 and len(lows)>=2:
        hh,hl=highs[-1]>highs[-2],lows[-1]>lows[-2]
        lh,ll=highs[-1]<highs[-2],lows[-1]<lows[-2]
        if (hh and hl) or (hl and last_c>ema20):return "UP"
        if (lh and ll) or (lh and last_c<ema20):return "DOWN"
    return "UP" if last_c>ema20*1.005 else ("DOWN" if last_c<ema20*0.995 else "NEUTRAL")

def check_1h_close(s1,direction):
    if not s1 or len(s1)<3:return False,""
    last=s1[-2]
    o,h,l,c=float(last["open"]),float(last["high"]),float(last["low"]),float(last["close"])
    rng=h-l
    if rng<=0:return False,""
    body=abs(c-o)
    uw=h-max(o,c)
    lw=min(o,c)-l
    if direction=="SHORT":
        is_bear=c<o
        is_rej=(uw/rng)>=0.45 and (c<=o+body*0.2)
        if is_bear or is_rej:
            desc="медвежья свеча" if is_bear else "отбойный пин-бар сверху"
            return True,f"🕯 1H закрытие: <b>подтверждено ({desc})</b>"
    else:
        is_bull=c>o
        is_rej=(lw/rng)>=0.45 and (c>=o-body*0.2)
        if is_bull or is_rej:
            desc="бычья свеча" if is_bull else "отбойный пин-бар снизу"
            return True,f"🕯 1H закрытие: <b>подтверждено ({desc})</b>"
    return False,""

def find_target_zone(cs,entry,direction):
    if not cs or len(cs)<15:return None
    cl=cs[:-1]
    if direction=="SHORT":
        cands=[max(float(cl[i]["open"]),float(cl[i]["close"])) for i in range(len(cl)-3,max(2,len(cl)-100),-1) if float(cl[i]["low"])<entry*0.985 and float(cl[i]["low"])<=min(float(cl[i-1]["low"]),float(cl[i+1]["low"])) and not any(float(c["low"])<float(cl[i]["low"])*0.998 for c in cl[i+1:])]
        return max(cands) if cands else min(float(c["low"]) for c in cl[-30:])
    cands=[min(float(cl[i]["open"]),float(cl[i]["close"])) for i in range(len(cl)-3,max(2,len(cl)-100),-1) if float(cl[i]["high"])>entry*1.015 and float(cl[i]["high"])>=max(float(cl[i-1]["high"]),float(cl[i+1]["high"])) and not any(float(c["high"])>float(cl[i]["high"])*1.002 for c in cl[i+1:])]
    return min(cands) if cands else max(float(c["high"]) for c in cl[-30:])

def scan_trend_zone(cs,pr,hi,lo,direction,tf_name="4H"):
    if not cs or len(cs)<25 or pr<=0:return None
    atr=calc_atr(cs)
    if atr<=0:return None
    cl=cs[:-1]
    for i in range(len(cl)-4,max(5,len(cl)-110),-1):
        if float(cl[i]["high"])<=float(cl[i]["low"]) or i+2>=len(cl):continue
        lb=cl[max(0,i-12):i-2]
        if len(lb)<3:continue
        if direction=="SHORT":
            sh=max(float(cl[i]["high"]),float(cl[i-1]["high"]),float(cl[i-2]["high"]))
            if sh<=max(float(c["high"]) for c in lb) or any(float(c["high"])>=sh*0.999 for c in cl[i+1:-2]):continue
            fk=next((k for k in range(i,min(i+7,len(cl)-2)) if float(cl[k+2]["high"])<float(cl[k]["low"])),None)
            is_fvg=fk is not None
            if (sh-min(float(c["low"]) for c in cl[i+1:-2]))<atr*1.5:continue
            obl_v=float(cl[fk]["low"]) if is_fvg else min(float(cl[i]["open"]),float(cl[i]["close"]))
            if ((sh-obl_v)/sh)>0.06:obl_v=min(float(cl[i]["open"]),float(cl[i]["close"]))
            swp=hi>sh;swp_pct=((hi-sh)/sh)*100 if swp else 0.0;dist_pct=((obl_v-pr)/pr)*100
            if (swp and (swp_pct>1.5 or pr>sh*1.005)) or (not swp and (dist_pct>6.0 or pr>sh*1.002)):continue
            entry,stop=obl_v,sh*1.004;target=find_target_zone(cs,entry,"SHORT")
            if not target or target>=entry:continue
            risk,reward=(stop-entry)/entry,(entry-target)/entry
        else:
            sl=min(float(cl[i]["low"]),float(cl[i-1]["low"]),float(cl[i-2]["low"]))
            if sl>=min(float(c["low"]) for c in lb) or any(float(c["low"])<=sl*1.001 for c in cl[i+1:-2]):continue
            fk=next((k for k in range(i,min(i+7,len(cl)-2)) if float(cl[k+2]["low"])>float(cl[k]["high"])),None)
            is_fvg=fk is not None
            if (max(float(c["high"]) for c in cl[i+1:-2])-sl)<atr*1.5:continue
            obh_v=float(cl[fk]["high"]) if is_fvg else max(float(cl[i]["open"]),float(cl[i]["close"]))
            if ((obh_v-sl)/sl)>0.06:obh_v=max(float(cl[i]["open"]),float(cl[i]["close"]))
            swp=lo<sl;swp_pct=((sl-lo)/sl)*100 if swp else 0.0;dist_pct=((pr-obh_v)/pr)*100
            if (swp and (swp_pct>1.5 or pr<sl*0.995)) or (not swp and (dist_pct>6.0 or pr<sl*0.998)):continue
            entry,stop=obh_v,sl*0.996;target=find_target_zone(cs,entry,"LONG")
            if not target or target<=entry:continue
            risk,reward=(entry-stop)/entry,(target-entry)/entry
        if risk<=0 or reward<=0:continue
        rrr=round((reward-FEE_PCT/100)/risk,2)
        if rrr<1.6:continue
        zl,zh=(obl_v,sh) if direction=="SHORT" else (sl,obh_v)
        sgn="+" if direction=="SHORT" else "-"
        md=f"🧲 <b>ПЕРЕКРЫТИЕ FVG + OB [{tf_name}]</b>" if is_fvg else (f"📉 <b>ПАДАЮЩИЙ ТРЕНД (LH) + OB [{tf_name}]</b>" if direction=="SHORT" else f"📈 <b>РАСТУЩИЙ ТРЕНД (HL) + OB [{tf_name}]</b>")
        st=f"🔥 <b>СВИП</b> зоны <code>{fmt(zl)}–{fmt(zh)}</code> (закол <b>{sgn}{round(swp_pct,2)}%</b>)" if swp else f"⏳ <b>КОРРЕКЦИЯ</b> к зоне <code>{fmt(zl)}–{fmt(zh)}</code> (до входа <b>{round(max(0.0,dist_pct),2)}%</b>)"
        return {"st":st,"md":md,"tf":tf_name,"zl":zl,"zh":zh,"entry":entry,"stop":stop,"target":target,"rrr":rrr,"sl_pct":round(risk*100,1),"tp_pct":round(reward*100,1),"dist":0.0 if swp else max(0.0,dist_pct)}
    return None
def check_ob(sym):
    try:
        res=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":350})
        if not res or len(res)<35:return None
        cs=sorted(res,key=lambda x:int(x["time"]))
        r_btc=calc_btc_corr(cs)
        if r_btc is None or r_btc>=0.35:return None
        r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":80})
        if not r1 or len(r1)<25:return None
        s1=sorted(r1,key=lambda x:int(x["time"]))
        gk=lambda iv,lm:sorted(d,key=lambda x:int(x["time"])) if (d:=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":iv,"limit":lm})) and len(d)>=15 else list()
        csd,csw,s30,s15,s5=gk("1d",180),gk("1w",80),gk("30m",60),gk("15m",60),gk("5m",60)
        trends={"1D":get_trend(csd),"4H":get_trend(cs),"1H":get_trend(s1),"30M":get_trend(s30),"15M":get_trend(s15),"5M":get_trend(s5)}
        if trends["4H"]=="NEUTRAL" or trends["1H"]!=trends["4H"]:return None
        opp="DOWN" if trends["4H"]=="UP" else "UP"
        if trends["1D"]==opp:return None
        direction="LONG" if trends["4H"]=="UP" else "SHORT"
        aligned=sum(1 for t in trends.values() if t==trends["4H"])
        if aligned<3:return None
        pr=float(cs[-1]["close"]);hi=max(float(cs[-1]["high"]),float(cs[-2]["high"]));lo=min(float(cs[-1]["low"]),float(cs[-2]["low"]))
        base=scan_trend_zone(cs,pr,hi,lo,direction,"4H") or scan_trend_zone(s1,pr,max(float(s1[-1]["high"]),float(s1[-2]["high"])),min(float(s1[-1]["low"]),float(s1[-2]["low"])),direction,"1H")
        if not base:return None
        ok_1h,h1_note=check_1h_close(s1,direction)
        if base["dist"]<=2.5 and not ok_1h:return None
        if not h1_note:h1_note=f"⏳ 1H закрытие: <b>ранний сигнал ({round(base['dist'],1)}% до OB)</b>"
        obl,obh=base["zl"],base["zh"]
        grade="Оценка A" if (aligned>=5 and base["rrr"]>=2.3) else "Оценка B"
        extra=list()
        uh4=unmit_levels(cs,obl,obh,direction,0.03)
        if uh4:extra.append(f"📍 Уровень [4H] в пределах 3%: <code>{fmt(min(uh4) if direction=='SHORT' else max(uh4))}</code>")
        dp,tot=depth_info(sym,obl,obh,pr,cs,s1,direction)
        return {"s":disp_name(sym),"dir":direction,"grade":grade,"aligned":aligned,"tf":base["tf"],"st":base["st"],"md":base["md"],"obl":fmt(obl),"obh":fmt(obh),"entry":fmt(base["entry"]),"stop":fmt(base["stop"]),"target":fmt(base["target"]),"rrr":base["rrr"],"sl_pct":base["sl_pct"],"tp_pct":base["tp_pct"],"pr":fmt(pr),"h1":h1_note,"sc":senior_ctx(sym,csw,csd,obl,obh,pr,direction,extra),"bt":btc_tag(cs),"dp":dp,"vol":tot,"fr":fund_tag(sym,direction)}
    except Exception as e:
        ERR.append(f"{sym}: {e}")
        return None

def tg(txt):
    u=f"{TG}/bot{BOT}/sendMessage";ch,cur=list(),""
    for ln in txt.split("\n"):
        if len(cur)+len(ln)+1>3800:ch.append(cur);cur=ln
        else:cur=f"{cur}\n{ln}" if cur else ln
    if cur:ch.append(cur)
    for part in ch:
        for attempt in range(3):
            try:
                urllib.request.urlopen(urllib.request.Request(u,data=urllib.parse.urlencode({"chat_id":CID,"text":part,"parse_mode":"HTML"}).encode()),timeout=20)
                break
            except Exception as e:
                print(f"TG error (try {attempt+1}):",e)
                time.sleep(1.5)

def main():
    global BTC_4H
    ERR.clear()
    rb=gbx("/openApi/swap/v3/quote/klines",{"symbol":"BTC-USDT","interval":"4h","limit":30})
    BTC_4H=sorted(rb,key=lambda x:int(x["time"])) if rb else list()
    cs=gbx("/openApi/swap/v2/quote/contracts")
    if not cs:err_t=ERR[-1].replace("<","&lt;").replace(">","&gt;") if ERR else "пустой ответ";tg(f"Не удалось получить список фьючерсов BingX.\n<code>{err_t}</code>");return
    tk=gbx("/openApi/swap/v2/quote/ticker");vm={t.get("symbol",""):(float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0)*float(t.get("lastPrice") or 0)) for t in (tk if isinstance(tk,list) else list())}
    syms=[c["symbol"] for c in cs if c.get("status")==1 and c.get("currency")=="USDT" and not any(c["symbol"].startswith(p) for p in ("NCCO","NCSK","NCSI","NCFX","NCET")) and (not vm or vm.get(c["symbol"],0)>=MIN_VOL)]
    res=[r for r in ThreadPoolExecutor(max_workers=12).map(check_ob,syms) if r]
    if not res:tg(f"Проверено {len(syms)} крипто-пар [1D/4H/1H/30M/15M/5M] (объём ≥150K). Трендовых коррекций к OB (до 6%) на автономных от BTC монетах сейчас нет.");return
    res.sort(key=lambda x:(x["grade"]=="Оценка A",x["rrr"],x["vol"]),reverse=True)
    lines=[f"🎯 <b>[КРИПТА] Трендовые OB/FVG (до 6% до зоны, 4H=1H, автономные от BTC)</b> (проверено {len(syms)} пар):\n"]
    for r in res:
        db="🟢 <b>ДЛИННЫЙ (LONG)</b>" if r["dir"]=="LONG" else "🔴 <b>КОРОТКИЙ (SHORT)</b>"
        lines.append(f"• <b>{r['s']} [{r['tf']}]</b> | {db} | <b>{r['grade']}</b> ({r['aligned']}/6 ТФ)\n  {r['st']} (цена: <code>{r['pr']}</code>)\n  {r['md']}\n  📍 Вход: <code>{r['entry']}</code> | Стоп: <code>{r['stop']}</code> (-{r['sl_pct']}%) | Цель: <code>{r['target']}</code> (+{r['tp_pct']}%) | <b>RRR: {r['rrr']}</b>\n  {r['h1']}\n  {r['bt']}\n  {r['sc']}\n  {r['dp']}\n  {r['fr']}\n────────────────────")
    tg("\n".join(lines))

if __name__=="__main__":main()
