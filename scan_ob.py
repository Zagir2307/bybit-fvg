import os,time,json,urllib.request,urllib.parse
from concurrent.futures import ThreadPoolExecutor

BOT=os.environ["BOT_TOKEN"].strip().strip("<>")
if BOT.lower().startswith("bot"):BOT=BOT[3:].strip()
CID=os.environ["CHAT_ID"].strip().strip("<>")
REL=os.environ.get("RELAY_URL","").strip().rstrip("/")
H="https://"
BX=H+"open-api."+"bingx"+".com"
BN=H+"fapi."+"binance"+".com"
BY=H+"api."+"bybit"+".com"
OKX=H+"www."+"okx"+".com"
BG=H+"api."+"bitget"+".com"
GT=H+"api."+"gateio"+".ws"
TG=H+"api."+"telegram"+".org"
fmt=lambda v:f"{v:.8g}"
ERR=[]

def fj(u,r=2):
    for i in range(r):
        try:
            with urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0","Accept":"application/json"}),timeout=8) as w:return json.loads(w.read().decode())
        except Exception as e:
            ERR.append(f"{u[:40]} -> {e}");time.sleep(0.25+i*0.3)

def cf(u):
    d=fj(f"{REL}?url={urllib.parse.quote(u,safe='')}",2) if REL else None
    return d if d else fj(u,2)

def gbx(p,pr=None):
    d=cf(f"{BX}{p}"+(f"?{urllib.parse.urlencode(pr)}" if pr else ""))
    return d["data"] if isinstance(d,dict) and d.get("code")==0 else None

def asks_ex(ex,sym,cl):
    u={"Binance":f"{BN}/fapi/v1/depth?symbol={cl}&limit=500","Bybit":f"{BY}/v5/market/orderbook?category=linear&symbol={cl}&limit=200","OKX":f"{OKX}/api/v5/market/books?instId={sym}-SWAP&sz=400","Bitget":f"{BG}/api/v2/mix/market/merge-depth?productType=USDT-FUTURES&symbol={cl}&limit=150"}.get(ex)
    if ex in("Binance","Bybit"):
        d=cf(u);a=d.get("asks") if ex=="Binance" and isinstance(d,dict) else (d.get("result",{}).get("a") if isinstance(d,dict) and d.get("retCode")==0 else None)
        return [(float(p),float(p)*float(q)) for p,q in (a or []) if float(p)>0 and float(q)>0]
    if ex in("OKX","Bitget"):
        d=fj(u,1);a=next(iter(d["data"]),{}).get("asks") if ex=="OKX" and isinstance(d,dict) and d.get("code")=="0" and d.get("data") else (d.get("data",{}).get("asks") if isinstance(d,dict) and d.get("code")=="00000" else None)
        return [(float(p),float(p)*float(q)) for p,q,*_ in (a or []) if float(p)>0 and float(q)>0]
    if ex=="Gate":
        gs=sym.replace("-","_");c=fj(f"{GT}/api/v4/futures/usdt/contracts/{gs}",1);m=float(c.get("quanto_multiplier",1)) if isinstance(c,dict) and c.get("quanto_multiplier") else 1.0;d=fj(f"{GT}/api/v4/futures/usdt/order_book?contract={gs}&limit=100",1)
        return [(float(x["p"]),float(x["p"])*float(x["s"])*m) for x in (d.get("asks") if isinstance(d,dict) else []) if float(x.get("p",0))>0 and float(x.get("s",0))>0]
    d=gbx("/openApi/swap/v2/quote/depth",{"symbol":sym,"limit":100})
    return [(float(p),float(p)*float(q)) for p,q in (d.get("asks") if isinstance(d,dict) else []) if float(p)>0 and float(q)>0]

