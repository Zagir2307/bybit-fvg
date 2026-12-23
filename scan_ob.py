import os,re,time,json,urllib.request,urllib.parse
from concurrent.futures import ThreadPoolExecutor

BOT=os.environ["BOT_TOKEN"].strip().strip("<>")
if BOT.lower().startswith("bot"):BOT=BOT[3:].strip()
CID=os.environ["CHAT_ID"].strip().strip("<>")
REL=os.environ.get("RELAY_URL","").strip().rstrip("/")
MIN_VOL=300000.0
FEE_PCT=0.1
MIN_RRR=1.6
H="https://"
BX=H+"open-api."+"bingx"+".com"
BN=[H+f"fapi{i}."+"binance"+".com" for i in ("","1","2","3","4")]
BY=[H+"api."+"bybit"+".com",H+"api."+"bytick"+".com"]
OKX,BG,GT,TG=H+"www."+"okx"+".com",H+"api."+"bitget"+".com",H+"api."+"gateio"+".ws",H+"api."+"telegram"+".org"
fmt=lambda v:f"{v:.8g}"
ERR,BTC_4H,BTC_1D=list(),list(),list()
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

def pearson(b_cs,m_cs,n=28):
    if len(b_cs)<n or len(m_cs)<n:return None
    bm={int(c["time"]):(float(c["close"])-float(c["open"]))/float(c["open"])*100 for c in b_cs[-n:] if float(c["open"])>0}
    pr=[(bm[int(c["time"])],(float(c["close"])-float(c["open"]))/float(c["open"])*100) for c in m_cs[-n:] if int(c["time"]) in bm and float(c["open"])>0]
    if len(pr)<12:return None
    mx,my=sum(x for x,_ in pr)/len(pr),sum(y for _,y in pr)/len(pr)
    dx,dy=sum((x-mx)**2 for x,_ in pr),sum((y-my)**2 for _,y in pr)
    return sum((x-mx)*(y-my) for x,y in pr)/((dx*dy)**0.5) if dx>0 and dy>0 else 0.0

def is_btc_independent(cs4,csd):
    r4=pearson(BTC_4H,cs4,28)
    if r4 is None or abs(r4)>0.35:return False,r4
    rd=pearson(BTC_1D,csd,20)
    if rd is not None and abs(rd)>0.40:return False,r4
    return True,r4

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
    return um,f"🛡 1H объём x{rt} — напор слабый"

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
        time.sleep(8)
        rem_a=book_ex(ex,sym,cl,side)
        rem=sum(u for p,u in rem_a if abs(p-wp)/wp<=0.0005)
        pct=min(100,int(rem/wu*100)) if rem_a else 0
        if rem>=wu*0.6:
            pf="🔥 <b>ДВОЙНАЯ СТЕНА" if len(bx)>1 else "🧱 <b>СТЕНА"
            return f"{pf} [{el}] ✅ ({pct}% стоит)!</b>\n  📍 Цена стены: <code>{fmt(wp)}</code> | Размер: <b>${int(wu):,}</b>{wt}\n  🛡 Запас {slbl}: <b>${int(tot):,}</b> ({et}) | Перекос: <b>x{round(rt,1)}</b>\n  {v1h}\n  🌐 Биржи: {exl}",tot
        return f"⚠️ <b>СПУФ [{ex}] (сняли, осталось {pct}%)!</b>\n  📍 Была цена: <code>{fmt(wp)}</code> | Было: ${int(wu):,}\n  {v1h}\n  🌐 Биржи: {exl}",max(0.0,tot-wu)
    return f"🧱 [{ex}] Макс @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b>{wt}\n  🛡 Запас {slbl}: <b>${int(tot):,}</b> ({et})\n  {v1h}\n  🌐 Биржи: {exl}",tot
def calc_atr(cs,n=20):
    sub=cs[-n-1:-1] if len(cs)>n+1 else cs[:-1]
    trs=[max(float(sub[k]["high"])-float(sub[k]["low"]),abs(float(sub[k]["high"])-float(sub[k-1]["close"])),abs(float(sub[k]["low"])-float(sub[k-1]["close"]))) for k in range(1,len(sub))]
    return sum(trs)/len(trs) if trs else 0.0

def get_swings(ks,direction="SHORT",lookback=40):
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

