import os,re,time,json,urllib.request,urllib.parse
from concurrent.futures import ThreadPoolExecutor

BOT=os.environ["BOT_TOKEN"].strip().strip("<>")
if BOT.lower().startswith("bot"):BOT=BOT[3:].strip()
CID=os.environ["CHAT_ID"].strip().strip("<>")
REL=os.environ.get("RELAY_URL","").strip().rstrip("/")
MIN_VOL=300000.0
MAX_BTC_CORR=0.35
H="https://"
BX=H+"open-api."+"bingx"+".com"
BN=[H+f"fapi{i}."+"binance"+".com" for i in ("","1","2","3","4")]
BY=[H+"api."+"bybit"+".com",H+"api."+"bytick"+".com"]
OKX,BG,GT,TG=H+"www."+"okx"+".com",H+"api."+"bitget"+".com",H+"api."+"gateio"+".ws",H+"api."+"telegram"+".org"
fmt=lambda v:f"{v:.8g}"
ERR,BTC_1D,BTC_1W=list(),list(),list()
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

def calc_corr_series(btc_ks,cs,bars=60,min_pts=25):
    if len(btc_ks)<min_pts or len(cs)<min_pts:return None
    bm={int(c["time"]):(float(c["close"])-float(c["open"]))/float(c["open"])*100 for c in btc_ks[-bars:] if float(c["open"])>0}
    pr=[(bm[int(c["time"])],(float(c["close"])-float(c["open"]))/float(c["open"])*100) for c in cs[-bars:] if int(c["time"]) in bm and float(c["open"])>0]
    if len(pr)<min_pts:return None
    mx,my=sum(x for x,_ in pr)/len(pr),sum(y for _,y in pr)/len(pr)
    dx,dy=sum((x-mx)**2 for x,_ in pr),sum((y-my)**2 for _,y in pr)
    return sum((x-mx)*(y-my) for x,y in pr)/((dx*dy)**0.5) if dx>0 and dy>0 else 0.0
def vol_1h(s1,cs4,direction="SHORT"):
    qv=lambda c:float(c.get("quoteVolume",0)) or float(c.get("volume",0))*float(c["close"])
    if not s1 or len(s1)<6:return qv(cs4[-2])/240.0,"📊 1H объём: нет данных"
    cl=s1[:-1];base=cl[:-3] if len(cl)>=6 else cl[:-1]
    ab=max(1.0,sum(qv(c) for c in base)/len(base) if base else 1.0);rec3=cl[-3:];ar=sum(qv(c) for c in rec3)/len(rec3)
    cp=qv(s1[-1])*(60.0/max(5,int((time.time()%3600)/60)))
    bv=[qv(c) for c in rec3+[s1[-1]] if (float(c["close"])>float(c["open"]) if direction=="SHORT" else float(c["close"])<float(c["open"]))]
    mb=max(bv)/ab if bv else 0.0;rt=round(max(ar,cp,mb*ab)/ab,2);um=max(ar,ab)/60.0
    if rt>=1.8 or mb>=2.0:return um,f"🚨 <b>1H объём x{rt} — ВЫСОКИЙ РИСК ПРОБОЯ!</b>"
    if rt>=1.25:return um,f"⚡ 1H объём x{rt} — напор повышен"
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
            ac.append(ex);av=sum(u for _,u in a)/len(a);io=[(p,u) for p,u in a if ol*0.997<=p<=oh*1.003]
            if io:zs=sum(u for _,u in io);tot+=zs;wu,wp=max((u,p) for p,u in io);wl.append((wu,wp,wu/av if av>0 else 0,wu/zs if zs>0 else 0,ex))
    um,v1h=vol_1h(s1,cs4,direction);exl="/".join(ac) or "нет связи"
    if not wl:return f"🧱 В зоне стен нет\n  {v1h}\n  🌐 Биржи: {exl}",0.0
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
            return f"{pf} [{el}] ✅ 15с ({pct}% стоит)!</b>\n  📍 Цена стены: <code>{fmt(wp)}</code> | Размер: <b>${int(wu):,}</b>{wt}{tr}\n  🛡 Запас {slbl}: <b>${int(tot):,}</b> ({et}) | Перекос: <b>x{round(rt,1)}</b>\n  {v1h}\n  🌐 Биржи: {exl}",tot
        return f"⚠️ <b>СПУФ [{ex}] (сняли за 15с, осталось {pct}%)!</b>\n  📍 Была цена: <code>{fmt(wp)}</code> | Было: ${int(wu):,}\n  {v1h}\n  🌐 Биржи: {exl}",max(0.0,tot-wu)
    return f"🧱 [{ex}] Макс @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b>{wt}\n  🛡 Запас {slbl}: <b>${int(tot):,}</b> ({et})\n  {v1h}\n  🌐 Биржи: {exl}",tot

