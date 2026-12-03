import os,time,json,urllib.request,urllib.parse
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
ERR,BTC_4H=[],[]
HDR={"User-Agent":"Mozilla/5.0","Accept":"application/json"}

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
    out=[]
    for x in rows or []:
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
    cl,rt=sym.replace("-",""),[]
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
    if r>=0.65:return "⚠️ <b>Ходит 1в1 за BTC</b> (опасно при росте BTC)"
    if r>=0.35:return "⚡ <b>Средне зависит от BTC</b>"
    return "✅ <b>Живёт своей жизнью</b> (слабая связь с BTC)"

def vol_1h(s1,cs4):
    qv=lambda c:float(c.get("quoteVolume",0)) or float(c.get("volume",0))*float(c["close"])
    if not s1 or len(s1)<6:return qv(cs4[-2])/240.0,"📊 1H объём: нет данных"
    cl=s1[:-1];base=cl[:-3] if len(cl)>=6 else cl[:-1]
    ab=max(1.0,sum(qv(c) for c in base)/len(base) if base else 1.0);rec3=cl[-3:];ar=sum(qv(c) for c in rec3)/len(rec3)
    cp=qv(s1[-1])*(60.0/max(5,int((time.time()%3600)/60)))
    bv=[qv(c) for c in rec3+[s1[-1]] if float(c["close"])>float(c["open"])]
    mb=max(bv)/ab if bv else 0.0;rt=round(max(ar,cp,mb*ab)/ab,2);um=max(ar,ab)/60.0
    if rt>=1.8 or mb>=2.0:return um,f"🚨 <b>1H объём x{rt} — ВЫСОКИЙ РИСК ПРОБОЯ OB!</b>"
    if rt>=1.25:return um,f"⚡ 1H объём x{rt} — напор покупателей повышен"
    return um,f"🛡 1H объём x{rt} — напор слабый (покупатель выдыхается)"

def wall_sz(m):return "ОГРОМНАЯ" if m>=10 else ("КРУПНАЯ" if m>=3 else ("СРЕДНЯЯ" if m>=1 else "МЕЛКАЯ"))