def get_strict_trend(cs):
    if not cs or len(cs)<25:return "NEUTRAL"
    cl=cs[:-1]
    closes=[float(c["close"]) for c in cl[-20:]]
    ema20=sum(closes)/len(closes)
    last_c=closes[-1]
    sw_h=get_swings(cs,"SHORT",40);sw_l=get_swings(cs,"LONG",40)
    if len(sw_h)>=2 and len(sw_l)>=2:
        if sw_h[-1][1]>sw_h[-2][1] and sw_l[-1][1]>sw_l[-2][1] and last_c>ema20:return "UP"
        if sw_h[-1][1]<sw_h[-2][1] and sw_l[-1][1]<sw_l[-2][1] and last_c<ema20:return "DOWN"
    return "NEUTRAL"

def b_fvgs(ks,pr,direction="SHORT"):
    gs=list()
    for j in range(2,len(ks)-1):
        if direction=="SHORT":
            c1l,c3h=float(ks[j-2]["low"]),float(ks[j]["high"])
            if c1l>c3h:
                mx=max(float(c["high"]) for c in ks[j+1:-1]) if j+1<len(ks)-1 else 0.0
                if mx<c1l and c1l>=pr*0.995:gs.append((max(c3h,mx),c1l))
        else:
            c1h,c3l=float(ks[j-2]["high"]),float(ks[j]["low"])
            if c3l>c1h:
                mn=min(float(c["low"]) for c in ks[j+1:-1]) if j+1<len(ks)-1 else 1e18
                if mn>c1h and c1h<=pr*1.005:gs.append((c1h,min(c3l,mn)))
    return gs

def check_1d_clear(csd,stop,pr,direction):
    if not csd or len(csd)<10:return True
    gd=b_fvgs(csd,pr,direction)
    sw_d=get_swings(csd,direction,30)
    cl_d=csd[:-1]
    if direction=="SHORT":
        if any(stop<gl<=stop*1.035 for gl,_ in gd):return False
        for idx,lvl in sw_d:
            if stop<lvl<=stop*1.035 and not any(float(c["high"])>=lvl*0.999 for c in cl_d[idx+1:]):return False
    else:
        if any(stop*0.965<=gh<stop for _,gh in gd):return False
        for idx,lvl in sw_d:
            if stop*0.965<=lvl<stop and not any(float(c["low"])<=lvl*1.001 for c in cl_d[idx+1:]):return False
    return True

def get_1h_continuation_trigger(s1,direction):
    if not s1 or len(s1)<12:return None
    cl=s1[:-1]
    last=cl[-1]
    o,h,l,c=float(last["open"]),float(last["high"]),float(last["low"]),float(last["close"])
    rng=h-l
    if rng<=0:return None
    if direction=="LONG":
        highs=[float(cl[i]["high"]) for i in range(len(cl)-8,len(cl)-2) if float(cl[i]["high"])>=max(float(cl[i-1]["high"]),float(cl[i+1]["high"]))]
        mss=bool(highs) and c>max(highs)
        pin=(min(o,c)-l)/rng>=0.45 and c>=o
        if mss or pin:
            lvl=max(highs) if mss else (o+c)/2
            return lvl,("Слом структуры [1H MSS] вверх" if mss else "Отбойный пин-бар [1H] вверх")
    else:
        lows=[float(cl[i]["low"]) for i in range(len(cl)-8,len(cl)-2) if float(cl[i]["low"])<=min(float(cl[i-1]["low"]),float(cl[i+1]["low"]))]
        mss=bool(lows) and c<min(lows)
        pin=(h-max(o,c))/rng>=0.45 and c<=o
        if mss or pin:
            lvl=min(lows) if mss else (o+c)/2
            return lvl,("Слом структуры [1H MSS] вниз" if mss else "Отбойный пин-бар [1H] вниз")
    return None
