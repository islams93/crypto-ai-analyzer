import React, { useCallback, useEffect, useState } from 'react';

const API = import.meta.env.VITE_API_URL || '';
const SYMBOLS = ['BTCUSDT', 'ETHUSDT', 'BNBUSDT', 'SOLUSDT', 'XRPUSDT'];
const INTERVALS = ['1m', '5m', '15m', '1h', '4h', '1d'];
const number = (value, digits = 2) => value == null ? '—' : new Intl.NumberFormat('en-US', { maximumFractionDigits: digits }).format(value);
const money = value => value == null ? '—' : '$' + number(value);

function PriceChart({ candles = [] }) {
  const values = candles.slice(-48).map(c => c.close);
  if (values.length < 2) return <div className="chart-empty">لا توجد بيانات كافية للرسم</div>;
  const min = Math.min(...values), max = Math.max(...values), spread = max - min || 1;
  const points = values.map((v, i) => `${(i / (values.length - 1)) * 1000},${180 - ((v - min) / spread) * 155}`).join(' ');
  const rising = values.at(-1) >= values[0];
  return <div className="chart-wrap"><svg viewBox="0 0 1000 200" preserveAspectRatio="none" role="img" aria-label="مخطط حركة السعر">
    <defs><linearGradient id="chartFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor={rising ? '#28c997' : '#f16d78'} stopOpacity=".28"/><stop offset="100%" stopColor={rising ? '#28c997' : '#f16d78'} stopOpacity="0"/></linearGradient></defs>
    {[45, 90, 135, 180].map(y => <line key={y} x1="0" x2="1000" y1={y} y2={y} stroke="#26354b" strokeDasharray="5 8" />)}
    <polygon points={`0,200 ${points} 1000,200`} fill="url(#chartFill)"/>
    <polyline points={points} fill="none" stroke={rising ? '#28c997' : '#f16d78'} strokeWidth="4" strokeLinejoin="round" strokeLinecap="round"/>
  </svg><div className="chart-labels"><span>الأقدم</span><span>آخر 48 شمعة</span><span>الأحدث</span></div></div>;
}