def depth_info(sym,ol,oh,pr,cs4,s1):
    cl,tot,wl,ac=sym.replace("-",""),0.0,[],[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs={ex:pool.submit(asks_ex,ex,sym,cl) for ex in ("Binance","Bybit","OKX","Bitget","Gate","BingX")}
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
        time.sleep(10);rem=sum(u for p,u in asks_ex(ex,sym,cl) if abs(p-wp)/wp<=0.002);pct=int(rem/wu*100)
        if rem>=wu*0.6:
            td=cfm(BN,f"/fapi/v1/aggTrades?symbol={cl}&limit=200") if abs(wp-pr)/pr<=0.005 else None
            bv=sum(float(t["p"])*float(t["q"]) for t in td if not t.get("m") and abs(float(t["p"])-wp)/wp<=0.002) if isinstance(td,list) else 0
            tr=f" + 🔥 лента: <b>${int(bv):,}</b> в стену!" if bv>=5000 else "";pf="🔥 <b>ДВОЙНАЯ СТЕНА" if len(bx)>1 else "🧱 <b>СТЕНА"
            return f"{pf} [{el}] ✅ ({pct}% стоит)!</b>\n  📍 Цена стены: <code>{fmt(wp)}</code> | Размер: <b>${int(wu):,}</b>{wt}{tr}\n  🛡 Ликвидность в OB: <b>${int(tot):,}</b> ({et})\n  {v1h}\n  🌐 Биржи: {exl}",tot
        return f"⚠️ <b>СПУФ [{ex}] (сняли, осталось {pct}%)!</b>\n  📍 Была: <code>{fmt(wp)}</code> (${int(wu):,})\n  {v1h}\n  🌐 Биржи: {exl}",max(0.0,tot-wu)
    return f"🧱 [{ex}] Макс @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b>{wt}\n  🛡 Ликвидность в OB: <b>${int(tot):,}</b> ({et})\n  {v1h}\n  🌐 Биржи: {exl}",tot
def fvg_b(cs,pr):
    cl=cs[:-1]
    for j in range(len(cl)-3,max(0,len(cl)-18),-1):
        c1h,c3l=float(cl[j]["high"]),float(cl[j+2]["low"])
        if c3l>c1h and ((c3l-c1h)/c1h)*100>=0.3 and min(float(c["low"]) for c in cl[j+3:]+[cs[-1]])>c1h+(c3l-c1h)*0.5 and pr>c3l*0.995:return fmt(c1h),fmt(c3l)

def b_fvgs(ks,pr):
    gs=[]
    for j in range(2,len(ks)-1):
        c1l,c3h=float(ks[j-2]["low"]),float(ks[j]["high"])
        if c1l>c3h:
            mx=max(float(c["high"]) for c in ks[j+1:-1]) if j+1<len(ks)-1 else 0.0
            if mx<c1l and c1l>=pr*0.992:gs.append((max(c3h,mx),c1l))
    return gs

def has_mir(ks,lo,hi):
    tl=(hi-lo)*0.25+hi*0.005
    return any((lo-tl)<=v<=(hi+tl) for c in ks[2:-3] for v in (float(c["open"]),float(c["close"])))

def senior_ctx(sym,csd,obl,obh,pr):
    rw=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1w","limit":50})
    csw=sorted(rw,key=lambda x:int(x["time"])) if rw and len(rw)>=10 else []
    gw,gd=b_fvgs(csw,pr) if csw else [],b_fvgs(csd,pr) if csd else []
    abw=[(gl,gh) for gl,gh in gw if gh>obh*1.012];abd=[(gl,gh) for gl,gh in gd if gh>obh*1.012]
    cw=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gw) or (has_mir(csw,obl,obh) if csw else False)
    cd=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gd) or (has_mir(csd,obl,obh) if csd else False)
    tg=["1W"] if cw else [];tg+=["1D"] if cd else [];ls=[]
    if tg:ls.append(f"🔥 <b>МАКСИМАЛЬНОЕ СОВПАДЕНИЕ [{'/'.join(tg)}]</b> — перекрытие имбаланса/зеркального уровня!")
    if abw:gl,gh=min(abw,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1W] выше: <code>{fmt(gl)}–{fmt(gh)}</code> (риск сквиза туда)")
    if abd:gl,gh=min(abd,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1D] выше: <code>{fmt(gl)}–{fmt(gh)}</code> (риск сквиза туда)")
    return "\n  ".join(ls) if ls else "✅ Старших имбалансов выше нет — зона чистая"

