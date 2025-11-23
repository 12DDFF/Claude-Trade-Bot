"""
Multi-Dimensional Parameter Optimization Module
Tests different combinations of MA periods, Stop Loss percentage, and RSI filter bands
to find the optimal parameters.
"""

import pandas as pd
import os
import numpy as np
from backtester import run_backtest, INITIAL_CAPITAL, DATA_FILE
import warnings

warnings.simplefilter(action='ignore', category=pd.errors.SettingWithCopyWarning)

# --- Configuration ---
# Parameter ranges to test for multi-dimensional optimization
FAST_MA_RANGE = range(5, 50, 5)   # 5, 10, 15, ..., 45
SLOW_MA_RANGE = range(50, 200, 20)  # 50, 70, 90, ..., 190

# New optimization ranges
SL_PERCENT_RANGE = [0.003, 0.005, 0.007, 0.01, 0.015]  # 0.3% to 1.5% Stop Loss
RSI_OVERBOUGHT_RANGE = [65.0, 70.0, 75.0, 80.0]
RSI_OVERSOLD_RANGE = [35.0, 30.0, 25.0, 20.0]


def load_data(file_path):
    """Loads historical data from CSV."""
    try:
        if os.path.exists(file_path):
            print(f"-> Loading historical data from {file_path}...")
            df = pd.read_csv(file_path, index_col='timestamp', parse_dates=True)
            return df
        else:
            print(f"ERROR: {file_path} not found. Please run backtester.py first to generate the data file.")
            return pd.DataFrame()
    except Exception as e:
        print(f"Error loading data: {e}")
        return pd.DataFrame()


def run_single_backtest(df, fast_period, slow_period, sl_percent, rsi_ob, rsi_os):
    """
    Runs a single backtest with given parameters and returns profit and trade count.
    Uses the backtester's run_backtest function with all optimized parameters.
    
    :param df: DataFrame with historical OHLCV data
    :param fast_period: Fast MA period
    :param slow_period: Slow MA period
    :param sl_percent: Stop loss percentage
    :param rsi_ob: RSI overbought threshold
    :param rsi_os: RSI oversold threshold
    :return: Tuple of (final_profit, total_trades)
    """
    # Suppress print output during optimization
    import sys
    from io import StringIO
    
    # Redirect stdout to suppress backtest print statements
    old_stdout = sys.stdout
    sys.stdout = StringIO()
    
    try:
        # Run backtest with all parameters
        result = run_backtest(df, fast_period, slow_period, sl_percent, rsi_ob, rsi_os)
        
        if result is None:
            return (0.0, 0)
        
        final_capital = result['final_capital']
        trades = result['trades']
        final_profit = final_capital - INITIAL_CAPITAL
        
        return (final_profit, len(trades))
    except Exception as e:
        # Restore stdout
        sys.stdout = old_stdout
        print(f"Error in backtest: {e}")
        return (0.0, 0)
    finally:
        # Restore stdout
        sys.stdout = old_stdout


