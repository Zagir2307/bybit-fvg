import os,re,time,json,urllib.request,urllib.parse
from concurrent.futures import ThreadPoolExecutor

BOT=os.environ["BOT_TOKEN"].strip().strip("<>")
if BOT.lower().startswith("bot"):BOT=BOT[3:].strip()
CID=os.environ["CHAT_ID"].strip().strip("<>")
REL=os.environ.get("RELAY_URL","").strip().rstrip("/")
MIN_VOL=300000.0
H="https://"
BX=H+"open-api."+"bingx"+".com"
BN=[H+"data-api."+"binance"+".vision",H+"api."+"binance"+".com"]
BY=[H+"api."+"bybit"+".com",H+"api."+"bytick"+".com"]
OKX,BG,GT,TG=H+"www."+"okx"+".com",H+"api."+"bitget"+".com",H+"api."+"gateio"+".ws",H+"api."+"telegram"+".org"
fmt=lambda v:f"{v:.8g}"
ERR,BTC_4H=list(),list()
BN_SYMS,BY_SYMS=set(),set()
HDR={"User-Agent":"Mozilla/5.0","Accept":"application/json"}

def disp_name(sym):return sym.replace("-","")

def fj(u,r=2):
    for i in range(r):
        try:
            with urllib.request.urlopen(urllib.request.Request(u,headers=HDR),timeout=8) as w:return json.loads(w.read().decode())
        except Exception as e:ERR.append(f"{u[:45]} -> {e}");time.sleep(0.25+i*0.3)

def cf(u):
    d=fj(f"{REL}?url={urllib.parse.quote(u,safe='')}",2) if REL else None
    return d if d else fj(u,2)

def cfm(hs,p):
    for h in hs:
        d=cf(f"{h}{p}")
        if (isinstance(d,list) and d) or (isinstance(d,dict) and (d.get("asks") or d.get("retCode")==0 or "lastFundingRate" in d or "symbols" in d)):return d

def gbx(p,pr=None):
    d=cf(f"{BX}{p}"+(f"?{urllib.parse.urlencode(pr)}" if pr else ""))
    return d["data"] if isinstance(d,dict) and d.get("code")==0 else None

def load_ex_symbols():
    global BN_SYMS,BY_SYMS
    bd=cfm(BN,"/api/v3/exchangeInfo")
    if isinstance(bd,dict) and isinstance(bd.get("symbols"),list):
        BN_SYMS={s["symbol"] for s in bd["symbols"] if s.get("status")=="TRADING"}
    by=cfm(BY,"/v5/market/instruments-info?category=linear")
    if isinstance(by,dict) and by.get("retCode")==0:
        BY_SYMS={s["symbol"] for s in by.get("result",{}).get("list",list()) if s.get("status")=="Trading"}

def res_sym(cl,ex_set):
    if not ex_set:return cl,1.0
    if cl in ex_set:return cl,1.0
    if f"1000{cl}" in ex_set:return f"1000{cl}",1000.0
    if f"10000{cl}" in ex_set:return f"10000{cl}",10000.0
    if cl.startswith("1000") and cl[4:] in ex_set:return cl[4:],0.001
    return cl,1.0
def pa(rows,m=1.0,div=1.0):
    out=list()
    for x in rows or list():
        if isinstance(x,dict):p,q=float(x["p"]),float(x["s"])
        else:it=iter(x);p,q=float(next(it)),float(next(it))
        if p>0 and q>0:out.append((p/div,p*q*m))
    return out

