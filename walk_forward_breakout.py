#!/usr/bin/env python3
"""
Walk-Forward Validation for Volatility Breakout Strategy

Prevents overfitting by testing on truly unseen data:
1. Split data into multiple rolling windows
2. Optimize on train window
3. Test on out-of-sample test window
4. Repeat across time periods
5. Final validation on completely held-out data

This reveals if the strategy is robust or just curve-fitted.
"""

import pandas as pd
import numpy as np
import random
from deap import base, creator, tools, algorithms
import sys
from io import StringIO
from typing import Dict, List, Tuple
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

# Import strategy components
from strategies.volatility_breakout import VolatilityBreakoutStrategy, StrategyConfig
from backtester import run_backtest_breakout, INITIAL_CAPITAL, load_data, DATA_FILE

# === WALK-FORWARD CONFIGURATION ===
TRAIN_WINDOW_DAYS = 14  # 2 weeks of training data
TEST_WINDOW_DAYS = 5    # 5 days of testing data
STEP_SIZE_DAYS = 5      # Roll forward 5 days each iteration
OUT_OF_SAMPLE_PCT = 0.15  # Hold out final 15% for validation

# Parameter search space (same as optimize_breakout.py)
PARAM_BOUNDS = {
    'squeeze_threshold': (0.015, 0.050),
    'breakout_multiplier': (1.1, 1.8),
    'volume_multiplier': (1.0, 1.5),
    'trail_multiplier': (2.0, 4.0),
    'profit_target_multiplier': (3.0, 6.0),
}

FIXED_PARAMS = {
    'bb_period': 20,
    'bb_std': 2.0,
    'atr_period': 14,
    'atr_ma_period': 20,
    'ema_period': 20,
    'rsi_period': 14,
    'stop_loss_pct': 0.02,
    'rsi_bullish_min': 50.0,
    'rsi_bullish_max': 70.0,
    'rsi_bearish_min': 30.0,
    'rsi_bearish_max': 50.0,
}