def find_trend_continuation(cs4,s1,csd,direction):
    if not cs4 or len(cs4)<30 or not s1 or len(s1)<15:return None
    trig=get_1h_continuation_trigger(s1,direction)
    if not trig:return None
    trig_lvl,trig_desc=trig
    atr=calc_atr(cs4)
    if atr<=0:return None
    pr=float(s1[-1]["close"])
    cl4=cs4[:-1]
    cl1=s1[:-1]
    pull_h=max(float(c["high"]) for c in cl1[-10:]+[s1[-1]])
    pull_l=min(float(c["low"]) for c in cl1[-10:]+[s1[-1]])
    # 1. Ищем свежий опорный 4H OB/FVG по тренду, в который цена сделала откат
    for i in range(len(cl4)-3,max(5,len(cl4)-45),-1):
        if float(cl4[i]["high"])<=float(cl4[i]["low"]) or i+2>=len(cl4):continue
        lb=cl4[max(0,i-10):i-1]
        if len(lb)<3:continue
        if direction=="LONG":
            sl=min(float(cl4[i]["low"]),float(cl4[i-1]["low"]))
            if sl>=min(float(c["low"]) for c in lb):continue
            imp_hi=max(float(c["high"]) for c in cl4[i+1:])
            if (imp_hi-sl)<atr*1.5:continue
            fk=next((k for k in range(i,min(i+6,len(cl4)-2)) if float(cl4[k+2]["low"])>float(cl4[k]["high"])),None)
            zone_hi=float(cl4[fk]["high"]) if fk is not None else max(float(cl4[i]["open"]),float(cl4[i]["close"]))
            if ((zone_hi-sl)/sl)>0.05:zone_hi=max(float(cl4[i]["open"]),float(cl4[i]["close"]))
            # Откат должен коснуться 4H зоны, не пробив её низ, и снять локальную ликвидность отката (минимум 1H/4H свинга)
            if not (pull_l<=zone_hi*1.004 and pull_l>=sl*0.996):continue
            sw_lows=[float(cl1[m]["low"]) for m in range(len(cl1)-24,len(cl1)-3) if float(cl1[m]["low"])<=min(float(cl1[m-1]["low"]),float(cl1[m+1]["low"])) and float(cl1[m]["low"])>pull_l]
            if not sw_lows:continue
            swept_lvl=min(sw_lows)
            entry=min(pr,max(trig_lvl,(zone_hi+pull_l)/2))
            if entry<=pull_l*1.003:entry=pr
            stop=pull_l*0.997
            target=imp_hi
            if target<=entry:continue
            risk,rew=(entry-stop)/entry,(target-entry)/entry
        else:
            sh=max(float(cl4[i]["high"]),float(cl4[i-1]["high"]))
            if sh<=max(float(c["high"]) for c in lb):continue
            imp_lo=min(float(c["low"]) for c in cl4[i+1:])
            if (sh-imp_lo)<atr*1.5:continue
            fk=next((k for k in range(i,min(i+6,len(cl4)-2)) if float(cl4[k+2]["high"])<float(cl4[k]["low"])),None)
            zone_lo=float(cl4[fk]["low"]) if fk is not None else min(float(cl4[i]["open"]),float(cl4[i]["close"]))
            if ((sh-zone_lo)/sh)>0.05:zone_lo=min(float(cl4[i]["open"]),float(cl4[i]["close"]))
            if not (pull_h>=zone_lo*0.996 and pull_h<=sh*1.004):continue
            sw_highs=[float(cl1[m]["high"]) for m in range(len(cl1)-24,len(cl1)-3) if float(cl1[m]["high"])>=max(float(cl1[m-1]["high"]),float(cl1[m+1]["high"])) and float(cl1[m]["high"])<pull_h]
            if not sw_highs:continue
            swept_lvl=max(sw_highs)
            entry=max(pr,min(trig_lvl,(zone_lo+pull_h)/2))
            if entry>=pull_h*0.997:entry=pr
            stop=pull_h*1.003
            target=imp_lo
            if target>=entry:continue
            risk,rew=(stop-entry)/entry,(entry-target)/entry
        if risk<=0.0025 or rew<=0:continue
        rrr=round((rew-FEE_PCT/100)/risk,2)
        if rrr<MIN_RRR:continue
        if not check_1d_clear(csd,stop,entry,direction):continue
        zl,zh=(sl,zone_hi) if direction=="LONG" else (zone_lo,sh)
        ztype="4H FVG + OB" if fk is not None else "4H OB"
        return {"zl":zl,"zh":zh,"ztype":ztype,"swept":fmt(swept_lvl),"trig":trig_desc,"pr":fmt(pr),"entry":fmt(entry),"stop":fmt(stop),"target":fmt(target),"rrr":rrr,"sl":round(risk*100,1),"tp":round(rew*100,1)}
    return None

