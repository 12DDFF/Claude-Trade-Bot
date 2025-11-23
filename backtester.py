"""
Backtesting Module
Fetches historical data and simulates trading to test strategy performance.
"""

import pandas as pd
import os
import ccxt
import time
import numpy as np
from strategy_logic import get_signal, calculate_position_size
from strategies.volatility_breakout import VolatilityBreakoutStrategy, StrategyConfig, OptimizedConfig
import warnings

# Suppress SettingWithCopyWarning from Pandas, common in backtesting
warnings.simplefilter(action='ignore', category=pd.errors.SettingWithCopyWarning)

# --- Transaction Cost Configuration ---
MAKER_FEE = 0.0002   # Hyperliquid: 0.02%
TAKER_FEE = 0.0005   # Hyperliquid: 0.05%
BASE_SLIPPAGE_BPS = 1.0  # 1 basis point = 0.01%
FUNDING_RATE_8H = 0.0001  # 0.01% per 8 hours

# --- Configuration ---
DATA_FILE = 'history.csv'
INITIAL_CAPITAL = 10000.0  # Starting capital for the backtest
RISK_PERCENT = 0.01        # 1% of equity risked per trade
FAST_MA_PERIOD = 20
SLOW_MA_PERIOD = 50
SYMBOL = 'BTC/USDT'       # Bitget symbol for Bitcoin
TIMEFRAME = '1h'          # 1-hour candles
LIMIT_CANDLES = 1000       # How many historical candles to fetch (approx 42 days for 1h)
POSITION_SIZE_PCT = 0.10   # Use 10% of capital per trade


# --- Transaction Cost Calculation Functions ---

def calculate_trading_fee(notional_value: float, is_maker: bool = False) -> float:
    """
    Calculate Hyperliquid trading fee.

    :param notional_value: USD value of the trade
    :param is_maker: True for limit orders (maker), False for market orders (taker)
    :return: Fee amount in USD
    """
    fee_rate = MAKER_FEE if is_maker else TAKER_FEE
    return notional_value * fee_rate


def calculate_slippage_cost(notional_value: float, is_stop_loss: bool = False) -> float:
    """
    Calculate slippage cost. Stop losses have 2x slippage due to market volatility.

    :param notional_value: USD value of the trade
    :param is_stop_loss: True if this is a stop loss execution
    :return: Slippage cost in USD
    """
    base_slippage = BASE_SLIPPAGE_BPS / 10000.0
    size_impact = (notional_value / 10000) * 0.0005  # 0.5 bps per $10k
    multiplier = 2.0 if is_stop_loss else 1.0
    total_slippage = (base_slippage + size_impact) * multiplier
    return notional_value * total_slippage


def calculate_funding_cost(position_value: float, entry_time, exit_time, is_long: bool = True) -> float:
    """
    Calculate perpetual funding costs.

    :param position_value: USD value of the position
    :param entry_time: Position entry timestamp
    :param exit_time: Position exit timestamp
    :param is_long: True for long positions, False for short positions
    :return: Funding cost in USD (positive = cost, negative = rebate)
    """
    hours_held = (exit_time - entry_time).total_seconds() / 3600
    funding_periods = int(hours_held / 8)
    cost = position_value * FUNDING_RATE_8H * funding_periods
    return cost if is_long else -cost  # Longs pay, shorts receive


# --- Data Fetching Function ---

def fetch_historical_data_bitget(symbol, timeframe, limit):
    """
    Fetches historical OHLCV data from Bitget and saves it to a CSV.
    Requires: pip install ccxt
    
    :param symbol: Trading pair symbol (e.g., 'BTC/USDT')
    :param timeframe: Timeframe string (e.g., '1h', '1d')
    :param limit: Number of candles to fetch
    :return: DataFrame with OHLCV data
    """
    print(f"-> history.csv not found. Attempting to fetch {limit} {timeframe} candles for {symbol} from Bitget...")
    
    try:
        # Initialize Bitget exchange object
        exchange = ccxt.bitget({
            'enableRateLimit': True,  # Good practice for API calls
        })
        
        # Fetch data
        ohlcv = exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
        
        # Convert to Pandas DataFrame
        df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')  # Timestamps are in milliseconds
        df.set_index('timestamp', inplace=True)
        
        # Save to CSV for future runs
        df.to_csv(DATA_FILE)
        print(f"-> Successfully fetched {len(df)} candles and saved to {DATA_FILE}.")
        return df
    
    except Exception as e:
        print(f"ERROR: Failed to fetch data using CCXT. Please check your internet connection or install ccxt.")
        print(f"Error details: {e}")
        # Return an empty DataFrame on failure
        return pd.DataFrame()


