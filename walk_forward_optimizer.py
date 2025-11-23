"""
Walk-Forward Validation System
Prevents overfitting by testing strategy parameters on truly out-of-sample data.

This module implements a rolling window approach where:
1. Parameters are optimized on a training window
2. Validated on an unseen test window
3. Process repeats across multiple time periods
4. Final validation on completely held-out data
"""

import pandas as pd
import numpy as np
from typing import List, Tuple, Dict
import sys
from datetime import datetime
import json
from io import StringIO

# Import backtester
sys.path.append('/Users/macbookpro/Desktop/Alpha Bot Claude')
from backtester import run_backtest, INITIAL_CAPITAL


class WalkForwardOptimizer:
    """
    Walk-Forward Optimizer for trading strategy validation.

    Implements a time-series cross-validation approach that prevents overfitting
    by ensuring parameters are tested on data they've never seen during optimization.
    """

    def __init__(self,
                 data: pd.DataFrame,
                 train_window_candles: int = 2160,  # 90 days @ 1hr
                 test_window_candles: int = 720,     # 30 days @ 1hr
                 step_size_candles: int = 720,       # Step 30 days
                 out_of_sample_pct: float = 0.20):
        """
        Initialize walk-forward optimizer.

        :param data: Full historical DataFrame with OHLCV data
        :param train_window_candles: Number of candles for training window
        :param test_window_candles: Number of candles for test window
        :param step_size_candles: Number of candles to step forward each iteration
        :param out_of_sample_pct: Percentage of data to hold out for final validation
        """
        self.data = data.copy()
        self.train_window = train_window_candles
        self.test_window = test_window_candles
        self.step_size = step_size_candles
        self.out_of_sample_pct = out_of_sample_pct

        # Split data into optimization data and final out-of-sample test
        split_idx = int(len(self.data) * (1 - out_of_sample_pct))
        self.optimization_data = self.data.iloc[:split_idx].copy()
        self.out_of_sample_data = self.data.iloc[split_idx:].copy()

        print(f"Walk-Forward Optimizer initialized:")
        print(f"  Total data: {len(self.data)} candles")
        print(f"  Optimization data: {len(self.optimization_data)} candles")
        print(f"  Out-of-sample data: {len(self.out_of_sample_data)} candles ({out_of_sample_pct*100:.0f}%)")
        print(f"  Train window: {train_window_candles} candles")
        print(f"  Test window: {test_window_candles} candles")
        print(f"  Step size: {step_size_candles} candles\n")

    def create_windows(self) -> List[Tuple[pd.DataFrame, pd.DataFrame]]:
        """
        Create rolling train/test windows.

        Returns list of (train_data, test_data) tuples.
        Each window slides forward by step_size candles.
        """
        windows = []
        data_len = len(self.optimization_data)

        # Calculate window positions
        start = 0
        while start + self.train_window + self.test_window <= data_len:
            train_end = start + self.train_window
            test_end = train_end + self.test_window

            train_data = self.optimization_data.iloc[start:train_end].copy()
            test_data = self.optimization_data.iloc[train_end:test_end].copy()

            windows.append((train_data, test_data))

            # Move forward by step size
            start += self.step_size

        return windows

    def _optimize_grid_search(self, train_data: pd.DataFrame) -> Dict:
        """
        Grid search with REDUCED parameter space to prevent overfitting.

        Uses coarse granularity to test fundamental relationships,
        not fine-tune to noise.
        """
        best_fitness = float('-inf')
        best_params = None
        best_metrics = None

        # REDUCED granularity to speed up optimization and prevent overfitting
        fast_range = range(5, 50, 10)  # 5, 15, 25, 35, 45 (5 values)
        slow_range = range(50, 200, 30)  # 50, 80, 110, 140, 170 (5 values)
        sl_range = [0.005, 0.01, 0.015]  # 3 values
        rsi_ob_range = [70.0, 75.0]  # 2 values
        rsi_os_range = [25.0, 30.0]  # 2 values

        total = 0
        for fast in fast_range:
            for slow in slow_range:
                if fast >= slow:
                    continue

                for sl_pct in sl_range:
                    for rsi_ob in rsi_ob_range:
                        for rsi_os in rsi_os_range:
                            if rsi_os >= rsi_ob:
                                continue

                            total += 1

                            # Calculate metrics for this parameter set
                            metrics = self._calculate_metrics(
                                train_data, fast, slow, sl_pct, rsi_ob, rsi_os
                            )

                            # Skip if backtest failed
                            if metrics is None:
                                continue

                            # Calculate composite fitness
                            fitness = self._calculate_fitness(metrics)

                            if fitness > best_fitness:
                                best_fitness = fitness
                                best_params = {
                                    'fast': fast,
                                    'slow': slow,
                                    'sl_pct': sl_pct,
                                    'rsi_ob': rsi_ob,
                                    'rsi_os': rsi_os
                                }
                                best_metrics = metrics

        return {
            'params': best_params,
            'fitness': best_fitness,
            'metrics': best_metrics,
            'combinations_tested': total
        }

    def optimize_window(self, train_data: pd.DataFrame) -> Dict:
        """
        Optimize parameters on training data.

        :param train_data: Training DataFrame
        :return: Dictionary with best parameters and metrics
        """
        return self._optimize_grid_search(train_data)

    def validate_window(self, test_data: pd.DataFrame, params: Dict) -> Dict:
        """
        Test parameters on unseen test data.

        :param test_data: Test DataFrame (never seen during optimization)
        :param params: Parameters to test
        :return: Dictionary with validation metrics
        """
        metrics = self._calculate_metrics(
            test_data,
            params['fast'],
            params['slow'],
            params['sl_pct'],
            params['rsi_ob'],
            params['rsi_os']
        )

        return metrics

    def _calculate_metrics(self, data: pd.DataFrame, fast: int, slow: int,
                          sl_pct: float, rsi_ob: float, rsi_os: float) -> Dict:
        """
        Calculate comprehensive metrics by running backtest.

        Suppresses output and extracts all relevant performance metrics.
        """
        # Suppress backtest output
        old_stdout = sys.stdout
        sys.stdout = StringIO()

        try:
            result = run_backtest(data, fast, slow, sl_pct, rsi_ob, rsi_os)

            if result is None:
                sys.stdout = old_stdout
                return None

            # Extract metrics
            final_capital = result['final_capital']
            profit = result['profit']
            roi = result['roi']
            trades = result['trades']

            # Calculate additional metrics
            sharpe = self._calculate_sharpe(trades)
            max_dd = self._calculate_max_drawdown(final_capital, trades)
            win_rate = self._calculate_win_rate(trades)
            profit_factor = self._calculate_profit_factor(trades)

            metrics = {
                'final_capital': final_capital,
                'profit': profit,
                'roi': roi,
                'num_trades': len(trades),
                'sharpe_ratio': sharpe,
                'max_drawdown': max_dd,
                'win_rate': win_rate,
                'profit_factor': profit_factor,
                'trades': trades
            }

            sys.stdout = old_stdout
            return metrics

        except Exception as e:
            sys.stdout = old_stdout
            print(f"Error calculating metrics: {e}")
            return None

    def _calculate_sharpe(self, trades: List[Dict]) -> float:
        """
        Calculate annualized Sharpe ratio from trades.

        Assumes hourly candles for annualization.
        """
        if len(trades) < 2:
            return 0.0

        # Extract P&L from trades
        returns = []
        for trade in trades:
            if 'pnl_net' in trade:
                # Normalize return by initial capital
                ret = trade['pnl_net'] / INITIAL_CAPITAL
                returns.append(ret)

        if len(returns) < 2:
            return 0.0

        returns_array = np.array(returns)

        if np.std(returns_array) == 0:
            return 0.0

        # Annualize for hourly candles (365 days * 24 hours)
        periods_per_year = 365 * 24
        sharpe = (np.mean(returns_array) / np.std(returns_array)) * np.sqrt(periods_per_year)

        return sharpe

    def _calculate_max_drawdown(self, final_capital: float, trades: List[Dict]) -> float:
        """
        Calculate maximum drawdown percentage.

        Tracks equity curve through all trades.
        """
        if len(trades) < 1:
            return 0.0

        # Build equity curve
        equity = [INITIAL_CAPITAL]
        current_equity = INITIAL_CAPITAL

        for trade in trades:
            if 'pnl_net' in trade:
                current_equity += trade['pnl_net']
                equity.append(current_equity)

        # Calculate max drawdown
        peak = equity[0]
        max_dd = 0.0

        for value in equity:
            if value > peak:
                peak = value
            dd = ((peak - value) / peak) * 100 if peak > 0 else 0
            if dd > max_dd:
                max_dd = dd

        return max_dd

    def _calculate_win_rate(self, trades: List[Dict]) -> float:
        """Calculate percentage of winning trades."""
        if not trades:
            return 0.0

        wins = sum(1 for t in trades if t.get('pnl_net', 0) > 0)
        return (wins / len(trades)) * 100

    def _calculate_profit_factor(self, trades: List[Dict]) -> float:
        """Calculate gross profit / gross loss ratio."""
        gross_profit = sum(t.get('pnl_net', 0) for t in trades if t.get('pnl_net', 0) > 0)
        gross_loss = abs(sum(t.get('pnl_net', 0) for t in trades if t.get('pnl_net', 0) < 0))

        if gross_loss == 0:
            return gross_profit if gross_profit > 0 else 1.0

        return gross_profit / gross_loss

    def _calculate_fitness(self, metrics: Dict) -> float:
        """
        Composite fitness function to prevent overfitting.

        DO NOT optimize for profit alone! Use multiple objectives
        to find robust parameters that generalize well.

        Components:
        - Sharpe ratio (40%): Risk-adjusted returns
        - Max drawdown (30%): Risk management
        - Win rate (15%): Consistency
        - Profit factor (10%): Reward/risk ratio
        - Trade frequency penalty (5%): Avoid overtrading or undertrading
        """
        sharpe = metrics['sharpe_ratio']
        max_dd = abs(metrics['max_drawdown'])
        win_rate = metrics['win_rate']
        profit_factor = metrics['profit_factor']
        num_trades = metrics['num_trades']

        # Normalize scores to 0-1 range
        sharpe_score = max(sharpe, 0) / 3.0  # Cap at 3.0
        dd_score = 1.0 / (1.0 + max_dd / 20.0)  # Penalize drawdowns > 20%
        win_score = win_rate / 100.0
        pf_score = min(profit_factor, 3.0) / 3.0  # Cap at 3.0

        # Trade frequency penalty
        if num_trades < 10:
            # Too few trades - not enough statistical significance
            trade_penalty = num_trades / 10.0
        elif num_trades > 100:
            # Too many trades - likely overfitting to noise
            trade_penalty = 1.0 - ((num_trades - 100) / 200.0)
            trade_penalty = max(trade_penalty, 0.5)
        else:
            # Good range of trades
            trade_penalty = 1.0

        # Weighted composite fitness
        fitness = (
            0.40 * sharpe_score +
            0.30 * dd_score +
            0.15 * win_score +
            0.10 * pf_score +
            0.05 * trade_penalty
        )

        return fitness

    def _select_final_parameters(self, all_params: List[Dict]) -> Dict:
        """
        Select final parameters using median approach.

        Takes median of each parameter across all windows to avoid
        selecting an outlier that worked well in one regime.
        """
        if not all_params:
            return None

        fast_values = [p['fast'] for p in all_params]
        slow_values = [p['slow'] for p in all_params]
        sl_values = [p['sl_pct'] for p in all_params]
        rsi_ob_values = [p['rsi_ob'] for p in all_params]
        rsi_os_values = [p['rsi_os'] for p in all_params]

        final_params = {
            'fast': int(np.median(fast_values)),
            'slow': int(np.median(slow_values)),
            'sl_pct': float(np.median(sl_values)),
            'rsi_ob': float(np.median(rsi_ob_values)),
            'rsi_os': float(np.median(rsi_os_values))
        }

        return final_params

    def _aggregate_results(self, train_results: List[Dict],
                          test_results: List[Dict],
                          all_params: List[Dict]) -> Dict:
        """
        Aggregate results across all windows.

        Computes mean and std of key metrics to assess consistency.
        """
        # Training metrics
        train_sharpe = [r['metrics']['sharpe_ratio'] for r in train_results if r['metrics']]
        train_roi = [r['metrics']['roi'] for r in train_results if r['metrics']]

        # Test metrics
        test_sharpe = [r['sharpe_ratio'] for r in test_results if r]
        test_roi = [r['roi'] for r in test_results if r]
        test_dd = [r['max_drawdown'] for r in test_results if r]

        # Count positive test windows
        positive_tests = sum(1 for r in test_results if r and r['roi'] > 0)

        aggregated = {
            'num_windows': len(train_results),
            'positive_test_windows': positive_tests,
            'train_sharpe_mean': np.mean(train_sharpe) if train_sharpe else 0.0,
            'train_sharpe_std': np.std(train_sharpe) if train_sharpe else 0.0,
            'train_roi_mean': np.mean(train_roi) if train_roi else 0.0,
            'test_sharpe_mean': np.mean(test_sharpe) if test_sharpe else 0.0,
            'test_sharpe_std': np.std(test_sharpe) if test_sharpe else 0.0,
            'test_roi_mean': np.mean(test_roi) if test_roi else 0.0,
            'test_roi_std': np.std(test_roi) if test_roi else 0.0,
            'test_dd_mean': np.mean(test_dd) if test_dd else 0.0,
            'test_dd_worst': max(test_dd) if test_dd else 0.0
        }

        return aggregated

    def run_walk_forward(self) -> Dict:
        """
        Main orchestration: Run full walk-forward analysis.

        Returns comprehensive results including:
        - Training performance per window
        - Test performance per window
        - Aggregated statistics
        - Final out-of-sample validation
        - Recommended parameters
        """
        print("="*70)
        print("WALK-FORWARD VALIDATION")
        print("="*70)

        # Create windows
        windows = self.create_windows()
        print(f"\nCreated {len(windows)} train/test windows")

        if len(windows) == 0:
            print("ERROR: Not enough data to create windows!")
            return None

        train_results = []
        test_results = []
        all_params = []

        # Process each window
        for i, (train_data, test_data) in enumerate(windows, 1):
            print(f"\n{'='*70}")
            print(f"WINDOW {i}/{len(windows)}")
            print(f"{'='*70}")
            print(f"Train: {train_data.index[0]} to {train_data.index[-1]} ({len(train_data)} candles)")
            print(f"Test:  {test_data.index[0]} to {test_data.index[-1]} ({len(test_data)} candles)")

            # Optimize on training data
            print(f"\nOptimizing on training data...")
            train_result = self.optimize_window(train_data)

            if train_result['params'] is None:
                print("WARNING: Optimization failed for this window, skipping...")
                continue

            print(f"Best parameters found:")
            print(f"  Fast MA: {train_result['params']['fast']}")
            print(f"  Slow MA: {train_result['params']['slow']}")
            print(f"  Stop Loss: {train_result['params']['sl_pct']*100:.2f}%")
            print(f"  RSI OB: {train_result['params']['rsi_ob']:.0f}")
            print(f"  RSI OS: {train_result['params']['rsi_os']:.0f}")
            print(f"  Fitness: {train_result['fitness']:.4f}")
            print(f"  Train Sharpe: {train_result['metrics']['sharpe_ratio']:.2f}")
            print(f"  Train ROI: {train_result['metrics']['roi']:.2f}%")

            # Validate on test data
            print(f"\nValidating on test data...")
            test_result = self.validate_window(test_data, train_result['params'])

            if test_result is None:
                print("WARNING: Validation failed for this window, skipping...")
                continue

            print(f"Test results:")
            print(f"  Test Sharpe: {test_result['sharpe_ratio']:.2f}")
            print(f"  Test ROI: {test_result['roi']:.2f}%")
            print(f"  Max Drawdown: {test_result['max_drawdown']:.2f}%")
            print(f"  Win Rate: {test_result['win_rate']:.1f}%")

            # Store results
            train_results.append(train_result)
            test_results.append(test_result)
            all_params.append(train_result['params'])

        # Select final parameters
        print(f"\n{'='*70}")
        print("PARAMETER SELECTION")
        print(f"{'='*70}")
        final_params = self._select_final_parameters(all_params)
        print(f"Final parameters (median across windows):")
        print(f"  Fast MA: {final_params['fast']}")
        print(f"  Slow MA: {final_params['slow']}")
        print(f"  Stop Loss: {final_params['sl_pct']*100:.2f}%")
        print(f"  RSI OB: {final_params['rsi_ob']:.0f}")
        print(f"  RSI OS: {final_params['rsi_os']:.0f}")

        # Aggregate results
        aggregated = self._aggregate_results(train_results, test_results, all_params)

        # Final out-of-sample test
        print(f"\n{'='*70}")
        print("FINAL OUT-OF-SAMPLE VALIDATION")
        print(f"{'='*70}")
        print(f"Testing on completely held-out data:")
        print(f"  Period: {self.out_of_sample_data.index[0]} to {self.out_of_sample_data.index[-1]}")
        print(f"  Candles: {len(self.out_of_sample_data)}")

        oos_result = self.validate_window(self.out_of_sample_data, final_params)

        if oos_result:
            print(f"\nOut-of-sample performance:")
            print(f"  Sharpe Ratio: {oos_result['sharpe_ratio']:.2f}")
            print(f"  ROI: {oos_result['roi']:.2f}%")
            print(f"  Max Drawdown: {oos_result['max_drawdown']:.2f}%")
            print(f"  Win Rate: {oos_result['win_rate']:.1f}%")
            print(f"  Profit Factor: {oos_result['profit_factor']:.2f}")
            print(f"  Number of Trades: {oos_result['num_trades']}")

        # Compile final results
        results = {
            'final_params': final_params,
            'train_results': train_results,
            'test_results': test_results,
            'out_of_sample': oos_result if oos_result else {},
            **aggregated
        }

        return results

    def generate_validation_report(self, aggregated_results: Dict) -> str:
        """
        Generate comprehensive validation report.

        Provides clear assessment of strategy viability and overfitting risk.
        """
        report = f"""
╔══════════════════════════════════════════════════════════════╗
║         WALK-FORWARD VALIDATION REPORT                       ║
╚══════════════════════════════════════════════════════════════╝

OVERVIEW:
  Number of Windows: {aggregated_results['num_windows']}
  Positive Test Windows: {aggregated_results['positive_test_windows']}
    ({aggregated_results['positive_test_windows']/aggregated_results['num_windows']*100:.1f}%)

IN-SAMPLE (TRAINING) PERFORMANCE:
  Sharpe Ratio: {aggregated_results['train_sharpe_mean']:.2f} ± {aggregated_results['train_sharpe_std']:.2f}
  ROI: {aggregated_results['train_roi_mean']:.2f}%

OUT-OF-SAMPLE (TEST) PERFORMANCE:
  Sharpe Ratio: {aggregated_results['test_sharpe_mean']:.2f} ± {aggregated_results['test_sharpe_std']:.2f}
  ROI: {aggregated_results['test_roi_mean']:.2f}% ± {aggregated_results['test_roi_std']:.2f}%
  Avg Max Drawdown: {aggregated_results['test_dd_mean']:.2f}%
  Worst Drawdown: {aggregated_results['test_dd_worst']:.2f}%

FINAL OUT-OF-SAMPLE TEST (NEVER SEEN):
  Sharpe Ratio: {aggregated_results['out_of_sample'].get('sharpe_ratio', 0):.2f}
  ROI: {aggregated_results['out_of_sample'].get('roi', 0):.2f}%
  Max Drawdown: {aggregated_results['out_of_sample'].get('max_drawdown', 0):.2f}%
  Win Rate: {aggregated_results['out_of_sample'].get('win_rate', 0):.1f}%
  Profit Factor: {aggregated_results['out_of_sample'].get('profit_factor', 0):.2f}
  Number of Trades: {aggregated_results['out_of_sample'].get('num_trades', 0)}

FINAL PARAMETERS FOR LIVE TRADING:
  Fast MA: {aggregated_results['final_params']['fast']}
  Slow MA: {aggregated_results['final_params']['slow']}
  Stop Loss: {aggregated_results['final_params']['sl_pct']*100:.2f}%
  RSI Overbought: {aggregated_results['final_params']['rsi_ob']:.0f}
  RSI Oversold: {aggregated_results['final_params']['rsi_os']:.0f}

OVERFITTING ASSESSMENT:
  Train/Test Sharpe Gap: {abs(aggregated_results['train_sharpe_mean'] - aggregated_results['test_sharpe_mean']):.2f}
    → Good if < 0.5 (parameters generalize well)
    → Warning if > 1.0 (possible overfitting)
    → Critical if > 2.0 (severe overfitting)

DEPLOYMENT RECOMMENDATION:
"""

        # Decision logic
        oos_sharpe = aggregated_results['out_of_sample'].get('sharpe_ratio', 0)
        oos_roi = aggregated_results['out_of_sample'].get('roi', 0)
        positive_pct = aggregated_results['positive_test_windows'] / aggregated_results['num_windows']

        if oos_sharpe < 0.5 or oos_roi < 0 or positive_pct < 0.6:
            recommendation = "❌ DO NOT DEPLOY - Strategy not viable"
        elif oos_sharpe < 1.0:
            recommendation = "⚠️  CAUTION - Marginal performance"
        elif oos_sharpe < 1.5:
            recommendation = "✓ ACCEPTABLE - Viable for paper trading"
        else:
            recommendation = "✓✓ GOOD - Suitable for live deployment"

        report += f"  {recommendation}\n"
        report += "╚══════════════════════════════════════════════════════════════╝\n"

        return report


if __name__ == '__main__':
    print("Walk-Forward Optimizer module loaded.")
    print("Import this module and use WalkForwardOptimizer class.")
