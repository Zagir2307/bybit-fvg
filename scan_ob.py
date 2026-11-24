import os,time,json,urllib.request,urllib.parse
from concurrent.futures import ThreadPoolExecutor

BOT_TOKEN,CHAT_ID=os.environ["BOT_TOKEN"].strip(),os.environ["CHAT_ID"].strip()
RELAY=(os.environ.get("RELAY_URL","").strip() or "https://workers.dev").rstrip("/")
BX,OKX,BG,GT="https://bingx.com","https://okx.com","https://bitget.com","https://gateio.ws"
fmt=lambda v:f"{v:.8g}"

def fj(u,r=2):
    for i in range(r):
        try:
            with urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0"}),timeout=8) as resp:
                return json.loads(resp.read().decode())
        except Exception:time.sleep(0.25+i*0.3)
    return None

def cf(u):
    d=fj(f"{RELAY}?url={urllib.parse.quote(u,safe='')}",2) if RELAY else None
    return d if d else fj(u,1)

def gbx(p,pr=None,r=3):
    d=fj(f"{BX}{p}"+(f"?{urllib.parse.urlencode(pr)}" if pr else ""),r)
    return d["data"] if d and d.get("code")==0 else None

def asks_ex(ex,sym,cl):
    if ex=="Binance":
        d=cf(f"https://binance.com{cl}&limit=500")
        if d and d.get("asks"):return [(float(p),float(p)*float(q)) for p,q in d["asks"] if float(p)>0 and float(q)>0]
    elif ex=="Bybit":
        d=cf(f"https://bybit.com{cl}&limit=200")
        if d and d.get("retCode")==0 and d.get("result",{}).get("a"):return [(float(p),float(p)*float(q)) for p,q in d["result"]["a"] if float(p)>0 and float(q)>0]
    elif ex=="OKX":
        d=fj(f"{OKX}/api/v5/market/books?instId={sym}-SWAP&sz=400",1)
        if d and d.get("code")=="0" and d.get("data"):return [(float(x[0]),float(x[0])*float(x[1])) for x in d["data"][0].get("asks",[]) if len(x)>=2 and float(x[0])>0 and float(x[1])>0]
    elif ex=="Bitget":
        d=fj(f"{BG}/api/v2/mix/market/merge-depth?productType=USDT-FUTURES&symbol={cl}&limit=150",1)
        if d and d.get("code")=="00000" and d.get("data",{}).get("asks"):return [(float(p),float(p)*float(q)) for p,q in d["data"]["asks"] if float(p)>0 and float(q)>0]
    elif ex=="Gate":
        gs=sym.replace("-","_")
        c=fj(f"{GT}/api/v4/futures/usdt/contracts/{gs}",1)
        m=float(c.get("quanto_multiplier",1)) if c and c.get("quanto_multiplier") else 1.0
        d=fj(f"{GT}/api/v4/futures/usdt/order_book?contract={gs}&limit=100",1)
        if d and d.get("asks"):return [(float(x["p"]),float(x["p"])*float(x["s"])*m) for x in d["asks"] if float(x.get("p",0))>0 and float(x.get("s",0))>0]
    elif ex=="BingX":
        d=gbx("/openApi/swap/v2/quote/depth",{"symbol":sym,"limit":100},2)
        if d and d.get("asks"):return [(float(p),float(p)*float(q)) for p,q in d["asks"] if float(p)>0 and float(q)>0]
    return []

def fund_tag(sym):
    cl,rates=sym.replace("-",""),[]
    bd=cf(f"https://binance.com{cl}")
    if bd and isinstance(bd,dict) and "lastFundingRate" in bd:rates.append((float(bd["lastFundingRate"])*100,int(bd.get("nextFundingTime",0)),"Binance"))
    by=cf(f"https://bybit.com{cl}")
    if by and by.get("retCode")==0 and by.get("result",{}).get("list"):
        it=by["result"]["list"][0]
        if it.get("fundingRate"):rates.append((float(it["fundingRate"])*100,int(it.get("nextFundingTime",0)),"Bybit"))
    bx=gbx("/openApi/swap/v2/quote/premiumIndex",{"symbol":sym},2)
    if bx and isinstance(bx,dict) and "lastFundingRate" in bx:rates.append((float(bx["lastFundingRate"])*100,int(bx.get("nextFundingTime",0)),"BingX"))
    if not rates:return ""
    fr,nxt,ex=min(rates,key=lambda x:x[0])
    now=time.time()*1000
    nxts=[max(0,int((r[1]-now)/60000)) for r in rates if r[1]>now]
    ml=min(nxts) if nxts else (max(0,int((nxt-now)/60000)) if nxt>0 else 0)
    ts=f"через {ml} мин" if nxts or nxt>0 else ""
    if fr<=-0.15:return f"🚨 <b>Фандинг [{ex}] {round(fr,2)}% ({ts} — риск сквиза!)</b>" if ts else f"🚨 <b>Фандинг [{ex}] {round(fr,2)}% (риск сквиза!)</b>"
    if fr>=0.03:return f"✅ Фандинг [{ex}] +{round(fr,3)}% ({ts})" if ts else f"✅ Фандинг [{ex}] +{round(fr,3)}%"
    return f"Фандинг [{ex}] {round(fr,3)}% ({ts})" if ts else f"Фандинг [{ex}] {round(fr,3)}%"
