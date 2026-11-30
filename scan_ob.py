def vol_1h(sym,cs4):
    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":15})
    qv=lambda c:float(c.get("quoteVolume",0)) or float(c.get("volume",0))*float(c["close"])
    if not r1 or len(r1)<6:return qv(cs4[-2])/240.0,"📊 1H объём: нет данных"
    s1=sorted(r1,key=lambda x:int(x["time"]));cl=s1[:-1];base=cl[:-3] if len(cl)>=6 else cl[:-1]
    ab=max(1.0,sum(qv(c) for c in base)/len(base) if base else 1.0);rec3=cl[-3:];ar=sum(qv(c) for c in rec3)/len(rec3)
    cp=qv(s1[-1])*(60.0/max(5,int((time.time()%3600)/60)))
    bv=[qv(c) for c in rec3+[s1[-1]] if float(c["close"])>float(c["open"])]
    mb=max(bv)/ab if bv else 0.0;rt=round(max(ar,cp,max(bv) if bv else 0)/ab,2);um=max(ar,ab)/60.0
    if rt>=1.8 or mb>=2.0:return um,f"🚨 <b>1H объём x{rt} — ВЫСОКИЙ РИСК ПРОБОЯ OB!</b>"
    if rt>=1.25:return um,f"⚡ 1H объём x{rt} — напор покупателей повышен"
    return um,f"🛡 1H объём x{rt} — напор слабый (пробой маловероятен)"
def wall_sz(m):return "ОГРОМНАЯ" if m>=10 else ("КРУПНАЯ" if m>=3 else ("СРЕДНЯЯ" if m>=1 else "МЕЛКАЯ"))
def depth_info(sym,ol,oh,pr,cs4):
    cl,tot,wl,ac=sym.replace("-",""),0.0,[],[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs={ex:pool.submit(asks_ex,ex,sym,cl) for ex in ("Binance","Bybit","OKX","Bitget","Gate","BingX")}
        for ex,fut in futs.items():
            a=fut.result()
            if not a:continue
            ac.append(ex);av=sum(u for _,u in a)/len(a);io=[(p,u) for p,u in a if ol*0.998<=p<=oh*1.005]
            if io:zs=sum(u for _,u in io);tot+=zs;wu,wp=max((u,p) for p,u in io);wl.append((wu,wp,wu/av if av>0 else 0,wu/zs if zs>0 else 0,ex))
    um,v1h=vol_1h(sym,cs4);exl="/".join(ac) or "нет связи"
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
    abw=[g for g in gw if g[1]>obh*1.012];abd=[g for g in gd if g[1]>obh*1.012];lns=[]
    if abw:tw=max(abw,key=lambda x:x[1]);lns.append(f"⚠️ Имбаланс [1W] выше: <code>{fmt(tw[0])}–{fmt(tw[1])}</code> (возможен протяг до <code>{fmt(tw[1])}</code>!)")
    if abd:td=max(abd,key=lambda x:x[1]);lns.append(f"⚠️ Имбаланс [1D] выше: <code>{fmt(td[0])}–{fmt(td[1])}</code> (возможен протяг до <code>{fmt(td[1])}</code>!)")
    if not lns:
        cw=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gw) or (has_mir(csw,obl,obh) if csw else False)
        cd=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gd) or (has_mir(csd,obl,obh) if csd else False)
        tg=["1W"] if cw else [];tg+=["1D"] if cd else []
        lns.append(f"🔥 <b>МАКСИМАЛЬНОЕ СОВПАДЕНИЕ [{'/'.join(tg)}]</b> — перекрытие имбаланса/зеркального уровня!" if tg else "✅ Старших имбалансов выше нет — зона чистая")
    return "\n  ".join(lns)