def book_ex(ex,sym,cl):
    if ex=="Binance":
        s,dv=res_sym(cl,BN_SYMS)
        d=cfm(BN,f"/api/v3/depth?symbol={s}&limit=500")
        return pa(d.get("asks") if isinstance(d,dict) else None,1.0,dv),pa(d.get("bids") if isinstance(d,dict) else None,1.0,dv)
    if ex=="Bybit":
        s,dv=res_sym(cl,BY_SYMS)
        d=cfm(BY,f"/v5/market/orderbook?category=linear&symbol={s}&limit=500")
        r=d.get("result",{}) if isinstance(d,dict) and d.get("retCode")==0 else {}
        return pa(r.get("a"),1.0,dv),pa(r.get("b"),1.0,dv)
    if ex=="OKX":
        d=cf(f"{OKX}/api/v5/market/books?instId={sym}-SWAP&sz=400")
        r=next(iter(d["data"]),{}) if isinstance(d,dict) and d.get("code")=="0" and d.get("data") else {}
        return pa(r.get("asks")),pa(r.get("bids"))
    if ex=="Bitget":
        d=cf(f"{BG}/api/v2/mix/market/merge-depth?productType=USDT-FUTURES&symbol={cl}&limit=150")
        r=d.get("data",{}) if isinstance(d,dict) and d.get("code")=="00000" else {}
        return pa(r.get("asks")),pa(r.get("bids"))
    if ex=="Gate":
        gs=sym.replace("-","_");c=cf(f"{GT}/api/v4/futures/usdt/contracts/{gs}")
        m=float(c.get("quanto_multiplier",1)) if isinstance(c,dict) and c.get("quanto_multiplier") else 1.0
        d=cf(f"{GT}/api/v4/futures/usdt/order_book?contract={gs}&limit=100")
        return (pa(d.get("asks"),m),pa(d.get("bids"),m)) if isinstance(d,dict) else (list(),list())
    d=gbx("/openApi/swap/v2/quote/depth",{"symbol":sym,"limit":100})
    return (pa(d.get("asks")),pa(d.get("bids"))) if isinstance(d,dict) else (list(),list())

def fund_tag(sym):
    cl,rt=sym.replace("-",""),list()
    s_by,_=res_sym(cl,BY_SYMS)
    by,bx=cfm(BY,f"/v5/market/tickers?category=linear&symbol={s_by}"),gbx("/openApi/swap/v2/quote/premiumIndex",{"symbol":sym})
    if isinstance(by,dict) and by.get("retCode")==0 and by.get("result",{}).get("list"):
        it=next(iter(by["result"]["list"]),{})
        if it.get("fundingRate"):rt.append((float(it["fundingRate"])*100,int(it.get("nextFundingTime") or 0),"Bybit"))
    if isinstance(bx,dict) and "lastFundingRate" in bx:rt.append((float(bx["lastFundingRate"])*100,int(bx.get("nextFundingTime") or 0),"BingX"))
    if not rt:return "",0.0
    fr,nxt,ex=min(rt);nw=time.time()*1000;nx=[max(0,int((t-nw)/60000)) for _,t,_ in rt if t>nw]
    ml=min(nx) if nx else (max(0,int((nxt-nw)/60000)) if nxt>0 else 0);ts=f" (через {ml} мин)" if nx or nxt>0 else ""
    if fr<=-0.15:return f"🚨 <b>Фандинг [{ex}] {round(fr,2)}%{ts} — толпа в шортах (риск сквиза)!</b>",fr
    if fr>=0.03:return f"✅ Фандинг [{ex}] +{round(fr,3)}%{ts}",fr
    return f"💰 Фандинг [{ex}] {round(fr,3)}%{ts}",fr

