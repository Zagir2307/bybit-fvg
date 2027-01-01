import os,re,time,json,urllib.request,urllib.parse
from concurrent.futures import ThreadPoolExecutor

BOT=os.environ["BOT_TOKEN"].strip().strip("<>")
if BOT.lower().startswith("bot"):BOT=BOT[3:].strip()
CID=os.environ["CHAT_ID"].strip().strip("<>")
REL=os.environ.get("RELAY_URL","").strip().rstrip("/")
MIN_VOL=350000.0
H="https://"
BX=H+"open-api."+"bingx"+".com"
BN=[H+f"fapi{i}."+"binance"+".com" for i in ("","1","2","3","4")]
BY=[H+"api."+"bybit"+".com",H+"api."+"bytick"+".com"]
OKX,BG,GT,TG=H+"www."+"okx"+".com",H+"api."+"bitget"+".com",H+"api."+"gateio"+".ws",H+"api."+"telegram"+".org"
fmt=lambda v:f"{v:.8g}"
ERR,BTC_4H=list(),list()
HDR={"User-Agent":"Mozilla/5.0","Accept":"application/json"}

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
    if not rt:return "",0.0
    fr,nxt,ex=min(rt);nw=time.time()*1000;nx=[max(0,int((t-nw)/60000)) for _,t,_ in rt if t>nw]
    ml=min(nx) if nx else (max(0,int((nxt-nw)/60000)) if nxt>0 else 0);ts=f" (через {ml} мин)" if nx or nxt>0 else ""
    if fr<=-0.15:return f"🚨 <b>Фандинг [{ex}] {round(fr,2)}%{ts} — толпа в шортах (риск добоя вверх)!</b>",fr
    if fr>=0.03:return f"✅ Фандинг [{ex}] +{round(fr,3)}%{ts}",fr
    return f"💰 Фандинг [{ex}] {round(fr,3)}%{ts}",fr