def scan_tf(cs,pr,hi,depth,gap,strict=True):
    if len(cs)<15 or pr<=0:return None
    if strict and any(((float(c["high"])-float(c["low"]))/float(c["low"]))*100>65.0 for c in cs[-15:] if float(c["low"])>0):return None
    if sum(1 for c in cs[-6:-1] if float(c["close"])>float(c["open"]))>=4:return None
    hl,hh=min(float(c["low"]) for c in cs),max(float(c["high"]) for c in cs);pos=(pr-hl)/(hh-hl) if hh>hl else 0
    if ((pr-hl)/pr)*100<8.0 or pos<0.08:return None
    cut=-2 if strict else -3;pk=max(hi,float(cs[-2]["high"]))
    for i in range(len(cs)-gap,max(5,len(cs)-depth),-1):
        if float(cs[i]["close"])==float(cs[i]["open"]) or float(cs[i]["high"])<=float(cs[i]["low"]) or i+2>=len(cs):continue
        sh=float(cs[i]["high"])
        if sh<max(float(c["high"]) for c in cs[max(0,i-6):i]):continue
        if float(cs[i+2]["high"])>=float(cs[i]["low"]) or len(cs[i+1:cut])<3:continue
        if ((sh-min(float(c["low"]) for c in cs[i+1:cut]))/sh)*100<4.5:continue
        mi=min(range(len(cs[i+1:cut])),key=lambda k:float(cs[i+1:cut][k]["low"]))
        if mi<1 or max(float(c["high"]) for c in cs[i+1:cut][mi:])>=sh:continue
        swp=pk>sh;dist=((sh-pr)/sh)*100
        if not swp and dist>5.0:continue
        if swp and (((pk-sh)/sh)*100>3.0 or max(0.0,dist)>18.0):continue
        lh=max((float(c["high"]) for c in cs[max(0,i-35):max(0,i-6)]),default=0.0)>sh
        md="📉 <b>ПАДАЮЩИЙ РЫНОК (LH)</b>" if lh else "⚖️ <b>ДИАПАЗОН / ТЕСТ ХАЯ</b>"
        st=f"🔥 <b>СВИП</b> хай <code>{fmt(sh)}</code> (<b>+{round(((pk-sh)/sh)*100,1)}%</b>)" if swp else f"⏳ <b>ПОДХОД</b> к хаю <code>{fmt(sh)}</code> (до пика <b>{round(max(0.0,dist),1)}%</b>)"
        return st,round(max(0.0,dist),1),float(cs[i]["low"]),sh,md
    return None

def tf_bearish(cs,entry):
    if not cs or len(cs)<22:return False
    closes=[float(c["close"]) for c in cs[-21:]]
    ema20=sum(closes)/len(closes)
    hi_recent=max(float(c["high"]) for c in cs[-20:])
    return (closes[-1]<ema20) or (hi_recent>=entry*0.995 and closes[-1]<hi_recent*0.985)

def find_supply(cs,pr,lookback=90,min_drop=1.5):
    if len(cs)<35 or pr<=0:return None
    for i in range(len(cs)-4,max(6,len(cs)-lookback),-1):
        o,c,h,l=float(cs[i]["open"]),float(cs[i]["close"]),float(cs[i]["high"]),float(cs[i]["low"])
        if c<o*0.993:continue
        imp_end=min(len(cs),i+6)
        imp_low=min(float(x["low"]) for x in cs[i+1:imp_end])
        drop_pct=((h-imp_low)/h)*100
        if drop_pct<min_drop:continue
        zone_low=min(o,l) if (h-min(o,l))/h<=0.02 else o
        zone_high=h
        if (zone_high-zone_low)/zone_low>0.03:continue
        after=cs[i+2:]
        if not after or max(float(x["high"]) for x in after)>zone_high:continue
        touches=sum(1 for x in after if float(x["high"])>=zone_low)
        if touches>1:continue
        dist_pct=((zone_low-pr)/pr)*100
        if dist_pct<0.15 or dist_pct>4.5:continue
        win_start=max(0,i-25)
        swing_hi=max(float(x["high"]) for x in cs[win_start:])
        safe_top=swing_hi if swing_hi<=zone_high*1.03 else zone_high
        entry=zone_low;sl=safe_top*1.003;tp=min(float(x["low"]) for x in cs[i+1:])
        if tp>=pr*0.988:continue
        risk=sl-entry;reward=entry-tp
        rrr=round(reward/risk,2) if risk>0 else 0
        if rrr<1.8:continue
        return entry,sl,tp,rrr,round(dist_pct,2),round(((sl-entry)/entry)*100,2),round(((entry-tp)/entry)*100,2)
    return None
