from pathlib import Path
import asyncio
import time

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import httpx
from .indicators import analyze, ema, rsi

app = FastAPI(title="Crypto AI Analyzer API", version="0.2.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def ensure_utf8_json(request, call_next):
    response = await call_next(request)
    content_type = response.headers.get("content-type", "")
    if content_type.startswith("application/json") and "charset=" not in content_type.lower():
        response.headers["content-type"] = "application/json; charset=utf-8"
    return response


KLINE_URLS = [
    "https://data-api.binance.vision/api/v3/klines",
    "https://api.binance.com/api/v3/klines",
    "https://api1.binance.com/api/v3/klines",
    "https://api2.binance.com/api/v3/klines",
    "https://api3.binance.com/api/v3/klines",
]
INTERVALS = {"1m", "5m", "15m", "1h", "4h", "1d"}


def only_closed_candles(rows):
    now_ms = int(time.time() * 1000)
    return [row for row in rows if len(row) > 6 and int(row[6]) < now_ms]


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
            else:
                last_error = f"Unexpected response from {url}"
        except (httpx.HTTPError, ValueError) as exc:
            last_error = f"{url}: {type(exc).__name__}"
    raise HTTPException(502, f"Market data unavailable ({last_error})")


def analyze_rows(rows):
    closes = [float(row[4]) for row in rows]
    highs = [float(row[2]) for row in rows]
    lows = [float(row[3]) for row in rows]
    volumes = [float(row[5]) for row in rows]
    return closes, analyze(highs, lows, closes, volumes)


@app.get("/health")
def health():
    return {"status": "ok", "version": app.version}


@app.get("/api/market")
async def market(
    symbol: str = Query("BTCUSDT", pattern=r"^[A-Z0-9]{5,20}$"),
    interval: str = "1h",
    limit: int = Query(300, ge=50, le=500),
):
    if interval not in INTERVALS:
        raise HTTPException(400, "Unsupported interval")
    async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0),
                                 headers={"User-Agent": "CryptoAIAnalyzer/0.2"},
                                 follow_redirects=True) as client:
        rows = await fetch_klines(client, symbol, interval, limit)
    try:
        closes, result = analyze_rows(rows)
        fast, slow, rs = ema(closes, 12), ema(closes, 26), rsi(closes)
    except (IndexError, TypeError, ValueError) as exc:
        raise HTTPException(502, "Invalid candle data received from market provider") from exc
    return {
        "symbol": symbol, "interval": interval, "price": closes[-1],
        "rsi14": rs[-1], "ema12": fast[-1], "ema26": slow[-1],
        "signal": result["signal"], "analysis": result,
        "candles": [{"time": row[0], "open": float(row[1]), "high": float(row[2]),
                     "low": float(row[3]), "close": float(row[4]), "volume": float(row[5])}
                    for row in rows],
        "last_closed_candle_time": rows[-1][6],
        "data_source": "Binance public market data",
        "disclaimer": "Experimental technical analysis only; not financial advice.",
    }