def pearson_corr(cs,bars_cnt):
    if len(BTC_4H)<bars_cnt or len(cs)<bars_cnt:return None
    bm={int(c["time"]):(float(c["close"])-float(c["open"]))/float(c["open"])*100 for c in BTC_4H[-bars_cnt:] if float(c["open"])>0}
    pr=[(bm[int(c["time"])],(float(c["close"])-float(c["open"]))/float(c["open"])*100) for c in cs[-bars_cnt:] if int(c["time"]) in bm and float(c["open"])>0]
    if len(pr)<max(20,bars_cnt//2):return None
    mx,my=sum(x for x,_ in pr)/len(pr),sum(y for _,y in pr)/len(pr)
    dx,dy=sum((x-mx)**2 for x,_ in pr),sum((y-my)**2 for _,y in pr)
    return sum((x-mx)*(y-my) for x,y in pr)/((dx*dy)**0.5) if dx>0 and dy>0 else 0.0

def check_btc_independence(cs):
    r30=pearson_corr(cs,180)
    r7=pearson_corr(cs,42)
    r_eff=r30 if r30 is not None else r7
    if r_eff is None:return False,None,""
    ok=(r30 is not None and r30<0.35) or (r7 is not None and r7<0.30)
    if not ok:return False,r_eff,""
    warn=""
    if len(BTC_4H)>=2:
        bo,bc=float(BTC_4H[-1]["open"]),float(BTC_4H[-1]["close"])
        if bo>0 and ((bc-bo)/bo)*100>=1.8:
            warn=f"\n  ⚠️ <b>ВНИМАНИЕ: BTC на импульсе вверх (+{round(((bc-bo)/bo)*100,1)}% на 4H) — риск сквиза выше!</b>"
    if r_eff<=-0.25:
        lbl=f"🔄 <b>Противоход BTC</b> (корр. 30д: <b>{round(r_eff,2)}</b> — растёт когда BTC падает){warn}"
    else:
        lbl=f"✅ <b>Живёт своей жизнью</b> (корр. BTC 30д: <b>{round(r_eff,2)}</b>){warn}"
    return True,r_eff,lbl

def cvd_analysis(cl):
    ks=cfm(BN,f"/fapi/v1/klines?symbol={cl}&interval=1h&limit=15")
    if not isinstance(ks,list) or len(ks)<10:return "neutral","📊 CVD (1H): нет данных Binance"
    bars,cvd=list(),0.0
    for k in ks:
        o,h,l,c=float(k[1]),float(k[2]),float(k[3]),float(k[4])
        qv,tb=float(k[7]),float(k[10])
        delta=2.0*tb-qv
        cvd+=delta
        bars.append({"o":o,"h":h,"l":l,"c":c,"v":qv,"d":delta,"cvd":cvd})
    rec,prev=bars[-6:],bars[-12:-6]
    max_h_rec,max_h_prev=max(b["h"] for b in rec),max(b["h"] for b in prev)
    max_cvd_rec,max_cvd_prev=max(b["cvd"] for b in rec),max(b["cvd"] for b in prev)
    avg_v=sum(b["v"] for b in bars[:-3])/max(1,len(bars[:-3]))
    last,prev_b=bars[-1],bars[-2]
    wick_top=max(last["h"]-max(last["o"],last["c"]),prev_b["h"]-max(prev_b["o"],prev_b["c"]))
    rng=max(1e-12,max(last["h"]-last["l"],prev_b["h"]-prev_b["l"]))
    # 1. Поглощение покупателей: CVD/объём вверх, но цена остановлена (хвост сверху или откат)
    if (last["d"]>avg_v*0.15 or prev_b["d"]>avg_v*0.15) and (wick_top/rng>=0.38 or last["c"]<prev_b["h"]*0.985):
        return "absorb","🧱 <b>CVD Поглощение:</b> покупки остановлены лимитками (тормоз!)"
    # 2. Продавцы в контроле / дивергенция: CVD падает
    if (max_h_rec>=max_h_prev*0.995 and max_cvd_rec<max_cvd_prev and last["d"]<=0) or (last["d"]<0 and prev_b["d"]<0):
        return "sellers","📉 <b>CVD Продавцы в контроле:</b> дельта падает (идёт разворот)"
    # 3. Опасный напор покупателей: CVD и зелёная свеча летят вверх без хвоста
    if last["c"]>last["o"] and last["d"]>avg_v*0.22 and (wick_top/rng)<0.25:
        return "danger","🚨 <b>CVD ОПАСНО:</b> агрессивные покупки толкают цену выше (не лезть!)"
    diff6=last["cvd"]-prev[-1]["cvd"]
    return "neutral",f"📊 CVD (6ч): {'+' if diff6>=0 else ''}${int(diff6):,} (спокойный подход)"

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
    cl,tot,wl,ac=sym.replace("-",""),0.0,list(),list()
    exs=("Binance","Bybit","OKX","Bitget","Gate","BingX")
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs={ex:pool.submit(asks_ex,ex,sym,cl) for ex in exs}
        for ex,fut in futs.items():
            a=fut.result()
            if not a:continue
            ac.append(ex);av=sum(u for _,u in a)/len(a);io=[(p,u) for p,u in a if ol*0.998<=p<=oh*1.015]
            if io:zs=sum(u for _,u in io);tot+=zs;wu,wp=max((u,p) for p,u in io);wl.append((wu,wp,wu/av if av>0 else 0,wu/zs if zs>0 else 0,ex))
    um,v1h=vol_1h(s1,cs4);exl="/".join(ac) or "нет связи"
    if not wl:return f"🧱 В зоне стен нет\n  {v1h}\n  🌐 Биржи: {exl}",0.0,False
    wl.sort(reverse=True);wu,wp,rt,sh,ex=next(iter(wl));em=round(tot/um,1) if um>0 else 0;wm=round(wu/um,1) if um>0 else 0
    et=f"~{em} мин — <b>БЕТОН</b>" if em>=5.0 else (f"~{em} мин" if em>0 else "н/д")
    wt=f" (~{wm} мин торгов — <b>{wall_sz(wm)}</b>)" if wm>0 else ""
    bx=[e for w_u,_,r_t,s_h,e in wl if w_u>=5000 and (r_t>=2.0 or s_h>=0.2)];el="+".join(bx) if len(bx)>1 else ex
    if wu>=5000 and (rt>=2.0 or sh>=0.2):
        time.sleep(15)
        rem_a=asks_ex(ex,sym,cl)
        rem=sum(u for p,u in rem_a if abs(p-wp)/wp<=0.0005)
        pct=min(100,int(rem/wu*100)) if rem_a else 0
        if rem>=wu*0.6:
            pf="🔥 <b>ДВОЙНАЯ СТЕНА" if len(bx)>1 else "🧱 <b>СТЕНА"
            return f"{pf} [{el}] ✅ 15с ({pct}% стоит)!</b>\n  📍 Цена стены: <code>{fmt(wp)}</code> | Размер: <b>${int(wu):,}</b>{wt}\n  🛡 Запас продаж: <b>${int(tot):,}</b> ({et}) | Перекос: <b>x{round(rt,1)}</b>\n  {v1h}\n  🌐 Биржи: {exl}",tot,True
        return f"⚠️ <b>СПУФ [{ex}] (сняли за 15с, осталось {pct}%)!</b>\n  📍 Была цена: <code>{fmt(wp)}</code> | Было: ${int(wu):,}\n  {v1h}\n  🌐 Биржи: {exl}",max(0.0,tot-wu),False
    return f"🧱 [{ex}] Макс @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b>{wt}\n  🛡 Запас продаж: <b>${int(tot):,}</b> ({et})\n  {v1h}\n  🌐 Биржи: {exl}",tot,False

def find_global_magnet_below(cs,pr,tf_name,min_gap_pct=1.5):
    if not cs or len(cs)<5 or pr<=0:return None
    cl=cs[:-1]
    best=None
    for j in range(len(cl)-3,0,-1):
        mag_bot=float(cl[j]["high"])
        mag_top=float(cl[j+2]["low"])
        gap=mag_top-mag_bot
        if mag_bot<=0 or gap<=0:continue
        if (gap/mag_bot)*100<min_gap_pct:continue
        # Магнит должен находиться строго ниже текущей цены
        if mag_top>=pr*0.97:continue
        # Проверяем, что ни одна последующая свеча не закрыла этот магнит на >=80%
        after=cl[j+3:]+[cs[-1]]
        min_l=min(float(c["low"]) for c in after)
        if min_l<=mag_bot+gap*0.20:continue
        drop_pct=round(((pr-mag_top)/pr)*100,1)
        best={"tf":tf_name,"bot":mag_bot,"top":mag_top,"drop":drop_pct}
        break
    return best

def has_global_downtrend(csw,csm,pr):
    # Проверяем на 1W (и 1M при наличии истории), что цена ниже ключевого свингового хая (нет слома глобального даунтренда вверх)
    if not csw or len(csw)<8:return False
    w_closed=csw[:-1]
    w_high=max(float(c["high"]) for c in w_closed[-24:])
    if pr>=w_high*0.995:return False
    if csm and len(csm)>=6:
        m_closed=csm[:-1]
        m_high=max(float(c["high"]) for c in m_closed[-12:])
        if pr>=m_high*0.995:return False
    return True

def find_local_target_fvg(cs,pr,lookback=120):
    # Ближайший нижний бычий FVG на 1H / 4H как первая цель фиксации (1-й тейк)
    if not cs or len(cs)<5:return None
    cl=cs[:-1]
    for j in range(len(cl)-3,max(0,len(cl)-lookback),-1):
        c1h,c3l=float(cl[j]["high"]),float(cl[j+2]["low"])
        gap=c3l-c1h
        if c1h>0 and gap>0 and (gap/c1h)*100>=0.25:
            min_l=min(float(c["low"]) for c in cl[j+3:]+[cs[-1]])
            if min_l>c1h+gap*0.25 and pr>c3l*0.995:
                return c1h,c3l
    return None

def find_unmitigated_bear_fvgs(cs,min_gap_pct=1.0,depth=150):
    # Ищем все нетронутые до текущего момента медвежьи FVG по чистой геометрии 3 свечей (без ATR и цвета)
    out=list()
    if not cs or len(cs)<5:return out
    start=max(1,len(cs)-depth)
    for i in range(len(cs)-3,start-1,-1):
        fvg_top=float(cs[i-1]["low"])
        fvg_bot=float(cs[i+1]["high"])
        gap=fvg_top-fvg_bot
        if fvg_bot<=0 or gap<=0:continue
        if (gap/fvg_bot)*100<min_gap_pct:continue
        # Проверяем, что закрытые свечи ДО текущей ещё не перекрыли этот FVG на >=85%
        after=cs[i+2:-1]
        if after and any(float(c["high"])>=fvg_bot+gap*0.85 for c in after):continue
        # Свеча Order Block прямо над FVG (любого цвета: зелёная, красная или доджи)
        ob_cand=max(range(max(0,i-2),i+1),key=lambda k:float(cs[k]["high"]))
        ob_low=float(cs[ob_cand]["low"])
        ob_high=float(cs[ob_cand]["high"])
        out.append({"idx":i,"bot":fvg_bot,"top":fvg_top,"gap":gap,"ob_low":ob_low,"ob_high":ob_high})
    return out

def find_nearest_swing_high(cs,ref_price,max_pct=15.0):
    # Ищем ближайший цельный неснятый свинговый хай выше зоны перекрытия (3-й этаж — крыша)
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

def check_fvg_trigger(cs,pr,hi,tf_name,min_gap_pct,depth):
    fvgs=find_unmitigated_bear_fvgs(cs,min_gap_pct,depth)
    if not fvgs:return None
    peak=max(pr,hi)
    for f in fvgs:
        fill_pct=((peak-f["bot"])/f["gap"])*100.0
        if fill_pct<85.0:continue
        max_ov=8.0 if tf_name in ("1D","1W") else 3.5
        max_dist=14.0 if tf_name in ("1D","1W") else 3.5
        swp=hi>f["top"]
        ov_pct=((hi-f["top"])/f["top"])*100.0 if swp else 0.0
        dist_pct=max(0.0,((f["top"]-pr)/f["top"])*100.0)
        if pr>f["top"]*(1.0+max_ov/100.0):continue
        if swp and ov_pct>max_ov:continue
        if dist_pct>max_dist:continue
        st=f"🔥 <b>СВИП верха FVG</b> <code>{fmt(f['top'])}</code> (<b>+{round(ov_pct,1)}%</b>)" if swp else f"🎯 <b>FVG перекрыт на {int(min(100,fill_pct))}%</b> (откат от верха <code>{fmt(f['top'])}</code>: <b>{round(dist_pct,2)}%</b>)"
        return {"tf":tf_name,"bot":f["bot"],"top":f["top"],"ob_low":f["ob_low"],"ob_high":f["ob_high"],"fill":round(min(100.0,fill_pct),1),"dist":round(dist_pct,2),"swp":swp,"st":st}
    return None

def build_three_floors(trig,csw,csd,cs4,pr):
    # Этаж 1: перекрытый FVG
    f1=f"1️⃣ <b>1-й этаж (FVG [{trig['tf']}] перекрыт):</b> <code>{fmt(trig['bot'])}–{fmt(trig['top'])}</code>"
    # Этаж 2: Order Block любого цвета сразу над FVG или ближайший нетронутый OB на 4H/1D выше
    ob2_hi=trig["ob_high"]
    ob2_lo=trig["ob_low"]
    for f in find_unmitigated_bear_fvgs(cs4,0.8,120)+find_unmitigated_bear_fvgs(csd,1.0,100):
        if trig["top"]*1.005<f["ob_high"]<=trig["top"]*1.10:
            if ob2_hi<=trig["top"]*1.005 or f["ob_high"]<ob2_hi:
                ob2_lo,ob2_hi=f["ob_low"],f["ob_high"]
    if ob2_hi>trig["top"]*1.002:
        p2=round(((ob2_hi-pr)/pr)*100,1)
        f2=f"2️⃣ <b>2-й этаж (OB любого цвета выше):</b> <code>{fmt(ob2_lo)}–{fmt(ob2_hi)}</code> (<b>+{p2}%</b> от цены)"
    else:
        f2=f"2️⃣ <b>2-й этаж (OB вплотную над FVG):</b> потолок <code>{fmt(ob2_hi)}</code>"
    # Этаж 3: Неснятый цельный хай (крыша) на 1D или 1W
    hw=find_nearest_swing_high(csw,max(trig["top"],ob2_hi),18.0)
    hd=find_nearest_swing_high(csd,max(trig["top"],ob2_hi),15.0)
    roof=min([x for x in (hw,hd) if x],default=None)
    if roof:
        p3=round(((roof-pr)/pr)*100,1)
        rtf="1W" if hw and roof==hw else "1D"
        f3=f"3️⃣ <b>3-й этаж (Крыша — цельный хай [{rtf}]):</b> <code>{fmt(roof)}</code> (<b>+{p3}%</b> — риск добоя)"
    else:
        f3="3️⃣ <b>3-й этаж (Крыша):</b> выше цельных хаёв рядом нет — путь вниз свободен"
    # Проверка: нет ли над 4H сигналом неперекрытого 1D или 1W FVG в пределах 8%
    warn_up=""
    if trig["tf"]=="4H":
        up_w=[f for f in find_unmitigated_bear_fvgs(csw,1.0,60) if trig["top"]*1.005<f["top"]<=trig["top"]*1.08]
        up_d=[f for f in find_unmitigated_bear_fvgs(csd,1.0,100) if trig["top"]*1.005<f["top"]<=trig["top"]*1.08]
        up_all=up_w+up_d
        if up_all:
            nxt=min(up_all,key=lambda x:x["top"])
            pu=round(((nxt["top"]-pr)/pr)*100,1)
            warn_up=f"\n  ⚠️ <b>ОПАСНО:</b> в <b>+{pu}%</b> выше висит неперекрытый старший FVG (<code>{fmt(nxt['bot'])}–{fmt(nxt['top'])}</code>)!"
    return f"{f1}\n  {f2}\n  {f3}{warn_up}",ob2_hi,bool(warn_up)


def make_verdict(cvd_state,has_wall,fr_val,has_warn_up):
    if has_warn_up:
        return "⚠️ <b>ВЕРДИКТ:</b> Над 4H висит старший FVG — высокий риск пробоя на следующий этаж!"
    if cvd_state=="danger":
        return "🚨 <b>ВЕРДИКТ:</b> Покупатели давят (CVD летит вверх) — <b>НЕ ЛЕЗТЬ</b>, ждём остановку!"
    if fr_val<=-0.15 and not has_wall:
        return "⚠️ <b>ВЕРДИКТ:</b> Сильный минус фандинг без стены — возможен добой на 3-й этаж (свип хая)!"
    if cvd_state in ("absorb","sellers") and has_wall:
        return "✅ <b>ВЕРДИКТ: ИДЕАЛЬНЫЙ ШОРТ</b> (стена в стакане + остановка/разворот по CVD)"
    if cvd_state in ("absorb","sellers"):
        return "✅ <b>ВЕРДИКТ: МОЖНО ШОРТИТЬ</b> (по CVD покупатели остановлены, забираем 1-й тейк)"
    if has_wall:
        return "🧱 <b>ВЕРДИКТ:</b> В зоне стоит стена — ждём красную 1H свечу и забираем откат"
    return "⏳ <b>ВЕРДИКТ:</b> Зона перекрыта, ждём подтверждение (остановку по CVD или 1H)"

def check_coin(sym):
    # 1. Загружаем 4H (200 свечей = >30 дней для честной корреляции с BTC и поиска 4H FVG)
    res4=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":200})
    if not res4 or len(res4)<45:return None
    cs4=sorted(res4,key=lambda x:int(x["time"]))
    ok_btc,r_btc,btc_lbl=check_btc_independence(cs4)
    if not ok_btc:return None
    pr=float(cs4[-1]["close"])
    if pr<=0:return None

    # 2. Загружаем 1W и 1M для проверки глобального даунтренда и глобального магнита снизу
    rw=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1w","limit":80})
    csw=sorted(rw,key=lambda x:int(x["time"])) if rw and len(rw)>=8 else list()
    rm=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1M","limit":36})
    csm=sorted(rm,key=lambda x:int(x["time"])) if rm and len(rm)>=4 else list()
    if not has_global_downtrend(csw,csm,pr):return None

    # Глобальный магнит снизу (неперекрытый бычий FVG на 1M или 1W после прошлого роста)
    mag_m=find_global_magnet_below(csm,pr,"1M",1.5) if csm else None
    mag_w=find_global_magnet_below(csw,pr,"1W",1.5) if csw else None
    mag=mag_m if mag_m else mag_w
    if not mag:return None

    # 3. Загружаем 1D и проверяем перекрытие медвежьих FVG (1W -> 1D -> 4H) без ATR
    rd=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1d","limit":150})
    csd=sorted(rd,key=lambda x:int(x["time"])) if rd and len(rd)>=8 else list()

    hi_w=max(float(csw[-1]["high"]),float(csw[-2]["high"])) if len(csw)>=2 else pr
    hi_d=max(float(csd[-1]["high"]),float(csd[-2]["high"])) if len(csd)>=2 else pr
    hi_4=max(float(cs4[-1]["high"]),float(cs4[-2]["high"]))

    trig_w=check_fvg_trigger(csw,pr,hi_w,"1W",1.0,60) if csw else None
    trig_d=check_fvg_trigger(csd,pr,hi_d,"1D",1.0,120) if csd else None
    trig_4=check_fvg_trigger(cs4,pr,hi_4,"4H",0.8,160)

    trig=trig_w if trig_w else (trig_d if trig_d else trig_4)
    if not trig:return None

    # 4. Строим 3 этажа (FVG -> OB любого цвета -> Цельный хай)
    floors_txt,ob2_hi,has_warn_up=build_three_floors(trig,csw,csd,cs4,pr)

    # 5. Ближайшая цель отката снизу (1H -> 4H бычий FVG для 1-го тейка)
    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":48})
    s1=sorted(r1,key=lambda x:int(x["time"])) if r1 and len(r1)>=10 else list()
    loc_tf,loc_fb=None,None
    for t_nm,t_cs,lb in (("1H",s1,45),("4H",cs4,120)):
        loc_fb=find_local_target_fvg(t_cs,pr,lb)
        if loc_fb:loc_tf=t_nm;break
    loc_txt=f"🎯 <b>1-й тейк (откат [{loc_tf} FVG]):</b> <code>{fmt(loc_fb[0])}–{fmt(loc_fb[1])}</code>" if loc_fb else "🎯 <b>1-й тейк:</b> ближайший локальный минимум"
    mag_txt=f"🧲 <b>Глобальный магнит [{mag['tf']}] снизу:</b> <code>{fmt(mag['bot'])}–{fmt(mag['top'])}</code> (потенциал <b>-{mag['drop']}%</b>)"

    # 6. Order Flow: стакан, Volume + CVD, фандинг и итоговый вердикт
    cl=sym.replace("-","")
    dp_txt,tot_vol,has_wall=depth_info(sym,trig["bot"],max(trig["top"],ob2_hi),pr,cs4,s1)
    cvd_state,cvd_txt=cvd_analysis(cl)
    fr_txt,fr_val=fund_tag(sym)
    verdict=make_verdict(cvd_state,has_wall,fr_val,has_warn_up)

    return {
        "s":disp_name(sym),
        "tf":trig["tf"],
        "st":trig["st"],
        "pr":fmt(pr),
        "floors":floors_txt,
        "loc":loc_txt,
        "mag":mag_txt,
        "btc":btc_lbl,
        "cvd":cvd_txt,
        "dp":dp_txt,
        "fr":fr_txt,
        "vd":verdict,
        "vol":tot_vol,
        "score":(100 if trig["tf"]=="1W" else (50 if trig["tf"]=="1D" else 10))+(30 if has_wall else 0)+(20 if cvd_state in ("absorb","sellers") else 0)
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
        tg(f"Проверено {len(syms)} крипто-пар (объём ≥350K). Подходящих перекрытий старших FVG с глобальным магнитом снизу сейчас нет.")
        return
    res.sort(key=lambda x:(x["score"],x["vol"]),reverse=True)
    header=f"🐻 <b>[КРИПТА] Перекрытие FVG [1W/1D/4H] + Глобальный магнит [1M/1W]</b> (проверено {len(syms)} пар):\n"
    cards=[
        f"• <b>{r['s']} [{r['tf']} FVG]</b> — {r['st']} (цена: <code>{r['pr']}</code>)\n"
        f"  {r['vd']}\n"
        f"  {r['floors']}\n"
        f"  {r['loc']}\n"
        f"  {r['mag']}\n"
        f"  {r['btc']}\n"
        f"  {r['cvd']}\n"
        f"  {r['dp']}\n"
        f"  {r['fr']}\n"
        f"────────────────────"
        for r in res
    ]
    tg("\n".join([header]+cards))

if __name__=="__main__":main()
