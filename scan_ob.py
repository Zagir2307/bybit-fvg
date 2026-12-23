import os,re,time,json,urllib.request,urllib.parse
from concurrent.futures import ThreadPoolExecutor

BOT=os.environ["BOT_TOKEN"].strip().strip("<>")
if BOT.lower().startswith("bot"):BOT=BOT[3:].strip()
CID=os.environ["CHAT_ID"].strip().strip("<>")
REL=os.environ.get("RELAY_URL","").strip().rstrip("/")
MIN_VOL=300000.0
FEE_PCT=0.1
MIN_RRR=1.5
MAX_DIST=2.5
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

def vol_1h(s1,cs4,direction="SHORT"):
    qv=lambda c:float(c.get("quoteVolume",0)) or float(c.get("volume",0))*float(c["close"])
    if not s1 or len(s1)<6:return qv(cs4[-2])/240.0,"📊 1H объём: нет данных"
    cl=s1[:-1];base=cl[:-3] if len(cl)>=6 else cl[:-1]
    ab=max(1.0,sum(qv(c) for c in base)/len(base) if base else 1.0);rec3=cl[-3:];ar=sum(qv(c) for c in rec3)/len(rec3)
    cp=qv(s1[-1])*(60.0/max(5,int((time.time()%3600)/60)))
    bv=[qv(c) for c in rec3+[s1[-1]] if (float(c["close"])>float(c["open"]) if direction=="SHORT" else float(c["close"])<float(c["open"]))]
    mb=max(bv)/ab if bv else 0.0;rt=round(max(ar,cp,mb*ab)/ab,2);um=max(ar,ab)/60.0
    if rt>=1.8 or mb>=2.0:return um,f"🚨 <b>1H объём x{rt} — ВЫСОКИЙ РИСК ПРОБОЯ!</b>"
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
            ac.append(ex);av=sum(u for _,u in a)/len(a);io=[(p,u) for p,u in a if ol*0.996<=p<=oh*1.004]
            if io:zs=sum(u for _,u in io);tot+=zs;wu,wp=max((u,p) for p,u in io);wl.append((wu,wp,wu/av if av>0 else 0,wu/zs if zs>0 else 0,ex))
    um,v1h=vol_1h(s1,cs4,direction);exl="/".join(ac) or "нет связи"
    if not wl:return f"🧱 В зоне стен нет\n  {v1h}\n  🌐 Биржи: {exl}",0.0
    wl.sort(reverse=True);wu,wp,rt,sh,ex=next(iter(wl));em=round(tot/um,1) if um>0 else 0;wm=round(wu/um,1) if um>0 else 0
    et=f"~{em} мин — <b>БЕТОН</b>" if em>=5.0 else (f"~{em} мин" if em>0 else "н/д")
    wt=f" (~{wm} мин торгов — <b>{wall_sz(wm)}</b>)" if wm>0 else ""
    bx=[e for w_u,_,r_t,s_h,e in wl if w_u>=5000 and (r_t>=2.0 or s_h>=0.2)];el="+".join(bx) if len(bx)>1 else ex
    if wu>=5000 and (rt>=2.0 or sh>=0.2):
        time.sleep(1.5)
        rem_a=book_ex(ex,sym,cl,side)
        rem=sum(u for p,u in rem_a if abs(p-wp)/wp<=0.0005)
        pct=min(100,int(rem/wu*100)) if rem_a else 0
        if rem>=wu*0.6:
            pf="🔥 <b>ДВОЙНАЯ СТЕНА" if len(bx)>1 else "🧱 <b>СТЕНА"
            return f"{pf} [{el}] ✅ ({pct}% стоит)!</b>\n  📍 Цена стены: <code>{fmt(wp)}</code> | Размер: <b>${int(wu):,}</b>{wt}\n  🛡 Запас {slbl}: <b>${int(tot):,}</b> ({et}) | Перекос: <b>x{round(rt,1)}</b>\n  {v1h}\n  🌐 Биржи: {exl}",tot
        return f"⚠️ <b>СПУФ [{ex}] (сняли, осталось {pct}%)!</b>\n  📍 Была цена: <code>{fmt(wp)}</code> | Было: ${int(wu):,}\n  {v1h}\n  🌐 Биржи: {exl}",max(0.0,tot-wu)
    return f"🧱 [{ex}] Макс @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b>{wt}\n  🛡 Запас {slbl}: <b>${int(tot):,}</b> ({et})\n  {v1h}\n  🌐 Биржи: {exl}",tot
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