def fvg_b(cs,pr,lookback=150):
    if not cs or len(cs)<5:return None
    cl=cs[:-1]
    for j in range(len(cl)-3,max(0,len(cl)-lookback),-1):
        c1h,c3l=float(cl[j]["high"]),float(cl[j+2]["low"])
        if c3l>c1h and ((c3l-c1h)/c1h)*100>=0.25 and min(float(c["low"]) for c in cl[j+3:]+[cs[-1]])>c1h+(c3l-c1h)*0.25 and pr>c3l*0.995:return fmt(c1h),fmt(c3l)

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

def unmit_highs(ks,obh,max_pct=0.08):
    out=list()
    if not ks or len(ks)<5:return out
    for idx in range(1,len(ks)-1):
        h=float(ks[idx]["high"])
        if obh*1.003<h<=obh*(1.0+max_pct):
            if h>=max(float(ks[idx-1]["high"]),float(ks[idx+1]["high"])):
                if not any(float(c["high"])>=h*0.999 for c in ks[idx+1:-1]):out.append(h)
    return out

def senior_ctx(sym,csw,csd,obl,obh,pr,extra_notes=None):
    gw,gd=b_fvgs(csw,pr) if csw else list(),b_fvgs(csd,pr) if csd else list()
    abw=[(gl,gh) for gl,gh in gw if gh>obh*1.012];abd=[(gl,gh) for gl,gh in gd if gh>obh*1.012]
    cw=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gw) or (has_mir(csw,obl,obh) if csw else False)
    cd=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gd) or (has_mir(csd,obl,obh) if csd else False)
    sw_w=len(csw)>=2 and any(float(c["high"])<obh and (obh-float(c["high"]))/float(c["high"])<=0.05 for c in csw[-3:-1])
    sw_d=len(csd)>=2 and any(float(c["high"])<obh and (obh-float(c["high"]))/float(c["high"])<=0.04 for c in csd[-4:-1])
    uhw=unmit_highs(csw,obh,0.08);uhd=unmit_highs(csd,obh,0.06)
    tg=["1W"] if cw else list();tg+=["1D"] if cd else list()
    lt=["1W"] if sw_w else list();lt+=["1D"] if sw_d else list()
    ls=list(extra_notes) if extra_notes else list()
    if lt:ls.append(f"🔥 <b>СНЯТИЕ ЛИКВИДНОСТИ [{'/'.join(lt)}]</b> — OB стоит сразу за прошлым хаем!")
    if tg:ls.append(f"🔥 <b>МАКСИМАЛЬНОЕ СОВПАДЕНИЕ [{'/'.join(tg)}]</b> — перекрытие имбаланса/зеркального уровня!")
    if uhw:ls.append(f"⚠️ Неснятый хай [1W] выше: <code>{fmt(min(uhw))}</code> (магнит ликвидности)")
    if uhd:ls.append(f"⚠️ Неснятый хай [1D] выше: <code>{fmt(min(uhd))}</code> (магнит ликвидности)")
    if abw:gl,gh=min(abw,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1W] выше: <code>{fmt(gl)}–{fmt(gh)}</code> (риск сквиза туда)")
    if abd:gl,gh=min(abd,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1D] выше: <code>{fmt(gl)}–{fmt(gh)}</code> (риск сквиза туда)")
    return "\n  ".join(ls) if ls else "✅ Старших имбалансов выше нет — зона чистая"

