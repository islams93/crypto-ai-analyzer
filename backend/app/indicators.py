from math import sqrt


def ema(values, period):
    if len(values) < period:
        return [None] * len(values)
    alpha = 2 / (period + 1)
    out = [None] * (period - 1)
    current = sum(values[:period]) / period
    out.append(current)
    for value in values[period:]:
        current = alpha * value + (1 - alpha) * current
        out.append(current)
    return out


def sma(values, period):
    out = [None] * len(values)
    for i in range(period - 1, len(values)):
        out[i] = sum(values[i - period + 1:i + 1]) / period
    return out


def rsi(values, period=14):
    if len(values) <= period:
        return [None] * len(values)
    gains = [max(values[i] - values[i - 1], 0) for i in range(1, len(values))]
    losses = [max(values[i - 1] - values[i], 0) for i in range(1, len(values))]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    out = [None] * period
    out.append(100 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss))
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        out.append(100 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss))
    return out


def macd(values, fast=12, slow=26, signal_period=9):
    fast_line, slow_line = ema(values, fast), ema(values, slow)
    line = [None if a is None or b is None else a - b for a, b in zip(fast_line, slow_line)]
    valid = [v for v in line if v is not None]
    signal_valid = ema(valid, signal_period)
    signal = [None] * (len(line) - len(signal_valid)) + signal_valid
    hist = [None if a is None or b is None else a - b for a, b in zip(line, signal)]
    return line, signal, hist


def bollinger(values, period=20, multiplier=2):
    middle = sma(values, period)
    upper, lower = [], []
    for i, mid in enumerate(middle):
        if mid is None:
            upper.append(None)
            lower.append(None)
            continue
        window = values[i - period + 1:i + 1]
        deviation = sqrt(sum((v - mid) ** 2 for v in window) / period)
        upper.append(mid + multiplier * deviation)
        lower.append(mid - multiplier * deviation)
    return upper, middle, lower


def true_ranges(highs, lows, closes):
    return [high - low if i == 0 else max(
        high - low, abs(high - closes[i - 1]), abs(low - closes[i - 1])
    ) for i, (high, low) in enumerate(zip(highs, lows))]


def atr(highs, lows, closes, period=14):
    tr = true_ranges(highs, lows, closes)
    out = [None] * len(tr)
    if len(tr) < period:
        return out
    current = sum(tr[:period]) / period
    out[period - 1] = current
    for i in range(period, len(tr)):
        current = (current * (period - 1) + tr[i]) / period
        out[i] = current
    return out


def adx(highs, lows, closes, period=14):
    size = len(closes)
    result = [None] * size
    if size < period * 2:
        return result
    plus_dm, minus_dm, tr = [0.0], [0.0], [highs[0] - lows[0]]
    for i in range(1, size):
        up, down = highs[i] - highs[i - 1], lows[i - 1] - lows[i]
        plus_dm.append(up if up > down and up > 0 else 0.0)
        minus_dm.append(down if down > up and down > 0 else 0.0)
        tr.append(max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1])))
    smooth_tr, smooth_plus, smooth_minus = sum(tr[1:period + 1]), sum(plus_dm[1:period + 1]), sum(minus_dm[1:period + 1])
    dx_values = []
    for i in range(period, size):
        if i > period:
            smooth_tr -= smooth_tr / period
            smooth_tr += tr[i]
            smooth_plus = smooth_plus - smooth_plus / period + plus_dm[i]
            smooth_minus = smooth_minus - smooth_minus / period + minus_dm[i]
        pdi = 100 * smooth_plus / smooth_tr if smooth_tr else 0
        mdi = 100 * smooth_minus / smooth_tr if smooth_tr else 0
        denom = pdi + mdi
        dx_values.append(100 * abs(pdi - mdi) / denom if denom else 0)
    if len(dx_values) < period:
        return result
    current = sum(dx_values[:period]) / period
    result[period * 2 - 1] = current
    for j in range(period, len(dx_values)):
        current = (current * (period - 1) + dx_values[j]) / period
        result[period + j] = current
    return result


def stochastic(highs, lows, closes, period=14, smooth=3):
    raw = [None] * len(closes)
    for i in range(period - 1, len(closes)):
        highest, lowest = max(highs[i-period+1:i+1]), min(lows[i-period+1:i+1])
        raw[i] = 50.0 if highest == lowest else 100 * (closes[i] - lowest) / (highest - lowest)
    valid = [v for v in raw if v is not None]
    smoothed = sma(valid, smooth)
    signal = [None] * (len(raw) - len(smoothed)) + smoothed
    return raw, signal


def cci(highs, lows, closes, period=20):
    typical = [(h + l + c) / 3 for h, l, c in zip(highs, lows, closes)]
    means = sma(typical, period)
    out = [None] * len(closes)
    for i in range(period - 1, len(closes)):
        mean = means[i]
        window = typical[i-period+1:i+1]
        deviation = sum(abs(v - mean) for v in window) / period
        out[i] = (typical[i] - mean) / (0.015 * deviation) if deviation else 0.0
    return out


