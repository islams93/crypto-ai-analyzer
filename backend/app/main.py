from pathlib import Path
import time

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import httpx
from .indicators import analyze, ema, rsi

app = FastAPI(title="Crypto AI Analyzer API", version="0.1.1")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def ensure_utf8_json(request, call_next):
    response = await call_next(request)
    content_type = response.headers.get("content-type", "")
    if content_type.startswith("application/json") and "charset=" not in content_type.lower():
        response.headers["content-type"] = "application/json; charset=utf-8"
    return response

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


def only_closed_candles(rows):
    """Exclude the currently forming Binance candle to avoid repainting signals."""
    now_ms = int(time.time() * 1000)
    return [row for row in rows if len(row) > 6 and int(row[6]) < now_ms]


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

    if rows is not None:
        rows = only_closed_candles(rows)

    if rows is None or len(rows) < 50:
        raise HTTPException(
            status_code=502,
            detail=f"Market data unavailable from Binance endpoints ({last_error})",
        )

    try:
        closes = [float(row[4]) for row in rows]
        fast, slow, rs = ema(closes, 12), ema(closes, 26), rsi(closes)
    except (IndexError, TypeError, ValueError) as exc:
        raise HTTPException(502, "Invalid candle data received from market provider") from exc

    highs = [float(row[2]) for row in rows]
    lows = [float(row[3]) for row in rows]
    volumes = [float(row[5]) for row in rows]
    analysis = analyze(highs, lows, closes, volumes)
    signal = analysis["signal"]

    return {
        "symbol": symbol,
        "interval": interval,
        "price": closes[-1],
        "rsi14": rs[-1],
        "ema12": fast[-1],
        "ema26": slow[-1],
        "signal": signal,
        "analysis": analysis,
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


async def fetch_klines(client, symbol, interval, limit=200):
    params = {"symbol": symbol, "interval": interval, "limit": limit}
    last_error = "No market-data endpoint responded"
    for url in KLINE_URLS:
        try:
            response = await client.get(url, params=params)
            response.raise_for_status()
            payload = response.json()
            if isinstance(payload, list) and payload:
                closed = only_closed_candles(payload)
                if len(closed) >= 50:
                    return closed
                last_error = f"Insufficient closed candles from {url}"
            last_error = f"Unexpected response from {url}"
        except (httpx.HTTPError, ValueError) as exc:
            last_error = f"{url}: {type(exc).__name__}"
    raise HTTPException(502, f"Market data unavailable ({last_error})")


@app.get("/api/multi-timeframe")
async def multi_timeframe(
    symbol: str = Query("BTCUSDT", pattern=r"^[A-Z0-9]{5,20}$"),
):
    timeframes = ["15m", "1h", "4h", "1d"]
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(20.0, connect=10.0),
        headers={"User-Agent": "CryptoAIAnalyzer/0.1"},
        follow_redirects=True,
    ) as client:
        results = []
        for timeframe in timeframes:
            rows = await fetch_klines(client, symbol, timeframe, 200)
            closes = [float(row[4]) for row in rows]
            highs = [float(row[2]) for row in rows]
            lows = [float(row[3]) for row in rows]
            volumes = [float(row[5]) for row in rows]
            result = analyze(highs, lows, closes, volumes)
            results.append({
                "interval": timeframe,
                "price": closes[-1],
                "signal": result["signal"],
                "score": result["score"],
                "market_state": result["market_state"],
                "rsi14": result["indicators"]["rsi14"],
                "adx14": result["indicators"]["adx14"],
                "signal_strength": result["signal_strength"],
                "volume_ratio": result["indicators"]["volume_ratio"],
                "reasons": result["reasons"],
                "risk_plan": result["risk_plan"],
                "levels": result["levels"],
                "volatility_percent": result["volatility_percent"],
            })
    votes = {"LONG": 0, "SHORT": 0, "WAIT": 0}
    for item in results:
        votes[item["signal"]] += 1
    if votes["LONG"] >= 3:
        overall = "LONG"
    elif votes["SHORT"] >= 3:
        overall = "SHORT"
    else:
        overall = "WAIT"
    # The decision engine requires at least 3 of 4 timeframe votes.
    # It uses the 1h plan as the reference plan; if 1h does not confirm
    # the consensus direction, it withholds entry levels and keeps the user cautious.
    votes_for = votes[overall]
    reference = next((item for item in results if item["interval"] == "1h"), None)
    reference_confirms = bool(reference and reference["signal"] == overall and overall in ("LONG", "SHORT"))
    if overall == "WAIT":
        decision_reason = "لا يوجد اتفاق كافٍ بين الأطر الزمنية؛ القرار هو الانتظار."
    # Informational setup-quality score: five independent confirmations.
    # It is only calculated when a directional consensus exists.
    quality_checks = []
    quality_score = None
    quality_label = "لا توجد فرصة اتجاهية لتقييمها"
    if overall in ("LONG", "SHORT"):
        four_hour = next((item for item in results if item["interval"] == "4h"), None)
        direction_matches = lambda item: bool(item and item["signal"] == overall)
        quality_checks = [
            {"name": "تأكيد إطار الساعة", "passed": direction_matches(reference)},
            {"name": "تأكيد إطار 4 ساعات", "passed": direction_matches(four_hour)},
            {"name": "قوة الاتجاه (ADX)", "passed": bool(reference and reference.get("adx14") is not None and reference["adx14"] >= 20)},
            {"name": "تأكيد حجم التداول", "passed": bool(reference and reference.get("volume_ratio") is not None and reference["volume_ratio"] >= 1.2)},
            {"name": "توافق RSI مع الاتجاه", "passed": bool(reference and reference.get("rsi14") is not None and (reference["rsi14"] > 50 if overall == "LONG" else reference["rsi14"] < 50))},
        ]
        quality_score = sum(1 for check in quality_checks if check["passed"])
        quality_label = "جيدة جداً" if quality_score >= 4 else "متوسطة" if quality_score >= 3 else "ضعيفة"
    quality_confirms = quality_score is not None and quality_score >= 3
    entry_confirmed = reference_confirms and quality_confirms
    if overall != "WAIT" and not reference_confirms:
        decision_reason = "يوجد توافق في أغلبية الأطر، لكن إطار الساعة لا يؤكد الاتجاه؛ ننتظر تأكيداً إضافياً."
    elif overall != "WAIT" and reference_confirms and not quality_confirms:
        decision_reason = "الاتجاه متوافق، لكن جودة فرصة الدخول ضعيفة؛ القرار هو الانتظار حتى تتحسن الشروط."
    elif overall != "WAIT" and entry_confirmed:
        decision_reason = f"اتفق {votes_for} من 4 أطر زمنية، وإطار الساعة يؤكد الاتجاه، واجتازت الجودة الحد الأدنى."
    decision = {
        "action": overall if entry_confirmed else "WAIT",
        "entry_eligible": entry_confirmed,
        "entry_quality_confirms": quality_confirms,
        "consensus": overall,
        "agreement": votes_for,
        "required_agreement": 3,
        "reference_interval": "1h",
        "reference_confirms": reference_confirms,
        "quality_score": quality_score,
        "quality_label": quality_label,
        "quality_checks": quality_checks,
        "reason": decision_reason,
        "supporting_factors": [
            f'{item["interval"]}: {item["signal"]} ({item["signal_strength"]})'
            for item in results if item["signal"] == overall
        ],
        "conflicting_factors": [
            f'{item["interval"]}: {item["signal"]}'
            for item in results if item["signal"] != overall
        ],
        "risk_plan": reference["risk_plan"] if entry_confirmed else None,
        "levels": reference["levels"] if reference else None,
        "conditions": [
            "إعادة التقييم عند إغلاق شمعة جديدة.",
            "لا تعتمد الإشارة إذا أصبحت بيانات السوق غير متاحة أو متأخرة.",
            "تجنب الدخول إذا انعكس توافق الأطر الزمنية."
        ],
    }
    return {
        "symbol": symbol,
        "timeframes": results,
        "decision": decision,
        "overall_signal": overall,
        "agreement": votes_for,
        "total_timeframes": len(results),
        "votes": votes,
        "method": "Consensus of 15m, 1h, 4h and 1d technical signals; at least 3 matching signals required.",
    }


# Serve the built React website from the same Render service as the API.
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