def fund_tag(sym):
    cl,rt=sym.replace("-",""),[];bd=cf(f"{BN}/fapi/v1/premiumIndex?symbol={cl}");by=cf(f"{BY}/v5/market/tickers?category=linear&symbol={cl}");bx=gbx("/openApi/swap/v2/quote/premiumIndex",{"symbol":sym})
    if isinstance(bd,dict) and "lastFundingRate" in bd:rt.append((float(bd["lastFundingRate"])*100,int(bd.get("nextFundingTime",0)),"Binance"))
    if isinstance(by,dict) and by.get("retCode")==0 and by.get("result",{}).get("list"):
        it=next(iter(by["result"]["list"]),{})
        if it.get("fundingRate"):rt.append((float(it["fundingRate"])*100,int(it.get("nextFundingTime",0)),"Bybit"))
    if isinstance(bx,dict) and "lastFundingRate" in bx:rt.append((float(bx["lastFundingRate"])*100,int(bx.get("nextFundingTime",0)),"BingX"))
    if not rt:return ""
    fr,nxt,ex=min(rt);nw=time.time()*1000;nx=[max(0,int((t-nw)/60000)) for _,t,_ in rt if t>nw];ml=min(nx) if nx else (max(0,int((nxt-nw)/60000)) if nxt>0 else 0);ts=f" (через {ml} мин)" if nx or nxt>0 else ""
    return f"🚨 <b>Фандинг [{ex}] {round(fr,2)}%{ts} — риск сквиза!</b>" if fr<=-0.15 else (f"✅ Фандинг [{ex}] +{round(fr,3)}%{ts}" if fr>=0.03 else f"Фандинг [{ex}] {round(fr,3)}%{ts}")

def depth_info(sym,ol,oh,pr,cs4):
    cl,tot,wl,ac=sym.replace("-",""),0.0,[],[]
    for ex in ("Binance","Bybit","OKX","Bitget","Gate","BingX"):
        a=asks_ex(ex,sym,cl)
        if not a:continue
        ac.append(ex);av=sum(u for _,u in a)/len(a);io=[(p,u) for p,u in a if ol<=p<=oh*1.005]
        if io:tot+=sum(u for _,u in io);wu,wp=max((u,p) for p,u in io);wl.append((wu,wp,wu/av if av>0 else 0,ex))
    if not wl:return f"в OB стен нет ({'/'.join(ac) or 'нет связи'})",0.0
    wl.sort(reverse=True);wu,wp,rt,ex=next(iter(wl));r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":8})
    if r1 and len(r1)>=4:
        s1=sorted(r1,key=lambda x:int(x["time"]));vs=[float(c.get("quoteVolume",0)) or float(c.get("volume",0))*float(c["close"]) for c in s1[-4:-1]];a1=sum(vs)/len(vs) if vs else 0
        um,ch=a1/60.0,float(s1[-1].get("quoteVolume",0)) or float(s1[-1].get("volume",0))*float(s1[-1]["close"]);prs="⚠️ высокий напор" if a1>0 and ch>a1*1.4 else "📉 напор стихает"
    else:um,prs=(float(cs4[-2].get("quoteVolume",0)) or float(cs4[-2].get("volume",0))*float(cs4[-2]["close"]))/240.0,""
    em=round(tot/um,1) if um>0 else 0;et=f"🛡 <b>БЕТОН (~{em} мин)</b>" if em>=5.0 else (f"⚡ съедят за ~{em} мин" if em>0 else "");bx=[e for w_u,_,r_t,e in wl if r_t>=3.5 and w_u>=8000];el="+".join(bx) if len(bx)>1 else ex
    if rt>=3.5 and wu>=8000:
        time.sleep(15)
        if sum(u for p,u in asks_ex(ex,sym,cl) if abs(p-wp)/wp<=0.0015)>=wu*0.5:
            td=cf(f"{BN}/fapi/v1/aggTrades?symbol={cl}&limit=200") if abs(wp-pr)/pr<=0.004 else None
            bv=sum(float(t["p"])*float(t["q"]) for t in td if not t.get("m") and abs(float(t["p"])-wp)/wp<=0.002) if isinstance(td,list) else 0
            tr=f" + 🔥 лента: <b>${int(bv):,}</b> в стену!" if bv>=5000 else "";pf="🔥 <b>ДВОЙНАЯ СТЕНА" if len(bx)>1 else "🧱 <b>СТЕНА"
            return f"{pf} [{el}] ✅ 15с!</b> @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b> (в OB: ${int(tot):,}, x{round(rt,1)}) | {et} ({prs}){tr}",tot
        return f"⚠️ <b>СПУФ [{ex}] (сняли за 15с)!</b> Была @ <code>{fmt(wp)}</code> на ${int(wu):,}",max(0.0,tot-wu)
    return f"[{ex}] Макс @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b> (в OB: ${int(tot):,}) | {et} ({prs})",tot