def depth_info(sym,ob_l,ob_h,pr,cs4):
    cl,tot,walls,act=sym.replace("-",""),0.0,[],[]
    for ex in ("Binance","Bybit","OKX","Bitget","Gate","BingX"):
        a=asks_ex(ex,sym,cl)
        if not a:continue
        act.append(ex)
        avg=sum(u for _,u in a)/len(a)
        in_ob=[(p,u) for p,u in a if ob_l<=p<=ob_h*1.005]
        if not in_ob:continue
        tot+=sum(u for _,u in in_ob)
        wp,wu=max(in_ob,key=lambda x:x[1])
        walls.append((wu,wp,wu/avg if avg>0 else 0,ex))
    if not walls:return f"в OB стен нет ({'/'.join(act) or 'нет связи'})",0.0
    walls.sort(key=lambda x:-x[0])
    wu,wp,rt,ex=walls[0]
    r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":8})
    if r1 and len(r1)>=4:
        s1=sorted(r1,key=lambda x:int(x["time"]))
        vs=[float(c.get("quoteVolume",0)) or float(c.get("volume",0))*float(c["close"]) for c in s1[-4:-1]]
        a1=sum(vs)/len(vs) if vs else 0
        um,ch=a1/60.0,float(s1[-1].get("quoteVolume",0)) or float(s1[-1].get("volume",0))*float(s1[-1]["close"])
        prs="⚠️ высокий напор" if a1>0 and ch>a1*1.4 else "📉 напор стихает"
    else:
        um,prs=(float(cs4[-2].get("quoteVolume",0)) or float(cs4[-2].get("volume",0))*float(cs4[-2]["close"]))/240.0,""
    em=round(tot/um,1) if um>0 else 0
    et=f"🛡 <b>БЕТОН (~{em} мин)</b>" if em>=5.0 else (f"⚡ съедят за ~{em} мин" if em>0 else "")
    bex=[w[3] for w in walls if w[2]>=3.5 and w[0]>=8000]
    el="+".join(bex) if len(bex)>1 else ex
    if rt>=3.5 and wu>=8000:
        time.sleep(15)
        a2=asks_ex(ex,sym,cl)
        if sum(u for p,u in a2 if abs(p-wp)/wp<=0.0015)>=wu*0.5:
            tr=""
            if abs(wp-pr)/pr<=0.004:
                td=cf(f"https://binance.com{cl}&limit=200")
                if isinstance(td,list):
                    bv=sum(float(t["p"])*float(t["q"]) for t in td if not t.get("m") and abs(float(t["p"])-wp)/wp<=0.002)
                    if bv>=5000:tr=f" + 🔥 лента: <b>${int(bv):,}</b> в стену!"
            pf="🔥 <b>ДВОЙНАЯ СТЕНА" if len(bex)>1 else "🧱 <b>СТЕНА"
            return f"{pf} [{el}] ✅ 15с!</b> @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b> (в OB: ${int(tot):,}, x{round(rt,1)}) | {et} ({prs}){tr}",tot
        return f"⚠️ <b>СПУФ [{ex}] (сняли за 15с)!</b> Была @ <code>{fmt(wp)}</code> на ${int(wu):,}",max(0.0,tot-wu)
    return f"[{ex}] Макс @ <code>{fmt(wp)}</code> на <b>${int(wu):,}</b> (в OB: ${int(tot):,}) | {et} ({prs})",tot

def fvg_b(cs,pr,lb=5):
    cl=cs[:-1]
    for j in range(len(cl)-3,max(0,len(cl)-(lb+3)),-1):
        c1h,c3l=float(cl[j]["high"]),float(cl[j+2]["low"])
        if c3l>c1h and ((c3l-c1h)/c1h)*100>=0.3 and min(float(c["low"]) for c in cl[j+3:]+[cs[-1]])>c1h+(c3l-c1h)*0.5 and pr>c3l*0.995:
            return fmt(c1h),fmt(c3l)
    return None

