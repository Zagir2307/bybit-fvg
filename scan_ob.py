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
ERR,BTC_4H,BTC_1H,GT_MULT=list(),list(),list(),dict()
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
        if (isinstance(d,list) and d) or (isinstance(d,dict) and (d.get("asks") or d.get("bids") or d.get("retCode")==0 or "lastFundingRate" in d)):return d

def gbx(p,pr=None):
    d=cf(f"{BX}{p}"+(f"?{urllib.parse.urlencode(pr)}" if pr else ""))
    return d["data"] if isinstance(d,dict) and d.get("code")==0 else None

def pa(rows,m=1.0):
    out=list()
    for x in rows or list():
        try:
            if isinstance(x,dict):p,q=float(x["p"]),float(x["s"])
            else:it=iter(x);p,q=float(next(it)),float(next(it))
            if p>0 and q>0:out.append((p,p*q*m))
        except Exception:continue
    return out

def ob_book(ex,sym,cl,side):
    k="asks" if side=="SHORT" else "bids"
    bk="a" if side=="SHORT" else "b"
    if ex=="Binance":d=cfm(BN,f"/fapi/v1/depth?symbol={cl}&limit=500");return pa(d.get(k) if isinstance(d,dict) else None)
    if ex=="Bybit":d=cfm(BY,f"/v5/market/orderbook?category=linear&symbol={cl}&limit=500");return pa(d.get("result",{}).get(bk) if isinstance(d,dict) and d.get("retCode")==0 else None)
    if ex=="OKX":d=cf(f"{OKX}/api/v5/market/books?instId={sym}-SWAP&sz=400");return pa(next(iter(d["data"]),{}).get(k) if isinstance(d,dict) and d.get("code")=="0" and d.get("data") else None)
    if ex=="Bitget":d=cf(f"{BG}/api/v2/mix/market/merge-depth?productType=USDT-FUTURES&symbol={cl}&limit=150");return pa(d.get("data",{}).get(k) if isinstance(d,dict) and d.get("code")=="00000" else None)
    if ex=="Gate":
        gs=sym.replace("-","_");m=GT_MULT.get(gs,1.0)
        d=cf(f"{GT}/api/v4/futures/usdt/order_book?contract={gs}&limit=100");return pa(d.get(k) if isinstance(d,dict) else None,m)
    d=gbx("/openApi/swap/v2/quote/depth",{"symbol":sym,"limit":100});return pa(d.get(k) if isinstance(d,dict) else None)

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
    return f"💰 Фандинг [{ex}] {round(fr,3)}%{ts}"
def btc_corr(cs,btc_ref):
    if len(btc_ref)<25 or len(cs)<25:return None
    bm={int(c["time"]):(float(c["close"])-float(c["open"]))/float(c["open"])*100 for c in btc_ref[-35:] if float(c["open"])>0}
    pr=[(bm[int(c["time"])],(float(c["close"])-float(c["open"]))/float(c["open"])*100) for c in cs[-35:] if int(c["time"]) in bm and float(c["open"])>0]
    if len(pr)<15:return None
    mx,my=sum(x for x,_ in pr)/len(pr),sum(y for _,y in pr)/len(pr)
    dx,dy=sum((x-mx)**2 for x,_ in pr),sum((y-my)**2 for _,y in pr)
    return sum((x-mx)*(y-my) for x,y in pr)/((dx*dy)**0.5) if dx>0 and dy>0 else 0.0

def depth_brief(sym,zl,zh,side):
    cl,tot,wl,ac=sym.replace("-",""),0.0,list(),list()
    exs=("Binance","Bybit","OKX","Bitget","Gate","BingX")
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs={ex:pool.submit(ob_book,ex,sym,cl,side) for ex in exs}
        for ex,fut in futs.items():
            a=fut.result()
            if not a:continue
            ac.append(ex);av=sum(u for _,u in a)/len(a)
            io=[(p,u) for p,u in a if zl*0.997<=p<=zh*1.003]
            if io:zs=sum(u for _,u in io);tot+=zs;wu,wp=max((u,p) for p,u in io);wl.append((wu,wp,wu/av if av>0 else 0,ex))
    exl="/".join(ac) or "BingX"
    if not wl:return f"🧱 Стакан: рынок ({exl})"
    wl.sort(reverse=True);wu,wp,rt,ex=next(iter(wl))
    return f"🧱 Стакан [{ex}]: плита <b>${int(wu):,}</b> @ <code>{fmt(wp)}</code> (всего в зоне: <b>${int(tot):,}</b>)"

