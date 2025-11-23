\# 🤖 Quantum Trading Bot \- Claude Handover Context  
\*\*Date:\*\* November 22, 2025    
\*\*Transition:\*\* Gemini → Claude Web → Claude CLI    
\*\*Project Status:\*\* Planning Phase (Pre-Implementation)

\---

\#\# \*\*🎯 PROJECT OBJECTIVE\*\*  
Build a profitable, adaptive crypto perpetual trading bot for paper trading (then live with $1k capital).

\---

\#\# \*\*📊 CURRENT STATE\*\*

\#\#\# \*\*Technical Setup:\*\*  
\- \*\*Exchange:\*\* Hyperliquid (perpetuals)  
\- \*\*Asset:\*\* BTC/USD perpetual  
\- \*\*Data Sources:\*\* Bitget \+ Hyperliquid (1-min candles, real-time \+ historical)  
\- \*\*Capital:\*\* $1,000 (planned for live trading after paper success)  
\- \*\*Leverage:\*\* TBD (recommended 2-5x max)  
\- \*\*Trading Mode:\*\* Paper trading currently  
\- \*\*Integration Status:\*\* Exchange API connections working

\#\#\# \*\*Code Base:\*\*  
\- \*\*Size:\*\* \~550MB (includes historical data, logs)  
\- \*\*Language:\*\* Python  
\- \*\*Origin:\*\* Built with Cursor using Gemini prompts  
\- \*\*Architecture:\*\* Likely needs refactoring (Gemini-generated, no review yet)

\#\#\# \*\*What's Missing (Critical Gaps):\*\*  
1\. ❌ Realistic fee simulation (Hyperliquid: 0.02% maker / 0.05% taker)  
2\. ❌ Slippage modeling  
3\. ❌ Funding rate accounting (perpetuals have 8-hour funding)  
4\. ❌ Risk management system (position sizing, drawdown limits)  
5\. ❌ Walk-forward validation in optimizer  
6\. ❌ Regime detection (market condition filtering)

\---

\#\# \*\*🧬 EVOLUTION HISTORY\*\*

\#\#\# \*\*Phase 1: Original Strategy (Gemini Era)\*\*  
\*\*Strategy:\*\* MA Crossover with RSI  
\- Fast MA, Slow MA, Stop Loss, RSI Overbought/Oversold  
\- \*\*Problem:\*\* 5,760 parameter combinations (5^5 grid search)  
\- \*\*Optimizer:\*\* Brute force → caused dimensionality explosion

\#\#\# \*\*Phase 2: Optimizer Upgrade\*\*  
\*\*Solution 1:\*\* Random search (capped at 5,000 iterations)  
\*\*Solution 2:\*\* Genetic Algorithm (DEAP library) \- ADOPTED  
\- Uses: Selection, Crossover, Mutation  
\- Enables scalable multi-parameter optimization

\#\#\# \*\*Phase 3: Strategy Evolution\*\*  
\*\*Proposed:\*\* MACD \+ RSI with GA optimization  
\*\*Problem Identified:\*\* Just stacking lagging indicators ≠ quant trading  
\*\*Strategic Pivot:\*\* Move to statistical arbitrage