def check_ob(sym):
    res=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":150})
    if not res or len(res)<35:return None
    cs4=sorted(res,key=lambda x:int(x["time"]))
    rd_raw=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1d","limit":70})
    csd=sorted(rd_raw,key=lambda x:int(x["time"])) if rd_raw and len(rd_raw)>=25 else list()
    indep,r_btc=is_btc_independent(cs4,csd)
    if not indep:return None
    tr_4h,tr_1d=get_strict_trend(cs4),get_strict_trend(csd)
    if tr_4h=="NEUTRAL" or tr_1d!=tr_4h:return None
    direction="LONG" if tr_4h=="UP" else "SHORT"
    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":80})
    if not r1 or len(r1)<25:return None
    s1=sorted(r1,key=lambda x:int(x["time"]))
    stp=find_trend_continuation(cs4,s1,csd,direction)
    if not stp:return None
    dp,tot=depth_info(sym,stp["zl"],stp["zh"],float(s1[-1]["close"]),cs4,s1,direction)
    if "ВЫСОКИЙ РИСК ПРОБОЯ" in dp or "СПУФ" in dp:return None
    return {"s":disp_name(sym),"dir":direction,"r_btc":round(r_btc,2),"ztype":stp["ztype"],"zl":fmt(stp["zl"]),"zh":fmt(stp["zh"]),"swept":stp["swept"],"trig":stp["trig"],"pr":stp["pr"],"entry":stp["entry"],"stop":stp["stop"],"target":stp["target"],"rrr":stp["rrr"],"sl":stp["sl"],"tp":stp["tp"],"dp":dp,"vol":tot,"fr":fund_tag(sym,direction)}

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
    global BTC_4H,BTC_1D
    ERR.clear()
    rb4=gbx("/openApi/swap/v3/quote/klines",{"symbol":"BTC-USDT","interval":"4h","limit":35})
    rbd=gbx("/openApi/swap/v3/quote/klines",{"symbol":"BTC-USDT","interval":"1d","limit":25})
    BTC_4H=sorted(rb4,key=lambda x:int(x["time"])) if rb4 else list()
    BTC_1D=sorted(rbd,key=lambda x:int(x["time"])) if rbd else list()
    cs=gbx("/openApi/swap/v2/quote/contracts")
    if not cs:err_t=ERR[-1].replace("<","&lt;").replace(">","&gt;") if ERR else "пустой ответ";tg(f"Не удалось получить список фьючерсов BingX.\n<code>{err_t}</code>");return
    tk=gbx("/openApi/swap/v2/quote/ticker");vm={t.get("symbol",""):(float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0)*float(t.get("lastPrice") or 0)) for t in (tk if isinstance(tk,list) else list())}
    syms=[c["symbol"] for c in cs if c.get("status")==1 and c.get("currency")=="USDT" and not any(c["symbol"].startswith(p) for p in ("NCCO","NCSK","NCSI","NCFX","NCET")) and (not vm or vm.get(c["symbol"],0)>=MIN_VOL)]
    res=[r for r in ThreadPoolExecutor(max_workers=12).map(check_ob,syms) if r]
    if not res:tg(f"Проверено {len(syms)} пар (объём ≥$300K). Продолжений тренда [1D+4H] после снятия ликвидности на автономных от BTC монетах сейчас нет.");return
    res.sort(key=lambda x:(x["rrr"],x["vol"]),reverse=True)
    lines=[f"🚀 <b>ПРОДОЛЖЕНИЕ ТРЕНДА [1D + 4H] (Откат + Снятие ликвидности в 4H зоне, без BTC)</b> | Проверено {len(syms)} пар:\n"]
    for r in res[:20]:
        db="🟢 <b>LONG (ПО ТРЕНДУ)</b>" if r["dir"]=="LONG" else "🔴 <b>SHORT (ПО ТРЕНДУ)</b>"
        lines.append(f"• <b>{r['s']}</b> | {db} | Корр. BTC: <b>{r['r_btc']}</b>\n  🧲 Опора: <b>{r['ztype']}</b> <code>{r['zl']}–{r['zh']}</code>\n  💧 На откате снята ликвидность: <code>{r['swept']}</code>\n  🕯 Подтверждение: <b>{r['trig']}</b> (сейчас: <code>{r['pr']}</code>)\n  📍 Вход: <code>{r['entry']}</code> | Стоп: <code>{r['stop']}</code> (-{r['sl']}%) | Цель: <code>{r['target']}</code> (+{r['tp']}%) | <b>RRR: {r['rrr']}</b>\n  {r['dp']}\n  {r['fr']}\n────────────────────")
    tg("\n".join(lines))

if __name__=="__main__":main()