def check_all(sym):
    r4=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":160})
    if not r4 or len(r4)<35:return None
    cs4=sorted(r4,key=lambda x:int(x["time"]));pr,hi=float(cs4[-1]["close"]),float(cs4[-1]["high"])
    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":100})
    cs1=sorted(r1,key=lambda x:int(x["time"])) if r1 and len(r1)>=35 else []
    rd=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1d","limit":180})
    csd=sorted(rd,key=lambda x:int(x["time"])) if rd and len(rd)>=15 else []

    sup_tf,sup="1H",find_supply(cs1,pr,85,min_drop=1.4) if cs1 else None
    if not sup:sup_tf,sup="4H",find_supply(cs4,pr,85,min_drop=2.2)
    sup_data=None
    if sup:
        entry,sl,tp,rrr,dist_pct,rk_pct,rw_pct=sup
        r30=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"30m","limit":40})
        cs30=sorted(r30,key=lambda x:int(x["time"])) if r30 else []
        r15=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"15m","limit":40})
        cs15=sorted(r15,key=lambda x:int(x["time"])) if r15 else []
        mtf=[n for n,c in (("15m",cs15),("30m",cs30),("1h",cs1),("4h",cs4),("1d",csd)) if tf_bearish(c,entry)]
        if len(mtf)>=3:sup_data={"tf":sup_tf,"en":entry,"sl":sl,"tp":tp,"rrr":rrr,"dist":dist_pct,"rk":rk_pct,"rw":rw_pct,"mtf":len(mtf),"mtf_s":"/".join(mtf)}

    ob,obtf=(scan_tf(csd,pr,float(csd[-1]["high"]),160,3,False),"1D") if csd else (None,"1D")
    if not ob:ob,obtf=scan_tf(cs4,pr,hi,140,7,True),"4H"
    ob_data=None
    if ob:
        st,pbv,obl,obh,md=ob;ftf,fb="4H",fvg_b(cs4,pr)
        if not fb and cs1:fb=fvg_b(cs1,pr);ftf="1H" if fb else "4H"
        if fb:ob_data={"tf":obtf,"st":st,"pb":pbv,"obl":obl,"obh":obh,"ftf":ftf,"fl":fb[0],"fh":fb[1],"md":md,"sc":senior_ctx(sym,csd,obl,obh,pr)}

    if not sup_data and not ob_data:return None
    zl=min(sup_data["en"],ob_data["obl"]) if (sup_data and ob_data) else (sup_data["en"] if sup_data else ob_data["obl"])
    zh=max(sup_data["sl"],ob_data["obh"]) if (sup_data and ob_data) else (sup_data["sl"] if sup_data else ob_data["obh"])
    dp,tot=depth_info(sym,zl,zh,pr,cs4,cs1)
    kind=2 if (sup_data and ob_data) else (1 if sup_data else 0)
    return {"s":sym,"kind":kind,"pr":fmt(pr),"sup":sup_data,"ob":ob_data,"dp":dp,"vol":tot,"fr":fund_tag(sym),"bt":btc_tag(cs4)}