def pearson_corr(cs,bars_cnt):
    if len(BTC_4H)<bars_cnt or len(cs)<bars_cnt:return None
    bm={int(c["time"]):(float(c["close"])-float(c["open"]))/float(c["open"])*100 for c in BTC_4H[-bars_cnt:] if float(c["open"])>0}
    pr=[(bm[int(c["time"])],(float(c["close"])-float(c["open"]))/float(c["open"])*100) for c in cs[-bars_cnt:] if int(c["time"]) in bm and float(c["open"])>0]
    if len(pr)<max(15,bars_cnt//2):return None
    mx,my=sum(x for x,_ in pr)/len(pr),sum(y for _,y in pr)/len(pr)
    dx,dy=sum((x-mx)**2 for x,_ in pr),sum((y-my)**2 for _,y in pr)
    return sum((x-mx)*(y-my) for x,y in pr)/((dx*dy)**0.5) if dx>0 and dy>0 else 0.0

def check_btc_independence(cs):
    r30=pearson_corr(cs,180)
    r7=pearson_corr(cs,42)
    r_eff=r30 if r30 is not None else r7
    if r_eff is None:return False,None,"",False
    ok=-0.25<r_eff<0.35
    if not ok:return False,r_eff,"",False
    warn,btc_pump="",False
    if len(BTC_4H)>=2:
        bo,bc=float(BTC_4H[-1]["open"]),float(BTC_4H[-1]["close"])
        if bo>0 and ((bc-bo)/bo)*100>=1.8:
            btc_pump=True
            warn=f"\n  ⚠️ <b>BTC летит вверх (+{round(((bc-bo)/bo)*100,1)}% на 4H) — риск сквиза!</b>"
    lbl=f"✅ <b>Живёт своей жизнью</b> (корр. BTC: <b>{round(r_eff,2)}</b>){warn}"
    return True,r_eff,lbl,btc_pump

def calc_poc(bars,bins=24):
    if not bars or len(bars)<5:return None
    lo=min(b["l"] for b in bars)
    hi=max(b["h"] for b in bars)
    if hi<=lo:return None
    step=(hi-lo)/bins
    vol_bins=[0.0]*bins
    for b in bars:
        mid=(b["h"]+b["l"]+b["c"])/3.0
        idx=min(bins-1,max(0,int((mid-lo)/step)))
        vol_bins[idx]+=b["v"]
    best_idx=max(range(bins),key=lambda i:vol_bins[i])
    return lo+(best_idx+0.5)*step
def cvd_analysis(sym,cl,s1):
    s_bn,_=res_sym(cl,BN_SYMS)
    ks=cfm(BN,f"/api/v3/klines?symbol={s_bn}&interval=1h&limit=24")
    bars,cvd,src=list(),0.0,"Binance"
    if isinstance(ks,list) and len(ks)>=12:
        for k in ks:
            o,h,l,c=float(k[1]),float(k[2]),float(k[3]),float(k[4])
            qv,tb=float(k[7]),float(k[10])
            delta=2.0*tb-qv
            cvd+=delta
            bars.append({"o":o,"h":h,"l":l,"c":c,"v":qv,"d":delta,"cvd":cvd})
    else:
        s_by,_=res_sym(cl,BY_SYMS)
        byd=cfm(BY,f"/v5/market/kline?category=linear&symbol={s_by}&interval=60&limit=24")
        brows=list(reversed(byd.get("result",{}).get("list",list()))) if isinstance(byd,dict) and byd.get("retCode")==0 else list()
        if len(brows)>=12:
            src="Bybit"
            for k in brows:
                o,h,l,c=float(k[1]),float(k[2]),float(k[3]),float(k[4])
                qv=float(k[6]) if len(k)>6 and float(k[6])>0 else float(k[5])*c
                rng_k=max(1e-12,h-l)
                delta=qv*((c-o)/rng_k)*0.6
                cvd+=delta
                bars.append({"o":o,"h":h,"l":l,"c":c,"v":qv,"d":delta,"cvd":cvd})
        else:
            okd=cf(f"{OKX}/api/v5/market/candles?instId={sym}-SWAP&bar=1H&limit=24")
            rows=list(reversed(okd["data"])) if isinstance(okd,dict) and okd.get("code")=="0" and len(okd.get("data",list()))>=12 else list()
            if rows:
                src="OKX"
                for k in rows:
                    o,h,l,c=float(k[1]),float(k[2]),float(k[3]),float(k[4])
                    qv=float(k[7]) if len(k)>7 and float(k[7])>0 else float(k[5])*c
                    rng_k=max(1e-12,h-l)
                    delta=qv*((c-o)/rng_k)*0.6
                    cvd+=delta
                    bars.append({"o":o,"h":h,"l":l,"c":c,"v":qv,"d":delta,"cvd":cvd})
            elif s1 and len(s1)>=12:
                src="BingX"
                for k in s1[-24:]:
                    o,h,l,c=float(k["open"]),float(k["high"]),float(k["low"]),float(k["close"])
                    qv=float(k.get("quoteVolume") or 0) or float(k.get("volume") or 0)*c
                    rng_k=max(1e-12,h-l)
                    delta=qv*((c-o)/rng_k)*0.6
                    cvd+=delta
                    bars.append({"o":o,"h":h,"l":l,"c":c,"v":qv,"d":delta,"cvd":cvd})
    if len(bars)<12:
        return "neutral","⚪ <b>CVD / Профиль: ТИШИНА</b> (нет данных для расчёта)"

    poc=calc_poc(bars,24)
    pr_cur=bars[-1]["c"]
    poc_str=""
    if poc and poc>0:
        dist_poc=round(((pr_cur-poc)/poc)*100,1)
        if pr_cur>poc:
            poc_str=f"\n  📊 <b>POC (24H профиль):</b> <code>{fmt(poc)}</code> (цена <b>+{dist_poc}%</b> выше POC)"
        else:
            poc_str=f"\n  📊 <b>POC (24H профиль):</b> <code>{fmt(poc)}</code> (цена <b>{dist_poc}%</b> под POC — сопротивление)"

    rec,prev=bars[-6:],bars[-12:-6]
    max_h_rec,max_h_prev=max(b["h"] for b in rec),max(b["h"] for b in prev)
    max_cvd_rec,max_cvd_prev=max(b["cvd"] for b in rec),max(b["cvd"] for b in prev)
    avg_v=sum(b["v"] for b in bars[:-3])/max(1,len(bars[:-3]))
    last,prev_b=bars[-1],bars[-2]
    wick_top=max(last["h"]-max(last["o"],last["c"]),prev_b["h"]-max(prev_b["o"],prev_b["c"]))
    rng=max(1e-12,max(last["h"]-last["l"],prev_b["h"]-prev_b["l"]))

    if last["c"]<last["o"] and last["v"]<avg_v*0.85 and last["cvd"]>prev[-1]["cvd"]:
        return "danger",f"🔴 <b>CVD [{src}]: ЛОЖНЫЙ ОТКАТ (НЕ ШОРТИТЬ!)</b> — объём сохнет, CVD растёт (нет реальных продавцов){poc_str}"
    if (max_h_rec>=max_h_prev*0.995 and max_cvd_rec<=max_cvd_prev and last["d"]<=0) or (last["d"]<0 and prev_b["d"]<0):
        low_vol_tag=" на слабом объёме" if last["v"]<avg_v else ""
        return "sellers",f"🟢 <b>CVD [{src}]: НЕТ РЕАЛЬНЫХ ПОКУПАТЕЛЕЙ{low_vol_tag}</b> — цена выше, но CVD падает/плоский (можно шортить){poc_str}"
    if (last["d"]>avg_v*0.15 or prev_b["d"]>avg_v*0.15) and (wick_top/rng>=0.38 or last["c"]<prev_b["h"]*0.985):
        return "absorb",f"🟡 <b>CVD [{src}]: ПОКУПАТЕЛИ УПЁРЛИСЬ</b> — поглощение лимитками (ждём красную свечу и шортим){poc_str}"
    if last["c"]>last["o"] and last["d"]>avg_v*0.22 and (wick_top/rng)<0.25:
        return "danger",f"🔴 <b>CVD [{src}]: АГРЕССИВНЫЕ ПОКУПКИ (НЕ ШОРТИТЬ!)</b> — реальные покупатели толкают вверх{poc_str}"
    return "neutral",f"⚪ <b>CVD [{src}]: ТИШИНА</b> — явного перекоса нет, ждём реакцию{poc_str}"

def vol_1h(s1,cs4):
    qv=lambda c:float(c.get("quoteVolume",0)) or float(c.get("volume",0))*float(c["close"])
    if not s1 or len(s1)<6:return qv(cs4[-2])/240.0,"📊 1H объём: нет данных"
    cl=s1[:-1];base=cl[:-3] if len(cl)>=6 else cl[:-1]
    ab=max(1.0,sum(qv(c) for c in base)/len(base) if base else 1.0);rec3=cl[-3:];ar=sum(qv(c) for c in rec3)/len(rec3)
    cp=qv(s1[-1])*(60.0/max(5,int((time.time()%3600)/60)))
    cur_bull=float(s1[-1]["close"])>=float(s1[-1]["open"])
    prev_bull=float(cl[-1]["close"])>=float(cl[-1]["open"])
    bv=[qv(c) for c in [cl[-1],s1[-1]] if float(c["close"])>float(c["open"])]
    mb=max(bv)/ab if bv else 0.0;rt=round(max(cp,mb*ab)/ab,2);um=max(ar,ab)/60.0
    if not cur_bull and not prev_bull:return um,"📉 1H объём — покупатели выдохлись (идёт откат)"
    if cur_bull and (rt>=1.8 or mb>=2.0):return um,f"🚨 <b>1H объём x{rt} — высокий напор покупателей</b>"
    return um,f"🛡 1H объём x{rt} — напор умеренный"
def wall_sz(m):return "ОГРОМНАЯ" if m>=10 else ("КРУПНАЯ" if m>=3 else ("СРЕДНЯЯ" if m>=1 else "МЕЛКАЯ"))

def depth_info(sym,ol,oh,pr,cs4,s1):
    cl,tot,tot_bids,wl,bl,ac=sym.replace("-",""),0.0,0.0,list(),list(),list()
    exs=("Binance","Bybit","OKX","Bitget","Gate","BingX")
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs={ex:pool.submit(book_ex,ex,sym,cl) for ex in exs}
        for ex,fut in futs.items():
            a,b=fut.result()
            if not a and not b:continue
            ac.append(ex)
            if a:
                av=sum(u for _,u in a)/len(a)
                io=[(p,u) for p,u in a if ol*0.998<=p<=oh*1.015]
                if io:
                    zs=sum(u for _,u in io);tot+=zs
                    wu,wp=max((u,p) for p,u in io)
                    wl.append((wu,wp,wu/av if av>0 else 0,wu/zs if zs>0 else 0,ex))
            if b:
                bi=[(p,u) for p,u in b if pr*0.97<=p<=pr*1.001]
                if bi:
                    bs=sum(u for _,u in bi);tot_bids+=bs
                    bu,bp=max((u,p) for p,u in bi)
                    bl.append((bu,bp,ex))

    um,v1h=vol_1h(s1,cs4);exl="/".join(ac) or "нет связи"
    bid_line=""
    if bl:
        bl.sort(reverse=True);bu,bp,bex=next(iter(bl))
        if tot_bids>tot*1.3 and bu>=5000:
            bid_line=f"\n  ⚠️ <b>Лимитки на покупку [{bex}]:</b> <b>${int(bu):,}</b> @ <code>{fmt(bp)}</code> (всего снизу <b>${int(tot_bids):,}</b> — подпирают вверх!)"
        else:
            bid_line=f"\n  🟢 <b>Лимитки на покупку снизу:</b> <b>${int(tot_bids):,}</b> (путь вниз свободен)"
    else:
        bid_line="\n  🟢 <b>Лимитки на покупку снизу:</b> пусто (путь вниз свободен)"

    if not wl:return f"🧱 В зоне стен на продажу нет{bid_line}\n  {v1h}\n  🌐 Биржи: {exl}",0.0,False
    wl.sort(reverse=True);wu,wp,rt,sh,ex=next(iter(wl));em=round(tot/um,1) if um>0 else 0;wm=round(wu/um,1) if um>0 else 0
    et=f"~{em} мин — <b>БЕТОН</b>" if em>=5.0 else (f"~{em} мин" if em>0 else "н/д")
    wt=f" (~{wm} мин торгов — <b>{wall_sz(wm)}</b>)" if wm>0 else ""
    bx=[e for w_u,_,r_t,s_h,e in wl if w_u>=5000 and (r_t>=2.0 or s_h>=0.2)];el="+".join(bx) if len(bx)>1 else ex
    if wu>=5000 and (rt>=2.0 or sh>=0.2):
        time.sleep(15)
        rem_a,_=book_ex(ex,sym,cl)
        rem=sum(u for p,u in rem_a if abs(p-wp)/wp<=0.0005)
        pct=min(100,int(rem/wu*100)) if rem_a else 0
        if rem>=wu*0.6:
            pf="🔥 <b>ДВОЙНАЯ СТЕНА" if len(bx)>1 else "🧱 <b>СТЕНА"
            return f"{pf} [{el}] ✅ 15с ({pct}% стоит)!</b>\n  📍 Цена стены: <code>{fmt(wp)}</code> | Размер: <b>${int(wu):,}</b>{wt}\n  🛡 Запас продаж: <b>${int(tot):,}</b> ({et}) | Перекос: <b>x{round(rt,1)}</b>{bid_line}\n  {v1h}\n  🌐 Биржи: {exl}",tot,True
        return f"⚠️ <b>СПУФ [{ex}] (сняли за 15с, осталось {pct}%)!</b>\n  📍 Была цена: <code>{fmt(wp)}</code> | Было: ${int(wu):,}{bid_line}\n  {v1h}\n  🌐 Биржи: {exl}",max(0.0,tot-wu),False
    return f"🧱 [{ex}] Макс продажа @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b>{wt}\n  🛡 Запас продаж: <b>${int(tot):,}</b> ({et}){bid_line}\n  {v1h}\n  🌐 Биржи: {exl}",tot,False

def find_unmitigated_bear_fvgs(cs,min_gap_pct=0.05,depth=180):
    out=list()
    if not cs or len(cs)<4:return out
    hist=cs[:-1]
    start=max(1,len(hist)-depth)
    for i in range(len(hist)-2,start-1,-1):
        if float(hist[i]["close"])>=float(hist[i]["open"]):continue
        fvg_top=float(hist[i-1]["low"])
        fvg_bot=float(hist[i+1]["high"])
        gap=fvg_top-fvg_bot
        if fvg_bot<=0 or gap<=0:continue
        if (gap/fvg_bot)*100.0<min_gap_pct:continue
        after=hist[i+2:]
        if after and any(float(c["high"])>=fvg_bot+gap*0.85 for c in after):continue
        ob_cand=max(range(max(0,i-2),i+1),key=lambda k:float(hist[k]["high"]))
        ob_low=float(hist[ob_cand]["low"])
        ob_high=float(hist[ob_cand]["high"])
        out.append({"idx":i,"bot":fvg_bot,"top":fvg_top,"gap":gap,"ob_low":ob_low,"ob_high":ob_high})
    return out

def find_nearest_swing_high(cs,ref_price,max_pct=35.0):
    if not cs or len(cs)<5:return None
    cl=cs[:-1]
    cands=list()
    for idx in range(1,len(cl)-1):
        h=float(cl[idx]["high"])
        if ref_price*1.003<h<=ref_price*(1.0+max_pct/100.0):
            if h>=max(float(cl[idx-1]["high"]),float(cl[idx+1]["high"])):
                if not any(float(c["high"])>=h*0.999 for c in cl[idx+1:]):
                    cands.append(h)
    return min(cands) if cands else None
def build_structure_and_stage(csm,csw,csd,pr):
    for tf_name,cs,depth in (("1M",csm,36),("1W",csw,80),("1D",csd,180)):
        if not cs or len(cs)<4:continue
        cur_high=float(cs[-1]["high"])
        peak=max(pr,cur_high)

        cands=find_unmitigated_bear_fvgs(cs,0.05,depth)
        for f in cands:
            f1_lo,f1_hi=f["bot"],f["top"]
            gap=max(1e-12,f1_hi-f1_lo)

            fill_1=((peak-f1_lo)/gap)*100.0
            if fill_1<85.0 or peak>f1_hi*1.035 or pr>f1_hi*1.035:
                continue

            if peak>f1_hi:
                stage=f"📍 <b>СЕЙЧАС: 1-й этаж [{tf_name} FVG]</b> (свип верха <b>+{round(((peak-f1_hi)/f1_hi)*100,1)}%</b>)"
            else:
                stage=f"📍 <b>СЕЙЧАС: 1-й этаж [{tf_name} FVG]</b> (перекрыт на <b>{int(min(100,fill_1))}%</b>)"
            zone_lo,zone_hi=f1_lo,f1_hi

            f2_lo=max(f1_hi,f["ob_low"])
            f2_hi=f["ob_high"]
            for up_f in find_unmitigated_bear_fvgs(csd,0.05,120)+find_unmitigated_bear_fvgs(csw,0.05,80):
                if up_f["ob_high"]>f1_hi*1.004:
                    cand_lo=max(f1_hi,up_f["ob_low"])
                    cand_hi=up_f["ob_high"]
                    if cand_hi>cand_lo*1.002 and (f2_hi<=f1_hi*1.002 or cand_hi<f2_hi):
                        f2_lo,f2_hi=cand_lo,cand_hi
            has_f2=f2_hi>f2_lo*1.002
            top_2=f2_hi if has_f2 else f1_hi

            hm=find_nearest_swing_high(csm,top_2,35.0)
            hw=find_nearest_swing_high(csw,top_2,30.0)
            hd=find_nearest_swing_high(csd,top_2,25.0)
            f3_hi=min([x for x in (hm,hw,hd) if x],default=None)
            rtf="1M" if (hm and f3_hi==hm) else ("1W" if (hw and f3_hi==hw) else "1D")

            l1=f"1️⃣ <b>1-й этаж (FVG [{tf_name}]):</b> <code>{fmt(f1_lo)}–{fmt(f1_hi)}</code>"
            if has_f2:
                p2=round(((f2_hi-pr)/pr)*100,1)
                t2=f" (<b>+{p2}%</b>)" if f2_hi>pr else " (цена у верха)"
                l2=f"2️⃣ <b>2-й этаж (OB выше):</b> <code>{fmt(f2_lo)}–{fmt(f2_hi)}</code>{t2}"
            else:
                l2=f"2️⃣ <b>2-й этаж (OB):</b> вплотную над 1-м этажом (<code>{fmt(f1_hi)}</code>)"
            if f3_hi:
                p3=round(((f3_hi-pr)/pr)*100,1)
                t3=f" (<b>+{p3}%</b> — риск добоя)" if f3_hi>pr else " (свип крыши!)"
                l3=f"3️⃣ <b>3-й этаж (Крыша [{rtf}]):</b> <code>{fmt(f3_hi)}</code>{t3}"
            else:
                l3="3️⃣ <b>3-й этаж (Крыша):</b> выше цельных хаёв рядом нет"

            warn_up=""
            if tf_name=="1D":
                up_all=[u for u in (find_unmitigated_bear_fvgs(csm,0.05,36)+find_unmitigated_bear_fvgs(csw,0.05,80)) if u["bot"]>f1_hi*1.005 and u["top"]<=pr*1.15]
                if up_all:
                    nxt=min(up_all,key=lambda x:x["bot"])
                    pu=round(((nxt["top"]-pr)/pr)*100,1)
                    warn_up=f"\n  ⚠️ <b>Старший FVG выше:</b> <code>{fmt(nxt['bot'])}–{fmt(nxt['top'])}</code> (<b>+{pu}%</b>)"

            return {
                "tf":tf_name,
                "stage":stage,
                "floors":f"{l1}\n  {l2}\n  {l3}{warn_up}",
                "zone_lo":zone_lo,
                "zone_hi":zone_hi,
                "has_warn_up":bool(warn_up)
            }
    return None

def evaluate_reliability(cvd_state,has_wall,fr_val,btc_pump,has_warn_up):
    lock1=bool(has_wall)
    lock2=cvd_state in ("sellers","absorb")
    lock3=(fr_val>-0.15) and (not btc_pump)

    locks=int(lock1)+int(lock2)+int(lock3)
    l1_s="✅" if lock1 else "❌"
    l2_s="✅" if lock2 else "❌"
    l3_s="✅" if lock3 else "❌"
    locks_line=f"🔐 <b>Замки:</b> Стена {l1_s} | CVD {l2_s} | Фон/BTC {l3_s}"

    if cvd_state=="danger":
        return 0,f"🚫 <b>НАДЁЖНОСТЬ 0/3 (ОПАСНО — НЕ ШОРТИТЬ!):</b> крупные игроки покупают, цена пойдёт выше\n  {locks_line}"
    if locks==3:
        return 3,f"🛡️ <b>НАДЁЖНОСТЬ 3/3 (МАКСИМУМ):</b> все условия совпали — <b>можно уверенно шортить</b>\n  {locks_line}"
    if locks==2:
        hint="ждём красную 1H свечу" if lock1 and not lock2 else ("нет крупной стены — аккуратно" if not lock1 else "следим за фандингом/BTC")
        return 2,f"⚖️ <b>НАДЁЖНОСТЬ 2/3 (СРЕДНЯЯ):</b> {hint}\n  {locks_line}"
    extra=" (выше висит старший FVG)" if has_warn_up else ""
    return locks,f"🚫 <b>НАДЁЖНОСТЬ {locks}/3 (СЛАБО — ЖДЁМ):</b> не хватает подтверждений для шорта{extra}\n  {locks_line}"

def check_coin(sym):
    res4=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":200})
    if not res4 or len(res4)<10:return None
    cs4=sorted(res4,key=lambda x:int(x["time"]))
    ok_btc,r_btc,btc_lbl,btc_pump=check_btc_independence(cs4)
    if not ok_btc:return None
    pr=float(cs4[-1]["close"])
    if pr<=0:return None

    rm=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1M","limit":36})
    csm=sorted(rm,key=lambda x:int(x["time"])) if rm and len(rm)>=3 else list()
    rw=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1w","limit":80})
    csw=sorted(rw,key=lambda x:int(x["time"])) if rw and len(rw)>=3 else list()
    rd=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1d","limit":180})
    csd=sorted(rd,key=lambda x:int(x["time"])) if rd and len(rd)>=3 else list()

    st_info=build_structure_and_stage(csm,csw,csd,pr)
    if not st_info:return None

    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":48})
    s1=sorted(r1,key=lambda x:int(x["time"])) if r1 and len(r1)>=10 else list()
    cl=sym.replace("-","")
    dp_txt,tot_vol,has_wall=depth_info(sym,st_info["zone_lo"],st_info["zone_hi"],pr,cs4,s1)
    cvd_state,cvd_txt=cvd_analysis(sym,cl,s1)
    fr_txt,fr_val=fund_tag(sym)
    locks,rel_txt=evaluate_reliability(cvd_state,has_wall,fr_val,btc_pump,st_info["has_warn_up"])

    tf_w=30 if st_info["tf"]=="1M" else (20 if st_info["tf"]=="1W" else 10)
    return {
        "s":disp_name(sym),
        "tf":st_info["tf"],
        "stage":st_info["stage"],
        "pr":fmt(pr),
        "rel":rel_txt,
        "floors":st_info["floors"],
        "btc":btc_lbl,
        "cvd":cvd_txt,
        "dp":dp_txt,
        "fr":fr_txt,
        "vol":tot_vol,
        "score":locks*100+tf_w
    }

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
    global BTC_4H
    ERR.clear()
    load_ex_symbols()
    bn_st="✅" if BN_SYMS else "❌"
    by_st="✅" if BY_SYMS else "❌"
    rel_st="ВКЛ" if REL else "ВЫКЛ"
    err_hint=f"\n⚠️ Причина: <code>{ERR[0][:80]}</code>" if (not BN_SYMS or not BY_SYMS) and ERR else ""
    conn_line=f"🌐 Связь: Binance {bn_st} | Bybit {by_st} | Relay: {rel_st}{err_hint}"

    rb=gbx("/openApi/swap/v3/quote/klines",{"symbol":"BTC-USDT","interval":"4h","limit":200})
    BTC_4H=sorted(rb,key=lambda x:int(x["time"])) if rb else list()
    cs=gbx("/openApi/swap/v2/quote/contracts")
    if not cs:
        err_t=ERR[-1].replace("<","&lt;").replace(">","&gt;") if ERR else "пустой ответ"
        tg(f"Не удалось получить список фьючерсов BingX.\n<code>{err_t}</code>")
        return
    tk=gbx("/openApi/swap/v2/quote/ticker")
    vm={t.get("symbol",""):(float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0)*float(t.get("lastPrice") or 0)) for t in (tk if isinstance(tk,list) else list())}
    syms=[c["symbol"] for c in cs if c.get("status")==1 and c.get("currency")=="USDT" and not any(c["symbol"].startswith(p) for p in ("NCCO","NCSK","NCSI","NCFX","NCET")) and (not vm or vm.get(c["symbol"],0)>=MIN_VOL)]
    res=[r for r in ThreadPoolExecutor(max_workers=6).map(check_coin,syms) if r]
    if not res:
        tg(f"Проверено {len(syms)} крипто-пар (объём ≥300K).\n{conn_line}\nПодходящих монет на этажах [1M/1W/1D] сейчас нет.")
        return
    res.sort(key=lambda x:(x["score"],x["vol"]),reverse=True)
    header=f"🐻 <b>[КРИПТА] Подход к этажам [1M/1W/1D]</b> (проверено {len(syms)} пар):\n{conn_line}\n"
    cards=[
        f"• <b>{r['s']}</b> (цена: <code>{r['pr']}</code>)\n"
        f"  {r['stage']}\n"
        f"  {r['rel']}\n"
        f"  {r['floors']}\n"
        f"  {r['btc']}\n"
        f"  {r['cvd']}\n"
        f"  {r['dp']}\n"
        f"  {r['fr']}\n"
        f"────────────────────"
        for r in res
    ]
    tg("\n".join([header]+cards))

if __name__=="__main__":main()