def senior_ctx(csw,csd,obl,obh,pr,direction="SHORT"):
    gw,gd=b_fvgs(csw,pr,direction) if csw else list(),b_fvgs(csd,pr,direction) if csd else list()
    if direction=="SHORT":
        abw=[(gl,gh) for gl,gh in gw if gh>obh*1.012];abd=[(gl,gh) for gl,gh in gd if gh>obh*1.012]
        cw=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gw) or (has_mir(csw,obl,obh) if csw else False)
        cd=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gd) or (has_mir(csd,obl,obh) if csd else False)
    else:
        abw=[(gl,gh) for gl,gh in gw if gl<obl*0.988];abd=[(gl,gh) for gl,gh in gd if gl<obl*0.988]
        cw=any(abs(gl-obl)/obl<=0.012 or (gl*0.995<=obl<=gh) for gl,gh in gw) or (has_mir(csw,obl,obh) if csw else False)
        cd=any(abs(gl-obl)/obl<=0.012 or (gl*0.995<=obl<=gh) for gl,gh in gd) or (has_mir(csd,obl,obh) if csd else False)
    tg=["1W"] if cw else list();tg+=["1D"] if cd else list()
    ls=list()
    if tg:ls.append(f"🔥 <b>МАКСИМАЛЬНОЕ СОВПАДЕНИЕ [{'/'.join(tg)}]</b> — перекрытие имбаланса/зеркального уровня!")
    if direction=="SHORT":
        if abw:gl,gh=min(abw,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1W] выше: <code>{fmt(gl)}–{fmt(gh)}</code> (риск сквиза туда)")
        if abd:gl,gh=min(abd,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1D] выше: <code>{fmt(gl)}–{fmt(gh)}</code> (риск сквиза туда)")
    else:
        if abw:gl,gh=max(abw,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1W] ниже: <code>{fmt(gl)}–{fmt(gh)}</code> (риск пролива туда)")
        if abd:gl,gh=max(abd,key=lambda x:x);ls.append(f"⚠️ Имбаланс [1D] ниже: <code>{fmt(gl)}–{fmt(gh)}</code> (риск пролива туда)")
    return "\n  ".join(ls) if ls else "✅ Старших имбалансов против зоны нет"

def calc_atr(cs,n=20):
    sub=cs[-n-1:-1] if len(cs)>n+1 else cs[:-1]
    trs=[max(float(sub[k]["high"])-float(sub[k]["low"]),abs(float(sub[k]["high"])-float(sub[k-1]["close"])),abs(float(sub[k]["low"])-float(sub[k-1]["close"]))) for k in range(1,len(sub))]
    return sum(trs)/len(trs) if trs else 0.0

def get_swings(ks,direction="SHORT",lookback=45):
    out=list()
    if not ks or len(ks)<7:return out
    cl=ks[:-1]
    start=max(2,len(cl)-lookback)
    for i in range(start,len(cl)-2):
        if direction=="SHORT":
            h=float(cl[i]["high"])
            if h>=max(float(cl[i-1]["high"]),float(cl[i-2]["high"]),float(cl[i+1]["high"]),float(cl[i+2]["high"])):out.append((i,h))
        else:
            l=float(cl[i]["low"])
            if l<=min(float(cl[i-1]["low"]),float(cl[i-2]["low"]),float(cl[i+1]["low"]),float(cl[i+2]["low"])):out.append((i,l))
    return out