def scan_tf(cs,pr,hi,depth,gap,strict=True):
    if len(cs)<15 or pr<=0:return None
    if strict and any(((float(c["high"])-float(c["low"]))/float(c["low"]))*100>65.0 for c in cs[-15:] if float(c["low"])>0):return None
    hl,hh=min(float(c["low"]) for c in cs),max(float(c["high"]) for c in cs);pos=(pr-hl)/(hh-hl) if hh>hl else 0
    if ((pr-hl)/pr)*100<8.0 or pos<0.08:return None
    cut=-2 if strict else -3
    return next(((f"тест OB + свип <b>+{round(((max(hi,float(cs[-2]['high']))-float(cs[i]['high']))/float(cs[i]['high']))*100,1)}%</b>" if max(hi,float(cs[-2]['high']))>float(cs[i]['high']) else "внутри зоны OB",round(max(0.0,((float(cs[i]['high'])-pr)/float(cs[i]['high']))*100),1),float(cs[i]['low']),float(cs[i]['high'])) for i in range(len(cs)-gap,max(0,len(cs)-depth),-1) if float(cs[i]['close'])!=float(cs[i]['open']) and float(cs[i]['high'])>float(cs[i]['low']) and i+2<len(cs) and float(cs[i+2]['high'])<float(cs[i]['low']) and len(cs[i+1:cut])>=3 and ((float(cs[i]['high'])-min(float(c['low']) for c in cs[i+1:cut]))/float(cs[i]['high']))*100>=4.5 and (mi:=min(range(len(cs[i+1:cut])),key=lambda k:float(cs[i+1:cut][k]['low'])))>=1 and max(float(c['high']) for c in cs[i+1:cut][mi:])<float(cs[i]['low']) and max(hi,float(cs[-2]['high']))>=float(cs[i]['low']) and ((max(hi,float(cs[-2]['high']))-float(cs[i]['high']))/float(cs[i]['high']))*100<=3.0 and max(0.0,((float(cs[i]['high'])-pr)/float(cs[i]['high']))*100)<=18.0),None)

def check_ob(sym):
    res=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":160})
    if not res or len(res)<30:return None
    cs=sorted(res,key=lambda x:int(x["time"]));pr,hi=float(cs[-1]["close"]),float(cs[-1]["high"])
    rd=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1d","limit":180})
    csd=sorted(rd,key=lambda x:int(x["time"])) if rd and len(rd)>=15 else []
    ob,obtf=(scan_tf(csd,pr,float(csd[-1]["high"]),160,3,False),"1D") if csd else (None,"1D")
    if not ob:ob,obtf=scan_tf(cs,pr,hi,140,7,True),"4H"
    if not ob:return None
    st,pbv,obl,obh=ob;ftf,fb="4H",fvg_b(cs,pr)
    if not fb:
        r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":45})
        if r1 and len(r1)>=10:fb=fvg_b(sorted(r1,key=lambda x:int(x["time"])),pr);ftf="1H" if fb else "4H"
    if not fb:return None
    fl,fh=fb;dp,tot=depth_info(sym,obl,obh,pr,cs);sc=senior_ctx(sym,csd,obl,obh,pr)
    return {"s":sym,"tf":obtf,"st":st,"pb":pbv,"obl":fmt(obl),"obh":fmt(obh),"ftf":ftf,"fl":fl,"fh":fh,"dp":dp,"vol":tot,"fr":fund_tag(sym),"pr":fmt(pr),"sc":sc,"bt":btc_tag(cs)}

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
    if not cs:tg(f"Не удалось получить список фьючерсов BingX.\n<code>{ERR[-1] if ERR else 'пустой ответ'}</code>");return
    tk=gbx("/openApi/swap/v2/quote/ticker");vm={t.get("symbol",""):(float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0)*float(t.get("lastPrice") or 0)) for t in (tk if isinstance(tk,list) else [])}
    syms=[c["symbol"] for c in cs if c.get("currency")=="USDT" and c.get("status")==1 and not c["symbol"].startswith("NCSK") and (not vm or vm.get(c["symbol"],0)>=MIN_VOL)]
    res=[r for r in ThreadPoolExecutor(max_workers=6).map(check_ob,syms) if r]
    if not res:tg(f"Проверено {len(syms)} пар [1D+4H] (объём ≥800k). Сетапов сейчас нет.");return
    res.sort(key=lambda x:x["vol"],reverse=True)
    tg("\n".join([f"🐻 <b>1D/4H Bearish OB + нижний FVG</b> (проверено {len(syms)} пар, объём ≥800k):\n"]+[f"• <b>{r['s'].replace('-','')} [{r['tf']}]</b> — {r['st']}, откат {r['pb']}%\n  OB: <code>{r['obl']}–{r['obh']}</code> | FVG цель [{r['ftf']}]: <code>{r['fl']}–{r['fh']}</code> (цена: <code>{r['pr']}</code>)\n  {r['bt']}\n  {r['sc']}\n  {r['dp']}\n  {r['fr']}\n────────────────────" for r in res]))