def calc_atr(cs,n=20):
    sub=cs[-n-1:-1] if len(cs)>n+1 else cs[:-1]
    trs=[max(float(sub[k]["high"])-float(sub[k]["low"]),abs(float(sub[k]["high"])-float(sub[k-1]["close"])),abs(float(sub[k]["low"])-float(sub[k-1]["close"]))) for k in range(1,len(sub))]
    return sum(trs)/len(trs) if trs else 0.0

def get_strict_bias(cs4,csd):
    if len(cs4)<45:return "NONE"
    atr4=calc_atr(cs4)
    if atr4<=0:return "NONE"
    old4=cs4[-60:-15] if len(cs4)>=60 else cs4[:-15]
    rec4=cs4[-15:-1]
    if not old4 or not rec4:return "NONE"
    hi_o,hi_n=max(float(c["high"]) for c in old4),max(float(c["high"]) for c in rec4)
    lo_o,lo_n=min(float(c["low"]) for c in old4),min(float(c["low"]) for c in rec4)
    down4=(hi_n<hi_o-atr4*0.35) and (lo_n<lo_o-atr4*0.25)
    up4=(hi_n>hi_o+atr4*0.35) and (lo_n>lo_o+atr4*0.25)
    if down4==up4:return "NONE"
    bias="SHORT" if down4 else "LONG"

    if csd and len(csd)>=25:
        atrd=calc_atr(csd,14)
        if atrd>0:
            old_d,rec_d=csd[-25:-7],csd[-7:-1]
            if old_d and rec_d:
                d_up=(max(float(c["high"]) for c in rec_d)>max(float(c["high"]) for c in old_d)+atrd*0.3) and (min(float(c["low"]) for c in rec_d)>min(float(c["low"]) for c in old_d)+atrd*0.3)
                d_dn=(max(float(c["high"]) for c in rec_d)<max(float(c["high"]) for c in old_d)-atrd*0.3) and (min(float(c["low"]) for c in rec_d)<min(float(c["low"]) for c in old_d)-atrd*0.3)
                if bias=="SHORT" and d_up:return "NONE"
                if bias=="LONG" and d_dn:return "NONE"
    return bias

def find_zones(cs,pr,tf_name,bias,depth=110):
    out=list()
    if bias not in ("SHORT","LONG") or len(cs)<25 or pr<=0:return out
    atr=calc_atr(cs)
    if atr<=0:return out
    end_idx=len(cs)-3
    start_idx=max(4,len(cs)-depth)
    for i in range(end_idx,start_idx,-1):
        if i+3>=len(cs):continue
        o,h,l,cl=float(cs[i]["open"]),float(cs[i]["high"]),float(cs[i]["low"]),float(cs[i]["close"])
        if h<=l:continue
        lb=cs[max(0,i-7):i-2]
        if bias=="SHORT":
            is_bear_fvg=h<float(cs[i-1]["high"]) and float(cs[i+1]["high"])<float(cs[i-1]["low"])
            sw_hi=max(h,float(cs[i-1]["high"]),float(cs[i-2]["high"]))
            is_bear_ob=(len(lb)>=3 and sw_hi>max(float(c["high"]) for c in lb))
            if is_bear_fvg or is_bear_ob:
                zh=float(cs[i-1]["low"]) if is_bear_fvg else sw_hi
                zl=float(cs[i+1]["high"]) if is_bear_fvg else min(o,cl)
                if zh>zl and (zh-zl)/zh<=0.055:
                    fut=cs[i+2:] if is_bear_fvg else cs[i+1:]
                    if len(fut)<3:continue
                    if any(max(float(c["open"]),float(c["close"]))>zh for c in fut):continue
                    if len(fut)>2 and any(float(c["high"])>zh*1.003 for c in fut[:-2]):continue
                    min_after=min(float(c["low"]) for c in fut[:-1])
                    if (zh-min_after)>=atr*1.2:
                        dist=((zl-pr)/pr)*100
                        if -0.3<=dist<=1.6 and pr<=zh*1.002:
                            out.append({"side":"SHORT","tf":tf_name,"zl":zl,"zh":zh,"idx":i,"dist":round(dist,2),"kind":"FVG" if is_bear_fvg else "OB"})
        elif bias=="LONG":
            is_bull_fvg=l>float(cs[i-1]["low"]) and float(cs[i+1]["low"])>float(cs[i-1]["high"])
            sw_lo=min(l,float(cs[i-1]["low"]),float(cs[i-2]["low"]))
            is_bull_ob=(len(lb)>=3 and sw_lo<min(float(c["low"]) for c in lb))
            if is_bull_fvg or is_bull_ob:
                zl=float(cs[i-1]["high"]) if is_bull_fvg else sw_lo
                zh=float(cs[i+1]["low"]) if is_bull_fvg else max(o,cl)
                if zh>zl and (zh-zl)/zh<=0.055:
                    fut=cs[i+2:] if is_bull_fvg else cs[i+1:]
                    if len(fut)<3:continue
                    if any(min(float(c["open"]),float(c["close"]))<zl for c in fut):continue
                    if len(fut)>2 and any(float(c["low"])<zl*0.997 for c in fut[:-2]):continue
                    max_after=max(float(c["high"]) for c in fut[:-1])
                    if (max_after-zl)>=atr*1.2:
                        dist=((pr-zh)/pr)*100
                        if -0.3<=dist<=1.6 and pr>=zl*0.998:
                            out.append({"side":"LONG","tf":tf_name,"zl":zl,"zh":zh,"idx":i,"dist":round(dist,2),"kind":"FVG" if is_bull_fvg else "OB"})
    return out

