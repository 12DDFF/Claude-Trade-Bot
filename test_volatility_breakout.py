"""
Test script for Volatility Breakout strategy
"""
import pandas as pd
import sys
import os
sys.path.append('/Users/macbookpro/Desktop/Alpha Bot Claude')

from strategies.volatility_breakout import VolatilityBreakoutStrategy, StrategyConfig

def test_strategy():
    """Test the Volatility Breakout strategy"""

    print("=" * 80)
    print("VOLATILITY BREAKOUT STRATEGY TEST")
    print("=" * 80)

    # Check if history.csv exists
    history_file = '/Users/macbookpro/Desktop/Alpha Bot Claude/history.csv'
    if not os.path.exists(history_file):
        print(f"\nERROR: {history_file} not found!")
        print("Please ensure you have historical data to test the strategy.")
        return

    # Load sample data
    print("\n[1] Loading historical data...")
    df = pd.read_csv(history_file, parse_dates=['timestamp'])
    df.set_index('timestamp', inplace=True)
    print(f"    Loaded {len(df)} rows of data")
    print(f"    Date range: {df.index[0]} to {df.index[-1]}")

    # Initialize strategy
    print("\n[2] Initializing strategy...")
    config = StrategyConfig()
    strategy = VolatilityBreakoutStrategy(config)

    print(f"\n    Strategy Configuration:")
    print(f"    - BB Period: {config.bb_period}")
    print(f"    - BB Std Dev: {config.bb_std}")
    print(f"    - Squeeze Threshold: {config.squeeze_threshold * 100}%")
    print(f"    - ATR Period: {config.atr_period}")
    print(f"    - ATR Breakout Multiplier: {config.breakout_multiplier}x")
    print(f"    - EMA Period: {config.ema_period}")
    print(f"    - RSI Period: {config.rsi_period}")
    print(f"    - Volume Multiplier: {config.volume_multiplier}x")
    print(f"    - Trail Multiplier: {config.trail_multiplier}x ATR")
    print(f"    - Profit Target: {config.profit_target_multiplier}x ATR")
    print(f"    - Hard Stop Loss: {config.stop_loss_pct * 100}%")

    # Calculate indicators
    print("\n[3] Calculating indicators...")
    df_with_indicators = strategy.calculate_indicators(df)
    print("    Indicators calculated successfully!")

    # Check for NaN values
    required_cols = ['bb_upper', 'bb_lower', 'bb_width', 'atr', 'atr_ma', 'ema', 'rsi', 'volume_ma']
    nan_counts = df_with_indicators[required_cols].isna().sum()
    print(f"\n    NaN values per indicator:")
    for col in required_cols:
        print(f"    - {col}: {nan_counts[col]}")

    # Get signal
    print("\n[4] Generating trading signal...")
    signal = strategy.get_signal(df_with_indicators)
    print(f"    Current Signal: {signal}")

    # Display latest indicators
    print("\n[5] Latest Indicator Values (Last 5 bars):")
    print("=" * 80)
    display_cols = ['close', 'bb_upper', 'bb_lower', 'bb_width', 'atr', 'atr_ma', 'ema', 'rsi', 'volume', 'volume_ma']
    latest_data = df_with_indicators[display_cols].tail(5)
    pd.set_option('display.max_columns', None)
    pd.set_option('display.width', None)
    pd.set_option('display.precision', 2)
    print(latest_data.to_string())

    # Analyze latest bar for entry conditions
    print("\n[6] Entry Condition Analysis (Latest Bar):")
    print("=" * 80)
    latest = df_with_indicators.iloc[-1]

    squeeze_active = latest['bb_width'] < config.squeeze_threshold
    atr_breakout = latest['atr'] > (latest['atr_ma'] * config.breakout_multiplier)
    volume_surge = latest['volume'] > (latest['volume_ma'] * config.volume_multiplier)
    price_above_ema = latest['close'] > latest['ema']
    price_below_ema = latest['close'] < latest['ema']
    rsi_bullish = config.rsi_bullish_min < latest['rsi'] < config.rsi_bullish_max
    rsi_bearish = config.rsi_bearish_min < latest['rsi'] < config.rsi_bearish_max
    breakout_long = latest['close'] > latest['bb_upper']
    breakout_short = latest['close'] < latest['bb_lower']

    print(f"Setup Conditions:")
    print(f"  - Squeeze Active (BB width < {config.squeeze_threshold*100}%): {squeeze_active} [{latest['bb_width']:.4f}]")
    print(f"  - ATR Breakout (ATR > {config.breakout_multiplier}x MA): {atr_breakout} [{latest['atr']:.2f} vs {latest['atr_ma']:.2f}]")
    print(f"  - Volume Surge (Vol > {config.volume_multiplier}x MA): {volume_surge} [{latest['volume']:.0f} vs {latest['volume_ma']:.0f}]")

    print(f"\nLONG Conditions:")
    print(f"  - Price > EMA: {price_above_ema} [{latest['close']:.2f} vs {latest['ema']:.2f}]")
    print(f"  - RSI Bullish ({config.rsi_bullish_min}-{config.rsi_bullish_max}): {rsi_bullish} [{latest['rsi']:.2f}]")
    print(f"  - Price > BB Upper: {breakout_long} [{latest['close']:.2f} vs {latest['bb_upper']:.2f}]")

    print(f"\nSHORT Conditions:")
    print(f"  - Price < EMA: {price_below_ema} [{latest['close']:.2f} vs {latest['ema']:.2f}]")
    print(f"  - RSI Bearish ({config.rsi_bearish_min}-{config.rsi_bearish_max}): {rsi_bearish} [{latest['rsi']:.2f}]")
    print(f"  - Price < BB Lower: {breakout_short} [{latest['close']:.2f} vs {latest['bb_lower']:.2f}]")

    # Test position sizing
    print("\n[7] Position Sizing Test:")
    print("=" * 80)
    account_balance = 1000.0
    entry_price = latest['close']
    atr = latest['atr']

    position_size = strategy.calculate_position_size(account_balance, entry_price, atr)
    leverage_used = position_size / account_balance

    print(f"Account Balance: ${account_balance:.2f}")
    print(f"Entry Price: ${entry_price:.2f}")
    print(f"Current ATR: ${atr:.2f}")
    print(f"Position Size: ${position_size:.2f}")
    print(f"Effective Leverage: {leverage_used:.2f}x")
    print(f"Risk Amount (2%): ${account_balance * 0.02:.2f}")

    # Scan for historical signals
    print("\n[8] Scanning Historical Signals (Last 100 bars):")
    print("=" * 80)

    signals_found = []
    for i in range(len(df_with_indicators) - 100, len(df_with_indicators)):
        if i < max(config.bb_period, config.atr_ma_period, config.ema_period) + 10:
            continue

        temp_df = df_with_indicators.iloc[:i+1].copy()
        test_strategy = VolatilityBreakoutStrategy(config)
        sig = test_strategy.get_signal(temp_df)

        if sig in ['BUY', 'SELL']:
            signals_found.append({
                'timestamp': temp_df.index[-1],
                'signal': sig,
                'price': temp_df.iloc[-1]['close'],
                'bb_width': temp_df.iloc[-1]['bb_width'],
                'atr': temp_df.iloc[-1]['atr'],
                'rsi': temp_df.iloc[-1]['rsi']
            })

    if signals_found:
        print(f"Found {len(signals_found)} signals in last 100 bars:")
        for sig in signals_found[-5:]:  # Show last 5
            print(f"  {sig['timestamp']} | {sig['signal']:4s} | Price: ${sig['price']:.2f} | BB Width: {sig['bb_width']:.4f} | ATR: ${sig['atr']:.2f} | RSI: {sig['rsi']:.2f}")
    else:
        print("No signals found in last 100 bars")

    print("\n" + "=" * 80)
    print("TEST COMPLETED SUCCESSFULLY!")
    print("=" * 80)


if __name__ == '__main__':
    test_strategy()
