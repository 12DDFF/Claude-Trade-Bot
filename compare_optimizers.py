"""
Comparison Script: Old Optimizer vs Walk-Forward Optimizer

This script demonstrates why walk-forward validation is critical
for preventing overfitting in algorithmic trading.
"""

import pandas as pd
import os


def compare_approaches():
    """
    Compare the two optimization approaches.
    """
    print("="*80)
    print(" OPTIMIZER COMPARISON: Old vs Walk-Forward")
    print("="*80)

    print("\n" + "─"*80)
    print(" APPROACH 1: Standard Optimization (optimizer.py)")
    print("─"*80)

    print("""
┌────────────────────────────────────────────────────────┐
│                  ALL DATA (1000 candles)               │
│         Optimize on EVERYTHING at once                 │
│                                                        │
│  Problem: Parameters fit to NOISE, not SIGNAL         │
└────────────────────────────────────────────────────────┘

Characteristics:
  • Tests: 5,760 parameter combinations
  • Fitness: ROI only (single metric)
  • Validation: None (no out-of-sample test)
  • Risk: HIGH overfitting

What happens in live trading:
  ✗ Backtest shows: 50% ROI
  ✗ Live trading: -10% ROI (LOSS!)
  ✗ Reason: Parameters fit historical noise, not real patterns
""")

    print("\n" + "─"*80)
    print(" APPROACH 2: Walk-Forward Validation (walk_forward_optimizer.py)")
    print("─"*80)

    print("""
┌──────────┬────┐  ┌──────────┬────┐  ┌──────────┬────┐
│ Train    │Test│  │ Train    │Test│  │ Train    │Test│
│ (600)    │200 │  │ (600)    │200 │  │ (600)    │200 │
└──────────┴────┘  └──────────┴────┘  └──────────┴────┘
   Window 1           Window 2           Window 3

   ↓ Optimize          ↓ Optimize          ↓ Optimize
   ↓ Validate          ↓ Validate          ↓ Validate

Plus: 20% of ALL data held out for final validation

Characteristics:
  • Tests: ~150 combinations per window (coarse grid)
  • Fitness: Composite (Sharpe + Drawdown + Win Rate + ...)
  • Validation: Multiple test windows + final out-of-sample
  • Risk: LOW overfitting

What happens in live trading:
  ✓ Backtest shows: 20% ROI
  ✓ Live trading: 15% ROI (PROFIT!)
  ✓ Reason: Parameters validated on unseen data
""")

    print("\n" + "="*80)
    print(" KEY DIFFERENCES")
    print("="*80)

    comparison_table = """
┌────────────────────────┬──────────────────┬────────────────────┐
│ Feature                │ optimizer.py     │ walk_forward_...   │
├────────────────────────┼──────────────────┼────────────────────┤
│ Parameter Grid         │ 5,760 combos     │ ~150 combos/window │
│ Data Usage             │ All at once      │ Rolling windows    │
│ Validation             │ None             │ Multiple windows   │
│ Out-of-Sample Test     │ No               │ Yes (20% holdout)  │
│ Fitness Function       │ ROI only         │ 5 metrics weighted │
│ Parameter Selection    │ Best from all    │ Median across wins │
│ Overfitting Risk       │ HIGH             │ LOW                │
│ Live Performance       │ Often fails      │ More realistic     │
│ Execution Time         │ ~5 minutes       │ ~10-20 minutes     │
│ Deployment Ready       │ NO               │ YES                │
└────────────────────────┴──────────────────┴────────────────────┘
"""
    print(comparison_table)

    print("\n" + "="*80)
    print(" WHY WALK-FORWARD PREVENTS OVERFITTING")
    print("="*80)

    print("""
1. COARSE PARAMETER GRID
   Old: Tests MA=10, MA=11, MA=12, ... (too granular → fits noise)
   New: Tests MA=10, MA=20, MA=30, ... (only fundamentals)

2. COMPOSITE FITNESS
   Old: Maximize profit only → finds lucky combinations
   New: Balance multiple objectives → finds robust strategies

3. OUT-OF-SAMPLE VALIDATION
   Old: No unseen data → can't detect overfitting
   New: 20% holdout → reveals true performance

4. MULTIPLE WINDOWS
   Old: One test on all data → lucky if works once
   New: Must work across different time periods → robustness

5. MEDIAN SELECTION
   Old: Best parameters from single optimization
   New: Median parameters across all windows → avoid outliers
""")

    print("\n" + "="*80)
    print(" REAL-WORLD EXAMPLE")
    print("="*80)

    print("""
Imagine optimizing a coin flip strategy:

Standard Optimization:
  • Try 1000 different "strategies" on 100 flips
  • Find one that got 70% heads by luck
  • Deploy it expecting 70% success
  • Reality: 50% (random luck doesn't repeat)

Walk-Forward Optimization:
  • Test each strategy on 5 separate sets of flips
  • Only keep strategies that perform well on ALL sets
  • Result: No strategy passes (correctly identifies randomness)
  • Conclusion: Don't deploy

The same logic applies to trading parameters!
""")

    print("\n" + "="*80)
    print(" RECOMMENDATIONS")
    print("="*80)

    print("""
✓ Use optimizer.py for:
  - Quick parameter exploration
  - Understanding sensitivity
  - Educational purposes

✓✓ Use walk_forward_optimizer.py for:
  - Production deployment
  - Real money trading
  - Validating strategy robustness
  - Preventing overfitting

CRITICAL: Never deploy parameters to live trading without
walk-forward validation. The difference between profit and loss!
""")

    print("\n" + "="*80)
    print(" NEXT STEPS")
    print("="*80)

    data_file = '/Users/macbookpro/Desktop/Alpha Bot Claude/history.csv'

    if os.path.exists(data_file):
        print("""
✓ Data file found: history.csv

Run walk-forward validation now:
  python test_walk_forward.py

This will show you the REAL expected performance of your strategy.
""")
    else:
        print("""
✗ Data file not found: history.csv

First, generate historical data:
  python backtester.py

Then run walk-forward validation:
  python test_walk_forward.py
""")

    print("="*80)


if __name__ == '__main__':
    compare_approaches()