\#\#\# \*\*Phase 4: Z-Score Mean Reversion (Gemini's Final Plan)\*\*  
\*\*Strategy:\*\* Statistical mean reversion using Z-scores  
\`\`\`python  
Z-Score \= (Price \- Rolling\_Mean) / Rolling\_StdDev  
Entry: |Z-Score| \> threshold (e.g., 2.5)  
Exit: |Z-Score| \< exit\_threshold (e.g., 0.5)  
\`\`\`

\*\*Parameters to Optimize:\*\*  
1\. \`window\` \- Lookback period for mean/stddev  
2\. \`z\_score\_entry\` \- Entry threshold  
3\. \`z\_score\_exit\` \- Exit threshold    
4\. \`sl\_percent\` \- Stop loss %

\*\*Status:\*\* Designed but NOT implemented (paused for Claude review)

\---

\#\# \*\*🔍 CLAUDE'S CRITICAL ANALYSIS (Web Session)\*\*

\#\#\# \*\*Major Concerns Raised:\*\*

\#\#\#\# \*\*1. Strategy Selection Risk\*\*  
\- \*\*Problem:\*\* Z-score mean reversion assumes stationarity (crypto violates this)  
\- \*\*Issue:\*\* Works in range-bound markets, FAILS in trends  
\- \*\*Example:\*\* Would keep shorting BTC during a bull run → catastrophic losses

\#\#\#\# \*\*2. Small Capital Reality ($1k)\*\*  
\*\*Fee Math:\*\*  
\`\`\`  
Hyperliquid round-trip cost: \~0.07%  
Funding rate: \~0.03%/day  
If 10 trades/day: 0.7% daily fee drag

To break even: \>0.73% daily return  
To profit 10%/month: \~1.1% daily AFTER fees  
\`\`\`  
\*\*Conclusion:\*\* High-frequency mean reversion is extremely challenging with $1k

\#\#\#\# \*\*3. Missing Infrastructure\*\*  
\- No realistic backtest (fees/slippage/funding not modeled)  
\- No regime detection (can't tell trending vs sideways markets)  
\- No risk management (position sizing, circuit breakers)  
\- No walk-forward validation (risk of overfitting)

\---

\#\# \*\*🎯 RECOMMENDED STRATEGY (Claude's Assessment)\*\*

\#\#\# \*\*Option 1: Breakout/Momentum (BEST for BTC \+ small capital)\*\*  
\*\*Why:\*\*  
\- BTC trends well (mean reversion fights trends)  
\- Fewer trades \= lower fee drag (3-8 trades/week)  
\- Works with leverage \+ trailing stops

\*\*Logic:\*\*  
\- Detect volatility expansion (ATR breakout / Bollinger squeeze)  
\- Enter on momentum confirmation  
\- Trail stop-loss to lock profits

\*\*Parameters:\*\* Lookback period, ATR multiplier, trail stop %

\#\#\# \*\*Option 2: Adaptive Mean Reversion (Modified Z-Score)\*\*  
\*\*Modifications needed:\*\*  
\`\`\`python  
if ADX \< 25:  \# Only trade in sideways markets  
    z\_score \= (price \- EMA) / ATR  \# Use ATR not stddev  
    \# Enter on extremes  
else:  
    \# Trending market \- don't trade  
    pass  
\`\`\`  
\*\*Parameters:\*\* EMA window, ATR window, z\_threshold, ADX threshold

\#\#\# \*\*Option 3: Hybrid Adaptive System (RECOMMENDED)\*\*  
\*\*Concept:\*\* Auto-switch strategies based on market regime  
\`\`\`python  
if trending\_market():  
    use\_breakout()  
elif sideways\_market():  
    use\_mean\_reversion()  
else:  
    stay\_flat()  
\`\`\`  
\*\*This is what pro quant funds do.\*\*

\---

\#\# \*\*🛠️ PROPOSED ARCHITECTURE\*\*  
\`\`\`  
quantum-bot/  
├── strategies/  
│   ├── base\_strategy.py           \# Abstract class  
│   ├── breakout\_strategy.py       \# Momentum  
│   ├── mean\_reversion\_strategy.py \# Adaptive Z-score  
│   └── hybrid\_strategy.py         \# Regime-switching  
├── optimizer/  
│   ├── genetic\_algo.py            \# DEAP GA  
│   └── walk\_forward.py            \# Anti-overfitting  
├── backtest/  
│   ├── engine.py                  \# Fee/slippage simulator  
│   └── metrics.py                 \# Sharpe, Sortino, Calmar  
├── risk/  
│   ├── position\_sizer.py          \# Kelly / fixed %  
│   └── risk\_manager.py            \# Drawdown limits  
└── main.py  
\`\`\`

\---

\#\# \*\*🚀 IMMEDIATE NEXT STEPS\*\*

\#\#\# \*\*Phase 1: Fix Simulation (Week 1\) \- CRITICAL\*\*  
\*\*Must implement:\*\*  
\`\`\`python  
MAKER\_FEE \= 0.0002  
TAKER\_FEE \= 0.0005    
FUNDING\_RATE \= 0.0001  \# per 8 hours  
SLIPPAGE \= 0.0001      \# Conservative for BTC  
\`\`\`

\#\#\# \*\*Phase 2: Strategy Implementation (Week 2)\*\*  
\*\*Decision needed:\*\*  
\- Start fresh with clean architecture? (Recommended)  
\- Or refactor existing Gemini code?

\#\#\# \*\*Phase 3: Risk Management (Week 3)\*\*  
\*\*Position Sizing:\*\*  
\- Risk 2% per trade ($20 with $1k capital)  
\- Max leverage: 2-3x  
\- Stop trading if daily DD \> 5% or total DD \> 15%

\---

\#\# \*\*❓ OPEN DECISIONS (Need User Input)\*\*

1\. \*\*Strategy Choice:\*\*  
   \- A) Breakout/Momentum (simpler, proven for BTC)  
   \- B) Adaptive Mean Reversion (more complex, needs regime filter)  
   \- C) Hybrid (best but hardest)

2\. \*\*Code Approach:\*\*  
   \- Start fresh with clean architecture?  
   \- Refactor existing Gemini code?

3\. \*\*Timeline:\*\*  
   \- 1 month to live trading?  
   \- 3 months to production-ready?

4\. \*\*Python Skill Level:\*\*  
   \- Comfortable with OOP (classes/inheritance)?  
   \- Prefer functional/procedural code?

\---

\#\# \*\*📊 KEY METRICS TO OPTIMIZE\*\*

\*\*Not just profit \- use composite fitness:\*\*  
\`\`\`python  
fitness \= (  
    0.4 \* sharpe\_ratio \+      \# Risk-adjusted return  
    0.3 \* (1 / max\_drawdown) \+ \# Drawdown penalty  
    0.2 \* win\_rate \+           \# Consistency  
    0.1 \* profit\_factor        \# Gross profit/loss ratio  
)  
\`\`\`

\---

\#\# \*\*🔗 RESOURCES\*\*

\- \*\*Hyperliquid Docs:\*\* https://hyperliquid.gitbook.io/  
\- \*\*DEAP (GA Library):\*\* https://deap.readthedocs.io/  
\- \*\*Backtrader (Backtesting):\*\* https://www.backtrader.com/  
\- \*\*TA-Lib (Indicators):\*\* https://ta-lib.org/

\---

\#\# \*\*📝 HANDOVER COMPLETE\*\*  
\*\*Ready for Claude CLI to take over.\*\*  
\*\*Next:\*\* User answers open decisions → Claude provides Cursor prompts  