def obv(volumes, closes):
    if volumes is None or len(volumes) != len(closes):
        return [None] * len(closes)
    out = [0.0]
    for i in range(1, len(closes)):
        out.append(out[-1] + volumes[i] if closes[i] > closes[i-1] else out[-1] - volumes[i] if closes[i] < closes[i-1] else out[-1])
    return out


def _nearest_levels(highs, lows, price, lookback=100):
    recent_highs, recent_lows = highs[-lookback:], lows[-lookback:]
    resistance = [recent_highs[i] for i in range(1, len(recent_highs)-1) if recent_highs[i] >= recent_highs[i-1] and recent_highs[i] > recent_highs[i+1]]
    support = [recent_lows[i] for i in range(1, len(recent_lows)-1) if recent_lows[i] <= recent_lows[i-1] and recent_lows[i] < recent_lows[i+1]]
    below, above = [v for v in support if v < price], [v for v in resistance if v > price]
    return max(below) if below else min(recent_lows), min(above) if above else max(recent_highs)



def market_structure(highs, lows, closes, volumes=None, atr_value=None):
    """Describe confirmed swing structure and possible liquidity sweeps."""
    size = len(closes)
    start = max(0, size - 120)
    swing_highs, swing_lows = [], []
    for i in range(max(start + 2, 2), size - 2):
        if highs[i] >= max(highs[i-2:i]) and highs[i] > max(highs[i+1:i+3]):
            swing_highs.append({"index": i, "price": highs[i]})
        if lows[i] <= min(lows[i-2:i]) and lows[i] < min(lows[i+1:i+3]):
            swing_lows.append({"index": i, "price": lows[i]})
    last_highs, last_lows = swing_highs[-2:], swing_lows[-2:]
    structure = "غير واضح"
    if len(last_highs) == 2 and len(last_lows) == 2:
        higher_high = last_highs[-1]["price"] > last_highs[-2]["price"]
        higher_low = last_lows[-1]["price"] > last_lows[-2]["price"]
        lower_high = last_highs[-1]["price"] < last_highs[-2]["price"]
        lower_low = last_lows[-1]["price"] < last_lows[-2]["price"]
        structure = "صاعد (قمم وقيعان أعلى)" if higher_high and higher_low else "هابط (قمم وقيعان أدنى)" if lower_high and lower_low else "مختلط / انتقالي"
    price, last = closes[-1], size - 1
    prior_high = swing_highs[-1]["price"] if swing_highs else None
    prior_low = swing_lows[-1]["price"] if swing_lows else None
    sweep = "لا توجد إشارة سحب سيولة مؤكدة"
    if prior_high is not None and highs[-1] > prior_high and price < prior_high:
        sweep = "احتمال سحب سيولة أعلى (اختراق القمة ثم إغلاق أسفلها)"
    elif prior_low is not None and lows[-1] < prior_low and price > prior_low:
        sweep = "احتمال سحب سيولة أسفل (كسر القاع ثم إغلاق فوقه)"
    volume_ratio = None
    if volumes is not None and len(volumes) >= 21:
        avg = sum(volumes[-21:-1]) / 20
        volume_ratio = volumes[-1] / avg if avg else None
    breakout = "لا يوجد اختراق مؤكد"
    if prior_high is not None and price > prior_high and volume_ratio is not None and volume_ratio >= 1.2:
        breakout = "اختراق صاعد مدعوم بالحجم"
    elif prior_low is not None and price < prior_low and volume_ratio is not None and volume_ratio >= 1.2:
        breakout = "اختراق هابط مدعوم بالحجم"
    band = max((atr_value or price * 0.005) * 0.25, price * 0.0005)
    return {
        "trend": structure,
        "last_swing_high": prior_high,
        "last_swing_low": prior_low,
        "liquidity_event": sweep,
        "breakout_status": breakout,
        "resistance_zone": {"low": prior_high - band, "high": prior_high + band} if prior_high is not None else None,
        "support_zone": {"low": prior_low - band, "high": prior_low + band} if prior_low is not None else None,
        "note": "القمم والقيعان نقاط محورية مؤكدة بعد شمعتين؛ مناطق السيولة احتمالية وليست قياساً مباشراً لدفتر الأوامر."
    }

