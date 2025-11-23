"""
Volatility Breakout Strategy with Momentum Confirmation

Strategy Logic:
1. Setup: Bollinger Band squeeze (volatility compression)
2. Trigger: ATR expansion (volatility breakout)
3. Filter: Momentum confirmation (EMA, RSI, volume)
4. Entry: Price breakout above/below Bollinger Bands
5. Exit: Trailing stop (ATR-based) or take-profit

Optimized for:
- BTC/USD perpetuals on Hyperliquid
- $1k capital (fee-sensitive)
- 15-minute timeframe
- 5-10 trades/week target
"""

import pandas as pd
import numpy as np
from typing import Dict, Tuple, Optional
from dataclasses import dataclass
from datetime import datetime

@dataclass
class StrategyConfig:
    """Configuration for Volatility Breakout strategy (Default - Conservative)"""
    # Bollinger Bands (Squeeze Detection)
    bb_period: int = 20
    bb_std: float = 2.0
    squeeze_threshold: float = 0.030  # 3% width threshold (relaxed from 2%)

    # ATR (Volatility Breakout)
    atr_period: int = 14
    atr_ma_period: int = 20
    breakout_multiplier: float = 1.2  # ATR must be 1.2x average (relaxed from 1.5x)

    # Momentum Filters
    ema_period: int = 20
    rsi_period: int = 14
    volume_multiplier: float = 1.2  # 20% volume increase required (relaxed from 30%)

    # Exit Parameters
    trail_multiplier: float = 2.5  # Trailing stop at 2.5x ATR
    profit_target_multiplier: float = 4.0  # Take profit at 4x ATR
    stop_loss_pct: float = 0.02  # Hard stop at 2%

    # RSI Bounds
    rsi_bullish_min: float = 50.0
    rsi_bullish_max: float = 70.0
    rsi_bearish_min: float = 30.0
    rsi_bearish_max: float = 50.0


@dataclass
class OptimizedConfig(StrategyConfig):
    """GA-Optimized Configuration - 18.50% ROI on historical data"""
    squeeze_threshold: float = 0.0335
    breakout_multiplier: float = 1.1133
    volume_multiplier: float = 1.4912
    trail_multiplier: float = 2.6012
    profit_target_multiplier: float = 3.6218


