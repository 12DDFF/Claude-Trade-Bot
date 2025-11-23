"""
Core Strategy Logic Module
Contains the pure trading strategy logic that is shared between backtesting and live trading.
"""

import pandas as pd
import numpy as np


def get_signal(df: pd.DataFrame, fast_period: int = 50, slow_period: int = 200, rsi_ob: float = 70.0, rsi_os: float = 30.0) -> str:
    """
    Calculates the Moving Average Crossover signal with RSI filter based on the DataFrame.
    
    Uses SMA (Simple Moving Average) for the fast period and EMA (Exponential Moving Average)
    for the slow period. Detects crossovers and applies RSI filter to generate BUY/SELL signals.
    
    This function also calculates and adds indicator columns (SMA_Fast, EMA_Slow, RSI) 
    to the DataFrame in place for dashboard visualization.
    
    :param df: The historical or real-time OHLCV DataFrame slice.
    :param fast_period: The period for the fast Simple Moving Average (SMA).
    :param slow_period: The period for the slow Exponential Moving Average (EMA).
    :param rsi_ob: RSI overbought threshold (default: 70.0).
    :param rsi_os: RSI oversold threshold (default: 30.0).
    :return: 'BUY', 'SELL', or 'HOLD'.
    """
    if df.empty or len(df) < slow_period:
        # Not enough data to calculate the slow moving average
        return 'HOLD'
    
    # 1. Calculate Indicators
    # We use SMA for the fast MA and EMA for the slow MA as a common pattern
    # to demonstrate two different calculations.
    # Note: This modifies the DataFrame in place to add indicator columns
    df['SMA_Fast'] = df['close'].rolling(window=fast_period).mean()
    df['EMA_Slow'] = df['close'].ewm(span=slow_period, adjust=False).mean()
    
    # Calculate RSI (14 period) for dashboard display and signal filtering
    rsi_period = 14
    if len(df) >= rsi_period:
        delta = df['close'].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=rsi_period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=rsi_period).mean()
        rs = gain / loss
        df['RSI'] = 100 - (100 / (1 + rs))
    else:
        # Initialize RSI column with NaN if not enough data
        if 'RSI' not in df.columns:
            df['RSI'] = np.nan
    
    # 2. Get the last calculated values
    last_fast = df['SMA_Fast'].iloc[-1]
    last_slow = df['EMA_Slow'].iloc[-1]
    current_rsi = df['RSI'].iloc[-1] if 'RSI' in df.columns else np.nan
    
    # Check if we have valid values (not NaN)
    if pd.isna(last_fast) or pd.isna(last_slow):
        return 'HOLD'
    
    # Get the value just before the last one (for crossover detection)
    if len(df) < 2:
        return 'HOLD'
    
    prev_fast = df['SMA_Fast'].iloc[-2]
    prev_slow = df['EMA_Slow'].iloc[-2]
    
    if pd.isna(prev_fast) or pd.isna(prev_slow):
        return 'HOLD'
    
    # 3. Determine the Crossover Signal with RSI Filter
    
    # Check for MA crossover signals
    ma_buy_signal = last_fast > last_slow and prev_fast <= prev_slow
    ma_sell_signal = last_fast < last_slow and prev_fast >= prev_slow
    
    # Apply RSI filter: Only take BUY when RSI is not overbought, only take SELL when RSI is not oversold
    if ma_buy_signal:
        # BUY signal: MA crossover + RSI filter (not overbought)
        if pd.isna(current_rsi) or current_rsi < rsi_ob:
            return 'BUY'
    
    if ma_sell_signal:
        # SELL signal: MA crossover + RSI filter (not oversold)
        if pd.isna(current_rsi) or current_rsi > rsi_os:
            return 'SELL'
    
    return 'HOLD'


def calculate_position_size(account_balance: float, risk_percent: float, entry_price: float, sl_percent: float) -> float:
    """
    Calculates the dollar value of the position (notional size) to take 
    based on the percentage of capital risked per trade and the Stop Loss distance.
    
    This function implements risk-based position sizing where the position size
    is determined by how much capital you're willing to risk and how far away
    the stop loss is placed.
    
    :param account_balance: Total capital in the account (e.g., $10000).
    :param risk_percent: Percentage of capital to risk on one trade (e.g., 0.01 for 1%).
    :param entry_price: The price the trade will be entered at.
    :param sl_percent: The optimized maximum price distance allowed before hitting stop loss (e.g., 0.01 for 1%).
    :return: The total NOTIONAL (USD) value of the position.
    """
    if entry_price <= 0 or sl_percent <= 0:
        return 0.0
    
    # Max USD loss willing to accept on this trade (e.g., 1% of capital)
    max_risk_usd = account_balance * risk_percent
    
    # Stop Loss Distance (SL Distance = Entry Price * SL Percent)
    # This is the price difference in USD per 1 coin.
    stop_loss_distance_per_coin = entry_price * sl_percent
    
    if stop_loss_distance_per_coin <= 0:
        return 0.0
    
    # Position Size (in COINS) = Max Risk USD / Stop Loss Distance (per coin)
    position_size_coins = max_risk_usd / stop_loss_distance_per_coin
    
    # Return the total NOTIONAL (USD) value of the position
    notional_usd = position_size_coins * entry_price
    
    return round(notional_usd, 2)


if __name__ == '__main__':
    # Example usage (This part is for testing the functions only)
    print("Strategy Logic file is ready to be imported.")
    print("Functions available:")
    print("  - get_signal(df, fast_period, slow_period)")
    print("  - calculate_position_size(account_balance, risk_percent, entry_price, stop_loss_price)")