def optimize_parameters(df):
    """
    Tests all parameter combinations across 5 dimensions and finds the best one.
    
    :param df: DataFrame with historical OHLCV data
    :return: Dictionary with best parameters and results
    """
    print("="*70)
    print("🔍 Multi-Dimensional Parameter Optimization - MA Crossover Strategy")
    print("="*70)
    
    # Calculate total combinations
    fast_count = len(list(FAST_MA_RANGE))
    slow_count = len(list(SLOW_MA_RANGE))
    sl_count = len(SL_PERCENT_RANGE)
    rsi_ob_count = len(RSI_OVERBOUGHT_RANGE)
    rsi_os_count = len(RSI_OVERSOLD_RANGE)
    
    total_combinations = fast_count * slow_count * sl_count * rsi_ob_count * rsi_os_count
    
    print(f"Testing Parameters:")
    print(f"  Fast MA: {fast_count} values")
    print(f"  Slow MA: {slow_count} values")
    print(f"  Stop Loss: {sl_count} values")
    print(f"  RSI Overbought: {rsi_ob_count} values")
    print(f"  RSI Oversold: {rsi_os_count} values")
    print(f"\nTotal combinations: {total_combinations:,}")
    print("="*70 + "\n")
    
    best_roi = float('-inf')
    best_params = None
    best_profit = 0.0
    best_trades = 0
    results = []
    
    current = 0
    
    # Nested loops for all 5 parameters
    for fast_period in FAST_MA_RANGE:
        for slow_period in SLOW_MA_RANGE:
            # Ensure fast < slow
            if fast_period >= slow_period:
                continue
            
            for sl_percent in SL_PERCENT_RANGE:
                for rsi_ob in RSI_OVERBOUGHT_RANGE:
                    for rsi_os in RSI_OVERSOLD_RANGE:
                        # Ensure oversold < overbought
                        if rsi_os >= rsi_ob:
                            continue
                        
                        current += 1
                        if current % 10 == 0 or current == 1:
                            print(f"[{current}/{total_combinations}] Testing: Fast={fast_period}, Slow={slow_period}, "
                                  f"SL={sl_percent*100:.1f}%, RSI_OB={rsi_ob:.0f}, RSI_OS={rsi_os:.0f}...", end=' ')
                        
                        # Run backtest
                        profit, trade_count = run_single_backtest(df, fast_period, slow_period, sl_percent, rsi_ob, rsi_os)
                        roi = (profit / INITIAL_CAPITAL) * 100 if INITIAL_CAPITAL != 0 else 0
                        
                        results.append({
                            'fast_period': fast_period,
                            'slow_period': slow_period,
                            'sl_percent': sl_percent,
                            'rsi_ob': rsi_ob,
                            'rsi_os': rsi_os,
                            'profit': profit,
                            'roi': roi,
                            'trades': trade_count
                        })
                        
                        if current % 10 == 0 or current == 1:
                            print(f"ROI: {roi:.2f}% | Profit: ${profit:.2f} | Trades: {trade_count}")
                        
                        # Track best result
                        if roi > best_roi:
                            best_roi = roi
                            best_params = (fast_period, slow_period, sl_percent, rsi_ob, rsi_os)
                            best_profit = profit
                            best_trades = trade_count
                            
                            if current % 10 != 0 and current != 1:
                                print(f"[{current}] 🎯 NEW BEST: Fast={fast_period}, Slow={slow_period}, "
                                      f"SL={sl_percent*100:.1f}%, RSI_OB={rsi_ob:.0f}, RSI_OS={rsi_os:.0f} | "
                                      f"ROI: {roi:.2f}% | Profit: ${profit:.2f}")
    
    # Print results summary
    print("\n" + "="*70)
    print("--- Optimization Results ---")
    print("="*70)
    print(f"🏆 BEST PARAMETERS FOUND:")
    print(f"   Fast MA Period: {best_params[0]}")
    print(f"   Slow MA Period: {best_params[1]}")
    print(f"   Stop Loss: {best_params[2]*100:.1f}%")
    print(f"   RSI Overbought: {best_params[3]:.0f}")
    print(f"   RSI Oversold: {best_params[4]:.0f}")
    print(f"\n📊 Performance Metrics:")
    print(f"   ROI: {best_roi:.2f}%")
    print(f"   Profit: ${best_profit:,.2f}")
    print(f"   Total Trades: {best_trades}")
    print("="*70)
    
    # Save all results to CSV
    results_df = pd.DataFrame(results)
    results_df = results_df.sort_values('roi', ascending=False)
    results_df.to_csv('optimization_results.csv', index=False)
    print(f"\n-> All results saved to optimization_results.csv")
    print(f"-> Top 5 combinations:")
    top5 = results_df.head(5)[['fast_period', 'slow_period', 'sl_percent', 'rsi_ob', 'rsi_os', 'roi', 'profit', 'trades']]
    print(top5.to_string(index=False))
    
    return {
        'best_fast': best_params[0],
        'best_slow': best_params[1],
        'best_sl_percent': best_params[2],
        'best_rsi_ob': best_params[3],
        'best_rsi_os': best_params[4],
        'best_roi': best_roi,
        'best_profit': best_profit,
        'best_trades': best_trades,
        'all_results': results
    }


# --- Main Execution ---
if __name__ == '__main__':
    # Load historical data
    historical_data = load_data(DATA_FILE)
    
    if not historical_data.empty:
        print(f"-> Loaded {len(historical_data)} candles for optimization\n")
        
        # Run optimization
        results = optimize_parameters(historical_data)
        
        print("\n✅ Optimization complete.")
        print(f"\n💡 Update your live_trader.py with:")
        print(f"   FAST_MA_PERIOD = {results['best_fast']}")
        print(f"   SLOW_MA_PERIOD = {results['best_slow']}")
        print(f"   STOP_LOSS_PCT = {results['best_sl_percent']}")
        print(f"   RSI_OVERBOUGHT = {results['best_rsi_ob']:.0f}")
        print(f"   RSI_OVERSOLD = {results['best_rsi_os']:.0f}")
    else:
        print("\n❌ Failed to load data. Please run backtester.py first to generate history.csv")