def get_trend(cs):
    if not cs or len(cs)<22:return "NEUTRAL"
    cl=cs[:-1]
    closes=[float(c["close"]) for c in cl[-20:]]
    ema20=sum(closes)/len(closes)
    last_c=closes[-1]
    sw_h=get_swings(cs,"SHORT",40);sw_l=get_swings(cs,"LONG",40)
    if len(sw_h)>=2 and len(sw_l)>=2:
        if sw_h[-1][1]>sw_h[-2][1] and sw_l[-1][1]>sw_l[-2][1]:return "UP"
        if sw_h[-1][1]<sw_h[-2][1] and sw_l[-1][1]<sw_l[-2][1]:return "DOWN"
    return "UP" if last_c>ema20*1.005 else ("DOWN" if last_c<ema20*0.995 else "NEUTRAL")

def find_target(cs,entry,direction):
    if not cs or len(cs)<15:return None
    cl=cs[:-1]
    if direction=="SHORT":
        cands=[float(cl[i]["low"]) for i in range(len(cl)-3,max(2,len(cl)-90),-1) if float(cl[i]["low"])<entry*0.985 and float(cl[i]["low"])<=min(float(cl[i-1]["low"]),float(cl[i+1]["low"])) and not any(float(c["low"])<float(cl[i]["low"])*0.998 for c in cl[i+1:])]
        return max(cands) if cands else min(float(c["low"]) for c in cl[-30:])
    cands=[float(cl[i]["high"]) for i in range(len(cl)-3,max(2,len(cl)-90),-1) if float(cl[i]["high"])>entry*1.015 and float(cl[i]["high"])>=max(float(cl[i-1]["high"]),float(cl[i+1]["high"])) and not any(float(c["high"])>float(cl[i]["high"])*1.002 for c in cl[i+1:])]
    return min(cands) if cands else max(float(c["high"]) for c in cl[-30:])
def scan_ob_and_fvg(cs,cs_tgt,pr,tf_name="4H",bias="BOTH"):
    if not cs or len(cs)<25 or pr<=0:return list()
    atr=calc_atr(cs)
    if atr<=0:return list()
    cl=cs[:-1]
    found=list()
    for i in range(len(cl)-3,max(5,len(cl)-70),-1):
        if float(cl[i]["high"])<=float(cl[i]["low"]) or i+2>=len(cl):continue
        lb=cl[max(0,i-10):i-1]
        if len(lb)<3:continue
        if bias in ("BOTH","SHORT"):
            sh=max(float(cl[i]["high"]),float(cl[i-1]["high"]))
            if sh>max(float(c["high"]) for c in lb) and not any(float(c["high"])>=sh*1.001 for c in cl[i+1:]):
                if (sh-min(float(c["low"]) for c in cl[i+1:]))>=atr*1.2:
                    fk=next((k for k in range(i,min(i+6,len(cl)-2)) if float(cl[k+2]["high"])<float(cl[k]["low"])),None)
                    obl_v=float(cl[fk]["low"]) if fk is not None else min(float(cl[i]["open"]),float(cl[i]["close"]))
                    if ((sh-obl_v)/sh)>0.05:obl_v=min(float(cl[i]["open"]),float(cl[i]["close"]))
                    dist=((obl_v-pr)/pr)*100
                    if -0.4<=dist<=MAX_DIST:
                        entry,stop=obl_v,sh*1.004;target=find_target(cs_tgt,entry,"SHORT")
                        if target and target<entry:
                            risk,rew=(stop-entry)/entry,(entry-target)/entry
                            rrr=round((rew-FEE_PCT/100)/risk,2) if risk>0.0025 else 0
                            if rrr>=MIN_RRR:
                                md=f"🧲 <b>ПЕРЕКРЫТИЕ FVG + OB [{tf_name}]</b>" if fk is not None else f"🧱 <b>СВЕЖИЙ ОРДЕРБЛОК [{tf_name}]</b>"
                                found.append({"dir":"SHORT","tf":tf_name,"md":md,"zl":obl_v,"zh":sh,"entry":entry,"stop":stop,"target":target,"rrr":rrr,"sl":round(risk*100,1),"tp":round(rew*100,1),"dist":round(max(0.0,dist),2)})
        if bias in ("BOTH","LONG"):
            sl=min(float(cl[i]["low"]),float(cl[i-1]["low"]))
            if sl<min(float(c["low"]) for c in lb) and not any(float(c["low"])<=sl*0.999 for c in cl[i+1:]):
                if (max(float(c["high"]) for c in cl[i+1:])-sl)>=atr*1.2:
                    fk=next((k for k in range(i,min(i+6,len(cl)-2)) if float(cl[k+2]["low"])>float(cl[k]["high"])),None)
                    obh_v=float(cl[fk]["high"]) if fk is not None else max(float(cl[i]["open"]),float(cl[i]["close"]))
                    if ((obh_v-sl)/sl)>0.05:obh_v=max(float(cl[i]["open"]),float(cl[i]["close"]))
                    dist=((pr-obh_v)/pr)*100
                    if -0.4<=dist<=MAX_DIST:
                        entry,stop=obh_v,sl*0.996;target=find_target(cs_tgt,entry,"LONG")
                        if target and target>entry:
                            risk,rew=(entry-stop)/entry,(target-entry)/entry
                            rrr=round((rew-FEE_PCT/100)/risk,2) if risk>0.0025 else 0
                            if rrr>=MIN_RRR:
                                md=f"🧲 <b>ПЕРЕКРЫТИЕ FVG + OB [{tf_name}]</b>" if fk is not None else f"🧱 <b>СВЕЖИЙ ОРДЕРБЛОК [{tf_name}]</b>"
                                found.append({"dir":"LONG","tf":tf_name,"md":md,"zl":sl,"zh":obh_v,"entry":entry,"stop":stop,"target":target,"rrr":rrr,"sl":round(risk*100,1),"tp":round(rew*100,1),"dist":round(max(0.0,dist),2)})
    return found