def vol_1h(s1,cs4,direction="SHORT"):
    qv=lambda c:float(c.get("quoteVolume",0)) or float(c.get("volume",0))*float(c["close"])
    if not s1 or len(s1)<6:return qv(cs4[-2])/240.0,"📊 1H объём: нет данных"
    cl=s1[:-1];base=cl[:-3] if len(cl)>=6 else cl[:-1]
    ab=max(1.0,sum(qv(c) for c in base)/len(base) if base else 1.0);rec3=cl[-3:];ar=sum(qv(c) for c in rec3)/len(rec3)
    cp=qv(s1[-1])*(60.0/max(5,int((time.time()%3600)/60)))
    bv=[qv(c) for c in rec3+[s1[-1]] if (float(c["close"])>float(c["open"]) if direction=="SHORT" else float(c["close"])<float(c["open"]))]
    mb=max(bv)/ab if bv else 0.0;rt=round(max(ar,cp,mb*ab)/ab,2);um=max(ar,ab)/60.0
    if rt>=1.8 or mb>=2.0:return um,f"🚨 <b>1H объём x{rt} — ВЫСОКИЙ РИСК ПРОБОЯ!</b>"
    if rt>=1.25:return um,f"⚡ 1H объём x{rt} — напор повышен"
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
            ac.append(ex);av=sum(u for _,u in a)/len(a);io=[(p,u) for p,u in a if ol*0.997<=p<=oh*1.003]
            if io:zs=sum(u for _,u in io);tot+=zs;wu,wp=max((u,p) for p,u in io);wl.append((wu,wp,wu/av if av>0 else 0,wu/zs if zs>0 else 0,ex))
    um,v1h=vol_1h(s1,cs4,direction);exl="/".join(ac) or "нет связи"
    if not wl:return f"🧱 В зоне стен нет\n  {v1h}\n  🌐 Биржи: {exl}",0.0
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
            return f"{pf} [{el}] ✅ 15с ({pct}% стоит)!</b>\n  📍 Цена стены: <code>{fmt(wp)}</code> | Размер: <b>${int(wu):,}</b>{wt}{tr}\n  🛡 Запас {slbl}: <b>${int(tot):,}</b> ({et}) | Перекос: <b>x{round(rt,1)}</b>\n  {v1h}\n  🌐 Биржи: {exl}",tot
        return f"⚠️ <b>СПУФ [{ex}] (сняли за 15с, осталось {pct}%)!</b>\n  📍 Была цена: <code>{fmt(wp)}</code> | Было: ${int(wu):,}\n  {v1h}\n  🌐 Биржи: {exl}",max(0.0,tot-wu)
    return f"🧱 [{ex}] Макс @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b>{wt}\n  🛡 Запас {slbl}: <b>${int(tot):,}</b> ({et})\n  {v1h}\n  🌐 Биржи: {exl}",tot

def fvg_b(cs,pr,lookback=150):
    if not cs or len(cs)<5:return None
    cl=cs[:-1]
    for j in range(len(cl)-3,max(0,len(cl)-lookback),-1):
        c1h,c3l=float(cl[j]["high"]),float(cl[j+2]["low"])
        if c3l>c1h and ((c3l-c1h)/c1h)*100>=0.25 and min(float(c["low"]) for c in cl[j+3:]+[cs[-1]])>c1h+(c3l-c1h)*0.25 and pr>c3l*0.995:return fmt(c1h),fmt(c3l)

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

def unmit_highs(ks,obh,max_pct=0.08):
    out=list()
    if not ks or len(ks)<5:return out
    for idx in range(1,len(ks)-1):
        h=float(ks[idx]["high"])
        if obh*1.003<h<=obh*(1.0+max_pct):
            if h>=max(float(ks[idx-1]["high"]),float(ks[idx+1]["high"])):
                if not any(float(c["high"])>=h*0.999 for c in ks[idx+1:-1]):out.append(h)
    return out