def load_data(file_path):
    """
    Loads historical data from CSV, or fetches it if the file doesn't exist.
    
    :param file_path: Path to the CSV file
    :return: DataFrame with OHLCV data
    """
    try:
        # 1. Try to load the saved CSV file
        if os.path.exists(file_path):
            print(f"-> Loading historical data from {file_path}...")
            df = pd.read_csv(file_path, index_col='timestamp', parse_dates=True)
            print(f"-> Loaded {len(df)} candles from file.")
            return df
        else:
            # 2. If CSV not found, fetch data from Bitget
            return fetch_historical_data_bitget(SYMBOL, TIMEFRAME, LIMIT_CANDLES)
    
    except Exception as e:
        print(f"Error loading or parsing data: {e}")
        return pd.DataFrame()


# --- Backtesting Function ---

def run_backtest(df, fast_period=None, slow_period=None, sl_percent=None, rsi_ob=None, rsi_os=None):
    """
    Simulates trading using the historical data and strategy logic with stop loss and RSI filters.
    
    :param df: DataFrame with historical OHLCV data
    :param fast_period: Fast MA period (default: FAST_MA_PERIOD)
    :param slow_period: Slow MA period (default: SLOW_MA_PERIOD)
    :param sl_percent: Stop loss percentage (default: 0.01 for 1%)
    :param rsi_ob: RSI overbought threshold (default: 70.0)
    :param rsi_os: RSI oversold threshold (default: 30.0)
    :return: Dictionary with backtest results
    """
    # Use defaults if not provided
    fast_period = fast_period if fast_period is not None else FAST_MA_PERIOD
    slow_period = slow_period if slow_period is not None else SLOW_MA_PERIOD
    sl_percent = sl_percent if sl_percent is not None else 0.01
    rsi_ob = rsi_ob if rsi_ob is not None else 70.0
    rsi_os = rsi_os if rsi_os is not None else 30.0
    
    print(f"\n--- Running Backtest: MA Crossover ({fast_period}/{slow_period}) ---")
    print(f"Stop Loss: {sl_percent*100:.1f}% | RSI Filter: OB={rsi_ob:.0f}, OS={rsi_os:.0f}")
    print(f"Initial Capital: ${INITIAL_CAPITAL:,.2f}")
    print(f"Risk per Trade: {RISK_PERCENT*100:.1f}%\n")
    
    # 1. Initialize variables
    capital = INITIAL_CAPITAL
    position = 0.0  # Current position size in coins (0 = flat, >0 = long, <0 = short)
    entry_price = 0.0
    entry_time = None  # Track entry time for funding cost calculation
    sl_price = 0.0  # Stop loss price
    trades = []

    # Cost tracking
    total_fees_paid = 0.0
    total_slippage_cost = 0.0
    total_funding_cost = 0.0
    
    # We need at least slow_period data points to calculate the MA correctly
    min_data_points = slow_period + 1
    if len(df) < min_data_points:
        print(f"ERROR: Insufficient data points ({len(df)}) for MA calculation. Need at least {min_data_points}.")
        return None
    
    # 2. Iterate through the historical data
    for i in range(min_data_points, len(df)):
        current_data = df.iloc[:i+1]
        current_close = current_data['close'].iloc[-1]
        current_low = current_data['low'].iloc[-1]
        current_high = current_data['high'].iloc[-1]
        current_time = current_data.index[-1]
        
        # CRITICAL: Check Stop Loss FIRST (before checking for new signals)
        if position != 0.0:
            stop_loss_triggered = False
            
            if position > 0:  # Long position
                # Check if low price hit stop loss
                if current_low <= sl_price:
                    # Stop loss triggered - close at stop loss price
                    exit_price = sl_price
                    notional_value = abs(position) * exit_price

                    # Calculate ALL costs
                    exit_fee = calculate_trading_fee(notional_value, is_maker=False)  # Market order
                    exit_slippage = calculate_slippage_cost(notional_value, is_stop_loss=True)
                    funding_cost = calculate_funding_cost(notional_value, entry_time, current_time, is_long=True)

                    # Calculate P&L with costs
                    pnl_gross = (exit_price - entry_price) * position
                    pnl_net = pnl_gross - exit_fee - exit_slippage - funding_cost

                    # Update capital with NET P&L
                    capital += pnl_net

                    # Track costs
                    total_fees_paid += exit_fee
                    total_slippage_cost += exit_slippage
                    total_funding_cost += funding_cost

                    # Log trade with cost breakdown
                    trades.append({
                        'time': current_time,
                        'action': 'Stop Loss (Long)',
                        'entry_price': entry_price,
                        'exit_price': exit_price,
                        'position_size': abs(position),
                        'pnl_gross': round(pnl_gross, 2),
                        'exit_fee': round(exit_fee, 2),
                        'exit_slippage': round(exit_slippage, 2),
                        'funding_cost': round(funding_cost, 2),
                        'pnl_net': round(pnl_net, 2),
                        'hours_held': round((current_time - entry_time).total_seconds() / 3600, 2)
                    })

                    position = 0.0
                    entry_price = 0.0
                    entry_time = None
                    sl_price = 0.0
                    stop_loss_triggered = True
                    print(f"[{current_time}] 🛑 STOP LOSS HIT (Long). Closed at ${exit_price:.2f}. P&L: ${pnl_net:.2f} (Net after costs)")
            
            elif position < 0:  # Short position
                # Check if high price hit stop loss
                if current_high >= sl_price:
                    # Stop loss triggered - close at stop loss price
                    exit_price = sl_price
                    notional_value = abs(position) * exit_price

                    # Calculate ALL costs
                    exit_fee = calculate_trading_fee(notional_value, is_maker=False)  # Market order
                    exit_slippage = calculate_slippage_cost(notional_value, is_stop_loss=True)
                    funding_cost = calculate_funding_cost(notional_value, entry_time, current_time, is_long=False)

                    # Calculate P&L with costs
                    pnl_gross = (entry_price - exit_price) * abs(position)
                    pnl_net = pnl_gross - exit_fee - exit_slippage - funding_cost

                    # Update capital with NET P&L
                    capital += pnl_net

                    # Track costs
                    total_fees_paid += exit_fee
                    total_slippage_cost += exit_slippage
                    total_funding_cost += funding_cost

                    # Log trade with cost breakdown
                    trades.append({
                        'time': current_time,
                        'action': 'Stop Loss (Short)',
                        'entry_price': entry_price,
                        'exit_price': exit_price,
                        'position_size': abs(position),
                        'pnl_gross': round(pnl_gross, 2),
                        'exit_fee': round(exit_fee, 2),
                        'exit_slippage': round(exit_slippage, 2),
                        'funding_cost': round(funding_cost, 2),
                        'pnl_net': round(pnl_net, 2),
                        'hours_held': round((current_time - entry_time).total_seconds() / 3600, 2)
                    })

                    position = 0.0
                    entry_price = 0.0
                    entry_time = None
                    sl_price = 0.0
                    stop_loss_triggered = True
                    print(f"[{current_time}] 🛑 STOP LOSS HIT (Short). Closed at ${exit_price:.2f}. P&L: ${pnl_net:.2f} (Net after costs)")
            
            # If stop loss was triggered, skip signal checking for this iteration
            if stop_loss_triggered:
                continue
        
        # Calculate signal using the function from strategy_logic.py with RSI parameters
        signal = get_signal(current_data, fast_period, slow_period, rsi_ob, rsi_os)
        
        # --- Execution Logic ---
        
        # Case 1: Received BUY signal (Enter Long or Close Short)
        if signal == 'BUY' and position <= 0:
            if position < 0:
                # Close Short Position first
                exit_price = current_close
                notional_value = abs(position) * exit_price

                # Calculate ALL costs
                exit_fee = calculate_trading_fee(notional_value, is_maker=False)  # Market order
                exit_slippage = calculate_slippage_cost(notional_value, is_stop_loss=False)
                funding_cost = calculate_funding_cost(notional_value, entry_time, current_time, is_long=False)

                # Calculate P&L with costs
                pnl_gross = (entry_price - exit_price) * abs(position)
                pnl_net = pnl_gross - exit_fee - exit_slippage - funding_cost

                # Update capital with NET P&L
                capital += pnl_net

                # Track costs
                total_fees_paid += exit_fee
                total_slippage_cost += exit_slippage
                total_funding_cost += funding_cost

                # Log trade with cost breakdown
                trades.append({
                    'time': current_time,
                    'action': 'Close Short',
                    'entry_price': entry_price,
                    'exit_price': exit_price,
                    'position_size': abs(position),
                    'pnl_gross': round(pnl_gross, 2),
                    'exit_fee': round(exit_fee, 2),
                    'exit_slippage': round(exit_slippage, 2),
                    'funding_cost': round(funding_cost, 2),
                    'pnl_net': round(pnl_net, 2),
                    'hours_held': round((current_time - entry_time).total_seconds() / 3600, 2)
                })

                position = 0.0
                entry_price = 0.0
                entry_time = None
                sl_price = 0.0
            
            # Enter Long Position using risk-based position sizing
            notional_usd = calculate_position_size(capital, RISK_PERCENT, current_close, sl_percent)
            if notional_usd > 0:
                # Calculate entry costs
                entry_fee = calculate_trading_fee(notional_usd, is_maker=True)  # Assume limit order
                entry_slippage = calculate_slippage_cost(notional_usd, is_stop_loss=False)

                # Deduct costs from capital BEFORE opening position
                capital -= (entry_fee + entry_slippage)
                total_fees_paid += entry_fee
                total_slippage_cost += entry_slippage

                # Adjust position size for costs
                notional_after_costs = notional_usd - entry_fee - entry_slippage
                position = notional_after_costs / current_close
                entry_price = current_close
                entry_time = current_time
                sl_price = current_close * (1 - sl_percent)  # Calculate stop loss price

                trades.append({
                    'time': current_time,
                    'action': 'Open Long',
                    'entry_price': entry_price,
                    'position_size': position,
                    'sl_price': sl_price,
                    'entry_fee': round(entry_fee, 2),
                    'entry_slippage': round(entry_slippage, 2)
                })
                print(f"[{current_time}] BUY Signal. Opened LONG at ${entry_price:.2f}. Size: {position:.4f}. SL: ${sl_price:.2f}. Capital: ${capital:.2f}")
        
        # Case 2: Received SELL signal (Enter Short or Close Long)
        elif signal == 'SELL' and position >= 0:
            if position > 0:
                # Close Long Position first
                exit_price = current_close
                notional_value = abs(position) * exit_price

                # Calculate ALL costs
                exit_fee = calculate_trading_fee(notional_value, is_maker=False)  # Market order
                exit_slippage = calculate_slippage_cost(notional_value, is_stop_loss=False)
                funding_cost = calculate_funding_cost(notional_value, entry_time, current_time, is_long=True)

                # Calculate P&L with costs
                pnl_gross = (exit_price - entry_price) * position
                pnl_net = pnl_gross - exit_fee - exit_slippage - funding_cost

                # Update capital with NET P&L
                capital += pnl_net

                # Track costs
                total_fees_paid += exit_fee
                total_slippage_cost += exit_slippage
                total_funding_cost += funding_cost

                # Log trade with cost breakdown
                trades.append({
                    'time': current_time,
                    'action': 'Close Long',
                    'entry_price': entry_price,
                    'exit_price': exit_price,
                    'position_size': abs(position),
                    'pnl_gross': round(pnl_gross, 2),
                    'exit_fee': round(exit_fee, 2),
                    'exit_slippage': round(exit_slippage, 2),
                    'funding_cost': round(funding_cost, 2),
                    'pnl_net': round(pnl_net, 2),
                    'hours_held': round((current_time - entry_time).total_seconds() / 3600, 2)
                })

                position = 0.0
                entry_price = 0.0
                entry_time = None
                sl_price = 0.0
            
            # Enter Short Position using risk-based position sizing
            notional_usd = calculate_position_size(capital, RISK_PERCENT, current_close, sl_percent)
            if notional_usd > 0:
                # Calculate entry costs
                entry_fee = calculate_trading_fee(notional_usd, is_maker=True)  # Assume limit order
                entry_slippage = calculate_slippage_cost(notional_usd, is_stop_loss=False)

                # Deduct costs from capital BEFORE opening position
                capital -= (entry_fee + entry_slippage)
                total_fees_paid += entry_fee
                total_slippage_cost += entry_slippage

                # Adjust position size for costs
                notional_after_costs = notional_usd - entry_fee - entry_slippage
                position = -(notional_after_costs / current_close)  # Convert notional to coin size (negative for short)
                entry_price = current_close
                entry_time = current_time
                sl_price = current_close * (1 + sl_percent)  # Calculate stop loss price for short

                trades.append({
                    'time': current_time,
                    'action': 'Open Short',
                    'entry_price': entry_price,
                    'position_size': abs(position),
                    'sl_price': sl_price,
                    'entry_fee': round(entry_fee, 2),
                    'entry_slippage': round(entry_slippage, 2)
                })
                print(f"[{current_time}] SELL Signal. Opened SHORT at ${entry_price:.2f}. Size: {abs(position):.4f}. SL: ${sl_price:.2f}. Capital: ${capital:.2f}")
    
    # 3. Final cleanup (close any open position)
    if position != 0:
        final_price = df['close'].iloc[-1]
        final_time = df.index[-1]
        exit_price = final_price
        notional_value = abs(position) * exit_price

        # Calculate ALL costs for final close
        exit_fee = calculate_trading_fee(notional_value, is_maker=False)
        exit_slippage = calculate_slippage_cost(notional_value, is_stop_loss=False)

        if position > 0:
            # Closing long position
            funding_cost = calculate_funding_cost(notional_value, entry_time, final_time, is_long=True)
            pnl_gross = (exit_price - entry_price) * position
        else:
            # Closing short position
            funding_cost = calculate_funding_cost(notional_value, entry_time, final_time, is_long=False)
            pnl_gross = (entry_price - exit_price) * abs(position)

        pnl_net = pnl_gross - exit_fee - exit_slippage - funding_cost
        capital += pnl_net

        # Track costs
        total_fees_paid += exit_fee
        total_slippage_cost += exit_slippage
        total_funding_cost += funding_cost

        trades.append({
            'time': final_time,
            'action': 'Final Close',
            'entry_price': entry_price,
            'exit_price': exit_price,
            'position_size': abs(position),
            'pnl_gross': round(pnl_gross, 2),
            'exit_fee': round(exit_fee, 2),
            'exit_slippage': round(exit_slippage, 2),
            'funding_cost': round(funding_cost, 2),
            'pnl_net': round(pnl_net, 2),
            'hours_held': round((final_time - entry_time).total_seconds() / 3600, 2)
        })
    
    # 4. Calculate Metrics
    final_capital = capital
    profit = final_capital - INITIAL_CAPITAL
    roi = (profit / INITIAL_CAPITAL) * 100
    
    print("\n" + "="*60)
    print("--- Backtest Results ---")
    print("="*60)
    print(f"Initial Capital: ${INITIAL_CAPITAL:,.2f}")
    print(f"Final Capital:   ${final_capital:,.2f}")
    print(f"Total Profit/Loss: ${profit:,.2f}")
    print(f"Return on Investment (ROI): {roi:.2f}%")
    print(f"Total Trades: {len(trades)}")
    print("="*60)

    # Cost breakdown
    total_costs = total_fees_paid + total_slippage_cost + total_funding_cost
    print(f"\n--- Cost Breakdown ---")
    print(f"Trading Fees:    ${total_fees_paid:,.2f} ({total_fees_paid/INITIAL_CAPITAL*100:.2f}%)")
    print(f"Slippage:        ${total_slippage_cost:,.2f} ({total_slippage_cost/INITIAL_CAPITAL*100:.2f}%)")
    print(f"Funding Costs:   ${total_funding_cost:,.2f} ({total_funding_cost/INITIAL_CAPITAL*100:.2f}%)")
    print(f"TOTAL COSTS:     ${total_costs:,.2f} ({total_costs/INITIAL_CAPITAL*100:.2f}%)")
    if len(trades) > 0:
        print(f"Cost per Trade:  ${total_costs/len(trades):.2f}")
    print("="*60)
    
    # Save trades to CSV
    if trades:
        trades_df = pd.DataFrame(trades)
        trades_df.to_csv('backtest_trades.csv', index=False)
        print(f"\n-> Trade details saved to backtest_trades.csv")
    
    return {
        'initial_capital': INITIAL_CAPITAL,
        'final_capital': final_capital,
        'profit': profit,
        'roi': roi,
        'total_trades': len(trades),
        'trades': trades,
        'cost_breakdown': {
            'total_fees': round(total_fees_paid, 2),
            'total_slippage': round(total_slippage_cost, 2),
            'total_funding': round(total_funding_cost, 2),
            'total_costs': round(total_fees_paid + total_slippage_cost + total_funding_cost, 2),
            'cost_pct_of_capital': round((total_fees_paid + total_slippage_cost + total_funding_cost) / INITIAL_CAPITAL * 100, 2)
        }
    }


