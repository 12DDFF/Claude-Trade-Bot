#!/usr/bin/env python3
"""Debug script to diagnose backtester zero values issue."""

import pandas as pd
from strategies.volatility_breakout import VolatilityBreakoutStrategy, StrategyConfig

# Load data
print("="*70)
print("DEBUGGING BACKTESTER ZERO VALUES ISSUE")
print("="*70)

print("\n[1] Loading historical data...")
df = pd.read_csv('history.csv', parse_dates=['timestamp'], index_col='timestamp')
print(f"    ✓ Loaded {len(df)} candles")
print(f"    Date range: {df.index[0]} to {df.index[-1]}")
print(f"    Price range: ${df['close'].min():.2f} - ${df['close'].max():.2f}")

# Initialize strategy
print("\n[2] Initializing strategy...")
config = StrategyConfig()
strategy = VolatilityBreakoutStrategy(config)
print(f"    ✓ Config: BB({config.bb_period},{config.bb_std}), ATR({config.atr_period}), EMA({config.ema_period})")

# Calculate indicators
print("\n[3] Calculating indicators...")
df = strategy.calculate_indicators(df)
min_periods = max(config.bb_period, config.atr_ma_period, config.ema_period) + 10
print(f"    ✓ Indicators calculated")
print(f"    Min periods needed: {min_periods}")
print(f"    Usable candles: {len(df) - min_periods}")

# Check for NaN in indicators
print("\n[4] Checking indicator validity...")
latest = df.iloc[-1]
required_cols = ['bb_upper', 'bb_lower', 'bb_width', 'atr', 'atr_ma', 'ema', 'rsi', 'volume_ma']
nan_cols = [col for col in required_cols if pd.isna(latest[col])]
if nan_cols:
    print(f"    ⚠️  WARNING: NaN values in: {nan_cols}")
else:
    print(f"    ✓ All indicators valid")

# Scan for signals
print("\n[5] Scanning for trading signals...")
print("-"*70)

signals_found = {'BUY': 0, 'SELL': 0, 'CLOSE_LONG': 0, 'CLOSE_SHORT': 0, 'HOLD': 0}
buy_signals = []
sell_signals = []

for i in range(min_periods, len(df)):
    current_data = df.iloc[:i+1]
    signal = strategy.get_signal(current_data)
    signals_found[signal] = signals_found.get(signal, 0) + 1

    if signal == 'BUY':
        buy_signals.append({
            'time': current_data.index[-1],
            'price': current_data.iloc[-1]['close'],
            'bb_width': current_data.iloc[-1]['bb_width'],
            'atr': current_data.iloc[-1]['atr'],
            'rsi': current_data.iloc[-1]['rsi']
        })
    elif signal == 'SELL':
        sell_signals.append({
            'time': current_data.index[-1],
            'price': current_data.iloc[-1]['close'],
            'bb_width': current_data.iloc[-1]['bb_width'],
            'atr': current_data.iloc[-1]['atr'],
            'rsi': current_data.iloc[-1]['rsi']
        })

print(f"\nSignal Summary:")
for signal, count in signals_found.items():
    pct = (count / (len(df) - min_periods)) * 100
    print(f"  {signal:12s}: {count:4d} ({pct:5.2f}%)")

# Show first few BUY signals
if buy_signals:
    print(f"\n📈 First {min(3, len(buy_signals))} BUY signals:")
    for sig in buy_signals[:3]:
        print(f"  [{sig['time']}] ${sig['price']:.2f} | BB: {sig['bb_width']:.4f} | ATR: ${sig['atr']:.2f} | RSI: {sig['rsi']:.2f}")
else:
    print("\n⚠️  NO BUY SIGNALS FOUND")

# Show first few SELL signals
if sell_signals:
    print(f"\n📉 First {min(3, len(sell_signals))} SELL signals:")
    for sig in sell_signals[:3]:
        print(f"  [{sig['time']}] ${sig['price']:.2f} | BB: {sig['bb_width']:.4f} | ATR: ${sig['atr']:.2f} | RSI: {sig['rsi']:.2f}")
else:
    print("\n⚠️  NO SELL SIGNALS FOUND")

# Analyze why no signals
if not buy_signals and not sell_signals:
    print("\n[6] DIAGNOSING: Why no signals generated?")
    print("-"*70)

    # Check squeeze condition
    squeezed_candles = df[df['bb_width'] < config.squeeze_threshold]
    print(f"\nSqueeze Analysis (BB width < {config.squeeze_threshold}):")
    print(f"  Candles in squeeze: {len(squeezed_candles)} / {len(df)} ({len(squeezed_candles)/len(df)*100:.1f}%)")
    if len(squeezed_candles) > 0:
        print(f"  Min BB width: {df['bb_width'].min():.6f}")
        print(f"  Max BB width: {df['bb_width'].max():.6f}")
    else:
        print(f"  ❌ NO CANDLES MEET SQUEEZE CONDITION")
        print(f"  Current threshold: {config.squeeze_threshold}")
        print(f"  Actual BB width range: {df['bb_width'].min():.6f} - {df['bb_width'].max():.6f}")

    # Check ATR breakout
    df['atr_ratio'] = df['atr'] / df['atr_ma']
    atr_breakouts = df[df['atr_ratio'] > config.breakout_multiplier]
    print(f"\nATR Breakout Analysis (ATR > {config.breakout_multiplier}x MA):")
    print(f"  Candles with ATR breakout: {len(atr_breakouts)} / {len(df)} ({len(atr_breakouts)/len(df)*100:.1f}%)")
    if len(atr_breakouts) > 0:
        print(f"  ATR ratio range: {df['atr_ratio'].min():.2f}x - {df['atr_ratio'].max():.2f}x")
    else:
        print(f"  ❌ NO CANDLES MEET ATR BREAKOUT CONDITION")
        print(f"  Current multiplier: {config.breakout_multiplier}x")
        print(f"  Actual ATR ratio range: {df['atr_ratio'].min():.2f}x - {df['atr_ratio'].max():.2f}x")

    # Check volume
    df['volume_ratio'] = df['volume'] / df['volume_ma']
    volume_surges = df[df['volume_ratio'] > config.volume_multiplier]
    print(f"\nVolume Surge Analysis (Vol > {config.volume_multiplier}x MA):")
    print(f"  Candles with volume surge: {len(volume_surges)} / {len(df)} ({len(volume_surges)/len(df)*100:.1f}%)")
    if len(volume_surges) > 0:
        print(f"  Volume ratio range: {df['volume_ratio'].min():.2f}x - {df['volume_ratio'].max():.2f}x")

    # Check combined conditions
    combined = df[
        (df['bb_width'] < config.squeeze_threshold) &
        (df['atr_ratio'] > config.breakout_multiplier) &
        (df['volume_ratio'] > config.volume_multiplier)
    ]
    print(f"\nCombined Conditions (Squeeze + ATR + Volume):")
    print(f"  Candles meeting ALL conditions: {len(combined)} / {len(df)}")

print("\n" + "="*70)
print("DIAGNOSIS COMPLETE")
print("="*70)