def senior_ctx(sym,csw,csd,obl,obh,pr,extra_notes=None):
    gw,gd=b_fvgs(csw,pr) if csw else list(),b_fvgs(csd,pr) if csd else list()
    abw=[(gl,gh) for gl,gh in gw if gh>obh*1.012];abd=[(gl,gh) for gl,gh in gd if gh>obh*1.012]
    cw=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gw) or (has_mir(csw,obl,obh) if csw else False)
    cd=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gd) or (has_mir(csd,obl,obh) if csd else False)
    sw_w=len(csw)>=2 and any(float(c["high"])<obh and (obh-float(c["high"]))/float(c["high"])<=0.05 for c in csw[-3:-1])
    sw_d=len(csd)>=2 and any(float(c["high"])<obh and (obh-float(c["high"]))/float(c["high"])<=0.04 for c in csd[-4:-1])
    uhw=unmit_highs(csw,obh,0.08);uhd=unmit_highs(csd,obh,0.06)
    tg=["1W"] if cw else list();tg+=["1D"] if cd else list()
    lt=["1W"] if sw_w else list();lt+=["1D"] if sw_d else list()
    ls=list(extra_notes) if extra_notes else list()
    if lt:ls.append(f"🔥 <b>СНЯТИЕ ЛИКВИДНОСТИ [{'/'.join(lt)}]</b> — OB стоит сразу за прошлым хаем!")
    if tg:ls.append(f"🔥 <b>МАКСИМАЛЬНОЕ СОВПАДЕНИЕ [{'/'.join(tg)}]</b> — перекрытие имбаланса/зеркального уровня!")
    if uhw:ls.append(f"⚠️ Неснятый хай [1W] выше: <code>{fmt(min(uhw))}</code> (магнит ликвидности)")
    if uhd:ls.append(f"⚠️ Неснятый хай [1D] выше: <code>{fmt(min(uhd))}</code> (магнит ликвидности)")
    if abw:gl,gh=min(abw,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1W] выше: <code>{fmt(gl)}–{fmt(gh)}</code> (риск сквиза туда)")
    if abd:gl,gh=min(abd,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1D] выше: <code>{fmt(gl)}–{fmt(gh)}</code> (риск сквиза туда)")
    return "\n  ".join(ls) if ls else "✅ Старших имбалансов выше нет — зона чистая"

def calc_atr(cs,n=20):
    sub=cs[-n-1:-1] if len(cs)>n+1 else cs[:-1]
    trs=[max(float(sub[k]["high"])-float(sub[k]["low"]),abs(float(sub[k]["high"])-float(sub[k-1]["close"])),abs(float(sub[k]["low"])-float(sub[k-1]["close"]))) for k in range(1,len(sub))]
    return sum(trs)/len(trs) if trs else 0.0

def scan_tf(cs,pr,hi,depth,gap,strict=True,tf_name="4H"):
    if len(cs)<15 or pr<=0:return None
    if strict and any(((float(c["high"])-float(c["low"]))/float(c["low"]))*100>65.0 for c in cs[-15:] if float(c["low"])>0):return None
    atr=calc_atr(cs)
    if atr<=0:return None
    min_drop=atr*2.5 if tf_name=="1H" else (atr*2.0 if strict else atr*0.75)
    max_app=atr*3.0 if tf_name=="1H" else atr*3.2
    min_bars=4 if tf_name=="1H" else (3 if strict else 2)
    hl,hh=min(float(c["low"]) for c in cs),max(float(c["high"]) for c in cs);pos=(pr-hl)/(hh-hl) if hh>hl else 0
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
        if any(float(c["high"])>=sh*0.999 for c in cs[i+1:-2]):continue
        if not swp and not is_fvg and any(float(c["high"])>sh*1.02 and not any(float(x["high"])>float(c["high"]) for x in cs[k+1:-1]) for k,c in enumerate(cs[max(0,i-25):i-2],start=max(0,i-25))):continue
        fk=i if is_fvg else next((k for k in range(i,min(i+7,len(cs)-2)) if float(cs[k+2]["high"])<float(cs[k]["low"])),None)
        if fk is None or len(cs[i+1:-2])<min_bars:continue
        min_l=min(float(c["low"]) for c in cs[i+1:-2])
        if (sh-min_l)<min_drop:continue
        if strict and (len(cs)-1-i)>18 and ((sh-min_l)/sh)*100<7.5:continue
        if not strict and tf_name=="1D" and (len(cs)-1-i)>5 and ((sh-min_l)/sh)*100<12.0:continue
        mi=min(range(len(cs[i+1:-2])),key=lambda k:float(cs[i+1:-2][k]["low"]))
        if (strict and mi<1) or max(float(c["high"]) for c in cs[i+1:-2][mi:])>=sh*0.999:continue
        obl_v=max(float(cs[i+1]["high"]),min(float(cs[i]["open"]),float(cs[i]["close"]))) if is_fvg else float(cs[fk]["low"])
        if not is_fvg and ((sh-obl_v)/sh)>0.065:obl_v=min(float(cs[i]["open"]),float(cs[i]["close"]))
        retest_lvl=obl_v+(sh-obl_v)*0.75
        if len(cs[i+1:-2][mi:])>1 and any(float(c["high"])>=retest_lvl for c in cs[i+1:-2][mi+1:]):continue
        eqh=any(abs(float(c["high"])-sh)/sh<=0.02 for idx,c in enumerate(cs[max(0,i-35):-1],start=max(0,i-35)) if abs(idx-i)>=3 and float(c["high"])>=sh*0.98)
        dist=((sh-pr)/sh)*100
        max_d=3.5 if tf_name=="1H" else 6.0
        if not swp and ((sh-pr)>max_app or dist>max_d):continue
        if swp and (((hi-sh)/sh)*100>3.5 or max(0.0,dist)>1.5):continue
        lh=max((float(c["high"]) for c in cs[max(0,i-45):max(0,i-4)]),default=0.0)>sh*1.02
        md=f"🧲 <b>ПЕРЕКРЫТИЕ FVG + OB [{tf_name}]</b>" if is_fvg else ("⚖️ <b>EQH (Равные хаи) + OB</b>" if eqh else ("📉 <b>ПАДАЮЩИЙ РЫНОК (LH)</b>" if lh else "⚖️ <b>ДИАПАЗОН / ТЕСТ ХАЯ</b>"))
        st=f"🔥 <b>СВЕЖИЙ СВИП</b> хай <code>{fmt(sh)}</code> (<b>+{round(((hi-sh)/sh)*100,1)}%</b>)" if swp else f"⏳ <b>ПОДХОД</b> к хаю <code>{fmt(sh)}</code> (до пика <b>{round(max(0.0,dist),1)}%</b>)"
        return {"st":st,"pb":round(max(0.0,dist),1),"obl":obl_v,"obh":sh,"md":md,"tf":tf_name}
    return None