def run_backtest_breakout(df, config: StrategyConfig = None):
    """
    Backtest using Volatility Breakout strategy.

    :param df: DataFrame with OHLCV data
    :param config: StrategyConfig object (uses defaults if None)
    :return: Dictionary with backtest results
    """
    # Initialize strategy
    strategy = VolatilityBreakoutStrategy(config or StrategyConfig())
    config = strategy.config  # Get actual config being used

    print(f"\n--- Running Backtest: Volatility Breakout Strategy ---")
    print(f"Config: BB({config.bb_period},{config.bb_std}), ATR({config.atr_period}), EMA({config.ema_period})")
    print(f"Initial Capital: ${INITIAL_CAPITAL:,.2f}\n")

    # Initialize
    capital = INITIAL_CAPITAL
    trades = []
    total_fees_paid = 0.0
    total_slippage_cost = 0.0
    total_funding_cost = 0.0

    # Calculate indicators once
    df = strategy.calculate_indicators(df)
    min_periods = max(config.bb_period, config.atr_ma_period, config.ema_period) + 10

    if len(df) < min_periods:
        print(f"ERROR: Insufficient data ({len(df)} candles). Need at least {min_periods}.")
        return None

    # Iterate through data
    for i in range(min_periods, len(df)):
        current_data = df.iloc[:i+1]
        current_candle = df.iloc[i]
        current_time = current_candle.name
        current_price = current_candle['close']
        current_atr = current_candle['atr']

        # Get signal
        signal = strategy.get_signal(current_data)

        # Handle signals
        if signal == 'BUY' and strategy.position is None:
            # Calculate position size
            position_size_usd = strategy.calculate_position_size(capital, current_price, current_atr)

            # Calculate entry costs
            entry_fee = calculate_trading_fee(position_size_usd, is_maker=True)
            entry_slippage = calculate_slippage_cost(position_size_usd, is_stop_loss=False)

            # Deduct costs
            capital -= (entry_fee + entry_slippage)
            total_fees_paid += entry_fee
            total_slippage_cost += entry_slippage

            # Open position
            position_size_btc = (position_size_usd - entry_fee - entry_slippage) / current_price
            strategy.open_position('LONG', current_price, current_time, current_atr)

            trades.append({
                'time': current_time,
                'action': 'BUY',
                'price': current_price,
                'size_usd': position_size_usd,
                'size_btc': position_size_btc,
                'entry_fee': round(entry_fee, 2),
                'entry_slippage': round(entry_slippage, 2),
                'trailing_stop': round(strategy.trailing_stop_price, 2)
            })
            print(f"[{current_time}] 📈 BUY ${position_size_usd:.2f} @ ${current_price:.2f} | Stop: ${strategy.trailing_stop_price:.2f}")

        elif signal == 'SELL' and strategy.position is None:
            # Similar logic for SHORT
            position_size_usd = strategy.calculate_position_size(capital, current_price, current_atr)
            entry_fee = calculate_trading_fee(position_size_usd, is_maker=True)
            entry_slippage = calculate_slippage_cost(position_size_usd, is_stop_loss=False)
            capital -= (entry_fee + entry_slippage)
            total_fees_paid += entry_fee
            total_slippage_cost += entry_slippage
            position_size_btc = (position_size_usd - entry_fee - entry_slippage) / current_price
            strategy.open_position('SHORT', current_price, current_time, current_atr)

            trades.append({
                'time': current_time,
                'action': 'SELL',
                'price': current_price,
                'size_usd': position_size_usd,
                'size_btc': position_size_btc,
                'entry_fee': round(entry_fee, 2),
                'entry_slippage': round(entry_slippage, 2),
                'trailing_stop': round(strategy.trailing_stop_price, 2)
            })
            print(f"[{current_time}] 📉 SELL ${position_size_usd:.2f} @ ${current_price:.2f} | Stop: ${strategy.trailing_stop_price:.2f}")

        elif signal in ['CLOSE_LONG', 'CLOSE_SHORT']:
            # Close position
            if len(trades) > 0:
                entry_trade = trades[-1]
                exit_price = current_price
                notional = entry_trade['size_usd']

                # Calculate exit costs
                exit_fee = calculate_trading_fee(notional, is_maker=False)
                exit_slippage = calculate_slippage_cost(notional, is_stop_loss=('Stop' in signal))
                funding_cost = calculate_funding_cost(notional, entry_trade['time'], current_time, is_long=(entry_trade['action']=='BUY'))

                # Calculate P&L
                if entry_trade['action'] == 'BUY':
                    pnl_gross = (exit_price - entry_trade['price']) * entry_trade['size_btc']
                else:
                    pnl_gross = (entry_trade['price'] - exit_price) * entry_trade['size_btc']

                pnl_net = pnl_gross - exit_fee - exit_slippage - funding_cost
                capital += pnl_net

                # Track costs
                total_fees_paid += exit_fee
                total_slippage_cost += exit_slippage
                total_funding_cost += funding_cost

                # Log
                trades.append({
                    'time': current_time,
                    'action': signal,
                    'price': exit_price,
                    'pnl_gross': round(pnl_gross, 2),
                    'pnl_net': round(pnl_net, 2),
                    'exit_fee': round(exit_fee, 2),
                    'exit_slippage': round(exit_slippage, 2),
                    'funding_cost': round(funding_cost, 2)
                })

                print(f"[{current_time}] ❌ {signal} @ ${exit_price:.2f} | P&L: ${pnl_net:.2f}")

                # Close strategy position
                strategy.close_position()

    # Final results
    final_capital = capital
    profit = final_capital - INITIAL_CAPITAL
    roi = (profit / INITIAL_CAPITAL) * 100

    print("\n" + "="*70)
    print("--- Volatility Breakout Backtest Results ---")
    print("="*70)
    print(f"Initial Capital: ${INITIAL_CAPITAL:,.2f}")
    print(f"Final Capital:   ${final_capital:,.2f}")
    print(f"Total Profit/Loss: ${profit:,.2f}")
    print(f"ROI: {roi:.2f}%")
    print(f"\n--- Cost Breakdown ---")
    print(f"Trading Fees:    ${total_fees_paid:,.2f}")
    print(f"Slippage:        ${total_slippage_cost:,.2f}")
    print(f"Funding Costs:   ${total_funding_cost:,.2f}")
    print(f"TOTAL COSTS:     ${total_fees_paid+total_slippage_cost+total_funding_cost:,.2f}")
    print(f"\nTotal Trades: {len([t for t in trades if 'CLOSE' in t.get('action', '')])}")
    print("="*70)

    return {
        'initial_capital': INITIAL_CAPITAL,
        'final_capital': final_capital,
        'profit': profit,
        'roi': roi,
        'trades': trades,
        'cost_breakdown': {
            'total_fees': round(total_fees_paid, 2),
            'total_slippage': round(total_slippage_cost, 2),
            'total_funding': round(total_funding_cost, 2),
            'total_costs': round(total_fees_paid + total_slippage_cost + total_funding_cost, 2)
        }
    }


