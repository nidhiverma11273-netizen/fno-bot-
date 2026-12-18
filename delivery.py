
"""
Shivra / yash1661_bot - F&O Intraday + Delivery Money Scanner
MODE=intraday  -> purana morning scanner (placeholder hook - apna existing logic yahan rakho)
MODE=delivery  -> shaam ko Delivery Money Scanner (NSE sec_bhavdata_full.csv se)

GitHub Secrets: BOT_TOKEN, CHAT_ID
Env: MODE (default: delivery jab workflow delivery job se chale)
"""
import os, sys, io, csv, math, time, requests
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "")
MODE = "delivery".lower().strip()
IST = ZoneInfo("Asia/Kolkata")

# ---------- Telegram ----------
def send(msg):
    if not BOT_TOKEN or not CHAT_ID:
        print("TELEGRAM CONFIG MISSING"); print(msg); return
    # Telegram limit 4096 chars - chunk karo
    for i in range(0, len(msg), 3900):
        chunk = msg[i:i+3900]
        try:
            r = requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                json={"chat_id": CHAT_ID, "text": chunk, "parse_mode": "HTML", "disable_web_page_preview": True}, timeout=30)
            print("TG:", r.status_code, r.text[:200])
        except Exception as e:
            print("TG ERROR:", e)
        time.sleep(0.5)

# ---------- NSE bhavdata ----------
# NSE ka full bhavcopy CSV - isme DELIV_QTY aur DELIV_PER hota hai
# URL pattern: https://archives.nseindia.com/content/equities/sec_bhavdata_full_DDMMYYYY.csv
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "text/csv,*/*", "Referer": "https://www.nseindia.com/"}
SESSION = requests.Session(); SESSION.headers.update(HEADERS)

def fetch_bhav(d: date):
    url = f"https://archives.nseindia.com/content/equities/sec_bhavdata_full_{d.strftime('%d%m%Y')}.csv"
    try:
        r = SESSION.get(url, timeout=40)
        if r.status_code != 200 or len(r.content) < 1000:
            return None
        text = r.content.decode("utf-8", errors="ignore")
        rows = list(csv.DictReader(io.StringIO(text)))
        # Sirf EQ series
        out = {}
        for row in rows:
            if (row.get("SERIES") or "").strip() != "EQ":
                continue
            sym = (row.get("SYMBOL") or "").strip()
            if not sym: continue
            def f(x):
                try: return float(str(x).replace(",", "").strip() or 0)
                except: return 0.0
            out[sym] = {
                "close": f(row.get("CLOSE_PRICE")),
                "open": f(row.get("OPEN_PRICE")),
                "high": f(row.get("HIGH_PRICE")),
                "ttl_trd": f(row.get("TTL_TRD_QNTY")),
                "deliv_qty": f(row.get("DELIV_QTY")),
                "deliv_per": f(row.get("DELIV_PER")),
                "turnover_lakh": f(row.get("TURNOVER_LACS")),
            }
        return out if out else None
    except Exception as e:
        print(f"Bhav {d} error:", e); return None

def last_trading_days(n=30):
    days, d = [], datetime.now(IST).date()
    # Aaj ka data shaam ko aata hai, isliye aaj se peeche jao
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    return days

# F&O / Nifty 500 focus - yahan apni list badha sakte ho.
# Agar FNO_LIST khaali hai to sab EQ stocks me se filter chalega (turnover se).
FNO_LIST = "NIFTY BANKNIFTY FINNIFTY MIDCPNIFTY RELIANCE TCS INFY HDFCBANK ICICIBANK SBIN ITC TITAN KOTAKBANK AXISBANK LT BHARTIARTL HCLTECH WIPRO TECHM MARUTI M&M TATAMOTORS TATASTEEL JSWSTEEL HINDALCO COALINDIA ONGC NTPC POWERGRID ADANIENT ADANIPORTS BAJFINANCE BAJFINSV HDFCLIFE SBILIFE INDUSINDBK FEDERALBNK IDFCFIRSTB PERSISTENT ANGELONE".split()