def find_htf_fvg_fill(ks,pr,tf_name,lookback=60):
    if not ks or len(ks)<5 or pr<=0:return None
    cands=list()
    for j in range(max(2,len(ks)-lookback),len(ks)-1):
        c1l=float(ks[j-2]["low"])
        c3h=float(ks[j]["high"])
        gap=c1l-c3h
        if gap<=0 or (gap/c3h)*100<0.5:continue
        prev_max=max((float(c["high"]) for c in ks[j+1:-1]),default=0.0)
        if prev_max>=c3h+gap*0.85:continue
        cur_hi=max(float(ks[-1]["high"]),pr)
        fill_pct=((cur_hi-c3h)/gap)*100
        rem_pct=round(((c1l-pr)/pr)*100,2)
        if 90.0<=fill_pct<=102.0 and -0.5<=rem_pct<=2.5:
            cands.append({"tf":tf_name,"gl":c3h,"gh":c1l,"fill":round(min(100.0,fill_pct),1),"dist":max(0.0,rem_pct),"st":f"🧲 <b>ПЕРЕКРЫТИЕ [{tf_name}] FVG НА {round(min(100.0,fill_pct),0)}%</b> (верх разрыва <code>{fmt(c1l)}</code>, до верха <b>{max(0.0,rem_pct)}%</b>)","md":f"📉 <b>ФИНАЛ ЗАПОЛНЕНИЯ [{tf_name}] ИМБАЛАНСА (ШОРТ от верха FVG)</b>"})
    if not cands:return None
    cands.sort(key=lambda x:x["dist"])
    return cands[0]

def find_htf_high_approach(ks,pr,tf_name,lookback=60,max_dist=5.0):
    if not ks or len(ks)<6 or pr<=0:return None
    cur_hi=float(ks[-1]["high"])
    cands=list()
    for idx in range(max(2,len(ks)-lookback),len(ks)-2):
        sh=float(ks[idx]["high"])
        if sh<max(float(ks[idx-1]["high"]),float(ks[idx-2]["high"])) or sh<max(float(ks[idx+1]["high"]),float(ks[idx+2]["high"])):continue
        if any(float(c["high"])>=sh*0.999 for c in ks[idx+1:-1]) or cur_hi>=sh:continue
        if pr<sh:
            dist=((sh-pr)/pr)*100
            if 0.1<=dist<=max_dist:
                cands.append({"tf":tf_name,"lvl":sh,"dist":round(dist,2),"st":f"⏳ <b>ПОДХОД К [{tf_name}] ХАЮ</b> <code>{fmt(sh)}</code> (до снятия ликвидности <b>{round(dist,2)}%</b>)","md":f"🎯 <b>НЕСНЯТЫЙ [{tf_name}] ХАЙ (Подход снизу перед снятием)</b>"})
    if not cands:return None
    cands.sort(key=lambda x:x["dist"])
    return cands[0]