if __name__=="__main__":main()
def vol_1h(sym,cs4):
    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":15})
    qv=lambda c:float(c.get("quoteVolume",0)) or float(c.get("volume",0))*float(c["close"])
    if not r1 or len(r1)<6:return qv(cs4[-2])/240.0,"📊 1H объём: нет данных"
    s1=sorted(r1,key=lambda x:int(x["time"]));cl=s1[:-1];base=cl[:-3] if len(cl)>=6 else cl[:-1]
    ab=max(1.0,sum(qv(c) for c in base)/len(base) if base else 1.0);rec3=cl[-3:];ar=sum(qv(c) for c in rec3)/len(rec3)
    cp=qv(s1[-1])*(60.0/max(5,int((time.time()%3600)/60)))
    bv=[qv(c) for c in rec3+[s1[-1]] if float(c["close"])>float(c["open"])]
    mb=max(bv)/ab if bv else 0.0;rt=round(max(ar,cp,max(bv) if bv else 0)/ab,2);um=max(ar,ab)/60.0
    if rt>=1.8 or mb>=2.0:return um,f"🚨 <b>1H объём x{rt} — ВЫСОКИЙ РИСК ПРОБОЯ OB!</b>"
    if rt>=1.25:return um,f"⚡ 1H объём x{rt} — напор покупателей повышен"
    return um,f"🛡 1H объём x{rt} — напор слабый (пробой маловероятен)"
def wall_sz(m):return "ОГРОМНАЯ" if m>=10 else ("КРУПНАЯ" if m>=3 else ("СРЕДНЯЯ" if m>=1 else "МЕЛКАЯ"))
def depth_info(sym,ol,oh,pr,cs4):
    cl,tot,wl,ac=sym.replace("-",""),0.0,[],[]
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs={ex:pool.submit(asks_ex,ex,sym,cl) for ex in ("Binance","Bybit","OKX","Bitget","Gate","BingX")}
        for ex,fut in futs.items():
            a=fut.result()
            if not a:continue
            ac.append(ex);av=sum(u for _,u in a)/len(a);io=[(p,u) for p,u in a if ol*0.998<=p<=oh*1.005]
            if io:zs=sum(u for _,u in io);tot+=zs;wu,wp=max((u,p) for p,u in io);wl.append((wu,wp,wu/av if av>0 else 0,wu/zs if zs>0 else 0,ex))
    um,v1h=vol_1h(sym,cs4);exl="/".join(ac) or "нет связи"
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
    abw=[g for g in gw if g[0]>obh*1.012];abd=[g for g in gd if g[0]>obh*1.012];lns=[]
    if abw:tw=max(abw,key=lambda x:x[1]);lns.append(f"⚠️ Имбаланс [1W] выше: <code>{fmt(tw[0])}–{fmt(tw[1])}</code> (возможен протяг до <code>{fmt(tw[1])}</code>!)")
    if abd:td=max(abd,key=lambda x:x[1]);lns.append(f"⚠️ Имбаланс [1D] выше: <code>{fmt(td[0])}–{fmt(td[1])}</code> (возможен протяг до <code>{fmt(td[1])}</code>!)")
    if not lns:
        cw=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gw) or (has_mir(csw,obl,obh) if csw else False)
        cd=any(abs(gh-obh)/obh<=0.012 or (gl<=obh<=gh*1.005) for gl,gh in gd) or (has_mir(csd,obl,obh) if csd else False)
        tg=["1W"] if cw else [];tg+=["1D"] if cd else []
        lns.append(f"🔥 <b>МАКСИМАЛЬНОЕ СОВПАДЕНИЕ [{'/'.join(tg)}]</b> — перекрытие имбаланса/зеркального уровня!" if tg else "✅ Старших имбалансов выше нет — зона чистая")
    return "\n  ".join(lns)

