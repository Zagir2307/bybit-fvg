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
    if rt>=1.8 or mb>=2.0:return um,f"🚨 <b>1H объём x{rt} — сильный напор покупателей!</b>"
    if rt>=1.25:return um,f"⚡ 1H объём x{rt} — объём повышен"
    return um,f"🛡 1H объём x{rt} — покупатель выдыхается"

def wall_sz(m):return "ОГРОМНАЯ" if m>=10 else ("КРУПНАЯ" if m>=3 else ("СРЕДНЯЯ" if m>=1 else "МЕЛКАЯ"))

def depth_info(sym,ol,oh,pr,cs4,s1):
    cl,tot,wl,ac=sym.replace("-",""),0.0,[],[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs={ex:pool.submit(asks_ex,ex,sym,cl) for ex in ("Binance","Bybit","OKX","Bitget","Gate","BingX")}
        for ex,fut in futs.items():
            a=fut.result()
            if not a:continue
            ac.append(ex);av=sum(u for _,u in a)/len(a);io=[(p,u) for p,u in a if ol*0.998<=p<=oh*1.003]
            if io:zs=sum(u for _,u in io);tot+=zs;wu,wp=max((u,p) for p,u in io);wl.append((wu,wp,wu/av if av>0 else 0,wu/zs if zs>0 else 0,ex))
    um,v1h=vol_1h(s1,cs4);exl="/".join(ac) or "нет связи"
    if not wl:return f"🧱 В зоне входа стен нет\n  {v1h}\n  🌐 Биржи: {exl}",0.0
    wl.sort(reverse=True);wu,wp,rt,sh,ex=next(iter(wl));em=round(tot/um,1) if um>0 else 0;wm=round(wu/um,1) if um>0 else 0
    et=f"~{em} мин — <b>БЕТОН</b>" if em>=5.0 else (f"~{em} мин" if em>0 else "н/д")
    wt=f" (~{wm} мин торгов — <b>{wall_sz(wm)}</b>)" if wm>0 else ""
    bx=[e for w_u,_,r_t,s_h,e in wl if w_u>=5000 and (r_t>=2.0 or s_h>=0.2)];el="+".join(bx) if len(bx)>1 else ex
    if wu>=5000 and (rt>=2.0 or sh>=0.2):
        time.sleep(10);rem=sum(u for p,u in asks_ex(ex,sym,cl) if abs(p-wp)/wp<=0.002);pct=int(rem/wu*100)
        if rem>=wu*0.6:
            pf="🔥 <b>ДВОЙНАЯ СТЕНА" if len(bx)>1 else "🧱 <b>СТЕНА"
            return f"{pf} [{el}] ✅ ({pct}% стоит)!</b>\n  📍 Цена: <code>{fmt(wp)}</code> | Размер: <b>${int(wu):,}</b>{wt}\n  🛡 Ликвидность в OB: <b>${int(tot):,}</b> ({et})\n  {v1h}\n  🌐 Биржи: {exl}",tot
        return f"⚠️ <b>СПУФ [{ex}] (сняли, осталось {pct}%)!</b>\n  📍 Была: <code>{fmt(wp)}</code> (${int(wu):,})\n  {v1h}\n  🌐 Биржи: {exl}",max(0.0,tot-wu)
    return f"🧱 [{ex}] Макс @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b>{wt}\n  🛡 Ликвидность в OB: <b>${int(tot):,}</b> ({et})\n  {v1h}\n  🌐 Биржи: {exl}",tot
def tf_bearish(cs,entry):
    if not cs or len(cs)<22:return False
    closes=[float(c["close"]) for c in cs[-21:]]
    ema20=sum(closes)/len(closes)
    hi_recent=max(float(c["high"]) for c in cs[-20:])
    return (closes[-1]<ema20) or (hi_recent>=entry*0.995 and closes[-1]<hi_recent*0.985)

def find_supply(cs,pr,lookback=90):
    if len(cs)<35 or pr<=0:return None
    best=None
    for i in range(len(cs)-5,max(6,len(cs)-lookback),-1):
        o,c,h,l=float(cs[i]["open"]),float(cs[i]["close"]),float(cs[i]["high"]),float(cs[i]["low"])
        # Ищем свечу базы (зелёную или доджи) перед резким падением вниз
        if c<o*0.996:continue
        imp_low=min(float(x["low"]) for x in cs[i+1:min(len(cs),i+5)])
        drop_pct=((h-imp_low)/h)*100
        if drop_pct<2.2:continue # Должен быть сильный импульс вниз от зоны
        zone_low=min(o,l) if (h-min(o,l))/h<=0.018 else o
        zone_high=h
        if (zone_high-zone_low)/zone_low>0.022:continue # Зона должна быть компактной (до 2.2%)
        # Проверяем, что цена ещё НЕ возвращалась в эту зону (зона нетронута)
        after=cs[i+2:]
        if not after or max(float(x["high"]) for x in after)>=zone_low:continue
        # Проверяем дистанцию от текущей цены до зоны входа (0.25% - 3.5%)
        dist_pct=((zone_low-pr)/pr)*100
        if dist_pct<0.25 or dist_pct>3.5:continue
        # Считаем торговый план: Лимитка на zone_low, Стоп за zone_high + 0.25%, Тейк на ближайший лой
        entry=zone_low
        sl=zone_high*1.0025
        tp=min(float(x["low"]) for x in cs[i+1:])
        if tp>=pr*0.985:continue
        risk=sl-entry
        reward=entry-tp
        rrr=round(reward/risk,2) if risk>0 else 0
        if rrr<2.5:continue # Отсекаем сделки с RRR ниже 2.5
        best=(entry,sl,tp,rrr,round(dist_pct,2),round(((sl-entry)/entry)*100,2),round(((entry-tp)/entry)*100,2))
        break
    return best

def check_supply(sym):
    r4=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":100})
    cs4=sorted(r4,key=lambda x:int(x["time"])) if r4 and len(r4)>=35 else []
    if not cs4:return None
    pr=float(cs4[-1]["close"])

    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":100})
    cs1=sorted(r1,key=lambda x:int(x["time"])) if r1 and len(r1)>=35 else []
    if not cs1:return None

    tf,res="1H",find_supply(cs1,pr,85)
    if not res:tf,res="4H",find_supply(cs4,pr,85)
    if not res:return None

    entry,sl,tp,rrr,dist_pct,rk_pct,rw_pct=res

    # Мультитаймфреймовая проверка (15m, 30m, 1h, 4h, 1d)
    rd=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1d","limit":40})
    csd=sorted(rd,key=lambda x:int(x["time"])) if rd else []
    r30=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"30m","limit":40})
    cs30=sorted(r30,key=lambda x:int(x["time"])) if r30 else []
    r15=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"15m","limit":40})
    cs15=sorted(r15,key=lambda x:int(x["time"])) if r15 else []

    mtf_list=[]
    for name,candles in (("15m",cs15),("30m",cs30),("1h",cs1),("4h",cs4),("1d",csd)):
        if tf_bearish(candles,entry):mtf_list.append(name)

    if len(mtf_list)<3:return None # Нужно подтверждение минимум на 3 из 5 таймфреймов

    dp,tot=depth_info(sym,entry,sl,pr,cs4,cs1)
    return {
        "s":sym,"tf":tf,"pr":fmt(pr),"en":fmt(entry),"sl":fmt(sl),"tp":fmt(tp),
        "rrr":rrr,"dist":dist_pct,"rk":rk_pct,"rw":rw_pct,
        "mtf":len(mtf_list),"mtf_s":"/".join(mtf_list),
        "dp":dp,"vol":tot,"fr":fund_tag(sym),"bt":btc_tag(cs4)
    }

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
    res=[r for r in ThreadPoolExecutor(max_workers=6).map(check_supply,syms) if r]
    if not res:tg(f"Проверено {len(syms)} пар. Подходящих зон предложения (x3+ TF, RRR >= 2.5) сейчас нет.");return
    res.sort(key=lambda x:(x["mtf"],x["vol"],x["rrr"]),reverse=True)
    header=f"🎯 <b>SHORT от зоны предложения (Supply Zone)</b> [найдено: {len(res)}]:\n"
    cards=[
        f"• <b>{r['s'].replace('-','')} [{r['tf']}]</b> | <b>x{r['mtf']} TF</b> ({r['mtf_s']}) | RRR <b>{r['rrr']}</b>\n"
        f"  📍 Текущая цена: <code>{r['pr']}</code> (до входа <b>+{r['dist']}%</b>)\n"
        f"  📉 <b>Лимит вход:</b> <code>{r['en']}</code>\n"
        f"  🛑 <b>Стоп:</b> <code>{r['sl']}</code> (-{r['rk']}%) | 🎯 <b>Тейк:</b> <code>{r['tp']}</code> (+{r['rw']}%)\n"
        f"  {r['bt']}\n"
        f"  {r['dp']}\n"
        f"  {r['fr']}\n────────────────────"
        for r in res
    ]
    tg("\n".join([header]+cards))

if __name__=="__main__":main()