def find_first_sr_flip(cs,pr,tf_name,swing_len=4,max_dist=4.5):
    if not cs or len(cs)<swing_len*3+5 or pr<=0:return None
    cands=list()
    for i in range(swing_len,len(cs)-swing_len-3):
        hi_i,lo_i=float(cs[i]["high"]),float(cs[i]["low"])
        if all(lo_i<=float(cs[i-j]["low"]) for j in range(1,swing_len+1)) and all(lo_i<=float(cs[i+j]["low"]) for j in range(1,swing_len+1)) and pr<lo_i:
            dist=((lo_i-pr)/pr)*100
            if 0.15<=dist<=max_dist:
                b_idx=next((k for k in range(i+swing_len,len(cs)-2) if float(cs[k]["close"])<lo_i*0.995),None)
                if b_idx is not None and len(cs[b_idx+1:-1])>=2:
                    pb=cs[b_idx+1:-1]
                    if ((lo_i-min(float(c["low"]) for c in pb))/lo_i)*100>=2.8 and all(float(c["high"])<lo_i*0.992 for c in pb):
                        cands.append({"tf":tf_name,"dir":"SHORT","lvl":lo_i,"dist":round(dist,2),"st":f"⏳ <b>ПЕРВЫЙ ПОДХОД</b> к зеркалке <code>{fmt(lo_i)}</code> (до уровня <b>{round(dist,1)}%</b>)","md":f"🪞 <b>ЗЕРКАЛЬНЫЙ УРОВЕНЬ [{tf_name}] (ШОРТ от пробитой поддержки)</b>"})
        if all(hi_i>=float(cs[i-j]["high"]) for j in range(1,swing_len+1)) and all(hi_i>=float(cs[i+j]["high"]) for j in range(1,swing_len+1)) and pr>hi_i:
            dist=((pr-hi_i)/pr)*100
            if 0.15<=dist<=max_dist:
                b_idx=next((k for k in range(i+swing_len,len(cs)-2) if float(cs[k]["close"])>hi_i*1.005),None)
                if b_idx is not None and len(cs[b_idx+1:-1])>=2:
                    pb=cs[b_idx+1:-1]
                    if ((max(float(c["high"]) for c in pb)-hi_i)/hi_i)*100>=2.8 and all(float(c["low"])>hi_i*1.008 for c in pb):
                        cands.append({"tf":tf_name,"dir":"LONG","lvl":hi_i,"dist":round(dist,2),"st":f"⏳ <b>ПЕРВЫЙ ПОДХОД</b> к зеркалке <code>{fmt(hi_i)}</code> (до уровня <b>{round(dist,1)}%</b>)","md":f"🪞 <b>ЗЕРКАЛЬНЫЙ УРОВЕНЬ [{tf_name}] (ЛОНГ от пробитого сопротивления)</b>"})
    if not cands:return None
    cands.sort(key=lambda x:x["dist"])
    return cands[0]