def analyze(highs, lows, closes, volumes=None):
    fast, medium, long = ema(closes, 20), ema(closes, 50), ema(closes, 200)
    rs = rsi(closes, 14)
    macd_line, macd_signal, macd_hist = macd(closes)
    bb_upper, bb_middle, bb_lower = bollinger(closes)
    atr_values, adx_values = atr(highs, lows, closes), adx(highs, lows, closes)
    stoch_k, stoch_d = stochastic(highs, lows, closes)
    cci_values = cci(highs, lows, closes)
    obv_values = obv(volumes, closes)
    i, price = len(closes) - 1, closes[-1]
    volume_ratio = None
    if volumes is not None and len(volumes) >= 21:
        baseline = sum(volumes[-21:-1]) / 20
        volume_ratio = volumes[-1] / baseline if baseline > 0 else None
    obv_trend = None
    if len(obv_values) >= 21 and obv_values[-1] is not None:
        obv_trend = "صاعد" if obv_values[-1] > obv_values[-21] else "هابط" if obv_values[-1] < obv_values[-21] else "محايد"
    vwap = None
    if volumes and sum(volumes[-20:]) > 0:
        vwap = sum(((highs[j] + lows[j] + closes[j]) / 3) * volumes[j] for j in range(len(closes)-20, len(closes))) / sum(volumes[-20:])
    current = {
        "volume_ratio": volume_ratio, "ema20": fast[i], "ema50": medium[i], "ema200": long[i],
        "rsi14": rs[i], "macd": macd_line[i], "macd_signal": macd_signal[i], "macd_histogram": macd_hist[i],
        "bollinger_upper": bb_upper[i], "bollinger_middle": bb_middle[i], "bollinger_lower": bb_lower[i],
        "atr14": atr_values[i], "adx14": adx_values[i], "stochastic_k": stoch_k[i], "stochastic_d": stoch_d[i],
        "cci20": cci_values[i], "obv_trend": obv_trend, "vwap20": vwap,
    }
    score, reasons = 0, []
    checks = []
    def add_check(label, value):
        nonlocal score
        if value > 0:
            score += 1
            reasons.append(label + " (إيجابي)")
        elif value < 0:
            score -= 1
            reasons.append(label + " (سلبي)")
        checks.append({"name": label, "direction": "LONG" if value > 0 else "SHORT" if value < 0 else "NEUTRAL"})
    if fast[i] is not None and medium[i] is not None:
        add_check("اتجاه EMA 20/50", 1 if fast[i] > medium[i] else -1 if fast[i] < medium[i] else 0)
    if long[i] is not None:
        add_check("الاتجاه طويل المدى EMA 200", 1 if price > long[i] else -1)
    if macd_hist[i] is not None:
        add_check("زخم MACD", 1 if macd_hist[i] > 0 else -1 if macd_hist[i] < 0 else 0)
    if rs[i] is not None:
        add_check("زخم RSI", 1 if 52 < rs[i] < 70 else -1 if 30 < rs[i] < 48 else 0)
        if rs[i] >= 70: reasons.append("RSI في منطقة تشبع شراء محتملة")
        elif rs[i] <= 30: reasons.append("RSI في منطقة تشبع بيع محتملة")
    if stoch_k[i] is not None and stoch_d[i] is not None:
        add_check("Stochastic", 1 if stoch_k[i] > stoch_d[i] and stoch_k[i] < 80 else -1 if stoch_k[i] < stoch_d[i] and stoch_k[i] > 20 else 0)
    if cci_values[i] is not None:
        add_check("CCI 20", 1 if cci_values[i] > 50 else -1 if cci_values[i] < -50 else 0)
    if obv_trend is not None:
        add_check("اتجاه تدفق الحجم OBV", 1 if obv_trend == "صاعد" else -1 if obv_trend == "هابط" else 0)
    if volume_ratio is not None:
        reasons.append("حجم التداول أعلى من متوسط 20 شمعة" if volume_ratio >= 1.2 else "حجم التداول دون متوسطه" if volume_ratio < 0.8 else "حجم التداول قريب من متوسطه")
    if adx_values[i] is not None:
        reasons.append("قوة الاتجاه مرتفعة (ADX)" if adx_values[i] >= 25 else "قوة الاتجاه متوسطة (ADX)" if adx_values[i] >= 20 else "السوق ضعيف الاتجاه أو عرضي (ADX)")
    signal = "LONG" if score >= 4 else "SHORT" if score <= -4 else "WAIT"
    support, resistance = _nearest_levels(highs, lows, price)
    volatility = atr_values[i]
    risk = None
    if volatility is not None and signal in ("LONG", "SHORT"):
        distance = 1.5 * volatility
        if signal == "LONG":
            risk = {"entry": price, "stop_loss": price-distance, "target_1": price+2*volatility, "target_2": price+3*volatility}
        else:
            risk = {"entry": price, "stop_loss": price+distance, "target_1": price-2*volatility, "target_2": price-3*volatility}
        risk.update({"risk_reward_1": round(2/1.5, 2), "risk_reward_2": 2.0, "stop_distance_percent": distance/price*100 if price else None, "atr_distance": distance})
    max_score = len(checks)
    structure = market_structure(highs, lows, closes, volumes, volatility)
    return {
        "signal": signal, "score": score, "max_score": max_score,
        "market_structure": structure,
        "signal_strength": "قوية" if abs(score) >= 5 and adx_values[i] is not None and adx_values[i] >= 25 else "متوسطة" if abs(score) >= 4 else "ضعيفة",
        "signal_strength_note": "قوة توافق المؤشرات وصف تحليلي وليست احتمال نجاح أو ضماناً للربح.",
        "indicators": current, "component_checks": checks,
        "levels": {"support": support, "resistance": resistance}, "risk_plan": risk, "reasons": reasons,
        "market_state": ("اتجاه قوي" if adx_values[i] >= 25 else "اتجاه متوسط" if adx_values[i] >= 20 else "اتجاه ضعيف أو عرضي") if adx_values[i] is not None else "بيانات ADX غير كافية",
        "volatility_percent": volatility/price*100 if volatility is not None and price else None,
    }