class VolatilityBreakoutStrategy:
    """
    Volatility Breakout Strategy Implementation
    """

    def __init__(self, config: StrategyConfig = None):
        """
        Initialize strategy with configuration.

        Args:
            config: StrategyConfig object (uses defaults if None)
        """
        self.config = config or StrategyConfig()

        # Position tracking
        self.position = None  # 'LONG', 'SHORT', or None
        self.entry_price = 0.0
        self.entry_time = None
        self.entry_atr = 0.0
        self.highest_price_since_entry = 0.0
        self.lowest_price_since_entry = 0.0
        self.trailing_stop_price = 0.0

    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Calculate all required technical indicators.

        Args:
            df: OHLCV DataFrame

        Returns:
            DataFrame with added indicator columns
        """
        # Make a copy to avoid modifying original
        df = df.copy()

        # 1. Bollinger Bands
        df['bb_middle'] = df['close'].rolling(window=self.config.bb_period).mean()
        bb_std_val = df['close'].rolling(window=self.config.bb_period).std()
        df['bb_upper'] = df['bb_middle'] + (bb_std_val * self.config.bb_std)
        df['bb_lower'] = df['bb_middle'] - (bb_std_val * self.config.bb_std)
        df['bb_width'] = (df['bb_upper'] - df['bb_lower']) / df['bb_middle']

        # 2. ATR (Average True Range)
        high_low = df['high'] - df['low']
        high_close = np.abs(df['high'] - df['close'].shift())
        low_close = np.abs(df['low'] - df['close'].shift())
        true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        df['atr'] = true_range.rolling(window=self.config.atr_period).mean()
        df['atr_ma'] = df['atr'].rolling(window=self.config.atr_ma_period).mean()

        # 3. EMA (Exponential Moving Average)
        df['ema'] = df['close'].ewm(span=self.config.ema_period, adjust=False).mean()

        # 4. RSI (Relative Strength Index)
        delta = df['close'].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=self.config.rsi_period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=self.config.rsi_period).mean()
        rs = gain / loss
        df['rsi'] = 100 - (100 / (1 + rs))

        # 5. Volume Moving Average
        df['volume_ma'] = df['volume'].rolling(window=20).mean()

        return df

    def get_signal(self, df: pd.DataFrame) -> str:
        """
        Generate trading signal based on strategy logic.

        Args:
            df: OHLCV DataFrame with indicators

        Returns:
            Signal: 'BUY', 'SELL', 'CLOSE_LONG', 'CLOSE_SHORT', 'HOLD'
        """
        # Ensure we have enough data
        min_periods = max(self.config.bb_period, self.config.atr_ma_period, self.config.ema_period)
        if len(df) < min_periods + 10:
            return 'HOLD'

        # Calculate indicators if not already present
        if 'bb_upper' not in df.columns:
            df = self.calculate_indicators(df)

        # Get latest values
        latest = df.iloc[-1]
        prev = df.iloc[-2]

        close = latest['close']
        high = latest['high']
        low = latest['low']

        # ----- EXIT LOGIC (Check first if in position) -----
        if self.position == 'LONG':
            exit_signal = self._check_long_exit(df, close, high, low)
            if exit_signal:
                return 'CLOSE_LONG'

        elif self.position == 'SHORT':
            exit_signal = self._check_short_exit(df, close, high, low)
            if exit_signal:
                return 'CLOSE_SHORT'

        # ----- ENTRY LOGIC (Only if flat) -----
        if self.position is None:
            # Setup: Bollinger Squeeze (volatility compression)
            squeeze_active = latest['bb_width'] < self.config.squeeze_threshold

            # Trigger: ATR Expansion (volatility breakout)
            atr_breakout = latest['atr'] > (latest['atr_ma'] * self.config.breakout_multiplier)

            # Filter: Volume Surge
            volume_surge = latest['volume'] > (latest['volume_ma'] * self.config.volume_multiplier)

            # Check if basic conditions met
            if squeeze_active and atr_breakout and volume_surge:

                # LONG Setup
                price_above_ema = close > latest['ema']
                rsi_bullish = self.config.rsi_bullish_min < latest['rsi'] < self.config.rsi_bullish_max
                breakout_long = close > latest['bb_upper']

                if price_above_ema and rsi_bullish and breakout_long:
                    return 'BUY'

                # SHORT Setup
                price_below_ema = close < latest['ema']
                rsi_bearish = self.config.rsi_bearish_min < latest['rsi'] < self.config.rsi_bearish_max
                breakout_short = close < latest['bb_lower']

                if price_below_ema and rsi_bearish and breakout_short:
                    return 'SELL'

        return 'HOLD'

    def _check_long_exit(self, df: pd.DataFrame, close: float, high: float, low: float) -> bool:
        """Check if long position should be exited."""
        latest = df.iloc[-1]

        # Update highest price
        if high > self.highest_price_since_entry:
            self.highest_price_since_entry = high
            # Update trailing stop
            self.trailing_stop_price = high - (self.entry_atr * self.config.trail_multiplier)

        # Exit 1: Trailing stop hit
        if low <= self.trailing_stop_price:
            return True

        # Exit 2: Take profit target
        profit_pct = (close - self.entry_price) / self.entry_price
        target_profit = (self.entry_atr / self.entry_price) * self.config.profit_target_multiplier
        if profit_pct >= target_profit:
            return True

        # Exit 3: Hard stop loss
        if close < (self.entry_price * (1 - self.config.stop_loss_pct)):
            return True

        # Exit 4: Momentum loss (RSI < 40 and price < EMA)
        if latest['rsi'] < 40 and close < latest['ema']:
            return True

        return False

    def _check_short_exit(self, df: pd.DataFrame, close: float, high: float, low: float) -> bool:
        """Check if short position should be exited."""
        latest = df.iloc[-1]

        # Update lowest price
        if low < self.lowest_price_since_entry:
            self.lowest_price_since_entry = low
            # Update trailing stop
            self.trailing_stop_price = low + (self.entry_atr * self.config.trail_multiplier)

        # Exit 1: Trailing stop hit
        if high >= self.trailing_stop_price:
            return True

        # Exit 2: Take profit target
        profit_pct = (self.entry_price - close) / self.entry_price
        target_profit = (self.entry_atr / self.entry_price) * self.config.profit_target_multiplier
        if profit_pct >= target_profit:
            return True

        # Exit 3: Hard stop loss
        if close > (self.entry_price * (1 + self.config.stop_loss_pct)):
            return True

        # Exit 4: Momentum loss (RSI > 60 and price > EMA)
        if latest['rsi'] > 60 and close > latest['ema']:
            return True

        return False

    def open_position(self, direction: str, entry_price: float, entry_time, atr: float):
        """
        Open a new position.

        Args:
            direction: 'LONG' or 'SHORT'
            entry_price: Entry price
            entry_time: Entry timestamp
            atr: Current ATR value
        """
        self.position = direction
        self.entry_price = entry_price
        self.entry_time = entry_time
        self.entry_atr = atr

        if direction == 'LONG':
            self.highest_price_since_entry = entry_price
            self.trailing_stop_price = entry_price - (atr * self.config.trail_multiplier)
        else:  # SHORT
            self.lowest_price_since_entry = entry_price
            self.trailing_stop_price = entry_price + (atr * self.config.trail_multiplier)

    def close_position(self):
        """Close current position and reset state."""
        self.position = None
        self.entry_price = 0.0
        self.entry_time = None
        self.entry_atr = 0.0
        self.highest_price_since_entry = 0.0
        self.lowest_price_since_entry = 0.0
        self.trailing_stop_price = 0.0

    def calculate_position_size(self, account_balance: float, entry_price: float,
                               atr: float, max_leverage: float = 3.0) -> float:
        """
        Calculate position size based on ATR and risk.

        Args:
            account_balance: Current capital
            entry_price: Intended entry price
            atr: Current ATR value
            max_leverage: Maximum leverage allowed

        Returns:
            Position size in USD
        """
        # Risk amount (2% of capital)
        risk_pct = 0.02
        risk_usd = account_balance * risk_pct

        # Stop distance = 2x ATR
        stop_distance = 2.0 * atr

        # Position size based on risk
        position_size_usd = risk_usd / (stop_distance / entry_price)

        # Apply leverage limit
        max_position = account_balance * max_leverage
        position_size_usd = min(position_size_usd, max_position)

        # Apply max exposure (95% of capital)
        max_exposure = account_balance * 0.95
        position_size_usd = min(position_size_usd, max_exposure)

        return position_size_usd


def get_signal_breakout(df: pd.DataFrame, config: StrategyConfig = None) -> str:
    """
    Standalone function for getting signals (backward compatible).

    Args:
        df: OHLCV DataFrame
        config: Strategy configuration

    Returns:
        Signal string
    """
    strategy = VolatilityBreakoutStrategy(config)
    return strategy.get_signal(df)
