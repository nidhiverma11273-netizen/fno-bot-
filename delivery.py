import os, sys, io, csv
from datetime import date, timedelta
import requests

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "Accept": "text/csv,*/*",
    "Referer": "https://www.nseindia.com/",
}

FNO = set("""RELIANCE TCS HDFCBANK INFY ICICIBANK SBIN BHARTIARTL ITC LT KOTAKBANK
AXISBANK BAJFINANCE HCLTECH MARUTI SUNPHARMA TITAN ULTRACEMCO WIPRO NTPC
POWERGRID TATAMOTORS ADANIENT ADANIPORTS COALINDIA ONGC JSWSTEEL TATASTEEL
HINDALCO GRASIM NESTLEIND TECHM INDUSINDBK BAJAJFINSV DRREDDY CIPLA DIVISLAB
APOLLOHOSP EICHERMOT HEROMOTOCO BPCL IOC HINDPETRO VEDL PIDILITIND HAVELLS
SIEMENS DLF GODREJCP DABUR BRITANNIA TATACONSUM ASIANPAINT SBILIFE HDFCLIFE
ICICIPRULI BAJAJ-AUTO M&M BANKBARODA PNB CANBK IDFCFIRSTB FEDERALBNK
AUBANK BANDHANBNK RBLBANK YESBANK PERSISTENT COFORGE MPHASIS LTIM LTTS
POLYCAB DIXON VOLTAS CROMPTON BATAINDIA TRENT ZOMATO PAYTM NYKAA DELHIVERY
IRCTC HAL BEL BDL MAZDOCK COCHINSHIP RVNL IRFC PFC RECLTD HUDCO NBCC
ANGELONE CDSL BSE MCX IEX KFINTECH CAMS HDFCAMC NAM-INDIA ABSLAMC
TATAPOWER ADANIGREEN ADANIENSOL NHPC SJVN TORNTPOWER JSWENERGY
INDIGO INTERGLOBE CONCOR BLUEDART GMRINFRA GMRAIRPORT
SRF PIIND DEEPAKNTR AARTIIND ATUL NAVINFLUOR FLUOROCHEM
CHOLAFIN MUTHOOTFIN MANAPPURAM LICHSGFIN PNBHOUSING CANFINHOME
AUROPHARMA LUPIN ALKEM TORNTPHARM GLENMARK BIOCON LAURUSLABS
MAXHEALTH FORTIS ASTERDM MEDANTA KRSNAA
OBEROIRLTY PRESTIGE PHOENIXLTD LODHA MACROTECH GODREJPROP
AMBUJACEM ACC SHREECEM DALBHARAT RAMCOCEM JKCEMENT
BALKRISHNA MRF APOLLOTYRE CEATLTD JKTYRE
ASHOKLEY BHARATFORG CUMMINSIND ABB BHEL THERMAX
PAGEIND ABFRL ARVIND RAYMOND
JUBLFOOD DEVYANI SAPPHIRE WESTLIFE
UPL COROMANDEL PIIND GNFC CHAMBLFERT GSFC
NMDC SAIL HINDCOPPER NATIONALUM MOIL GMDC
OIL PETRONET IGL MGL GUJGASLTD ATGL
IDEA TATACOMM HFCL TEJASNET
DIXON AMBER KAYNES SYRMA PGEL
KALYANKJIL TITAN SENCO PCJEWELLER
DMART VBL VARUNBEV RADICO UBL MCDOWELL-N
LODHA SOBHA BRIGADE SUNTECK""".split())

def send(msg):
    if not BOT_TOKEN or not CHAT_ID:
        print(msg); return
    for i in range(0, len(msg), 3800):
        requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            data={"chat_id": CHAT_ID, "text": msg[i:i+3800]},
            timeout=30,
        )

def fetch_day(d):
    """NSE sec_bhavdata_full for date d. Returns dict symbol->row or None."""
    ds = d.strftime("%d%m%Y")
    urls = [
        f"https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{ds}.csv",
        f"https://archives.nseindia.com/products/content/sec_bhavdata_full_{ds}.csv",
    ]
    for url in urls:
        try:
            r = requests.get(url, headers=HEADERS, timeout=30)
            if r.status_code != 200 or len(r.content) < 5000:
                continue
            text = r.content.decode("utf-8", errors="ignore")
            if "SYMBOL" not in text[:500].upper():
                continue
            rows = {}
            reader = csv.DictReader(io.StringIO(text))
            # normalize headers
            reader.fieldnames = [h.strip().upper() for h in reader.fieldnames]
            for row in reader:
                row = {k.strip().upper(): (v.strip() if isinstance(v, str) else v)
                       for k, v in row.items() if k}
                if row.get("SERIES") != "EQ":
                    continue
                sym = row.get("SYMBOL", "")
                if sym:
                    rows[sym] = row
            if len(rows) > 500:
                return rows
        except Exception as e:
            print(d, url, e)
    return None

