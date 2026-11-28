import os,time,json,urllib.request,urllib.parse
from operator import itemgetter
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
ERR=[]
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

def vol_1h(sym,cs4):
    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":15})
    qv=lambda c:float(c.get("quoteVolume",0)) or float(c.get("volume",0))*float(c["close"])
    if not r1 or len(r1)<6:return qv(cs4[-2])/240.0,"📊 1H объём: нет данных"
    s1=sorted(r1,key=lambda x:int(x["time"]));cl=s1[:-1];base=cl[:-3] if len(cl)>=6 else cl[:-1]
    ab=max(1.0,sum(qv(c) for c in base)/len(base) if base else 1.0);rec3=cl[-3:];ar=sum(qv(c) for c in rec3)/len(rec3)
    cp=qv(s1[-1])*(60.0/max(5,int((time.time()%3600)/60)))
    bv=[qv(c) for c in rec3+[s1[-1]] if float(c["close"])>float(c["open"])]
    mb=max(bv)/ab if bv else 0.0;rt=round(max(ar,cp,max(bv) if bv else 0)/ab,2);um=max(ar,ab)/60.0
    if rt>=1.8 or mb>=2.0:return um,f"🚨 <b>1H объём x{rt} — ВЫСОКИЙ РИСК ПРОБОЯ!</b>"
    if rt>=1.25:return um,f"⚡ 1H объём x{rt} — напор покупателей повышен"
    return um,f"🛡 1H объём x{rt} — напор слабый (пробой маловероятен)"

def check_m5_bos(sym,pr):
    r5=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"5m","limit":45})
    if not r5 or len(r5)<15:return None
    s5=sorted(r5,key=lambda x:int(x["time"]));rc=s5[-36:]
    pi=max(range(len(rc)),key=lambda k:float(rc[k]["high"]))
    if pi>=len(rc)-2:return None
    pl=float(rc[pi]["low"]);ca=rc[pi+1:-1]
    bp=rc[max(0,pi-10):pi];sl=min((float(c["low"]) for c in bp),default=pl)
    bs=any(float(c["close"])<sl for c in ca);bp_bar=any(float(c["close"])<pl for c in ca)
    if not (bs or bp_bar):return None
    fg=None
    for j in range(pi+2,len(rc)-1):
        c1l,c3h=float(rc[j-2]["low"]),float(rc[j]["high"])
        if c1l>c3h and ((c1l-c3h)/c3h)*100>=0.08 and pr<c1l*1.003:fg=(c3h,c1l);break
    if not fg and not bs:return None
    ma=(len(rc)-1-pi)*5
    if fg:fg0,fg1=fg;ft=f" | ретест M5 FVG: <code>{fmt(fg0)}–{fmt(fg1)}</code>"
    else:ft=""
    if bs and fg:return f"✅ <b>Слом M5 [BOS + FVG]</b> ({ma}м назад, пробит <code>{fmt(sl)}</code>){ft}"
    if bs:return f"✅ <b>Слом M5 [BOS]</b> ({ma}м назад, ниже <code>{fmt(sl)}</code>)"
    return f"⚡ <b>Импульс M5 [V-разворот + FVG]</b> ({ma}м назад){ft}"