def check_1h_close(s1,zl,zh,side):
    if not s1 or len(s1)<5:return False
    c1=s1[-2]
    o,h,l,cl=float(c1["open"]),float(c1["high"]),float(c1["low"]),float(c1["close"])
    rng=h-l
    if rng<=0:return False
    if side=="SHORT":
        if h<zl*0.998 or cl>zh:return False
        wick=h-max(o,cl)
        return cl<o or (wick/rng)>=0.45
    else:
        if l>zh*1.002 or cl<zl:return False
        wick=min(o,cl)-l
        return cl>o or (wick/rng)>=0.45

def calc_ema(vals,period=50):
    if len(vals)<period:return None
    k=2.0/(period+1)
    ema=sum(vals[:period])/period
    for v in vals[period:]:ema=v*k+ema*(1.0-k)
    return ema

def has_nearby_pool(cs,edge,side,pct=0.04):
    if not cs or len(cs)<6:return False
    for idx in range(1,len(cs)-1):
        if side=="SHORT":
            h=float(cs[idx]["high"])
            if edge<h<=edge*(1.0+pct):
                if h>=float(cs[idx-1]["high"]) and h>=float(cs[idx+1]["high"]):
                    if not any(float(c["high"])>=h*0.9995 for c in cs[idx+1:]):return True
        else:
            l=float(cs[idx]["low"])
            if edge*(1.0-pct)<=l<edge:
                if l<=float(cs[idx-1]["low"]) and l<=float(cs[idx+1]["low"]):
                    if not any(float(c["low"])<=l*1.0005 for c in cs[idx+1:]):return True
    return False

def find_target_by_time(cs,zone_ts,entry_p,side,atr):
    if not cs or len(cs)<10:return None
    cands=list()
    for idx in range(2,len(cs)-1):
        if int(cs[idx]["time"])<=zone_ts:continue
        if side=="SHORT":
            l=float(cs[idx]["low"])
            if l<entry_p-atr*0.8 and l<=min(float(cs[idx-1]["low"]),float(cs[idx+1]["low"])):
                if not any(float(c["low"])<=l*1.001 for c in cs[idx+1:]):cands.append(l)
        else:
            h=float(cs[idx]["high"])
            if h>entry_p+atr*0.8 and h>=max(float(cs[idx-1]["high"]),float(cs[idx+1]["high"])):
                if not any(float(c["high"])>=h*0.999 for c in cs[idx+1:]):cands.append(h)
    return (max(cands) if side=="SHORT" else min(cands)) if cands else None