def scan_sr_flip_and_sweeps(cs4,s1,csd,pr,bias="BOTH"):
    out=list()
    for tf_name,arr in (("4H",cs4),("1H",s1)):
        cl=arr[:-1]
        if bias in ("BOTH","SHORT"):
            for idx,lvl in reversed(get_swings(arr,"LONG",45)):
                if idx>len(cl)-4:continue
                if float(cl[-1]["close"])<lvl and any(float(c["close"])>lvl for c in cl[max(0,idx-5):idx]):
                    dist=((lvl-pr)/pr)*100
                    if 0.05<=dist<=MAX_DIST:
                        entry=lvl*0.999;stop=lvl*1.012;target=find_target(cs4,entry,"SHORT")
                        if target and target<entry:
                            risk,rew=(stop-entry)/entry,(entry-target)/entry
                            rrr=round((rew-FEE_PCT/100)/risk,2) if risk>0.003 else 0
                            if rrr>=MIN_RRR:
                                out.append({"dir":"SHORT","tf":tf_name,"md":f"🔄 <b>ЗЕРКАЛЬНЫЙ УРОВЕНЬ (S/R Flip [{tf_name}])</b>","zl":lvl*0.998,"zh":lvl*1.002,"entry":entry,"stop":stop,"target":target,"rrr":rrr,"sl":round(risk*100,1),"tp":round(rew*100,1),"dist":round(dist,2)})
        if bias in ("BOTH","LONG"):
            for idx,lvl in reversed(get_swings(arr,"SHORT",45)):
                if idx>len(cl)-4:continue
                if float(cl[-1]["close"])>lvl and any(float(c["close"])<lvl for c in cl[max(0,idx-5):idx]):
                    dist=((pr-lvl)/pr)*100
                    if 0.05<=dist<=MAX_DIST:
                        entry=lvl*1.001;stop=lvl*0.988;target=find_target(cs4,entry,"LONG")
                        if target and target>entry:
                            risk,rew=(entry-stop)/entry,(target-entry)/entry
                            rrr=round((rew-FEE_PCT/100)/risk,2) if risk>0.003 else 0
                            if rrr>=MIN_RRR:
                                out.append({"dir":"LONG","tf":tf_name,"md":f"🔄 <b>ЗЕРКАЛЬНЫЙ УРОВЕНЬ (S/R Flip [{tf_name}])</b>","zl":lvl*0.998,"zh":lvl*1.002,"entry":entry,"stop":stop,"target":target,"rrr":rrr,"sl":round(risk*100,1),"tp":round(rew*100,1),"dist":round(dist,2)})
    lvls_s=list();lvls_l=list()
    if len(csd)>=3:
        lvls_s.append(("PDH [1D]",float(csd[-2]["high"])))
        lvls_l.append(("PDL [1D]",float(csd[-2]["low"])))
    for _,sv in reversed(get_swings(cs4,"SHORT",35)):lvls_s.append(("свинг [4H]",sv))
    for _,sv in reversed(get_swings(cs4,"LONG",35)):lvls_l.append(("свинг [4H]",sv))
    if bias in ("BOTH","SHORT"):
        for lbl,lvl in lvls_s:
            dist=((lvl-pr)/pr)*100
            if 0.1<=dist<=1.5:
                entry=lvl*1.0015;stop=lvl*1.012;target=find_target(cs4,entry,"SHORT")
                if target and target<entry:
                    risk,rew=(stop-entry)/entry,(entry-target)/entry
                    rrr=round((rew-FEE_PCT/100)/risk,2) if risk>0.003 else 0
                    if rrr>=MIN_RRR:
                        out.append({"dir":"SHORT","tf":"1D/4H","md":f"💧 <b>ЛИКВИДНОСТЬ НА СВИП ({lbl})</b>","zl":lvl,"zh":stop,"entry":entry,"stop":stop,"target":target,"rrr":rrr,"sl":round(risk*100,1),"tp":round(rew*100,1),"dist":round(dist,2)})
    if bias in ("BOTH","LONG"):
        for lbl,lvl in lvls_l:
            dist=((pr-lvl)/pr)*100
            if 0.1<=dist<=1.5:
                entry=lvl*0.9985;stop=lvl*0.988;target=find_target(cs4,entry,"LONG")
                if target and target>entry:
                    risk,rew=(entry-stop)/entry,(target-entry)/entry
                    rrr=round((rew-FEE_PCT/100)/risk,2) if risk>0.003 else 0
                    if rrr>=MIN_RRR:
                        out.append({"dir":"LONG","tf":"1D/4H","md":f"💧 <b>ЛИКВИДНОСТЬ НА СВИП ({lbl})</b>","zl":stop,"zh":lvl,"entry":entry,"stop":stop,"target":target,"rrr":rrr,"sl":round(risk*100,1),"tp":round(rew*100,1),"dist":round(dist,2)})
    return out