def wall_sz(m):return "ОГРОМНАЯ" if m>=10 else ("КРУПНАЯ" if m>=3 else ("СРЕДНЯЯ" if m>=1 else "МЕЛКАЯ"))
def depth_info(sym,ol,oh,pr,cs4,um,v1h):
    cl,tot,wl,ac=sym.replace("-",""),0.0,[],[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs={ex:pool.submit(asks_ex,ex,sym,cl) for ex in ("Binance","Bybit","OKX","Bitget","Gate","BingX")}
        for ex,fut in futs.items():
            a=fut.result()
            if not a:continue
            ac.append(ex);av=sum(u for _,u in a)/len(a);io=[(p,u) for p,u in a if ol*0.996<=p<=oh*1.008]
            if io:zs=sum(u for _,u in io);tot+=zs;wu,wp=max((u,p) for p,u in io);wl.append((wu,wp,wu/av if av>0 else 0,wu/zs if zs>0 else 0,ex))
    exl="/".join(ac) or "нет связи"
    if not wl:return f"🧱 В OB стен нет\n  {v1h}\n  🌐 Биржи: {exl}",0.0
    wl.sort(reverse=True);wu,wp,rt,sh,ex=next(iter(wl));em=round(tot/um,1) if um>0 else 0;wm=round(wu/um,1) if um>0 else 0
    et=f"~{em} мин — <b>БЕТОН</b>" if em>=5.0 else (f"~{em} мин" if em>0 else "н/д")
    wt=f" (~{wm} мин торгов — <b>{wall_sz(wm)}</b>)" if wm>0 else ""
    bx=[e for w_u,_,r_t,s_h,e in wl if w_u>=5000 and (r_t>=2.0 or s_h>=0.2)];el="+".join(bx) if len(bx)>1 else ex
    if wu>=5000 and (rt>=2.0 or sh>=0.2):
        time.sleep(15);rem=sum(u for p,u in asks_ex(ex,sym,cl) if abs(p-wp)/wp<=0.002);pct=int(rem/wu*100)
        if rem>=wu*0.6:
            td=cfm(BN,f"/fapi/v1/aggTrades?symbol={cl}&limit=200") if abs(wp-pr)/pr<=0.005 else None
            bv=sum(float(t["p"])*float(t["q"]) for t in td if not t.get("m") and abs(float(t["p"])-wp)/wp<=0.002) if isinstance(td,list) else 0
            tr=f" + 🔥 лента: <b>${int(bv):,}</b> в стену!" if bv>=5000 else "";pf="🔥 <b>ДВОЙНАЯ СТЕНА" if len(bx)>1 else "🧱 <b>СТЕНА"
            return f"{pf} [{el}] ✅ 15с ({pct}% стоит)!</b>\n  📍 Цена стены: <code>{fmt(wp)}</code> | Размер: <b>${int(wu):,}</b>{wt}{tr}\n  🛡 Запас продаж в OB: <b>${int(tot):,}</b> ({et}) | Перекос: <b>x{round(rt,1)}</b>\n  {v1h}\n  🌐 Биржи: {exl}",tot
        return f"⚠️ <b>СПУФ [{ex}] (сняли за 15с, осталось {pct}%)!</b>\n  📍 Была цена: <code>{fmt(wp)}</code> | Было: ${int(wu):,}\n  {v1h}\n  🌐 Биржи: {exl}",max(0.0,tot-wu)
    return f"🧱 [{ex}] Макс @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b>{wt}\n  🛡 Запас продаж в OB: <b>${int(tot):,}</b> ({et})\n  {v1h}\n  🌐 Биржи: {exl}",tot
def fvg_b(cs,pr,lb=75):
    cl=cs[:-1]
    for j in range(len(cl)-3,max(0,len(cl)-lb),-1):
        c1h,c3l=float(cl[j]["high"]),float(cl[j+2]["low"])
        if c3l>c1h and ((c3l-c1h)/c1h)*100>=0.2 and min(float(c["low"]) for c in cl[j+3:]+[cs[-1]])>c1h+(c3l-c1h)*0.35 and pr>c3l*0.998:return fmt(c1h),fmt(c3l),c3l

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
    abw=[(gl,gh) for gl,gh in gw if gh>obh*1.015]
    abd=[(gl,gh) for gl,gh in gd if gh>obh*1.015]
    lns=[]
    if abw:tw0,tw1=max(abw,key=itemgetter(1));lns.append(f"⚠️ Имбаланс [1W] выше: <code>{fmt(tw0)}–{fmt(tw1)}</code>")
    if abd:td0,td1=max(abd,key=itemgetter(1));lns.append(f"⚠️ Имбаланс [1D] выше: <code>{fmt(td0)}–{fmt(td1)}</code>")
    if not lns:
        cw=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gw) or (has_mir(csw,obl,obh) if csw else False)
        cd=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gd) or (has_mir(csd,obl,obh) if csd else False)
        tg=["1W"] if cw else [];tg+=["1D"] if cd else []
        lns.append(f"🔥 <b>СОВПАДЕНИЕ [{'/'.join(tg)}]</b> — перекрытие старшего уровня!" if tg else "✅ Старших магнитов выше нет — зона чистая")
    return "\n  ".join(lns),bool(abw)