def render_card(r):
    s=r["s"].replace("-","");sup,ob=r["sup"],r["ob"]
    if r["kind"]==2:
        hd=f"👑 <b>КОМБО: {s} [{sup['tf']} Supply + {ob['tf']} OB]</b> | <b>x{sup['mtf']} TF</b> ({sup['mtf_s']}) | RRR <b>{sup['rrr']}</b>"
        b1=f"  📍 Текущая цена: <code>{r['pr']}</code> (до входа <b>+{sup['dist']}%</b>)\n  📉 <b>Лимит вход:</b> <code>{fmt(sup['en'])}</code> | 🛑 <b>Стоп:</b> <code>{fmt(sup['sl'])}</code> (-{sup['rk']}%) | 🎯 <b>Тейк:</b> <code>{fmt(sup['tp'])}</code> (+{sup['rw']}%)"
        b2=f"  {ob['st']}, {ob['md']}\n  📦 Зона OB [{ob['tf']}]: <code>{fmt(ob['obl'])}–{fmt(ob['obh'])}</code> | FVG цель [{ob['ftf']}]: <code>{ob['fl']}–{ob['fh']}</code>\n  {ob['sc']}"
        return f"{hd}\n{b1}\n{b2}\n  {r['bt']}\n  {r['dp']}\n  {r['fr']}\n────────────────────"
    if r["kind"]==1:
        hd=f"🎯 <b>SUPPLY: {s} [{sup['tf']}]</b> | <b>x{sup['mtf']} TF</b> ({sup['mtf_s']}) | RRR <b>{sup['rrr']}</b>"
        b1=f"  📍 Текущая цена: <code>{r['pr']}</code> (до входа <b>+{sup['dist']}%</b>)\n  📉 <b>Лимит вход:</b> <code>{fmt(sup['en'])}</code> | 🛑 <b>Стоп:</b> <code>{fmt(sup['sl'])}</code> (-{sup['rk']}%) | 🎯 <b>Тейк:</b> <code>{fmt(sup['tp'])}</code> (+{sup['rw']}%)"
        return f"{hd}\n{b1}\n  {r['bt']}\n  {r['dp']}\n  {r['fr']}\n────────────────────"
    hd=f"🐻 <b>OB: {s} [{ob['tf']}]</b> — {ob['st']}, откат {ob['pb']}%"
    b1=f"  {ob['md']}\n  📦 OB: <code>{fmt(ob['obl'])}–{fmt(ob['obh'])}</code> | FVG цель [{ob['ftf']}]: <code>{ob['fl']}–{ob['fh']}</code> (цена: <code>{r['pr']}</code>)\n  {ob['sc']}"
    return f"{hd}\n{b1}\n  {r['bt']}\n  {r['dp']}\n  {r['fr']}\n────────────────────"

def tg(txt):
    u=f"{TG}/bot{BOT}/sendMessage";ch,cur=[],""
    for ln in txt.split("\n"):
        if len(cur)+len(ln)+1>3800:ch.append(cur);cur=ln
        else:cur=f"{cur}\n{ln}" if cur else ln
    if cur:ch.append(cur)
    for part in ch:
        try:urllib.request.urlopen(urllib.request.Request(u,data=urllib.parse.urlencode({"chat_id":CID,"text":part,"parse_mode":"HTML"}).encode()),timeout=10)
        except Exception as e:print("TG error:",e)

def main():
    global BTC_4H
    rb=gbx("/openApi/swap/v3/quote/klines",{"symbol":"BTC-USDT","interval":"4h","limit":30})
    BTC_4H=sorted(rb,key=lambda x:int(x["time"])) if rb else []
    cs=gbx("/openApi/swap/v2/quote/contracts")
    if not cs:tg(f"Ошибка BingX:\n<code>{ERR[-1] if ERR else 'пустой ответ'}</code>");return
    tk=gbx("/openApi/swap/v2/quote/ticker");vm={t.get("symbol",""):(float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0)*float(t.get("lastPrice") or 0)) for t in (tk if isinstance(tk,list) else [])}
    syms=[c["symbol"] for c in cs if c.get("currency")=="USDT" and c.get("status")==1 and not c["symbol"].startswith("NCSK") and (not vm or vm.get(c["symbol"],0)>=MIN_VOL)]
    res=[r for r in ThreadPoolExecutor(max_workers=6).map(check_all,syms) if r]
    if not res:tg(f"Проверено {len(syms)} пар (объём ≥800K). Подходящих сетапов Supply / OB сейчас нет.");return
    res.sort(key=lambda x:(x["kind"],x["sup"]["mtf"] if x["sup"] else 0,x["vol"]),reverse=True)
    c_cmb=sum(1 for r in res if r["kind"]==2);c_sup=sum(1 for r in res if r["kind"]==1);c_ob=sum(1 for r in res if r["kind"]==0)
    header=f"📡 <b>Единый скринер SHORT</b> [найдено: {len(res)} | 👑{c_cmb} 🎯{c_sup} 🐻{c_ob}]:\n"
    tg("\n".join([header]+[render_card(r) for r in res]))

if __name__=="__main__":main()