# --- Main Execution ---
if __name__ == '__main__':
    import sys

    # Check for strategy argument
    strategy_type = sys.argv[1] if len(sys.argv) > 1 else 'breakout'

    print("="*70)
    if strategy_type == 'ma_crossover':
        print("🤖 Backtesting Module - MA Crossover Strategy")
    elif strategy_type == 'optimized':
        print("🚀 Backtesting Module - Volatility Breakout (OPTIMIZED)")
    else:
        print("🚀 Backtesting Module - Volatility Breakout Strategy")
    print("="*70)

    # Load data
    historical_data = load_data(DATA_FILE)

    if not historical_data.empty:
        if strategy_type == 'ma_crossover':
            # Run old MA Crossover backtest
            results = run_backtest(historical_data, FAST_MA_PERIOD, SLOW_MA_PERIOD)
        elif strategy_type == 'optimized':
            # Run with GA-optimized parameters
            print("📊 Using GA-Optimized Parameters (18.50% ROI backtest)\n")
            results = run_backtest_breakout(historical_data, OptimizedConfig())
        else:
            # Run new Volatility Breakout backtest (DEFAULT)
            results = run_backtest_breakout(historical_data)

        if results:
            print("\n✅ Backtesting complete.")
        else:
            print("\n⚠️ Backtest returned no results.")
    else:
        print("\n❌ Failed to load data. Cannot run backtest.")