def scan_ext(cs,pr,hi,depth,gap,is_1d=True):
    if len(cs)<20 or pr<=0:return None
    mb=25.0 if is_1d else 16.0
    if any(((float(c["high"])-float(c["low"]))/float(c["low"]))*100>mb for c in cs[-12:] if float(c["low"])>0):return None
    hl,hh=min(float(c["low"]) for c in cs),max(float(c["high"]) for c in cs)
    pos=(pr-hl)/(hh-hl) if hh>hl else 0
    if ((pr-hl)/pr)*100<6.0 or pos<0.05 or pos>0.90:return None
    cut,md,sw=(-1,7.0,3) if is_1d else (-2,4.5,3)
    for i in range(len(cs)-gap,max(0,len(cs)-depth),-1):
        lo,ob_hi=float(cs[i]["low"]),float(cs[i]["high"])
        if ob_hi<=lo or i+2>=len(cs) or float(cs[i+2]["high"])>=lo:continue
        lsw=cs[max(0,i-sw):i]
        if lsw and max(float(c["high"]) for c in lsw)>=ob_hi:continue
        mid=cs[i+1:cut]
        if len(mid)<3 or max(float(c["high"]) for c in mid)>=lo:continue
        sl=min(float(c["low"]) for c in mid);mi=min(range(len(mid)),key=lambda k:float(mid[k]["low"]))
        if mi<1 or ((ob_hi-sl)/ob_hi)*100<md or ((ob_hi-sl)/sl)*100>90.0:continue
        pk=max(hi,float(cs[-2]["high"]),float(cs[-3]["high"]));dist=((lo-pk)/lo)*100;sp=((pk-ob_hi)/ob_hi)*100;pb=((ob_hi-pr)/ob_hi)*100
        if dist<=3.5 and sp<=3.0 and pb<=8.5:
            if pk>ob_hi:st=f"тест Swing OB + свип <b>+{round(sp,1)}%</b>"
            elif pk>=lo:st="внутри зоны Swing OB"
            else:st=f"подход к Swing OB (осталось <b>{round(dist,1)}%</b>)"
            return "🎯 EXTREME OB",st,round(max(0.0,pb),1),lo,ob_hi,max(pk,ob_hi)

def scan_int(cs,pr,lb=75,is_1d=False):
    if len(cs)<25 or pr<=0:return None
    w=6 if is_1d else 15;rs=cs[-w:];pk=max(float(c["high"]) for c in rs)
    pi=len(cs)-w+max(range(len(rs)),key=lambda k:float(rs[k]["high"]));pb=((pk-pr)/pk)*100
    if pb<0.0 or pb>9.0:return None
    lw=cs[max(0,pi-30):max(0,pi-2)]
    if not lw:return None
    lh=max(float(c["high"]) for c in lw);sp=((pk-lh)/lh)*100
    if sp<-0.5 or sp>4.5 or pr>=lh*1.005:return None
    for i in range(max(2,pi-lb),pi-2):
        c1l,c3h=float(cs[i-2]["low"]),float(cs[i]["high"])
        if c1l>c3h and ((c1l-c3h)/c3h)*100>=0.3:
            mb=cs[i+1:max(i+2,pi-2)];mx=max((float(c["high"]) for c in mb),default=c3h)
            if mx<c1l*1.002 and (c3h+(c1l-c3h)*0.35)<=pk<=c1l*1.045:
                ft="полное перекрытие FVG" if pk>=c1l else "тест FVG"
                sw_t=f" + свип <b>+{round(sp,2)}%</b>" if sp>0 else " + тест ликвидности"
                return "⚡ FVG + SWEEP",f"{ft}{sw_t} у <code>{fmt(lh)}</code>",round(pb,1),c3h,c1l,pk