class WalkForwardValidator:
    """Walk-forward validation for Volatility Breakout strategy"""

    def __init__(self, data: pd.DataFrame):
        self.data = data

        # Assume 1-hour candles
        self.train_window = TRAIN_WINDOW_DAYS * 24
        self.test_window = TEST_WINDOW_DAYS * 24
        self.step_size = STEP_SIZE_DAYS * 24

        # Split data
        split_idx = int(len(self.data) * (1 - OUT_OF_SAMPLE_PCT))
        self.optimization_data = self.data.iloc[:split_idx].copy()
        self.final_test_data = self.data.iloc[split_idx:].copy()

        print(f"\n📊 Walk-Forward Validation Configuration:")
        print(f"  Total data: {len(self.data)} candles ({len(self.data)/24:.1f} days)")
        print(f"  Optimization data: {len(self.optimization_data)} candles ({len(self.optimization_data)/24:.1f} days)")
        print(f"  Final test data: {len(self.final_test_data)} candles ({len(self.final_test_data)/24:.1f} days)")
        print(f"  Train window: {self.train_window} candles ({TRAIN_WINDOW_DAYS} days)")
        print(f"  Test window: {self.test_window} candles ({TEST_WINDOW_DAYS} days)")
        print(f"  Step size: {self.step_size} candles ({STEP_SIZE_DAYS} days)")

    def create_windows(self) -> List[Tuple[pd.DataFrame, pd.DataFrame, int]]:
        """Create rolling train/test windows"""
        windows = []
        data_len = len(self.optimization_data)

        start = 0
        window_num = 1
        while start + self.train_window + self.test_window <= data_len:
            train_end = start + self.train_window
            test_end = train_end + self.test_window

            train_data = self.optimization_data.iloc[start:train_end].copy()
            test_data = self.optimization_data.iloc[train_end:test_end].copy()

            windows.append((train_data, test_data, window_num))

            start += self.step_size
            window_num += 1

        return windows

    def evaluate_individual(self, individual, data):
        """Evaluate parameter set on given data"""
        squeeze_thresh, breakout_mult, volume_mult, trail_mult, profit_mult = individual

        config = StrategyConfig(
            **FIXED_PARAMS,
            squeeze_threshold=squeeze_thresh,
            breakout_multiplier=breakout_mult,
            volume_multiplier=volume_mult,
            trail_multiplier=trail_mult,
            profit_target_multiplier=profit_mult
        )

        # Suppress output
        old_stdout = sys.stdout
        sys.stdout = StringIO()

        try:
            result = run_backtest_breakout(data, config)

            if result is None or result['trades'] is None:
                return None

            roi = result['roi']
            trades = result['trades']
            completed_trades = [t for t in trades if 'CLOSE' in t.get('action', '')]
            num_trades = len(completed_trades)

            if num_trades < 2:  # Minimum trades for validation
                return None

            # Calculate metrics
            winners = sum(1 for t in completed_trades if t.get('pnl_net', 0) > 0)
            win_rate = winners / num_trades

            # Drawdown
            capital_curve = [INITIAL_CAPITAL]
            for trade in completed_trades:
                capital_curve.append(capital_curve[-1] + trade.get('pnl_net', 0))

            max_capital = capital_curve[0]
            max_dd = 0
            for capital in capital_curve:
                if capital > max_capital:
                    max_capital = capital
                dd = (max_capital - capital) / max_capital
                if dd > max_dd:
                    max_dd = dd

            # Sharpe-like
            pnls = [t.get('pnl_net', 0) for t in completed_trades]
            avg_pnl = np.mean(pnls)
            std_pnl = np.std(pnls) if len(pnls) > 1 else 1
            sharpe_like = (avg_pnl / std_pnl) if std_pnl > 0 else 0

            return {
                'roi': roi,
                'num_trades': num_trades,
                'win_rate': win_rate,
                'max_dd': max_dd,
                'sharpe': sharpe_like,
                'avg_pnl': avg_pnl
            }

        except Exception as e:
            return None
        finally:
            sys.stdout = old_stdout

    def optimize_window(self, train_data, window_num, total_windows):
        """Run GA optimization on training window (faster than full optimization)"""
        print(f"\n  [{window_num}/{total_windows}] Optimizing on train window...")

        # Use smaller population for faster walk-forward
        population_size = 20
        generations = 15

        # Create DEAP types (only once)
        if not hasattr(creator, "FitnessMax"):
            creator.create("FitnessMax", base.Fitness, weights=(1.0,))
            creator.create("Individual", list, fitness=creator.FitnessMax)

        toolbox = base.Toolbox()

        # Attribute generators
        toolbox.register("squeeze_threshold", random.uniform, *PARAM_BOUNDS['squeeze_threshold'])
        toolbox.register("breakout_multiplier", random.uniform, *PARAM_BOUNDS['breakout_multiplier'])
        toolbox.register("volume_multiplier", random.uniform, *PARAM_BOUNDS['volume_multiplier'])
        toolbox.register("trail_multiplier", random.uniform, *PARAM_BOUNDS['trail_multiplier'])
        toolbox.register("profit_target_multiplier", random.uniform, *PARAM_BOUNDS['profit_target_multiplier'])

        toolbox.register("individual", tools.initCycle, creator.Individual,
                        (toolbox.squeeze_threshold, toolbox.breakout_multiplier,
                         toolbox.volume_multiplier, toolbox.trail_multiplier,
                         toolbox.profit_target_multiplier), n=1)
        toolbox.register("population", tools.initRepeat, list, toolbox.individual)

        # Fitness function
        def evaluate(individual):
            metrics = self.evaluate_individual(individual, train_data)
            if metrics is None:
                return (-1000.0,)

            # Composite fitness
            sharpe_score = min(metrics['sharpe'] / 2.0, 1.0) * 100
            dd_score = (1 - metrics['max_dd']) * 100 if metrics['max_dd'] < 1.0 else 0
            win_rate_score = metrics['win_rate'] * 100
            roi_score = min(metrics['roi'] / 20.0, 1.0) * 100
            trade_penalty = -abs(metrics['num_trades'] - 5) * 3

            fitness = (
                0.40 * sharpe_score +
                0.30 * dd_score +
                0.15 * win_rate_score +
                0.10 * roi_score +
                0.05 * (100 + trade_penalty)
            )

            return (fitness,)

        toolbox.register("evaluate", evaluate)
        toolbox.register("mate", tools.cxBlend, alpha=0.5)
        toolbox.register("mutate", tools.mutGaussian, mu=0, sigma=0.2, indpb=0.2)
        toolbox.register("select", tools.selTournament, tournsize=3)

        # Bounds enforcement
        def check_bounds(min_vals, max_vals):
            def decorator(func):
                def wrapper(*args, **kwargs):
                    offspring = func(*args, **kwargs)
                    for child in offspring:
                        for i in range(len(child)):
                            if child[i] < min_vals[i]:
                                child[i] = min_vals[i]
                            elif child[i] > max_vals[i]:
                                child[i] = max_vals[i]
                    return offspring
                return wrapper
            return decorator

        min_vals = [PARAM_BOUNDS[k][0] for k in ['squeeze_threshold', 'breakout_multiplier',
                                                   'volume_multiplier', 'trail_multiplier',
                                                   'profit_target_multiplier']]
        max_vals = [PARAM_BOUNDS[k][1] for k in ['squeeze_threshold', 'breakout_multiplier',
                                                   'volume_multiplier', 'trail_multiplier',
                                                   'profit_target_multiplier']]

        toolbox.decorate("mate", check_bounds(min_vals, max_vals))
        toolbox.decorate("mutate", check_bounds(min_vals, max_vals))

        # Run GA
        population = toolbox.population(n=population_size)

        # Silent evolution
        old_stdout = sys.stdout
        sys.stdout = StringIO()

        population, _ = algorithms.eaSimple(
            population, toolbox,
            cxpb=0.7,
            mutpb=0.2,
            ngen=generations,
            verbose=False
        )

        sys.stdout = old_stdout

        # Get best
        best_ind = tools.selBest(population, 1)[0]

        return best_ind

    def run_walk_forward(self):
        """Execute complete walk-forward validation"""
        print("\n" + "="*70)
        print("🔄 WALK-FORWARD VALIDATION - Volatility Breakout Strategy")
        print("="*70)

        windows = self.create_windows()
        print(f"\n  Created {len(windows)} train/test windows")

        results = []

        for train_data, test_data, window_num in windows:
            train_start = train_data.index[0]
            train_end = train_data.index[-1]
            test_start = test_data.index[0]
            test_end = test_data.index[-1]

            print(f"\n{'='*70}")
            print(f"Window {window_num}/{len(windows)}")
            print(f"  Train: {train_start} to {train_end} ({len(train_data)} candles)")
            print(f"  Test:  {test_start} to {test_end} ({len(test_data)} candles)")
            print(f"{'='*70}")

            # Optimize on train
            best_params = self.optimize_window(train_data, window_num, len(windows))

            # Test on out-of-sample
            print(f"  Testing on out-of-sample data...")
            test_metrics = self.evaluate_individual(best_params, test_data)

            if test_metrics:
                print(f"  ✓ Test ROI: {test_metrics['roi']:.2f}% | Trades: {test_metrics['num_trades']} | Win Rate: {test_metrics['win_rate']*100:.1f}%")

                results.append({
                    'window': window_num,
                    'train_start': train_start,
                    'train_end': train_end,
                    'test_start': test_start,
                    'test_end': test_end,
                    'params': best_params,
                    'test_roi': test_metrics['roi'],
                    'test_trades': test_metrics['num_trades'],
                    'test_win_rate': test_metrics['win_rate'],
                    'test_max_dd': test_metrics['max_dd'],
                    'test_sharpe': test_metrics['sharpe']
                })
            else:
                print(f"  ✗ Test failed (insufficient trades)")
                results.append({
                    'window': window_num,
                    'test_roi': 0.0,
                    'test_trades': 0,
                    'test_win_rate': 0.0,
                    'test_max_dd': 0.0,
                    'test_sharpe': 0.0
                })

        # Final out-of-sample test
        print(f"\n{'='*70}")
        print("FINAL OUT-OF-SAMPLE VALIDATION")
        print(f"{'='*70}")
        print(f"Testing on held-out data: {self.final_test_data.index[0]} to {self.final_test_data.index[-1]}")
        print(f"({len(self.final_test_data)} candles, {len(self.final_test_data)/24:.1f} days)")

        # Average the best parameters from all windows
        avg_params = []
        for i in range(5):
            param_values = [r['params'][i] for r in results if 'params' in r]
            avg_params.append(np.mean(param_values))

        final_metrics = self.evaluate_individual(avg_params, self.final_test_data)

        return results, final_metrics, avg_params