def check_ob(sym):
    rd=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1d","limit":180})
    if not rd or len(rd)<30:return None
    csd=sorted(rd,key=lambda x:int(x["time"]))

    # 1. Долгосрочная дневная корреляция с BTC за последние 60 дней (2 месяца)
    r_1d=calc_corr_series(BTC_1D,csd,60,25)
    if r_1d is None or abs(round(r_1d,2))>MAX_BTC_CORR:return None

    rw=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1w","limit":80})
    csw=sorted(rw,key=lambda x:int(x["time"])) if rw and len(rw)>=7 else list()

    # 2. Недельная корреляция за ~полгода (25 недель)
    r_1w=calc_corr_series(BTC_1W,csw,25,12) if len(csw)>=12 else None
    if r_1w is not None and abs(round(r_1w,2))>MAX_BTC_CORR:return None

    res=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":350})
    if not res or len(res)<30:return None
    cs=sorted(res,key=lambda x:int(x["time"]))
    pr=float(cs[-1]["close"]);hi=max(float(cs[-1]["high"]),float(cs[-2]["high"]))

    w_txt=f" | 1W: <b>{round(r_1w,2)}</b>" if r_1w is not None else " (новая монета)"
    bt=f"✅ <b>Глобально автономна от BTC</b> (1D 60д: <b>{round(r_1d,2)}</b>{w_txt})"
    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":180})
    s1=sorted(r1,key=lambda x:int(x["time"])) if r1 and len(r1)>=25 else list()

    # 1. Ранний подход снизу к неснятому недельному (до 6.0%) или дневному (до 5.0%) хаю
    app_w=find_htf_high_approach(csw,pr,"1W",55,6.0) if csw else None
    app_d=find_htf_high_approach(csd,pr,"1D",90,5.0) if csd else None
    app=app_w or app_d
    if app:
        lvl=app["lvl"]
        dp,tot=depth_info(sym,lvl*0.995,lvl*1.005,pr,cs,s1,"SHORT")
        sc_txt="✅ Цена подходит снизу к неснятому старшему хаю (ликвидность ещё не снята)"
        return {"s":disp_name(sym),"tf":app["tf"],"st":app["st"],"pb":app["dist"],"obl":fmt(lvl),"obh":fmt(lvl),"tgt":"Ждём закол / реакцию вниз","dp":dp,"vol":tot,"fr":fund_tag(sym,"SHORT"),"pr":fmt(pr),"sc":sc_txt,"bt":bt,"md":app["md"]}

    # 2. Перекрытие недельного (1W) или дневного (1D) имбаланса от 90%
    fvg_w=find_htf_fvg_fill(csw,pr,"1W",40) if csw else None
    fvg_d=find_htf_fvg_fill(csd,pr,"1D",60) if csd else None
    fvg_hit=fvg_w or fvg_d
    if fvg_hit:
        gl,gh=fvg_hit["gl"],fvg_hit["gh"]
        dp,tot=depth_info(sym,gh*0.995,gh*1.005,pr,cs,s1,"SHORT")
        sc_txt=f"✅ Имбаланс [{fvg_hit['tf']}] перекрыт на <b>{fvg_hit['fill']}%</b> — цена у верхней границы"
        return {"s":disp_name(sym),"tf":fvg_hit["tf"],"st":fvg_hit["st"],"pb":fvg_hit["dist"],"obl":fmt(gl),"obh":fmt(gh),"tgt":"Ждём реакцию вниз от верха FVG","dp":dp,"vol":tot,"fr":fund_tag(sym,"SHORT"),"pr":fmt(pr),"sc":sc_txt,"bt":bt,"md":fvg_hit["md"]}

    # 3. Строгие Bearish OB + структурный хай на 1H / 4H / 1D / 1W
    hi_1h=max(float(s1[-1]["high"]),float(s1[-2]["high"])) if len(s1)>=2 else hi
    ob1=scan_tf(s1,pr,hi_1h,160,6,True,"1H") if len(s1)>=30 else None
    ob4=scan_tf(cs,pr,hi,320,7,True,"4H")
    obd=scan_tf(csd,pr,max(float(csd[-1]["high"]),float(csd[-2]["high"])),160,3,False,"1D") if csd else None
    obw=scan_tf(csw,pr,float(csw[-1]["high"]),70,2,False,"1W") if csw else None
    cands=[x for x in (ob4,obd,obw,ob1) if x]
    if cands:
        base=ob4 if ob4 else (obd if obd else (obw if obw else ob1))
        obh,obl=base["obh"],base["obl"]
        has_4h_above=(base["tf"]=="1H" and bool(unmit_highs(cs,obh,0.04)))
        if not has_4h_above and not unmit_highs(csd,obh,0.03) and not unmit_highs(csw,obh,0.03):
            synced=[x["tf"] for x in cands if abs(x["obh"]-obh)/obh<=0.015]
            obtf="+".join(synced) if synced else base["tf"]
            extra=list()
            if len(synced)>1:extra.append(f"🔥 <b>СИНХРОН ТФ [{obtf}]</b> — зона подтверждена на нескольких таймфреймах!")
            for x in cands:
                if x["obh"]>obh*1.015:extra.append(f"⚠️ Свежий блок [{x['tf']}] выше: <code>{fmt(x['obl'])}–{fmt(x['obh'])}</code>")
            ftf,fb=None,None
            for t_name,t_cs,lb in (("1H",s1,45),("4H",cs,150),("1D",csd,180),("1W",csw,80)):
                fb=fvg_b(t_cs,pr,lb)
                if fb:ftf=t_name;break
            if fb:
                tgt=f"FVG цель [{ftf}]: <code>{fb[0]}–{fb[1]}</code>"
                dp,tot=depth_info(sym,obl,obh,pr,cs,s1,"SHORT")
                return {"s":disp_name(sym),"tf":obtf,"st":base["st"],"pb":base["pb"],"obl":fmt(obl),"obh":fmt(obh),"tgt":tgt,"dp":dp,"vol":tot,"fr":fund_tag(sym,"SHORT"),"pr":fmt(pr),"sc":senior_ctx(sym,csw,csd,obl,obh,pr,extra),"bt":bt,"md":base["md"]}

    # 4. Первый чистый ретест зеркального уровня на 1W (5.5%) / 1D (4.5%) / 4H (3.5%)
    sr_w=find_first_sr_flip(csw,pr,"1W",3,5.5) if csw else None
    sr_d=find_first_sr_flip(csd,pr,"1D",4,4.5) if csd else None
    sr_4=find_first_sr_flip(cs,pr,"4H",5,3.5)
    sr=sr_w or sr_d or sr_4
    if not sr:return None
    lvl,direction=sr["lvl"],sr["dir"]
    dp,tot=depth_info(sym,lvl,lvl,pr,cs,s1,direction)
    sc_txt="✅ Первый чистый ретест после импульсного пробоя (уровень не распилен)"
    return {"s":disp_name(sym),"tf":sr["tf"],"st":sr["st"],"pb":sr["dist"],"obl":fmt(lvl),"obh":fmt(lvl),"tgt":f"Направление: <b>{direction}</b>","dp":dp,"vol":tot,"fr":fund_tag(sym,direction),"pr":fmt(pr),"sc":sc_txt,"bt":bt,"md":sr["md"]}