def check_ob(sym):
    res=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":160})
    if not res or len(res)<30:return None
    cs=sorted(res,key=lambda x:int(x["time"]));pr,hi=float(cs[-1]["close"]),float(cs[-1]["high"])
    rd=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1d","limit":180})
    csd=sorted(rd,key=lambda x:int(x["time"])) if rd and len(rd)>=20 else []
    s,tf=(scan_ext(csd,pr,float(csd[-1]["high"]),140,4,True),"1D") if csd else (None,"1D")
    if not s:s,tf=scan_ext(cs,pr,hi,140,6,False),"4H"
    if not s and csd:s,tf=scan_int(csd,pr,55,True),"1D"
    if not s:s,tf=scan_int(cs,pr,75,False),"4H"
    if not s:return None
    md,st,pbv,zl,zh,pk=s;ftf,fb="4H",fvg_b(cs,pr,45)
    if not fb:
        r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":85})
        if r1 and len(r1)>=15:fb=fvg_b(sorted(r1,key=lambda x:int(x["time"])),pr,75);ftf="1H" if fb else "4H"
    if not fb:return None
    fl,fh,tp=fb;sc,_=senior_ctx(sym,csd,zl,zh,pr)
    bos=check_m5_bos(sym,pr);um,v1h=vol_1h(sym,cs);dp,tot=depth_info(sym,zl,zh,pr,cs,um,v1h)
    rr=round(max(0.0,pr-tp)/max(pr*0.003,(pk*1.003)-pr),1)
    return {"s":sym,"md":md,"tf":tf,"st":st,"pb":pbv,"zl":fmt(zl),"zh":fmt(zh),"pk":fmt(pk),"ftf":ftf,"fl":fl,"fh":fh,"rr":rr,"bos":bos,"dp":dp,"vol":tot,"fr":fund_tag(sym),"pr":fmt(pr),"sc":sc}

def tg(txt):
    u=f"{TG}/bot{BOT}/sendMessage";ch,cur=[],""
    for ln in txt.split("\n"):
        if len(cur)+len(ln)+1>3800:ch.append(cur);cur=ln
        else:cur=f"{cur}\n{ln}" if cur else ln
    if cur:ch.append(cur)
    for part in ch:
        try:urllib.request.urlopen(urllib.request.Request(u,data=urllib.parse.urlencode({"chat_id":CID,"text":part,"parse_mode":"HTML"}).encode()),timeout=10)
        except Exception as e:print("TG error:",e)

def card(r,ok=True):
    h=f"• <b>{r['s'].replace('-','')} [{r['tf']}]</b> | {r['md']}"+("" if ok else " | ⏳ <i>ЖДЁМ СЛОМ M5</i>")
    bl=f"  {r['bos']}\n" if ok else "  ⏳ <i>Цена у зоны — следить за сломом на M5</i>\n"
    return f"{h}\n  📌 {r['st']}, откат <b>{r['pb']}%</b>\n{bl}  Зона: <code>{r['zl']}–{r['zh']}</code> (стоп за <code>{r['pk']}</code>) | Цель FVG [{r['ftf']}]: <code>{r['fl']}–{r['fh']}</code> | RR ~<b>1:{r['rr']}</b> (цена: <code>{r['pr']}</code>)\n  {r['sc']}\n  {r['dp']}\n  {r['fr']}\n────────────────────"

def main():
    cs=gbx("/openApi/swap/v2/quote/contracts")
    if not cs:tg(f"Не удалось получить список фьючерсов BingX.\n<code>{ERR[-1] if ERR else 'пустой ответ'}</code>");return
    tk=gbx("/openApi/swap/v2/quote/ticker");vm={t.get("symbol",""):(float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0)*float(t.get("lastPrice") or 0)) for t in (tk if isinstance(tk,list) else [])}
    syms=[c["symbol"] for c in cs if c.get("currency")=="USDT" and c.get("status")==1 and not c["symbol"].startswith("NCSK") and (not vm or vm.get(c["symbol"],0)>=MIN_VOL)]
    res=[r for r in ThreadPoolExecutor(max_workers=6).map(check_ob,syms) if r]
    c1=sorted([r for r in res if r["bos"]],key=lambda x:(x["vol"],x["rr"]),reverse=True)
    c2=sorted([r for r in res if not r["bos"]],key=lambda x:(x["vol"],x["rr"]),reverse=True)
    if not c1 and not c2:tg(f"Проверено {len(syms)} пар [1D+4H]. Подходящих шорт-сетапов сейчас нет.");return
    out=[f"🐻 <b>Сканнер шорт-сетапов</b> (проверено {len(syms)} пар):\n"]
    if c1:out.append("🔥 <b>ГОТОВЫЕ СЕТАПЫ (слом M5 подтверждён):</b>");out.extend(card(r,True) for r in c1)
    if c2:out.append("\n👀 <b>НАБЛЮДЕНИЕ (в зоне / на подходе, ждём слом M5):</b>");out.extend(card(r,False) for r in c2)
    tg("\n".join(out))

main()