def delivery_scan():
    days = last_trading_days(30)
    today_data = None; today = None
    for d in days:
        today_data = fetch_bhav(d)
        if today_data:
            today = d; break
        time.sleep(0.3)
    if not today_data:
        send("❌ <b>Delivery Scanner:</b> Aaj ka NSE bhavcopy nahi mila. 30 min baad manual run karo.")
        return

    # Pichhle 20 sessions ka average delivery nikaalo (aaj ko chhod kar)
    hist = []  # list of dicts
    for d in days:
        if d == today: continue
        data = fetch_bhav(d)
        if data: hist.append(data)
        if len(hist) >= 20: break
        time.sleep(0.2)

    avg_qty, avg_per = {}, {}
    for data in hist:
        for sym, v in data.items():
            avg_qty.setdefault(sym, []).append(v["deliv_qty"])
            avg_per.setdefault(sym, []).append(v["deliv_per"])
    for sym in list(avg_qty):
        avg_qty[sym] = sum(avg_qty[sym]) / max(1, len(avg_qty[sym]))
        avg_per[sym] = sum(avg_per[sym]) / max(1, len(avg_per[sym]))

    scored = []
    for sym, v in today_data.items():
        if v["ttl_trd"] <= 0 or v["close"] <= 0: continue
        turnover_cr = v["turnover_lakh"] / 100.0  # Lacs -> Cr
        if turnover_cr < 50: continue  # chhote / illiquid stocks bahar
        deliv_val_cr = (v["deliv_qty"] * v["close"]) / 1e7
        if deliv_val_cr < 10: continue
        a_qty = avg_qty.get(sym, 0) or 0
        a_per = avg_per.get(sym, 0) or 0
        qty_mult = (v["deliv_qty"] / a_qty) if a_qty > 0 else 0
        # Hamara filter: delivery % > 60, qty 3x se zyada, price green, close high ke paas
        if v["deliv_per"] < 60: continue
        if qty_mult < 3: continue
        if v["close"] <= v["open"]: continue
        near_high = (v["close"] / v["high"] * 100) if v["high"] else 0
        if near_high < 97: continue
        scored.append({
            "sym": sym, "close": v["close"], "deliv_per": v["deliv_per"],
            "deliv_qty": v["deliv_qty"], "deliv_val": deliv_val_cr,
            "qty_mult": qty_mult, "avg_per": a_per, "turnover": turnover_cr,
            "change_pct": ((v["close"] - v["open"]) / v["open"] * 100) if v["open"] else 0,
        })

    # Sabse pehle Delivery Value ke hisaab se sort - paisa kahan ghusa
    scored.sort(key=lambda x: x["deliv_val"], reverse=True)
    top = scored[:12]

    date_str = today.strftime("%d %b %Y")
    if not top:
        send(f"⚠️ <b>Delivery Money Scanner — {date_str}</b>\n\nAaj koi stock hamare strict filter (Delivery % &gt;60, Qty 3x, Green Close, Turnover &gt;₹50 Cr) me nahi aaya.\n\nKal inhe watchlist me rakho jinki delivery % zyada thi lekin price flat thi.")
        return

    lines = [f"💰 <b>Delivery Money Scanner — {date_str}</b>",
             f"Filter: Delivery % &gt;60 | Qty &gt;3x Avg | Green Close | Turnover &gt;₹50 Cr",
             f"Delivery Value = Delivery Qty × Close",
             ""]
    for i, s in enumerate(top, 1):
        fno = " ⭐F&O" if s["sym"] in FNO_LIST else ""
        lines.append(
            f"<b>{i}. {s['sym']}{fno}</b> — ₹{s['close']:,.2f} (+{s['change_pct']:.2f}%)\n"
            f"   Delivery: <b>₹{s['deliv_val']:.1f} Cr</b> | {s['deliv_per']:.0f}% (Avg {s['avg_per']:.0f}%) | Qty <b>{s['qty_mult']:.1f}x</b> | Turnover ₹{s['turnover']:.0f} Cr"
        )
    lines += ["", "📌 <b>Kal ka plan:</b> Inme se jo Nifty green me PDH todte hain, wahi follow-up buying wale honge.",
              "⚠️ Delivery % akela signal nahi hai — price + PDH breakout ke saath confirm karo."]
    send("\n".join(lines))

def intraday_scan():
    # Yahan tumhara existing morning scanner ka code aayega.
    # Agar tumhara purana bot.py alag hai, to sirf delivery_scan() wala hissa copy karke usme jod do.
    send("ℹ️ Intraday mode: apna existing morning scanner code yahan rakho. Delivery ke liye MODE=delivery se chalao.")

if __name__ == "__main__":
    print(f"MODE={MODE}")
    if MODE == "delivery":
        delivery_scan()
    else:
        intraday_scan()
