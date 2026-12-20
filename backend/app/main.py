from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
import httpx
from .indicators import ema, rsi

app = FastAPI(title='Crypto AI Analyzer API', version='0.1.0')
app.add_middleware(CORSMiddleware, allow_origins=['*'], allow_methods=['*'], allow_headers=['*'])
URL = 'https://api.binance.com/api/v3/klines'
INTERVALS = {'1m','5m','15m','1h','4h','1d'}

@app.get('/health')
def health():
    return {'status':'ok'}

@app.get('/api/market')
async def market(symbol: str = Query('BTCUSDT', pattern=r'^[A-Z0-9]{5,20}$'), interval: str = '1h', limit: int = Query(200, ge=50, le=500)):
    if interval not in INTERVALS:
        raise HTTPException(400, 'Unsupported interval')
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(URL, params={'symbol':symbol,'interval':interval,'limit':limit})
            response.raise_for_status()
            rows = response.json()
    except httpx.HTTPError:
        raise HTTPException(502, 'Binance market data unavailable')
    closes = [float(x[4]) for x in rows]
    fast, slow, rs = ema(closes,12), ema(closes,26), rsi(closes)
    signal = 'WAIT'
    if fast[-1] is not None and slow[-1] is not None and rs[-1] is not None:
        if fast[-1] > slow[-1] and rs[-1] < 70: signal = 'LONG'
        elif fast[-1] < slow[-1] and rs[-1] > 30: signal = 'SHORT'
    return {'symbol':symbol,'interval':interval,'price':closes[-1],'rsi14':rs[-1],'ema12':fast[-1],'ema26':slow[-1],'signal':signal,'candles':[{'time':x[0],'open':float(x[1]),'high':float(x[2]),'low':float(x[3]),'close':float(x[4]),'volume':float(x[5])} for x in rows],'disclaimer':'Experimental indicator output; not financial advice.'}