def fnum(row, *keys):
    for k in keys:
        try:
            return float(str(row.get(k, "")).replace(",", ""))
        except Exception:
            pass
    return 0.0

def main():
    # 1) Latest available bhavcopy: aaj se peeche 7 din tak try karo
    #    (din me / weekend / holiday par pichla trading day milega)
    latest_date, latest = None, None
    d = date.today()
    for _ in range(8):
        if d.weekday() < 5:  # Mon-Fri
            data = fetch_day(d)
            if data:
                latest_date, latest = d, data
                break
        d -= timedelta(days=1)

    if not latest:
        send("❌ Delivery Scanner: Pichhle 7 din ka bhi NSE bhavcopy nahi mila.")
        return

    # 2) Usse pehle ke 20 trading days (delivery qty average ke liye)
    history = []  # list of dicts
    d = latest_date - timedelta(days=1)
    tries = 0
    while len(history) < 20 and tries < 40:
        if d.weekday() < 5:
            data = fetch_day(d)
            if data:
                history.append(data)
        d -= timedelta(days=1)
        tries += 1

    print(f"Latest: {latest_date}, history days: {len(history)}")

    results = []
    for sym, row in latest.items():
        close = fnum(row, "CLOSE_PRICE", "CLOSE")
        prev  = fnum(row, "PREV_CLOSE")
        high  = fnum(row, "HIGH_PRICE", "HIGH")
        del_qty = fnum(row, "DELIV_QTY", "DELIVERY_QTY")
        del_pct = fnum(row, "DELIV_PER", "DELIVERY_PER")
        turnover = fnum(row, "TURNOVER_LACS") * 100000  # lacs -> rupees
        if turnover == 0:
            turnover = fnum(row, "TTL_TRD_QNTY") * close

        if close <= 0 or del_qty <= 0:
            continue
        if del_pct <= 60:                 # Delivery % > 60
            continue
        if prev > 0 and close <= prev:    # Green close
            continue
        if high > 0 and close < 0.97 * high:  # Close high ke paas
            continue
        if turnover < 50 * 1e7:           # Turnover > Rs 50 crore
            continue

        # 20-day average delivery qty
        past = []
        for h in history:
            if sym in h:
                q = fnum(h[sym], "DELIV_QTY", "DELIVERY_QTY")
                if q > 0:
                    past.append(q)
        if len(past) < 10:
            continue
        avg_qty = sum(past) / len(past)
        if avg_qty <= 0 or del_qty <= 3 * avg_qty:  # 3x spike
            continue

        delivery_value_cr = del_qty * close / 1e7
        change_pct = (close - prev) / prev * 100 if prev else 0
        results.append({
            "sym": sym, "close": close, "chg": change_pct,
            "del_pct": del_pct, "spike": del_qty / avg_qty,
            "value_cr": delivery_value_cr,
            "fno": sym in FNO,
        })

    results.sort(key=lambda x: x["value_cr"], reverse=True)
    top = results[:20]

    date_str = latest_date.strftime("%d-%m-%Y")
    if not top:
        send(f"💰 Delivery Money Scanner {date_str}\n"
             f"Aaj koi stock condition par khara nahi utra.\n"
             f"(Del% >60, Qty >3x avg, Green, Turnover >50Cr, Close near High)")
        return

    lines = [f"💰 DELIVERY MONEY SCANNER {date_str}",
             f"Paisa kahan ghusa (Delivery Value ke hisab se)",
             f"⭐ = F&O stock", ""]
    for i, r in enumerate(top, 1):
        star = "⭐" if r["fno"] else ""
        lines.append(
            f"{i}. {r['sym']}{star} ₹{r['close']:.0f} ({r['chg']:+.1f}%)\n"
            f"   Delivery: ₹{r['value_cr']:.0f} Cr | Del% {r['del_pct']:.0f}% | Qty {r['spike']:.1f}x avg"
        )
    lines.append("")
    lines.append("Note: Ye sirf delivery data hai, buy signal nahi. Chart par PDH / apni condition check karke hi plan banao.")
    send("\n".join(lines))

if __name__ == "__main__":
    main()