export default function App() {
  const [symbol, setSymbol] = useState('BTCUSDT');
  const [interval, setInterval] = useState('1h');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [updated, setUpdated] = useState(null);
  const [multiTimeframe, setMultiTimeframe] = useState(null);
  const [backtest, setBacktest] = useState(null);
  const [multiBacktest, setMultiBacktest] = useState(null);

  const load = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const response = await fetch(`${API}/api/market?symbol=${symbol}&interval=${interval}&limit=200`);
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(body.detail || 'تعذر جلب بيانات السوق. حاول مرة أخرى.');
      }
      const result = await response.json();
      setData(result); setUpdated(new Date());
      try {
        const mtfResponse = await fetch(`${API}/api/multi-timeframe?symbol=${symbol}`);
        setMultiTimeframe(mtfResponse.ok ? await mtfResponse.json() : null);
        const btResponse = await fetch(`${API}/api/backtest?symbol=${symbol}&interval=${interval}&limit=500&fee_percent=0.1`);
        setBacktest(btResponse.ok ? await btResponse.json() : null);
        const mtfBtResponse = await fetch(`${API}/api/backtest/multi-timeframe?symbol=${symbol}&limit=1000&fee_percent_each_side=0.1&slippage_percent_each_side=0.05`);
        setMultiBacktest(mtfBtResponse.ok ? await mtfBtResponse.json() : null);
      } catch { setMultiTimeframe(null); setBacktest(null); setMultiBacktest(null); }
    } catch (e) {
      setError(e.message || 'تعذر الاتصال بالخادم');
    } finally { setLoading(false); }
  }, [symbol, interval]);

  useEffect(() => { load(); }, [load]);

  const signal = data?.signal || 'WAIT';
  const analysis = data?.analysis || {};
  const indicators = analysis.indicators || {};
  const latest = data?.candles?.at(-1);
  const previous = data?.candles?.at(-2);
  const change = latest && previous ? latest.close - previous.close : null;
  const changePct = change != null && previous.close ? change / previous.close * 100 : null;

  return <main className="shell">
    <header className="topbar">
      <div className="brand-mark">C<span>AI</span></div>
      <div className="brand-copy"><h1>Crypto AI Analyzer</h1><p>منصة تحليل الأسواق الرقمية</p></div>
      <div className="connection"><i/> اتصال الخادم</div>
    </header>

    <section className="intro">
      <div><span className="eyebrow">MARKET INTELLIGENCE</span><h2>افهم حركة السوق بوضوح</h2><p>بيانات مباشرة ومؤشرات فنية تساعدك على قراءة السوق.</p></div>
      <div className="intro-chip"><span>●</span> تحليل تجريبي</div>
    </section>

    <section className="toolbar">
      <label>الأصل الرقمي<select value={symbol} onChange={e => setSymbol(e.target.value)}>{SYMBOLS.map(s => <option key={s}>{s}</option>)}</select></label>
      <label>الإطار الزمني<select value={interval} onChange={e => setInterval(e.target.value)}>{INTERVALS.map(t => <option key={t}>{t}</option>)}</select></label>
      <button className="refresh" onClick={load} disabled={loading}>{loading ? 'جار التحديث…' : '↻ تحديث البيانات'}</button>
    </section>

    {error && <div className="error-box"><b>تعذر تحميل البيانات</b><span>{error}</span><button onClick={load}>إعادة المحاولة</button></div>}
    {!data && !error && <div className="loading-box">جار الاتصال بمصدر بيانات السوق…</div>}

    {data && <>
      <section className="overview">
        <div className="asset-title"><div className="coin-icon">{symbol.startsWith('BTC') ? '₿' : symbol.slice(0,1)}</div><div><b>{data.symbol}</b><small>السعر مقابل USDT</small></div></div>
        <div className="main-price"><strong>{money(data.price)}</strong><span className={change >= 0 ? 'positive' : 'negative'}>{change == null ? '—' : `${change >= 0 ? '+' : ''}${number(change)} (${number(changePct, 2)}%)`} <small>آخر شمعة</small></span></div>
        <div className="signal-card"><small>الإشارة الفنية</small><b className={signal.toLowerCase()}>{signal}</b><span>تحليل متعدد المؤشرات</span></div>
      </section>

      <section className="panel chart-panel">
        <div className="panel-heading"><div><h3>مخطط السعر</h3><p>حركة آخر 48 شمعة · {interval}</p></div><span className="live-pill"><i/> LIVE DATA</span></div>
        <PriceChart candles={data.candles}/>
        <div className="chart-foot"><span>أعلى سعر بالبيانات: <b>{money(Math.max(...data.candles.slice(-48).map(c => c.high)))}</b></span><span>أدنى سعر: <b>{money(Math.min(...data.candles.slice(-48).map(c => c.low)))}</b></span></div>
      </section>

      <div className="section-title"><h3>التحليل الفني المتقدم</h3><span>Technical analysis</span></div>
      <section className="metrics">
        <article><small>RSI · 14</small><b>{number(indicators.rsi14 ?? data.rsi14)}</b><span>{indicators.rsi14 >= 70 ? 'تشبع شراء محتمل' : indicators.rsi14 <= 30 ? 'تشبع بيع محتمل' : 'مؤشر الزخم'}</span><div className="meter"><i style={{width: `${Math.max(0, Math.min(100, indicators.rsi14 ?? data.rsi14 ?? 0))}%`}}/></div></article>
        <article><small>EMA · 20</small><b>{money(indicators.ema20)}</b><span>متوسط قصير المدى</span></article>
        <article><small>EMA · 50</small><b>{money(indicators.ema50)}</b><span>متوسط متوسط المدى</span></article>
        <article><small>EMA · 200</small><b>{money(indicators.ema200)}</b><span>الاتجاه طويل المدى</span></article>
        <article><small>MACD Histogram</small><b>{number(indicators.macd_histogram, 5)}</b><span>زخم الاتجاه</span></article>
        <article><small>ADX · 14</small><b>{number(indicators.adx14)}</b><span>قوة الاتجاه</span></article>
        <article><small>ATR · 14</small><b>{money(indicators.atr14)}</b><span>مقياس التذبذب</span></article>
        <article><small>Bollinger Bands</small><b>{money(indicators.bollinger_upper)} / {money(indicators.bollinger_lower)}</b><span>النطاق العلوي والسفلي</span></article>
        <article><small>حجم التداول</small><b>{number(latest?.volume, 4)}</b><span>حجم آخر شمعة</span></article>
        <article><small>Volume Ratio</small><b>{indicators.volume_ratio == null ? "—" : number(indicators.volume_ratio, 2) + "x"}</b><span>مقارنة بمتوسط 20 شمعة</span></article>
        <article><small>Stochastic K / D</small><b>{number(indicators.stochastic_k)} / {number(indicators.stochastic_d)}</b><span>زخم قصير المدى</span></article>
        <article><small>CCI · 20</small><b>{number(indicators.cci20)}</b><span>قياس انحراف السعر عن متوسطه</span></article>
        <article><small>VWAP · 20</small><b>{money(indicators.vwap20)}</b><span>متوسط السعر المرجح بالحجم</span></article>
        <article><small>OBV Flow</small><b>{indicators.obv_trend || "—"}</b><span>اتجاه تدفق الحجم</span></article>
      </section>

      <section className="panel analysis-panel">
        <div className="panel-heading"><div><h3>نتيجة التحليل وأسبابه</h3><p>تجميع عدة مؤشرات فنية لتقليل الاعتماد على إشارة واحدة</p></div><span className={`score-pill ${signal.toLowerCase()}`}>{analysis.score ?? 0} / {analysis.max_score ?? 7}</span></div>
        <div className="analysis-summary"><b className={signal.toLowerCase()}>{signal}</b><span>{analysis.market_state || '—'}</span><span>قوة توافق المؤشرات: {analysis.signal_strength || '—'}</span></div>
        <ul className="reason-list">{(analysis.reasons || []).map((reason, index) => <li key={index}>{reason}</li>)}</ul>
        <div className="component-checks"><h4>تفصيل مساهمة المؤشرات</h4><div className="component-grid">{(analysis.component_checks || []).map((item,i)=><div key={i}><span>{item.name}</span><b className={item.direction === "LONG" ? "positive" : item.direction === "SHORT" ? "negative" : "wait"}>{item.direction === "LONG" ? "إيجابي" : item.direction === "SHORT" ? "سلبي" : "محايد"}</b></div>)}</div></div>
        <div className="levels-grid">
          <div><small>الدعم التقريبي</small><b>{money(analysis.levels?.support)}</b></div>
          <div><small>المقاومة التقريبية</small><b>{money(analysis.levels?.resistance)}</b></div>
          <div><small>التذبذب %</small><b>{number(analysis.volatility_percent, 2)}%</b></div>
        </div>
        {analysis.risk_plan && <div className="risk-grid">
          <div><small>سعر مرجعي للدخول</small><b>{money(analysis.risk_plan.entry)}</b></div>
          <div><small>وقف خسارة حسابي</small><b>{money(analysis.risk_plan.stop_loss)}</b></div>
          <div><small>الهدف الأول</small><b>{money(analysis.risk_plan.target_1)}</b></div>
          <div><small>الهدف الثاني</small><b>{money(analysis.risk_plan.target_2)}</b></div>
          <div><small>العائد إلى المخاطرة · الهدف 1</small><b>1 : {number(analysis.risk_plan.risk_reward_1)}</b></div>
          <div><small>العائد إلى المخاطرة · الهدف 2</small><b>1 : {number(analysis.risk_plan.risk_reward_2)}</b></div>
          <div><small>مسافة وقف الخسارة</small><b>{number(analysis.risk_plan.stop_distance_percent)}%</b></div>
        </div>}
        <p className="analysis-note">{analysis.signal_strength_note || "قوة الإشارة وصف لتوافق المؤشرات وليست احتمال نجاح."} المستويات وخطة المخاطر تقديرات حسابية مبنية على ATR والبيانات السابقة، وليست أوامر تداول أو توصية مضمونة.</p>
      </section>

      <section className="panel analysis-panel">
        <div className="panel-heading"><div><h3>توافق الأطر الزمنية</h3><p>مقارنة الإشارات عبر 15 دقيقة وساعة و4 ساعات ويوم</p></div><span className={`score-pill ${(multiTimeframe?.overall_signal || 'WAIT').toLowerCase()}`}>{multiTimeframe?.overall_signal || '—'}</span></div>
        {multiTimeframe ? <>
          <div className="levels-grid">
            {multiTimeframe.timeframes.map(item => <div key={item.interval}><small>{item.interval}</small><b className={item.signal.toLowerCase()}>{item.signal}</b><span>قوة: {item.signal_strength || "—"}</span><span>النقاط {item.score}/{item.max_score} · RSI {number(item.rsi14)} · ADX {number(item.adx14)}</span><span>MACD {number(item.macd_histogram, 4)} · CCI {number(item.cci20)}</span><span>OBV: {item.obv_trend || "—"}</span></div>)}
          </div>
          <p className="analysis-note">الإشارة الموحدة تتطلب اتفاق 3 أطر زمنية على الأقل. حالياً: {multiTimeframe.votes.LONG} صعود، {multiTimeframe.votes.SHORT} هبوط، {multiTimeframe.votes.WAIT} انتظار.</p>
        </> : <p className="analysis-note">جارٍ تحميل مقارنة الأطر الزمنية أو أن البيانات غير متاحة مؤقتاً.</p>}
      </section>

      <section className="panel analysis-panel decision-panel">
        <div className="panel-heading">
          <div><h3>مركز القرار الذكي</h3><p>قرار آلي مبني على توافق الأطر الزمنية وتأكيد الساعة وجودة الفرصة</p></div>
          <span className={`score-pill ${(multiTimeframe?.decision?.action || 'WAIT').toLowerCase()}`}>{multiTimeframe?.decision?.action || 'WAIT'}</span>
        </div>
        {multiTimeframe?.decision ? <>
          <div className="analysis-summary">
            <b className={(multiTimeframe.decision.action || 'WAIT').toLowerCase()}>{multiTimeframe.decision.action}</b>
            <span>{multiTimeframe.decision.reason}</span>
          </div>
          <div className="levels-grid">
            <div><small>الاتفاق الاتجاهي</small><b>{multiTimeframe.decision.directional_agreement ?? multiTimeframe.decision.agreement} / 4</b></div>
            <div><small>شرط توافق الأطر</small><b>3 / 4 على الأقل</b></div>
            <div><small>تأكيد إطار الساعة</small><b>{multiTimeframe.decision.reference_confirms ? 'مؤكد' : 'غير مؤكد'}</b></div>
            <div><small>تأكيد جودة الدخول</small><b>{multiTimeframe.decision.entry_quality_confirms ? 'متحقق' : 'غير متحقق'}</b></div>
          </div>
          <section className="quality-panel">
            <h4>تقييم جودة فرصة الدخول</h4>
            {multiTimeframe.decision.quality_score == null ? <p className="analysis-note">لا يوجد توافق اتجاهي LONG أو SHORT حالياً؛ لذلك لا نحسب درجة جودة دخول.</p> : <>
              <div className="analysis-summary"><b>{multiTimeframe.decision.quality_score} / {multiTimeframe.decision.quality_max_score || 5}</b><span>{multiTimeframe.decision.quality_label}</span></div>
              <ul className="reason-list">{multiTimeframe.decision.quality_checks?.map((check,i)=><li key={i}>{check.passed ? '✓' : '—'} {check.name}: {check.passed ? 'متحقق' : 'غير متحقق'}</li>)}</ul>
            </>}
            <p className="analysis-note">يشترط المحرك درجة جودة لا تقل عن 3 من 5 مع تأكيد إطار الساعة قبل اعتماد LONG أو SHORT. التقييم تجريبي وليس احتمال نجاح أو ضماناً للربح.</p>
          </section>
          <div className="decision-columns">
            <div><h4>العوامل المؤيدة</h4><ul className="reason-list">{multiTimeframe.decision.supporting_factors?.length ? multiTimeframe.decision.supporting_factors.map((v,i)=><li key={i}>{v}</li>) : <li>لا يوجد اتجاه يحظى بتأييد كافٍ.</li>}</ul></div>
            <div><h4>العوامل المتعارضة</h4><ul className="reason-list">{multiTimeframe.decision.conflicting_factors?.length ? multiTimeframe.decision.conflicting_factors.map((v,i)=><li key={i}>{v}</li>) : <li>لا يوجد تعارض بين الأطر.</li>}</ul></div>
          </div>
          {multiTimeframe.decision.risk_plan && <div className="risk-grid">
            <div><small>سعر مرجعي للدخول · 1h</small><b>{money(multiTimeframe.decision.risk_plan.entry)}</b></div>
            <div><small>وقف الخسارة الحسابي</small><b>{money(multiTimeframe.decision.risk_plan.stop_loss)}</b></div>
            <div><small>الهدف الأول</small><b>{money(multiTimeframe.decision.risk_plan.target_1)}</b></div>
            <div><small>الهدف الثاني</small><b>{money(multiTimeframe.decision.risk_plan.target_2)}</b></div>
          </div>}
          <ul className="reason-list">{multiTimeframe.decision.conditions?.map((v,i)=><li key={i}>{v}</li>)}</ul>
        </> : <p className="analysis-note">بيانات محرك القرار غير متاحة حالياً.</p>}
        <p className="analysis-note">هذا قرار تحليلي تجريبي وليس تنفيذاً لصفقة. لا يرسل أوامر إلى منصة تداول، ولا يضمن النتائج. تحقق من السعر والرسوم والسيولة قبل أي قرار يدوي.</p>
      </section>

      <section className="panel analysis-panel">
        <div className="panel-heading"><div><h3>بنية السوق والسيولة</h3><p>تحليل القمم والقيعان المحورية والاختراقات المحتملة · {interval}</p></div></div>
        <div className="analysis-summary"><b>{analysis.market_structure?.trend || 'غير واضح'}</b><span>{analysis.market_structure?.liquidity_event || 'لا توجد بيانات كافية'}</span></div>
        <div className="levels-grid">
          <div><small>آخر قمة محورية</small><b>{money(analysis.market_structure?.last_swing_high)}</b></div>
          <div><small>آخر قاع محوري</small><b>{money(analysis.market_structure?.last_swing_low)}</b></div>
          <div><small>حالة الاختراق</small><b>{analysis.market_structure?.breakout_status || '—'}</b></div>
        </div>
        <p className="analysis-note">{analysis.market_structure?.note || 'تُستخدم شمعتان للتأكيد على كل نقطة محورية؛ إشارات السيولة احتمالية.'}</p>
      </section>

      <section className="panel analysis-panel">
        <div className="panel-heading"><div><h3>الاختبار التاريخي للاستراتيجية</h3><p>{symbol} · {interval} · حتى 500 شمعة · رسوم 0.1% لكل اتجاه</p></div><span className="score-pill">BACKTEST</span></div>
        {backtest ? <>
          <div className="levels-grid">
            <div><small>عدد الصفقات</small><b>{backtest.trades_count}</b></div>
            <div><small>نسبة الصفقات الرابحة</small><b>{backtest.win_rate_percent == null ? '—' : backtest.win_rate_percent + '%'}</b></div>
            <div><small>العائد الصافي التراكمي</small><b className={backtest.net_return_percent >= 0 ? 'positive' : 'negative'}>{backtest.net_return_percent}%</b></div>
            <div><small>متوسط الصفقة</small><b>{backtest.average_trade_percent}%</b></div>
            <div><small>معامل الربح</small><b>{backtest.profit_factor ?? '—'}</b></div>
            <div><small>أقصى تراجع</small><b className="negative">{backtest.max_drawdown_percent}%</b></div>
          </div>
          <p className="analysis-note">الشموع المختبرة: {backtest.candles_tested} · رابحة: {backtest.wins} · خاسرة: {backtest.losses}. {backtest.assumptions?.same_candle_rule}. الانزلاق السعري غير محتسب.</p>
          <div className="table-scroll"><table><thead><tr><th>الاتجاه</th><th>الدخول</th><th>الخروج</th><th>العائد الصافي</th><th>سبب الخروج</th></tr></thead><tbody>
            {(backtest.recent_trades || []).slice(-10).reverse().map((trade,i)=><tr key={i}><td className={trade.direction.toLowerCase()}>{trade.direction}</td><td>{money(trade.entry)}</td><td>{money(trade.exit)}</td><td className={trade.net_return_percent >= 0 ? 'positive' : 'negative'}>{trade.net_return_percent}%</td><td>{trade.exit_reason}</td></tr>)}
          </tbody></table></div>
        </> : <p className="analysis-note">الاختبار التاريخي غير متاح حالياً أو جارٍ تحميله.</p>}
        <p className="analysis-note">تنبيه: هذا اختبار أولي مبسط وليس إثباتاً لربحية الاستراتيجية. لا يشمل الانزلاق السعري أو تأثير السيولة، والنتائج السابقة لا تضمن النتائج المستقبلية.</p>
      </section>


      <section className="panel analysis-panel">
        <div className="panel-heading"><div><h3>اختبار الاستراتيجية متعددة الأطر</h3><p>محاكاة قواعد القرار الفعلية · دخول 15 دقيقة · توافق 3 من 4</p></div><span className="score-pill">WALK-FORWARD</span></div>
        {multiBacktest ? <>
          <div className="levels-grid">
            <div><small>عدد الصفقات</small><b>{multiBacktest.trades_count}</b></div>
            <div><small>نسبة الفوز</small><b>{multiBacktest.win_rate_percent == null ? '—' : multiBacktest.win_rate_percent + '%'}</b></div>
            <div><small>العائد الصافي</small><b className={multiBacktest.net_return_percent >= 0 ? 'positive' : 'negative'}>{multiBacktest.net_return_percent}%</b></div>
            <div><small>معامل الربحية</small><b>{multiBacktest.profit_factor ?? '—'}</b></div>
            <div><small>أقصى تراجع</small><b className="negative">{multiBacktest.max_drawdown_percent}%</b></div>
            <div><small>الشموع المختبرة</small><b>{multiBacktest.candles_tested_15m}</b></div>
          </div>
          <p className="analysis-note">رابحة: {multiBacktest.wins} · خاسرة: {multiBacktest.losses} · متوسط الصفقة: {multiBacktest.average_trade_percent}%</p>
          <p className="analysis-note">تم رفض {multiBacktest.skipped_decisions?.no_consensus ?? 0} قراراً لغياب التوافق و{multiBacktest.skipped_decisions?.quality_filter ?? 0} قراراً لعدم اجتياز شروط الجودة. الرسوم والانزلاق محسوبان لكل جانب.</p>
          <div className="table-scroll"><table><thead><tr><th>الاتجاه</th><th>الدخول</th><th>الخروج</th><th>العائد</th><th>الجودة</th><th>السبب</th></tr></thead><tbody>
            {(multiBacktest.recent_trades || []).slice(-10).reverse().map((trade,i)=><tr key={i}><td className={trade.direction.toLowerCase()}>{trade.direction}</td><td>{money(trade.entry)}</td><td>{money(trade.exit)}</td><td className={trade.net_return_percent >= 0 ? 'positive' : 'negative'}>{trade.net_return_percent}%</td><td>{trade.quality_score}/5</td><td>{trade.exit_reason}</td></tr>)}
          </tbody></table></div>
        </> : <p className="analysis-note">نتيجة الاختبار متعدد الأطر غير متاحة حالياً. أعد تحديث البيانات بعد نشر التحديث.</p>}
        <p className="analysis-note">هذا الاختبار يستخدم الشموع المغلقة فقط، ويطبق شروط التوافق والجودة الحالية. لا يثبت الربحية المستقبلية، وقد تختلف النتائج الفعلية بسبب السيولة والتنفيذ.</p>
      </section>

      <section className="panel candles-panel"><div className="panel-heading"><div><h3>آخر الشموع</h3><p>بيانات الأسعار والحجم</p></div></div>
        <div className="table-scroll"><table><thead><tr><th>الوقت</th><th>الافتتاح</th><th>الأعلى</th><th>الأدنى</th><th>الإغلاق</th><th>الحجم</th></tr></thead><tbody>
          {data.candles.slice(-6).reverse().map(c => <tr key={c.time}><td>{new Date(c.time).toLocaleString('ar-DZ', {hour:'2-digit', minute:'2-digit', day:'2-digit', month:'2-digit'})}</td><td>{number(c.open)}</td><td className="positive">{number(c.high)}</td><td className="negative">{number(c.low)}</td><td>{number(c.close)}</td><td>{number(c.volume, 3)}</td></tr>)}
        </tbody></table></div>
      </section>
      <p className="updated">آخر تحديث: {updated?.toLocaleTimeString('ar-DZ') || '—'}</p>
    </>}

    <footer><b>Crypto AI Analyzer</b><p>هذه نسخة تجريبية للتحليل وعرض البيانات فقط. لا تنفذ صفقات حقيقية، والإشارات ليست توصية استثمارية أو ضماناً للربح.</p></footer>
  </main>;
}
