"""
Test Walk-Forward Optimizer

This script demonstrates how to use the walk-forward validation system
to prevent overfitting in trading strategy optimization.
"""

import pandas as pd
from walk_forward_optimizer import WalkForwardOptimizer
import json
import os

def main():
    # Check if history.csv exists
    data_file = '/Users/macbookpro/Desktop/Alpha Bot Claude/history.csv'

    if not os.path.exists(data_file):
        print("="*70)
        print("ERROR: history.csv not found!")
        print("="*70)
        print("\nTo generate historical data, run:")
        print("  python backtester.py")
        print("\nThis will fetch historical data from Bitget and save to history.csv")
        print("="*70)
        return

    # Load data
    print("="*70)
    print("LOADING DATA")
    print("="*70)
    df = pd.read_csv(data_file, parse_dates=['timestamp'])
    df.set_index('timestamp', inplace=True)

    print(f"Loaded {len(df)} candles")
    print(f"Date range: {df.index[0]} to {df.index[-1]}")
    print(f"Time span: {(df.index[-1] - df.index[0]).days} days")

    # Check if we have enough data
    min_candles_needed = 2160 + 720 + 200  # train + test + buffer
    if len(df) < min_candles_needed:
        print(f"\nWARNING: Only {len(df)} candles available.")
        print(f"Recommended minimum: {min_candles_needed} candles")
        print(f"\nReducing window sizes for this dataset...")

        # Use smaller windows for limited data
        train_window = min(600, int(len(df) * 0.5))
        test_window = min(200, int(len(df) * 0.2))
        step_size = min(200, int(len(df) * 0.15))
    else:
        # Use standard windows for adequate data
        train_window = 2160  # 90 days @ 1hr
        test_window = 720    # 30 days @ 1hr
        step_size = 720      # Step 30 days

    # Initialize optimizer
    print("\n" + "="*70)
    print("INITIALIZING WALK-FORWARD OPTIMIZER")
    print("="*70)

    optimizer = WalkForwardOptimizer(
        data=df,
        train_window_candles=train_window,
        test_window_candles=test_window,
        step_size_candles=step_size,
        out_of_sample_pct=0.20
    )

    # Run walk-forward validation
    print("\n" + "="*70)
    print("RUNNING WALK-FORWARD VALIDATION")
    print("="*70)
    print("\nThis may take several minutes depending on data size...")
    print("Each window will optimize ~150 parameter combinations.\n")

    results = optimizer.run_walk_forward()

    if results is None:
        print("\nERROR: Walk-forward validation failed!")
        return

    # Generate report
    print("\n" + "="*70)
    print("GENERATING VALIDATION REPORT")
    print("="*70)

    report = optimizer.generate_validation_report(results)
    print(report)

    # Save results to JSON
    print("\n" + "="*70)
    print("SAVING RESULTS")
    print("="*70)

    # Prepare results for JSON (exclude trades list for cleaner output)
    save_results = {
        'final_params': results['final_params'],
        'num_windows': results['num_windows'],
        'positive_test_windows': results['positive_test_windows'],
        'train_sharpe_mean': results['train_sharpe_mean'],
        'train_sharpe_std': results['train_sharpe_std'],
        'train_roi_mean': results['train_roi_mean'],
        'test_sharpe_mean': results['test_sharpe_mean'],
        'test_sharpe_std': results['test_sharpe_std'],
        'test_roi_mean': results['test_roi_mean'],
        'test_roi_std': results['test_roi_std'],
        'test_dd_mean': results['test_dd_mean'],
        'test_dd_worst': results['test_dd_worst'],
        'out_of_sample': {
            'sharpe_ratio': results['out_of_sample'].get('sharpe_ratio', 0),
            'roi': results['out_of_sample'].get('roi', 0),
            'max_drawdown': results['out_of_sample'].get('max_drawdown', 0),
            'win_rate': results['out_of_sample'].get('win_rate', 0),
            'profit_factor': results['out_of_sample'].get('profit_factor', 0),
            'num_trades': results['out_of_sample'].get('num_trades', 0)
        }
    }

    # Save to JSON
    output_file = '/Users/macbookpro/Desktop/Alpha Bot Claude/walk_forward_results.json'
    with open(output_file, 'w') as f:
        json.dump(save_results, f, indent=2, default=str)

    print(f"Results saved to: {output_file}")

    # Save detailed report to text file
    report_file = '/Users/macbookpro/Desktop/Alpha Bot Claude/walk_forward_report.txt'
    with open(report_file, 'w') as f:
        f.write(report)

    print(f"Report saved to: {report_file}")

    # Print recommendations
    print("\n" + "="*70)
    print("NEXT STEPS")
    print("="*70)
    print("\n1. Review the validation report above")
    print("2. Check walk_forward_results.json for detailed metrics")
    print("3. If deployment recommendation is positive, update live_trader.py:")
    print(f"\n   FAST_MA_PERIOD = {results['final_params']['fast']}")
    print(f"   SLOW_MA_PERIOD = {results['final_params']['slow']}")
    print(f"   STOP_LOSS_PCT = {results['final_params']['sl_pct']}")
    print(f"   RSI_OVERBOUGHT = {results['final_params']['rsi_ob']:.0f}")
    print(f"   RSI_OVERSOLD = {results['final_params']['rsi_os']:.0f}")
    print("\n4. Start with paper trading to verify live performance")
    print("="*70)


if __name__ == '__main__':
    main()