def fvg_b(cs,pr):
    cl=cs[:-1]
    for j in range(len(cl)-3,max(0,len(cl)-8),-1):
        c1h,c3l=float(cl[j]["high"]),float(cl[j+2]["low"])
        if c3l>c1h and ((c3l-c1h)/c1h)*100>=0.3 and min(float(c["low"]) for c in cl[j+3:]+[cs[-1]])>c1h+(c3l-c1h)*0.5 and pr>c3l*0.995:return fmt(c1h),fmt(c3l)

def check_ob(sym):
    res=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":150})
    if not res or len(res)<30:return None
    cs=sorted(res,key=lambda x:int(x["time"]));pr,hi=float(cs[-1]["close"]),float(cs[-1]["high"])
    if pr<=0 or any(((float(c["high"])-float(c["low"]))/float(c["low"]))*100>45.0 for c in cs[-15:] if float(c["low"])>0):return None
    hl,hh=min(float(c["low"]) for c in cs),max(float(c["high"]) for c in cs);pos=(pr-hl)/(hh-hl) if hh>hl else 0
    if ((hh-pr)/hh)*100<12.0 or ((pr-hl)/pr)*100<8.0 or pos<0.08 or pos>0.65:return None
    ob=next(((f"тест OB + свип <b>+{round(((max(hi,float(cs[-2]['high']))-float(cs[i]['high']))/float(cs[i]['high']))*100,1)}%</b>" if max(hi,float(cs[-2]['high']))>float(cs[i]['high']) else "внутри зоны OB",round(max(0.0,((float(cs[i]['high'])-pr)/float(cs[i]['high']))*100),1),float(cs[i]['low']),float(cs[i]['high'])) for i in range(len(cs)-7,max(0,len(cs)-45),-1) if float(cs[i]['close'])>float(cs[i]['open']) and float(cs[i]['high'])>float(cs[i]['low']) and len(cs[i+1:-2])>=4 and ((float(cs[i]['high'])-min(float(c['low']) for c in cs[i+1:-2]))/float(cs[i]['high']))*100>=4.5 and (mi:=min(range(len(cs[i+1:-2])),key=lambda k:float(cs[i+1:-2][k]['low'])))>=1 and max(float(c['high']) for c in cs[i+1:-2][mi:])<float(cs[i]['low']) and max(hi,float(cs[-2]['high']))>=float(cs[i]['low']) and ((max(hi,float(cs[-2]['high']))-float(cs[i]['high']))/float(cs[i]['high']))*100<=2.5 and max(0.0,((float(cs[i]['high'])-pr)/float(cs[i]['high']))*100)<=4.0 and pr>=float(cs[i]['low'])*0.985),None)
    if not ob:return None
    st,pbv,obl,obh=ob;ftf,fb="4H",fvg_b(cs,pr)
    if not fb:
        r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":40})
        if r1 and len(r1)>=10:fb=fvg_b(sorted(r1,key=lambda x:int(x["time"])),pr);ftf="1H" if fb else "4H"
    if not fb:return None
    fl,fh=fb;dp,tot=depth_info(sym,obl,obh,pr,cs);return {"s":sym,"st":st,"pb":pbv,"obl":fmt(obl),"obh":fmt(obh),"ftf":ftf,"fl":fl,"fh":fh,"dp":dp,"vol":tot,"fr":fund_tag(sym),"pr":fmt(pr)}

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
    cs=gbx("/openApi/swap/v2/quote/contracts")
    if not cs:tg(f"Не удалось получить список фьючерсов BingX.\n<code>{ERR[-1] if ERR else 'пустой ответ'}</code>");return
    syms=[c["symbol"] for c in cs if c.get("currency")=="USDT" and c.get("status")==1]
    res=[r for r in ThreadPoolExecutor(max_workers=10).map(check_ob,syms) if r]
    if not res:tg(f"Проверено {len(syms)} пар [4H]. Сетапов по нисходящему тренду сейчас нет.");return
    res.sort(key=lambda x:x["vol"],reverse=True)
    tg("\n".join([f"🐻 <b>4H Bearish OB + нижний FVG (Даунтренд)</b> (проверено {len(syms)} пар):\n"]+[f"• <b>{r['s'].replace('-','')} [4H]</b> — {r['st']}, откат {r['pb']}%\n  OB: <code>{r['obl']}–{r['obh']}</code> | FVG цель [{r['ftf']}]: <code>{r['fl']}–{r['fh']}</code> (цена: <code>{r['pr']}</code>)\n  {r['dp']}\n  {r['fr']}" for r in res]))

if __name__=="__main__":main()