def check_ob(sym):
    res=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":150})
    if not res or len(res)<35:return None
    cs4=sorted(res,key=lambda x:int(x["time"]))
    r_btc=calc_btc_corr(cs4)
    if r_btc is None or abs(r_btc)>0.35:return None
    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":90})
    if not r1 or len(r1)<25:return None
    s1=sorted(r1,key=lambda x:int(x["time"]))
    gk=lambda iv,lm:sorted(d,key=lambda x:int(x["time"])) if (d:=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":iv,"limit":lm})) and len(d)>=15 else list()
    csd,csw=gk("1d",90),gk("1w",40)
    tr_1d,tr_4h=get_trend(csd),get_trend(cs4)
    bias="LONG" if (tr_1d=="UP" and tr_4h!="DOWN") or (tr_4h=="UP" and tr_1d!="DOWN") else ("SHORT" if (tr_1d=="DOWN" and tr_4h!="UP") or (tr_4h=="DOWN" and tr_1d!="UP") else "BOTH")
    pr=float(s1[-1]["close"])
    cands=scan_ob_and_fvg(cs4,cs4,pr,"4H",bias)+scan_ob_and_fvg(s1,cs4,pr,"1H",bias)+scan_sr_flip_and_sweeps(cs4,s1,csd,pr,bias)
    if not cands:return None
    cands.sort(key=lambda x:(x["dist"]<=1.0,x["rrr"]),reverse=True)
    best=cands[0]
    dp,tot=depth_info(sym,best["zl"],best["zh"],pr,cs4,s1,best["dir"])
    tr_lbl="Диапазон (флэт)" if bias=="BOTH" else ("Тренд UP" if bias=="LONG" else "Тренд DOWN")
    return {"s":disp_name(sym),"tf":best["tf"],"dir":best["dir"],"bias":tr_lbl,"r_btc":round(r_btc,2),"md":best["md"],"zl":fmt(best["zl"]),"zh":fmt(best["zh"]),"dist":best["dist"],"pr":fmt(pr),"entry":fmt(best["entry"]),"stop":fmt(best["stop"]),"target":fmt(best["target"]),"rrr":best["rrr"],"sl":best["sl"],"tp":best["tp"],"sc":senior_ctx(csw,csd,best["zl"],best["zh"],pr,best["dir"]),"dp":dp,"vol":tot,"fr":fund_tag(sym,best["dir"])}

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
    rb=gbx("/openApi/swap/v3/quote/klines",{"symbol":"BTC-USDT","interval":"4h","limit":35})
    BTC_4H=sorted(rb,key=lambda x:int(x["time"])) if rb else list()
    cs=gbx("/openApi/swap/v2/quote/contracts")
    if not cs:err_t=ERR[-1].replace("<","&lt;").replace(">","&gt;") if ERR else "пустой ответ";tg(f"Не удалось получить список фьючерсов BingX.\n<code>{err_t}</code>");return
    tk=gbx("/openApi/swap/v2/quote/ticker");vm={t.get("symbol",""):(float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0)*float(t.get("lastPrice") or 0)) for t in (tk if isinstance(tk,list) else list())}
    syms=[c["symbol"] for c in cs if c.get("status")==1 and c.get("currency")=="USDT" and not any(c["symbol"].startswith(p) for p in ("NCCO","NCSK","NCSI","NCFX","NCET")) and (not vm or vm.get(c["symbol"],0)>=MIN_VOL)]
    res=[r for r in ThreadPoolExecutor(max_workers=20).map(check_ob,syms) if r]
    if not res:tg(f"Проверено {len(syms)} пар (объём ≥$300K). Близких сетапов (до {MAX_DIST}%) на автономных от BTC монетах сейчас нет.");return
    res.sort(key=lambda x:(x["dist"]<=1.0,x["rrr"],x["vol"]),reverse=True)
    lines=[f"🎯 <b>СЕТАПЫ ВХОДА [OB/FVG + Зеркала + Свипы] (до {MAX_DIST}%, без BTC)</b> | Проверено {len(syms)} пар:\n"]
    for r in res[:25]:
        db="🟢 <b>LONG</b>" if r["dir"]=="LONG" else "🔴 <b>SHORT</b>"
        lines.append(f"• <b>{r['s']} [{r['tf']}]</b> | {db} | {r['bias']} | Корр. BTC: <b>{r['r_btc']}</b>\n  {r['md']} <code>{r['zl']}–{r['zh']}</code> (до входа: <b>{r['dist']}%</b>, сейчас: <code>{r['pr']}</code>)\n  📍 Лимитка: <code>{r['entry']}</code> | Стоп: <code>{r['stop']}</code> (-{r['sl']}%) | Цель: <code>{r['target']}</code> (+{r['tp']}%) | <b>RRR: {r['rrr']}</b>\n  {r['sc']}\n  {r['dp']}\n  {r['fr']}\n────────────────────")
    tg("\n".join(lines))

if __name__=="__main__":main()