def tg(txt):
    u=f"{TG}/bot{BOT}/sendMessage";ch,cur=list(),""
    for ln in txt.split("\n"):
        if len(cur)+len(ln)+1>3800:ch.append(cur);cur=ln
        else:cur=f"{cur}\n{ln}" if cur else ln
    if cur:ch.append(cur)
    for part in ch:
        try:urllib.request.urlopen(urllib.request.Request(u,data=urllib.parse.urlencode({"chat_id":CID,"text":part,"parse_mode":"HTML"}).encode()),timeout=10)
        except Exception as e:print("TG error:",e)

def main():
    global BTC_1D,BTC_1W
    ERR.clear()
    rd_b=gbx("/openApi/swap/v3/quote/klines",{"symbol":"BTC-USDT","interval":"1d","limit":70})
    BTC_1D=sorted(rd_b,key=lambda x:int(x["time"])) if rd_b else list()
    rw_b=gbx("/openApi/swap/v3/quote/klines",{"symbol":"BTC-USDT","interval":"1w","limit":35})
    BTC_1W=sorted(rw_b,key=lambda x:int(x["time"])) if rw_b else list()
    cs=gbx("/openApi/swap/v2/quote/contracts")
    if not cs:err_t=ERR[-1].replace("<","&lt;").replace(">","&gt;") if ERR else "пустой ответ";tg(f"Не удалось получить список фьючерсов BingX.\n<code>{err_t}</code>");return
    tk=gbx("/openApi/swap/v2/quote/ticker");vm={t.get("symbol",""):(float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0)*float(t.get("lastPrice") or 0)) for t in (tk if isinstance(tk,list) else list())}
    syms=[c["symbol"] for c in cs if c.get("status")==1 and c.get("currency")=="USDT" and not any(c["symbol"].startswith(p) for p in ("NCCO","NCSK","NCSI","NCFX","NCET")) and (not vm or vm.get(c["symbol"],0)>=MIN_VOL)]
    res=[r for r in ThreadPoolExecutor(max_workers=6).map(check_ob,syms) if r]
    if not res:tg(f"Проверено {len(syms)} крипто-пар [1H+4H+1D+1W] (глобальная корр. BTC 1D/1W ±{MAX_BTC_CORR}, объём ≥300K). Подходящих сетапов сейчас нет.");return
    res.sort(key=lambda x:x["vol"],reverse=True)
    tg("\n".join([f"🎯 <b>[КРИПТА] Хаи 1D/1W + FVG 90% + OB [1H-1W] + Зеркалки</b> (автономны от BTC ±{MAX_BTC_CORR}, проверено {len(syms)} пар):\n"]+[f"• <b>{r['s']} [{r['tf']}]</b> — {r['st']}\n  {r['md']}\n  Зона: <code>{r['obl']}–{r['obh']}</code> | {r['tgt']} (цена: <code>{r['pr']}</code>)\n  {r['bt']}\n  {r['sc']}\n  {r['dp']}\n  {r['fr']}\n────────────────────" for r in res]))

if __name__=="__main__":main()
