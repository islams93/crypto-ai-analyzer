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
            "market_structure": result["market_structure"],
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


@app.get("/api/backtest")
async def backtest(
    symbol: str = Query("BTCUSDT", pattern=r"^[A-Z0-9]{5,20}$"),
    interval: str = "1h",
    limit: int = Query(500, ge=300, le=500),
    fee_percent: float = Query(0.1, ge=0, le=1),
):
    """Simple, conservative historical simulation; not a guarantee of future performance."""
    if interval not in INTERVALS:
        raise HTTPException(400, "Unsupported interval")
    async with httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=10.0),
                                 headers={"User-Agent": "CryptoAIAnalyzer/0.3"},
                                 follow_redirects=True) as client:
        rows = await fetch_klines(client, symbol, interval, limit)

    trades = []
    equity = 1.0
    peak = 1.0
    max_drawdown = 0.0
    gross_profit = 0.0
    gross_loss = 0.0
    wins = 0
    losses = 0
    i = 220
    fee = fee_percent / 100
    while i < len(rows) - 2:
        history = rows[:i + 1]
        closes, result = analyze_rows(history)
        direction = result["signal"]
        atr_value = result["indicators"]["atr14"]
        if direction not in ("LONG", "SHORT") or atr_value is None or abs(result["score"]) < 5:
            i += 1
            continue

        entry_index = i + 1
        entry = float(rows[entry_index][1])
        distance = 1.5 * atr_value
        target_distance = 2.0 * atr_value
        if direction == "LONG":
            stop = entry - distance
            target = entry + target_distance
        else:
            stop = entry + distance
            target = entry - target_distance

        exit_index = min(entry_index + 20, len(rows) - 1)
        exit_price = float(rows[exit_index][4])
        exit_reason = "انتهاء مدة الاحتفاظ"
        for j in range(entry_index, exit_index + 1):
            high, low = float(rows[j][2]), float(rows[j][3])
            if direction == "LONG":
                stop_hit, target_hit = low <= stop, high >= target
            else:
                stop_hit, target_hit = high >= stop, low <= target
            if stop_hit:
                exit_price, exit_index, exit_reason = stop, j, "وقف الخسارة"
                break
            if target_hit:
                exit_price, exit_index, exit_reason = target, j, "الهدف (2 ATR)"
                break

        gross = (exit_price - entry) / entry if direction == "LONG" else (entry - exit_price) / entry
        net = gross - (2 * fee)
        equity *= (1 + net)
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, (peak - equity) / peak)
        if net > 0:
            wins += 1
            gross_profit += net
        else:
            losses += 1
            gross_loss += abs(net)
        trades.append({
            "direction": direction, "entry_time": int(rows[entry_index][0]),
            "exit_time": int(rows[exit_index][0]), "entry": round(entry, 8),
            "exit": round(exit_price, 8), "net_return_percent": round(net * 100, 4),
            "exit_reason": exit_reason, "score": result["score"],
            "max_score": result["max_score"]
        })
        i = exit_index + 1

    count = len(trades)
    average = sum(t["net_return_percent"] for t in trades) / count if count else 0
    return {
        "symbol": symbol, "interval": interval, "candles_tested": len(rows),
        "trades_count": count, "wins": wins, "losses": losses,
        "win_rate_percent": round(wins / count * 100, 2) if count else None,
        "net_return_percent": round((equity - 1) * 100, 2),
        "average_trade_percent": round(average, 4),
        "profit_factor": round(gross_profit / gross_loss, 3) if gross_loss else (None if not gross_profit else "infinite"),
        "max_drawdown_percent": round(max_drawdown * 100, 2),
        "assumptions": {
            "entry": "next candle open after a closed-candle signal",
            "stop": "1.5 x ATR(14)", "target": "2.0 x ATR(14)",
            "max_holding_candles": 20, "fee_percent_each_side": fee_percent,
            "same_candle_rule": "stop loss is assumed first if stop and target are both touched",
            "slippage": "not included; real results may be worse"
        },
        "recent_trades": trades[-30:],
        "warning": "Historical simulation only. It is not an independently validated strategy or a prediction of future returns."
    }