def check_ob(sym):
    res=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"4h","limit":150})
    if not res or len(res)<30:return None
    cs=sorted(res,key=lambda x:int(x["time"]))
    pr,hi=float(cs[-1]["close"]),float(cs[-1]["high"])
    if pr<=0 or any(((float(c["high"])-float(c["low"]))/float(c["low"]))*100>45.0 for c in cs[-15:] if float(c["low"])>0):return None
    hl,hh=min(float(c["low"]) for c in cs),max(float(c["high"]) for c in cs)
    pos=(pr-hl)/(hh-hl) if hh>hl else 0
    if ((hh-pr)/hh)*100<12.0 or ((pr-hl)/pr)*100<8.0 or pos<0.08 or pos>0.65:return None
    ob=None
    for i in range(len(cs)-7,max(0,len(cs)-45),-1):
        op,cl,ol,oh=float(cs[i]["open"]),float(cs[i]["close"]),float(cs[i]["low"]),float(cs[i]["high"])
        if cl<=op or oh<=ol:continue
        af=cs[i+1:-2]
        if len(af)<4 or ((oh-min(float(c["low"]) for c in af))/oh)*100<4.5:continue
        mi=min(range(len(af)),key=lambda k:float(af[k]["low"]))
        if mi<1 or max(float(c["high"]) for c in af[mi:])>=ol:continue
        rh=max(hi,float(cs[-2]["high"]))
        if rh<ol:continue
        sw,pb=((rh-oh)/oh)*100,max(0.0,((oh-pr)/oh)*100)
        if sw>2.5 or pb>4.0 or pr<ol*0.985:continue
        ob=(f"тест OB + свип <b>+{round(sw,1)}%</b>" if sw>0 else "внутри зоны OB",round(pb,1),ol,oh)
        break
    if not ob:return None
    ftf,fb="4H",fvg_b(cs,pr,5)
    if not fb:
        r1=gbx("/openApi/swap/v3/quote/klines",{"symbol":sym,"interval":"1h","limit":20})
        if r1 and len(r1)>=12:fb,ftf=fvg_b(sorted(r1,key=lambda x:int(x["time"])),pr,8),"1H"
    if not fb:return None
    st,pbv,ol,oh=ob
    di,vol=depth_info(sym,ol,oh,pr,cs)
    return {"s":sym.replace("-",""),"rs":sym,"st":st,"pb":pbv,"obl":fmt(ol),"obh":fmt(oh),"fl":fb[0],"fh":fb[1],"ftf":ftf,"dp":di,"fr":fund_tag(sym),"vol":vol,"pr":fmt(pr)}

def tg(txt):
    u="https://api.telegram"+f".org/bot{BOT_TOKEN}/sendMessage"
    ch,cur=[],""
    for ln in txt.split("\n"):
        if len(cur)+len(ln)+1>3800:ch.append(cur);cur=ln
        else:cur+=("\n" if cur else "")+ln
    if cur:ch.append(cur)
    for c in ch:
        for pm in ({"parse_mode":"HTML","disable_web_page_preview":True},{"disable_web_page_preview":True}):
            try:
                urllib.request.urlopen(urllib.request.Request(u,data=json.dumps({"chat_id":CHAT_ID,"text":c,**pm}).encode(),headers={"Content-Type":"application/json"}),timeout=10)
                break
            except Exception:pass
        time.sleep(0.5)

def main():
    raw=gbx("/openApi/swap/v2/quote/contracts")
    syms=[i["symbol"] for i in raw if i.get("currency")=="USDT" and i.get("status")==1 and not i["symbol"].startswith("NCSK")] if raw else []
    if not syms:return tg("Не удалось получить список фьючерсов BingX.")
    with ThreadPoolExecutor(max_workers=4) as ex:found=[r for r in ex.map(check_ob,syms) if r]
    if not found:return tg(f"✅ Проверено {len(syms)} пар [4H]. Сетапов по нисходящему тренду сейчас нет.")
    found.sort(key=lambda x:(-x["vol"],x["pb"]))
    lns=[f"🧱 <b>4H Bearish OB + нижний FVG + Умный Стакан</b> (проверено {len(syms)} пар):\n"]
    for it in found[:30]:
        lk=f"https://bingx.com{it['rs']}"
        fs=f" | {it['fr']}" if it['fr'] else ""
        lns.append(f"• <b>{it['s']}</b> [4H] — {it['st']}, откат <b>{it['pb']}%</b> (<a href='{lk}'>график</a>)\n  OB: <code>{it['obl']}</code>–<code>{it['obh']}</code> | {it['dp']}\n  FVG цель [{it['ftf']}]: <code>{it['fl']}</code>–<code>{it['fh']}</code>{fs} (цена: {it['pr']})")
    tg("\n".join(lns))

main()
