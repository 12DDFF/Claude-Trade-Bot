#!/usr/bin/env python3
"""
Time-Based Split Validation for Low-Frequency Strategies

Instead of rolling windows, split data into discrete periods:
- Period 1: First 40% (train + optimize)
- Period 2: Next 30% (validate)
- Period 3: Final 30% (out-of-sample test)

Better suited for strategies that generate few trades.
"""

import pandas as pd
import sys
from strategies.volatility_breakout import VolatilityBreakoutStrategy, StrategyConfig, OptimizedConfig
from backtester import run_backtest_breakout, INITIAL_CAPITAL, load_data, DATA_FILE

def main():
    print("\n" + "="*70)
    print("📅 TIME-BASED SPLIT VALIDATION")
    print("="*70)

    # Load data
    print("\n[1] Loading historical data...")
    df = load_data(DATA_FILE)
    if df.empty:
        print("ERROR: Failed to load data")
        return

    total_candles = len(df)
    print(f"    ✓ Loaded {total_candles} candles ({total_candles/24:.1f} days)")
    print(f"    Date range: {df.index[0]} to {df.index[-1]}")

    # Split into 3 periods
    split1 = int(total_candles * 0.40)  # 40% for optimization
    split2 = int(total_candles * 0.70)  # Next 30% for validation

    period1 = df.iloc[:split1].copy()      # Optimization period
    period2 = df.iloc[split1:split2].copy()  # Validation period
    period3 = df.iloc[split2:].copy()      # Out-of-sample test

    print(f"\n[2] Data Splits:")
    print(f"    Period 1 (Optimization): {len(period1)} candles ({len(period1)/24:.1f} days)")
    print(f"      {period1.index[0]} to {period1.index[-1]}")
    print(f"    Period 2 (Validation):   {len(period2)} candles ({len(period2)/24:.1f} days)")
    print(f"      {period2.index[0]} to {period2.index[-1]}")
    print(f"    Period 3 (OOS Test):     {len(period3)} candles ({len(period3)/24:.1f} days)")
    print(f"      {period3.index[0]} to {period3.index[-1]}")

    # Test with optimized parameters
    print(f"\n{'='*70}")
    print("PERIOD 1: OPTIMIZATION DATA (What GA saw)")
    print(f"{'='*70}")
    results1 = run_backtest_breakout(period1, OptimizedConfig())

    print(f"\n{'='*70}")
    print("PERIOD 2: VALIDATION DATA (Partially unseen)")
    print(f"{'='*70}")
    results2 = run_backtest_breakout(period2, OptimizedConfig())

    print(f"\n{'='*70}")
    print("PERIOD 3: OUT-OF-SAMPLE DATA (Completely unseen)")
    print(f"{'='*70}")
    results3 = run_backtest_breakout(period3, OptimizedConfig())

    # Summary comparison
    print(f"\n{'='*70}")
    print("📊 PERFORMANCE COMPARISON ACROSS TIME PERIODS")
    print(f"{'='*70}")

    print(f"\n{'Period':<20} {'ROI':<10} {'Trades':<10} {'Win Rate':<12} {'Max DD'}")
    print(f"{'-'*70}")

    if results1:
        completed1 = [t for t in results1['trades'] if 'CLOSE' in t.get('action', '')]
        winners1 = sum(1 for t in completed1 if t.get('pnl_net', 0) > 0)
        wr1 = (winners1 / len(completed1) * 100) if completed1 else 0
        print(f"{'Period 1 (Train)':<20} {results1['roi']:>6.2f}%   {len(completed1):<10} {wr1:>6.1f}%      N/A")

    if results2:
        completed2 = [t for t in results2['trades'] if 'CLOSE' in t.get('action', '')]
        winners2 = sum(1 for t in completed2 if t.get('pnl_net', 0) > 0)
        wr2 = (winners2 / len(completed2) * 100) if completed2 else 0
        print(f"{'Period 2 (Valid)':<20} {results2['roi']:>6.2f}%   {len(completed2):<10} {wr2:>6.1f}%      N/A")

    if results3:
        completed3 = [t for t in results3['trades'] if 'CLOSE' in t.get('action', '')]
        winners3 = sum(1 for t in completed3 if t.get('pnl_net', 0) > 0)
        wr3 = (winners3 / len(completed3) * 100) if completed3 else 0
        print(f"{'Period 3 (OOS)':<20} {results3['roi']:>6.2f}%   {len(completed3):<10} {wr3:>6.1f}%      N/A")

    # Verdict
    print(f"\n{'='*70}")
    print("🎓 ROBUSTNESS VERDICT")
    print(f"{'='*70}")

    if results2 and results3:
        if results2['roi'] > 0 and results3['roi'] > 0:
            print("✅ ROBUST STRATEGY")
            print("   Positive returns in both validation and out-of-sample periods.")
            print("   Strategy generalizes well to unseen data.")

            # Check for degradation
            if results3['roi'] < results1['roi'] * 0.5:
                print("\n⚠️  NOTE: Performance degraded in OOS period")
                print("   This is normal but monitor closely in paper trading.")
            else:
                print("\n✅ Performance stable across time periods")
                print("   Safe to proceed to paper trading.")

        elif results2['roi'] > 0 or results3['roi'] > 0:
            print("⚠️  MARGINALLY ROBUST")
            print("   Mixed results across validation periods.")
            print("   Proceed with caution, use smaller position sizes.")

        else:
            print("❌ NOT ROBUST")
            print("   Negative returns in validation periods.")
            print("   DO NOT use for live trading. Further optimization needed.")

    print(f"\n{'='*70}")


if __name__ == '__main__':
    main()