@app.get("/api/backtest/multi-timeframe")
async def multi_timeframe_backtest(
    symbol: str = Query("BTCUSDT", pattern=r"^[A-Z0-9]{5,20}$"),
    limit: int = Query(1000, ge=500, le=1000),
    fee_percent_each_side: float = Query(0.1, ge=0, le=1),
    slippage_percent_each_side: float = Query(0.05, ge=0, le=1),
):
    """Walk-forward simulation of the live 3-of-4 timeframe decision rules.
    Signals use only candles closed by the 15m decision candle; entry is next 15m open.
    """
    timeframes = ["15m", "1h", "4h", "1d"]
    async with httpx.AsyncClient(timeout=httpx.Timeout(40.0, connect=10.0),
                                 headers={"User-Agent": "CryptoAIAnalyzer/0.4"},
                                 follow_redirects=True) as client:
        candle_sets = await asyncio.gather(
            *(fetch_klines(client, symbol, timeframe, limit) for timeframe in timeframes)
        )

    base_rows = candle_sets[0]
    # Precompute closed-candle prefixes by timestamp; higher-timeframe bars are never
    # allowed into a decision before their close time.
    indices = [0, 0, 0, 0]
    trades = []
    equity = peak = 1.0
    max_drawdown = gross_profit = gross_loss = 0.0
    wins = losses = 0
    skipped = {"insufficient_history": 0, "no_consensus": 0, "quality_filter": 0}
    i = 220
    fee_and_slippage = (fee_percent_each_side + slippage_percent_each_side) / 100.0

    while i < len(base_rows) - 21:
        decision_close_time = int(base_rows[i][6])
        analyses = []
        enough = True
        for tf_index, rows in enumerate(candle_sets):
            while indices[tf_index] < len(rows) and int(rows[indices[tf_index]][6]) <= decision_close_time:
                indices[tf_index] += 1
            count = indices[tf_index]
            if count < 220:
                enough = False
                break
            _, result = analyze_rows(rows[:count])
            analyses.append(result)
        if not enough:
            skipped["insufficient_history"] += 1
            i += 1
            continue

        votes = {"LONG": 0, "SHORT": 0, "WAIT": 0}
        for result in analyses:
            votes[result["signal"]] += 1
        consensus = "LONG" if votes["LONG"] >= 3 else "SHORT" if votes["SHORT"] >= 3 else "WAIT"
        if consensus == "WAIT":
            skipped["no_consensus"] += 1
            i += 1
            continue

        reference = analyses[1]  # 1h
        four_hour = analyses[2]
        ref_ind = reference["indicators"]
        checks = [
            reference["signal"] == consensus,
            four_hour["signal"] == consensus,
            ref_ind["adx14"] is not None and ref_ind["adx14"] >= 20,
            ref_ind["volume_ratio"] is not None and ref_ind["volume_ratio"] >= 1.2,
            ref_ind["rsi14"] is not None and (
                ref_ind["rsi14"] > 50 if consensus == "LONG" else ref_ind["rsi14"] < 50
            ),
        ]
        if reference["signal"] != consensus or sum(checks) < 3:
            skipped["quality_filter"] += 1
            i += 1
            continue

        atr_value = ref_ind["atr14"]
        if atr_value is None or atr_value <= 0:
            skipped["quality_filter"] += 1
            i += 1
            continue

        entry_index = i + 1
        entry = float(base_rows[entry_index][1])
        stop_distance = 1.5 * atr_value
        target_distance = 2.0 * atr_value
        if consensus == "LONG":
            stop, target = entry - stop_distance, entry + target_distance
        else:
            stop, target = entry + stop_distance, entry - target_distance

        exit_index = min(entry_index + 20, len(base_rows) - 1)
        exit_price = float(base_rows[exit_index][4])
        exit_reason = "انتهاء مدة الاحتفاظ"
        for j in range(entry_index, exit_index + 1):
            high, low = float(base_rows[j][2]), float(base_rows[j][3])
            if consensus == "LONG":
                stop_hit, target_hit = low <= stop, high >= target
            else:
                stop_hit, target_hit = high >= stop, low <= target
            if stop_hit:
                exit_price, exit_index, exit_reason = stop, j, "وقف الخسارة"
                break
            if target_hit:
                exit_price, exit_index, exit_reason = target, j, "الهدف"
                break

        gross = ((exit_price - entry) / entry if consensus == "LONG"
                 else (entry - exit_price) / entry)
        net = gross - 2 * fee_and_slippage
        equity *= (1 + net)
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, (peak - equity) / peak)
        if net > 0:
            wins += 1
            gross_profit += net
        else:
            losses += 1
            gross_loss += abs(net)
        trades.append({
            "direction": consensus,
            "entry_time": int(base_rows[entry_index][0]),
            "exit_time": int(base_rows[exit_index][0]),
            "entry": round(entry, 8), "exit": round(exit_price, 8),
            "net_return_percent": round(net * 100, 4),
            "exit_reason": exit_reason,
            "votes": votes.copy(),
            "quality_score": sum(checks), "quality_max_score": 5,
        })
        i = exit_index + 1

    count = len(trades)
    average = sum(t["net_return_percent"] for t in trades) / count if count else 0.0
    return {
        "symbol": symbol, "entry_timeframe": "15m",
        "decision_timeframes": timeframes,
        "candles_tested_15m": len(base_rows),
        "trades_count": count, "wins": wins, "losses": losses,
        "win_rate_percent": round(wins / count * 100, 2) if count else None,
        "net_return_percent": round((equity - 1) * 100, 2),
        "average_trade_percent": round(average, 4),
        "profit_factor": round(gross_profit / gross_loss, 3) if gross_loss else (None if not gross_profit else "infinite"),
        "max_drawdown_percent": round(max_drawdown * 100, 2),
        "skipped_decisions": skipped,
        "assumptions": {
            "entry": "next 15m candle open after the 15m signal candle closes",
            "consensus": "at least 3 of 4 timeframes agree",
            "entry_quality": "1h confirmation plus at least 3 of 5 live quality checks",
            "stop": "1.5 x 1h ATR(14)",
            "target": "2.0 x 1h ATR(14)",
            "max_holding_15m_candles": 20,
            "fee_percent_each_side": fee_percent_each_side,
            "slippage_percent_each_side": slippage_percent_each_side,
            "same_candle_rule": "stop loss assumed first if stop and target are both touched",
            "no_lookahead": "each timeframe uses only candles whose close time is at or before the 15m decision candle close",
        },
        "recent_trades": trades[-30:],
        "warning": "Walk-forward historical simulation of the current rule set; not independently validated and not a prediction of future returns."
    }


FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