def scan_tf(cs,pr,hi,depth,gap,strict=True):
    if len(cs)<15 or pr<=0:return None
    if strict and any(((float(c["high"])-float(c["low"]))/float(c["low"]))*100>65.0 for c in cs[-15:] if float(c["low"])>0):return None
    hl,hh=min(float(c["low"]) for c in cs),max(float(c["high"]) for c in cs);pos=(pr-hl)/(hh-hl) if hh>hl else 0
    if ((pr-hl)/pr)*100<8.0 or pos<0.08:return None
    cut=-2 if strict else -3
    return next(((f"тест OB + свип <b>+{round(((max(hi,float(cs[-2]['high']))-float(cs[i]['high']))/float(cs[i]['high']))*100,1)}%</b>" if max(hi,float(cs[-2]['high']))>float(cs[i]['high']) else "внутри зоны OB",round(max(0.0,((float(cs[i]['high'])-pr)/float(cs[i]['high']))*100),1),float(cs[i]['low']),float(cs[i]['high'])) for i in range(len(cs)-gap,max(0,len(cs)-depth),-1) if float(cs[i]['close'])!=float(cs[i]['open']) and float(cs[i]['high'])>float(cs[i]['low']) and i+2<len(cs) and float(cs[i+2]['high'])<float(cs[i]['low']) and len(cs[i+1:cut])>=3 and ((float(cs[i]['high'])-min(float(c['low']) for c in cs[i+1:cut]))/float(cs[i]['high']))*100>=4.5 and (mi:=min(range(len(cs[i+1:cut])),key=lambda k:float(cs[i+1:cut][k]['low'])))>=1 and max(float(c['high']) for c in cs[i+1:cut][mi:])<float(cs[i]['low']) and max(hi,float(cs[-2]['high']))>=float(cs[i]['low']) and ((max(hi,float(cs[-2]['high']))-float(cs[i]['high']))/float(cs[i]['high']))*100<=3.0 and max(0.0,((float(cs[i]['high'])-pr)/float(cs[i]['high']))*100)<=18.0),None)

def check_ob(sym):
    res=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":160})
    if not res or len(res)<30:return None
    cs=sorted(res,key=lambda x:int(x["time"]));pr,hi=float(cs[-1]["close"]),float(cs[-1]["high"])
    rd=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1d","limit":180})
    csd=sorted(rd,key=lambda x:int(x["time"])) if rd and len(rd)>=15 else []
    ob,obtf=(scan_tf(csd,pr,float(csd[-1]["high"]),160,3,False),"1D") if csd else (None,"1D")
    if not ob:ob,obtf=scan_tf(cs,pr,hi,140,7,True),"4H"
    if not ob:return None
    st,pbv,obl,obh=ob;ftf,fb="4H",fvg_b(cs,pr)
    if not fb:
        r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":45})
        if r1 and len(r1)>=10:fb=fvg_b(sorted(r1,key=lambda x:int(x["time"])),pr);ftf="1H" if fb else "4H"
    if not fb:return None
    fl,fh=fb;dp,tot=depth_info(sym,obl,obh,pr,cs);sc=senior_ctx(sym,csd,obl,obh,pr)
    return {"s":sym,"tf":obtf,"st":st,"pb":pbv,"obl":fmt(obl),"obh":fmt(obh),"ftf":ftf,"fl":fl,"fh":fh,"dp":dp,"vol":tot,"fr":fund_tag(sym),"pr":fmt(pr),"sc":sc,"bt":btc_tag(cs)}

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
    if not cs:tg(f"Не удалось получить список фьючерсов BingX.\n<code>{ERR[-1] if ERR else 'пустой ответ'}</code>");return
    tk=gbx("/openApi/swap/v2/quote/ticker");vm={t.get("symbol",""):(float(t.get("quoteVolume") or 0) or float(t.get("volume") or 0)*float(t.get("lastPrice") or 0)) for t in (tk if isinstance(tk,list) else [])}
    syms=[c["symbol"] for c in cs if c.get("currency")=="USDT" and c.get("status")==1 and not c["symbol"].startswith("NCSK") and (not vm or vm.get(c["symbol"],0)>=MIN_VOL)]
    res=[r for r in ThreadPoolExecutor(max_workers=6).map(check_ob,syms) if r]
    if not res:tg(f"Проверено {len(syms)} пар [1D+4H] (объём ≥800k). Сетапов сейчас нет.");return
    res.sort(key=lambda x:x["vol"],reverse=True)
    tg("\n".join([f"🐻 <b>1D/4H Bearish OB + нижний FVG</b> (проверено {len(syms)} пар, объём ≥800k):\n"]+[f"• <b>{r['s'].replace('-','')} [{r['tf']}]</b> — {r['st']}, откат {r['pb']}%\n  OB: <code>{r['obl']}–{r['obh']}</code> | FVG цель [{r['ftf']}]: <code>{r['fl']}–{r['fh']}</code> (цена: <code>{r['pr']}</code>)\n  {r['bt']}\n  {r['sc']}\n  {r['dp']}\n  {r['fr']}\n────────────────────" for r in res]))

if __name__=="__main__":main()