def main():
    """Main execution"""
    print("\n" + "="*70)
    print("🎯 WALK-FORWARD VALIDATION - ROBUSTNESS TEST")
    print("="*70)

    # Load data
    print("\n[1] Loading historical data...")
    df = load_data(DATA_FILE)
    if df.empty:
        print("ERROR: Failed to load data")
        return

    print(f"    ✓ Loaded {len(df)} candles")

    # Run walk-forward
    validator = WalkForwardValidator(df)
    results, final_metrics, avg_params = validator.run_walk_forward()

    # Display summary
    print("\n" + "="*70)
    print("📊 WALK-FORWARD VALIDATION SUMMARY")
    print("="*70)

    successful_windows = [r for r in results if r['test_trades'] > 0]

    if successful_windows:
        avg_roi = np.mean([r['test_roi'] for r in successful_windows])
        std_roi = np.std([r['test_roi'] for r in successful_windows])
        avg_trades = np.mean([r['test_trades'] for r in successful_windows])
        avg_win_rate = np.mean([r['test_win_rate'] for r in successful_windows])
        avg_dd = np.mean([r['test_max_dd'] for r in successful_windows])

        print(f"\nOut-of-Sample Performance Across {len(successful_windows)} Windows:")
        print(f"  Average ROI:      {avg_roi:.2f}% (±{std_roi:.2f}%)")
        print(f"  Average Trades:   {avg_trades:.1f}")
        print(f"  Average Win Rate: {avg_win_rate*100:.1f}%")
        print(f"  Average Max DD:   {avg_dd*100:.2f}%")

        print(f"\nConsistency Analysis:")
        positive_windows = sum(1 for r in successful_windows if r['test_roi'] > 0)
        print(f"  Profitable windows: {positive_windows}/{len(successful_windows)} ({positive_windows/len(successful_windows)*100:.1f}%)")

    # Final validation
    if final_metrics:
        print(f"\n{'='*70}")
        print("🏆 FINAL OUT-OF-SAMPLE VALIDATION (Completely Unseen Data)")
        print(f"{'='*70}")
        print(f"  ROI:       {final_metrics['roi']:.2f}%")
        print(f"  Trades:    {final_metrics['num_trades']}")
        print(f"  Win Rate:  {final_metrics['win_rate']*100:.1f}%")
        print(f"  Max DD:    {final_metrics['max_dd']*100:.2f}%")
        print(f"  Sharpe:    {final_metrics['sharpe']:.2f}")

        print(f"\n📊 Average Parameters Across All Windows:")
        param_names = ['squeeze_threshold', 'breakout_multiplier', 'volume_multiplier',
                      'trail_multiplier', 'profit_target_multiplier']
        for name, value in zip(param_names, avg_params):
            print(f"  {name:25s}: {value:.4f}")

        # Verdict
        print(f"\n{'='*70}")
        print("🎓 VERDICT")
        print(f"{'='*70}")

        if final_metrics['roi'] > 5 and final_metrics['win_rate'] > 0.5:
            print("✅ ROBUST STRATEGY - Performs well on unseen data")
            print("   The strategy shows consistent out-of-sample performance.")
            print("   Safe to use for paper trading.")
        elif final_metrics['roi'] > 0:
            print("⚠️  MARGINALLY ROBUST - Modest out-of-sample performance")
            print("   The strategy is profitable but may need further tuning.")
        else:
            print("❌ OVERFITTED - Poor out-of-sample performance")
            print("   Parameters may be curve-fitted to historical data.")
            print("   Do NOT use for live trading without further optimization.")

    print("\n" + "="*70)


if __name__ == '__main__':
    main()