@app.get("/api/multi-timeframe")
async def multi_timeframe(symbol: str = Query("BTCUSDT", pattern=r"^[A-Z0-9]{5,20}$")):
    timeframes = ["15m", "1h", "4h", "1d"]
    async with httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=10.0),
                                 headers={"User-Agent": "CryptoAIAnalyzer/0.2"},
                                 follow_redirects=True) as client:
        candle_sets = await asyncio.gather(
            *(fetch_klines(client, symbol, timeframe, 300) for timeframe in timeframes)
        )

    results = []
    for timeframe, rows in zip(timeframes, candle_sets):
        closes, result = analyze_rows(rows)
        ind = result["indicators"]
        results.append({
            "interval": timeframe, "price": closes[-1], "signal": result["signal"],
            "score": result["score"], "max_score": result["max_score"],
            "market_state": result["market_state"], "rsi14": ind["rsi14"],
            "adx14": ind["adx14"], "signal_strength": result["signal_strength"],
            "volume_ratio": ind["volume_ratio"], "macd_histogram": ind["macd_histogram"],
            "ema20": ind["ema20"], "ema50": ind["ema50"], "ema200": ind["ema200"],
            "stochastic_k": ind["stochastic_k"], "cci20": ind["cci20"],
            "obv_trend": ind["obv_trend"], "vwap20": ind["vwap20"],
            "reasons": result["reasons"], "component_checks": result["component_checks"],
            "risk_plan": result["risk_plan"], "levels": result["levels"],
            "volatility_percent": result["volatility_percent"],
            "last_closed_candle_time": rows[-1][6],
        })

    votes = {"LONG": 0, "SHORT": 0, "WAIT": 0}
    for item in results:
        votes[item["signal"]] += 1
    directional = max(votes["LONG"], votes["SHORT"])
    consensus = "LONG" if votes["LONG"] >= 3 else "SHORT" if votes["SHORT"] >= 3 else "WAIT"
    reference = next(item for item in results if item["interval"] == "1h")
    reference_confirms = consensus in ("LONG", "SHORT") and reference["signal"] == consensus

    quality_checks = []
    quality_score = None
    quality_label = "لا توجد فرصة اتجاهية لتقييمها"
    if consensus in ("LONG", "SHORT"):
        four_hour = next(item for item in results if item["interval"] == "4h")
        quality_checks = [
            {"name": "تأكيد إطار الساعة", "passed": reference["signal"] == consensus},
            {"name": "تأكيد إطار 4 ساعات", "passed": four_hour["signal"] == consensus},
            {"name": "قوة الاتجاه ADX أكبر من 20", "passed": reference["adx14"] is not None and reference["adx14"] >= 20},
            {"name": "تأكيد حجم التداول أكبر من 1.2", "passed": reference["volume_ratio"] is not None and reference["volume_ratio"] >= 1.2},
            {"name": "توافق RSI مع الاتجاه", "passed": reference["rsi14"] is not None and (reference["rsi14"] > 50 if consensus == "LONG" else reference["rsi14"] < 50)},
        ]
        quality_score = sum(1 for check in quality_checks if check["passed"])
        quality_label = "قوية" if quality_score >= 4 else "متوسطة" if quality_score >= 3 else "ضعيفة"

    quality_confirms = quality_score is not None and quality_score >= 3
    entry_confirmed = reference_confirms and quality_confirms
    if consensus == "WAIT":
        decision_reason = (
            "لا يوجد اتجاه صاعد أو هابط مؤيد بثلاثة أطر؛ السوق متردد، والقرار هو الانتظار."
            if directional < 3 else "لم تكتمل شروط تأكيد الدخول؛ القرار هو الانتظار."
        )
    elif not reference_confirms:
        decision_reason = "الأغلبية تشير إلى اتجاه، لكن إطار الساعة لا يؤكده؛ لا دخول قبل التأكيد."
    elif not quality_confirms:
        decision_reason = "الاتجاه متوافق، لكن جودة فرصة الدخول أقل من 3/5؛ لا دخول حالياً."
    else:
        decision_reason = f"اتفق {votes[consensus]} من 4 أطر، وأكدت الساعة الاتجاه واجتازت الجودة الحد الأدنى."

    decision = {
        "action": consensus if entry_confirmed else "WAIT",
        "entry_eligible": entry_confirmed,
        "entry_quality_confirms": quality_confirms,
        "consensus": consensus,
        "agreement": votes[consensus],
        "directional_agreement": directional,
        "required_agreement": 3,
        "reference_interval": "1h",
        "reference_confirms": reference_confirms,
        "quality_score": quality_score,
        "quality_max_score": 5 if quality_score is not None else None,
        "quality_label": quality_label,
        "quality_checks": quality_checks,
        "reason": decision_reason,
        "supporting_factors": [f'{x["interval"]}: {x["signal"]} ({x["score"]}/{x["max_score"]})'
                               for x in results if x["signal"] == consensus and consensus != "WAIT"],
        "conflicting_factors": [f'{x["interval"]}: {x["signal"]} ({x["score"]}/{x["max_score"]})'
                                for x in results if x["signal"] != consensus or consensus == "WAIT"],
        "risk_plan": reference["risk_plan"] if entry_confirmed else None,
        "levels": reference["levels"],
        "conditions": [
            "يُعاد التقييم بعد إغلاق شمعة جديدة، وليس أثناء تكوّنها.",
            "تُحجب الإشارة عند نقص بيانات السوق أو تعارض الأطر.",
            "خطة المخاطر حسابية وتعتمد على ATR؛ راجع السيولة والرسوم والانزلاق السعري.",
            "لا تعتبر درجة التوافق احتمالاً إحصائياً للربح."
        ],
    }
    return {
        "symbol": symbol, "timeframes": results, "decision": decision,
        "overall_signal": consensus, "agreement": votes[consensus],
        "total_timeframes": len(results), "votes": votes,
        "method": "Seven-factor technical scoring per timeframe; 3-of-4 directional consensus, 1h confirmation and minimum 3/5 entry-quality checks.",
        "generated_at": int(time.time() * 1000),
        "disclaimer": "Analysis only. No trade execution and no guaranteed results.",
    }


FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
