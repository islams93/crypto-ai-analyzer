from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import httpx
from .indicators import ema, rsi

app = FastAPI(title="Crypto AI Analyzer API", version="0.1.1")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Binance's public-data-only endpoint is tried first. The standard API
# hostnames are fallbacks in case one hostname is unavailable from the host.
KLINE_URLS = [
    "https://data-api.binance.vision/api/v3/klines",
    "https://api.binance.com/api/v3/klines",
    "https://api1.binance.com/api/v3/klines",
    "https://api2.binance.com/api/v3/klines",
    "https://api3.binance.com/api/v3/klines",
]
INTERVALS = {"1m", "5m", "15m", "1h", "4h", "1d"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/market")
async def market(
    symbol: str = Query("BTCUSDT", pattern=r"^[A-Z0-9]{5,20}$"),
    interval: str = "1h",
    limit: int = Query(200, ge=50, le=500),
):
    if interval not in INTERVALS:
        raise HTTPException(400, "Unsupported interval")

    params = {"symbol": symbol, "interval": interval, "limit": limit}
    rows = None
    last_error = "No market-data endpoint responded"

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(20.0, connect=10.0),
        headers={"User-Agent": "CryptoAIAnalyzer/0.1"},
        follow_redirects=True,
    ) as client:
        for url in KLINE_URLS:
            try:
                response = await client.get(url, params=params)
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, list) or not payload:
                    last_error = f"Unexpected response from {url}"
                    continue
                rows = payload
                break
            except (httpx.HTTPError, ValueError) as exc:
                last_error = f"{url}: {type(exc).__name__}"
                continue

    if rows is None:
        raise HTTPException(
            status_code=502,
            detail=f"Market data unavailable from Binance endpoints ({last_error})",
        )

    try:
        closes = [float(row[4]) for row in rows]
        fast, slow, rs = ema(closes, 12), ema(closes, 26), rsi(closes)
    except (IndexError, TypeError, ValueError) as exc:
        raise HTTPException(502, "Invalid candle data received from market provider") from exc

    signal = "WAIT"
    if fast[-1] is not None and slow[-1] is not None and rs[-1] is not None:
        if fast[-1] > slow[-1] and rs[-1] < 70:
            signal = "LONG"
        elif fast[-1] < slow[-1] and rs[-1] > 30:
            signal = "SHORT"

    return {
        "symbol": symbol,
        "interval": interval,
        "price": closes[-1],
        "rsi14": rs[-1],
        "ema12": fast[-1],
        "ema26": slow[-1],
        "signal": signal,
        "candles": [
            {
                "time": row[0],
                "open": float(row[1]),
                "high": float(row[2]),
                "low": float(row[3]),
                "close": float(row[4]),
                "volume": float(row[5]),
            }
            for row in rows
        ],
        "disclaimer": "Experimental indicator output; not financial advice.",
    }


# Serve the built React website from the same Render service as the API.
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