def check_ob(sym):
    r4=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":200})
    if not r4 or len(r4)<60:return None
    cs4=sorted(r4,key=lambda x:int(x["time"]))
    r_btc4=btc_corr(cs4,BTC_4H)
    if r_btc4 is None or r_btc4>=0.35:return None

    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":180})
    if not r1 or len(r1)<45:return None
    s1=sorted(r1,key=lambda x:int(x["time"]))
    r_btc1=btc_corr(s1,BTC_1H)
    if r_btc1 is None or r_btc1>=0.35:return None

    rd=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1d","limit":90})
    csd=sorted(rd,key=lambda x:int(x["time"])) if rd and len(rd)>=25 else list()

    bias=get_strict_bias(cs4,csd)
    if bias=="NONE":return None

    pr=float(s1[-1]["close"])
    if pr<=0:return None

    closes4=[float(c["close"]) for c in cs4]
    ema50_now=calc_ema(closes4,50)
    ema50_prev=calc_ema(closes4[:-5],50)
    if ema50_now is None or ema50_prev is None:return None
    if bias=="SHORT" and (pr>ema50_now*1.008 or ema50_now>=ema50_prev):return None
    if bias=="LONG" and (pr<ema50_now*0.992 or ema50_now<=ema50_prev):return None

    z1=find_zones(s1,pr,"1H",bias,120)
    z4=find_zones(cs4,pr,"4H",bias,120)
    all_z=z1+z4
    if not all_z:return None

    r15=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"15m","limit":120})
    s15=sorted(r15,key=lambda x:int(x["time"])) if r15 and len(r15)>=45 else list()
    z15=find_zones(s15,pr,"15m",bias,90) if s15 else list()
    zd=find_zones(csd,pr,"1D",bias,60) if csd else list()

    c1=s1[-2]
    c0=s1[-1]
    atr1=calc_atr(s1)
    if atr1<=0:return None
    sig_rng=float(c1["high"])-float(c1["low"])
    if sig_rng>atr1*2.5:return None

    if s15 and len(s15)>=4:
        c15_prev=s15[-2]
        if bias=="SHORT" and pr>float(c15_prev["high"]):return None
        if bias=="LONG" and pr<float(c15_prev["low"]):return None

    best=None
    for z in all_z:
        side,zl,zh=z["side"],z["zl"],z["zh"]
        if side!=bias:continue

        if not check_1h_close(s1,zl,zh,side):continue

        if side=="SHORT":
            if float(c0["high"])>zh*1.002:continue
            sig_mid=(float(c1["open"])+float(c1["close"]))/2.0
            if float(c0["close"])>sig_mid and float(c1["close"])<float(c1["open"]):continue
        else:
            if float(c0["low"])<zl*0.998:continue
            sig_mid=(float(c1["open"])+float(c1["close"]))/2.0
            if float(c0["close"])<sig_mid and float(c1["close"])>float(c1["open"]):continue

        c4_prev=cs4[-2]
        if side=="SHORT" and float(c4_prev["close"])>zh:continue
        if side=="LONG" and float(c4_prev["close"])<zl:continue

        edge=zh if side=="SHORT" else zl
        if has_nearby_pool(cs4,edge,side,0.04) or (csd and has_nearby_pool(csd,edge,side,0.045)):
            continue

        recent_hi=max(float(c["high"]) for c in s1[-3:])
        recent_lo=min(float(c["low"]) for c in s1[-3:])
        swept=(recent_hi>zh) if side=="SHORT" else (recent_lo<zl)

        tfs=[z["tf"]]
        kinds={z["kind"]}
        for oz in (z15+z1+z4+zd):
            if oz["side"]==side and oz["tf"] not in tfs:
                if abs(oz["zh"]-zh)/zh<=0.015 or abs(oz["zl"]-zl)/zl<=0.015:
                    tfs.append(oz["tf"]);kinds.add(oz["kind"])
        if len(kinds)>1:tfs.append("OB+FVG")

        if len(tfs)<3:continue

        entry_p=pr
        sl_lvl=(max(zh,recent_hi)*1.003) if side=="SHORT" else (min(zl,recent_lo)*0.997)

        if side=="SHORT" and (entry_p>=sl_lvl or entry_p<zl*0.985):continue
        if side=="LONG" and (entry_p<=sl_lvl or entry_p>zh*1.015):continue

        ref_cs=s1 if z["tf"]=="1H" else cs4
        zone_ts=int(ref_cs[z["idx"]]["time"])
        atr_ref=calc_atr(ref_cs)
        tp_lvl=find_target_by_time(ref_cs,zone_ts,entry_p,side,atr_ref)
        if not tp_lvl and z["tf"]=="4H":
            tp_lvl=find_target_by_time(s1,zone_ts,entry_p,side,atr1)
        if not tp_lvl:continue

        if side=="SHORT":
            sl_pct=round(((sl_lvl-entry_p)/entry_p)*100,2)
            tp_pct=round(((entry_p-tp_lvl)/entry_p)*100,2)
        else:
            sl_pct=round(((entry_p-sl_lvl)/entry_p)*100,2)
            tp_pct=round(((tp_lvl-entry_p)/entry_p)*100,2)

        if sl_pct<0.8 or sl_pct>5.0 or tp_pct<2.5:continue
        rr=round(tp_pct/sl_pct,2)
        if rr<1.8:continue

        score=len(tfs)+(2 if swept else 1)+(1 if rr>=2.5 else 0)
        grade="A+" if score>=5 else "A"
        cand={"side":side,"zl":zl,"zh":zh,"tfs":tfs,"swept":swept,"entry":entry_p,"sl":sl_lvl,"sl_pct":sl_pct,"tp":tp_lvl,"tp_pct":tp_pct,"rr":rr,"grade":grade,"score":score}
        if best is None or (cand["swept"],cand["score"],cand["rr"])>(best["swept"],best["score"],best["rr"]):
            best=cand

    if not best:return None

    side_lbl="🔴 <b>ШОРТ (по 4H/1D тренду)</b>" if best["side"]=="SHORT" else "🟢 <b>ЛОНГ (по 4H/1D тренду)</b>"
    sw_lbl="💥 <b>СВИП СНЯТ + ОТБОЙ 1H</b>" if best["swept"] else "✅ <b>ЧИСТЫЙ ОТБОЙ 1H (путь за стопом чист)</b>"
    tfs_str=" + ".join(best["tfs"])
    dp=depth_brief(sym,best["zl"],best["zh"],best["side"])
    fr=fund_tag(sym)
    corr_max=round(max(r_btc4,r_btc1),2)

    card=(
        f"• <b>{disp_name(sym)}</b> | {side_lbl} | <b>Оценка {best['grade']}</b>\n"
        f"  {sw_lbl}\n"
        f"  🧩 Совпадения: <b>{tfs_str}</b> (макс. корр. BTC: <b>{corr_max}</b>)\n"
        f"  📥 <b>Вход:</b> <code>{fmt(best['entry'])}</code> (зона: <code>{fmt(best['zl'])}–{fmt(best['zh'])}</code>)\n"
        f"  🛑 <b>Стоп:</b> <code>{fmt(best['sl'])}</code> (<b>{best['sl_pct']}%</b>)\n"
        f"  🎯 <b>Цель:</b> <code>{fmt(best['tp'])}</code> (<b>{best['tp_pct']}%</b>) | <b>RRR: {best['rr']}</b>\n"
        f"  {dp}"+(f"\n  {fr}" if fr else "")
    )
    return {"swept":best["swept"],"score":best["score"],"rr":best["rr"],"card":card}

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
    global BTC_4H,BTC_1H,GT_MULT
    ERR.clear()
    gc=cf(f"{GT}/api/v4/futures/usdt/contracts")
    if isinstance(gc,list):GT_MULT={c.get("name",""):float(c.get("quanto_multiplier") or 1) for c in gc if c.get("name")}
    rb4=gbx("/openApi/swap/v3/quote/klines",{"symbol":"BTC-USDT","interval":"4h","limit":40})
    BTC_4H=sorted(rb4,key=lambda x:int(x["time"])) if rb4 else list()
    rb1=gbx("/openApi/swap/v3/quote/klines",{"symbol":"BTC-USDT","interval":"1h","limit":40})
    BTC_1H=sorted(rb1,key=lambda x:int(x["time"])) if rb1 else list()

    cs=gbx("/openApi/swap/v2/quote/contracts")
    if not cs:err_t=ERR[-1].replace("<","&lt;").replace(">","&gt;") if ERR else "пустой ответ";tg(f"Не удалось получить список фьючерсов BingX.\n<code>{err_t}</code>");return
    tk=gbx("/openApi/swap/v2/quote/ticker");vm={t.get("symbol",""):(float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0)*float(t.get("lastPrice") or 0)) for t in (tk if isinstance(tk,list) else list())}
    syms=[c["symbol"] for c in cs if c.get("status")==1 and c.get("currency")=="USDT" and not any(c["symbol"].startswith(p) for p in ("NCCO","NCSK","NCSI","NCFX","NCET")) and (not vm or vm.get(c["symbol"],0)>=MIN_VOL)]
    res=[r for r in ThreadPoolExecutor(max_workers=20).map(check_ob,syms) if r]
    if not res:
        tg(f"Проверено {len(syms)} пар. Строгих сетапов A/A+ по 4H/1D тренду (отбой 1H, без пулов за стопом) сейчас нет.")
        return

    res.sort(key=lambda x:(x["swept"],x["score"],x["rr"]),reverse=True)
    top=res[:5]
    hdr=f"💎 <b>[ИДЕАЛЬНЫЕ СЕТАПЫ A/A+ • СТРОГО ПО 4H/1D ТРЕНДУ]</b> (найдено {len(res)}, топ-{len(top)} из {len(syms)}):\n"
    tg("\n".join([hdr]+[f"{r['card']}\n────────────────────" for r in top]))

if __name__=="__main__":main()

