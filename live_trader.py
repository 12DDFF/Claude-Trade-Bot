"""
Live Paper Trading Module
Connects to Hyperliquid data stream and simulates trades with virtual capital.
CRITICAL: This bot runs in PAPER TRADING MODE by default - NO REAL TRADES ARE EXECUTED.
"""

import pandas as pd
import numpy as np
import asyncio
import time
import os
from datetime import datetime
from strategy_logic import get_signal, calculate_position_size
from hyperliquid.info import Info
from hyperliquid.utils import constants

# --- Configuration ---
# CRITICAL: Update these with your optimized parameters from optimizer.py
FAST_MA_PERIOD = 40   # Optimized fast MA period
SLOW_MA_PERIOD = 50   # Optimized slow MA period
STOP_LOSS_PCT = 0.003  # Optimized stop loss (0.3%)
RSI_OVERBOUGHT = 65   # Optimized RSI overbought threshold
RSI_OVERSOLD = 30     # Optimized RSI oversold threshold

SYMBOL = 'BTC'
TIMEFRAME = '1m'      # 1-minute candles for live trading
TESTNET = True        # Set to False for mainnet (data only, no trading)
RISK_PERCENT = 0.01   # 1% risk per trade

# Paper Trading Configuration
VIRTUAL_CAPITAL = 10000.0  # Starting virtual capital for paper trading
PAPER_TRADING_MODE = True  # MUST be True - this is a safety feature


class PaperTrader:
    """Paper trading bot that uses real market data but virtual capital."""
    
    def __init__(self):
        """Initialize the paper trader."""
        # Initialize Hyperliquid connection for DATA ONLY (no trading)
        self.api_url = constants.TESTNET_API_URL if TESTNET else constants.MAINNET_API_URL
        self.info = Info(self.api_url, skip_ws=True)  # Data connection only
        
        # Paper trading state
        self.virtual_capital = VIRTUAL_CAPITAL
        self.position_open = False
        self.entry_price = 0.0
        self.position_size = 0.0
        self.stop_loss_price = 0.0
        
        # Data storage
        self.df = pd.DataFrame()
        self.min_candles_needed = SLOW_MA_PERIOD + 1
        
        # Trade log
        self.trades = []
        
        print("="*60)
        print("🤖 Paper Trading Bot - MA Crossover Strategy")
        print("="*60)
        print(f"✅ Connected to Hyperliquid {'Testnet' if TESTNET else 'Mainnet'} (DATA ONLY)")
        print(f"📊 Symbol: {SYMBOL}")
        print(f"📈 Strategy: MA Crossover ({FAST_MA_PERIOD}/{SLOW_MA_PERIOD}) | SL: {STOP_LOSS_PCT*100:.1f}% | RSI: {RSI_OVERSOLD:.0f}/{RSI_OVERBOUGHT:.0f}")
        print(f"💰 Virtual Capital: ${VIRTUAL_CAPITAL:,.2f}")
        print(f"🛡️  PAPER TRADING MODE: ENABLED (No real trades will be executed)")
        print("="*60)
    
    async def fetch_latest_candle(self):
        """Fetch the latest candle from Hyperliquid."""
        try:
            end_time = int(time.time() * 1000)
            start_time = end_time - (2 * 60 * 1000)  # Last 2 minutes
            
            candles = self.info.candles_snapshot(SYMBOL, TIMEFRAME, start_time, end_time)
            
            if candles and len(candles) > 0:
                latest = candles[-1]
                if isinstance(latest, dict):
                    return {
                        'timestamp': pd.to_datetime(latest.get('t', 0), unit='ms'),
                        'open': float(latest.get('o', 0)),
                        'high': float(latest.get('h', 0)),
                        'low': float(latest.get('l', 0)),
                        'close': float(latest.get('c', 0)),
                        'volume': float(latest.get('v', 0))
                    }
        except Exception as e:
            print(f"Error fetching candle: {e}")
        return None
    
    def add_candle_to_df(self, candle_data):
        """Add a new candle to the DataFrame, avoiding duplicates."""
        if candle_data is None:
            return
        
        new_row = pd.DataFrame([candle_data])
        new_row.set_index('timestamp', inplace=True)
        
        # Check if this candle already exists
        if len(self.df) > 0:
            last_timestamp = self.df.index[-1]
            if candle_data['timestamp'] <= last_timestamp:
                return  # Candle already exists
        
        # Add to DataFrame
        self.df = pd.concat([self.df, new_row])
        
        # Keep only last 500 candles to manage memory
        if len(self.df) > 500:
            self.df = self.df.tail(500)
    
    def execute_paper_order(self, signal, current_price):
        """
        Execute a paper trade (virtual order, no real execution).
        Maintains virtual capital and logs all trades.
        
        :param signal: 'BUY' or 'SELL'
        :param current_price: Current market price
        """
        try:
            if signal == 'BUY' and not self.position_open:
                # Calculate position size based on virtual capital using risk-based sizing
                # calculate_position_size returns notional USD value
                notional_usd = calculate_position_size(
                    self.virtual_capital, RISK_PERCENT, current_price, STOP_LOSS_PCT
                )
                
                if notional_usd > 0:
                    # Convert notional USD to coin size
                    trade_size = notional_usd / current_price
                    # Calculate cost (same as notional for long positions)
                    trade_cost = notional_usd
                    # Calculate stop loss price
                    stop_loss_price = current_price * (1 - STOP_LOSS_PCT)
                    
                    if trade_cost <= self.virtual_capital:
                        # Execute paper buy
                        self.position_open = True
                        self.entry_price = current_price
                        self.position_size = trade_size
                        self.stop_loss_price = stop_loss_price
                        self.virtual_capital -= trade_cost  # Deduct from virtual capital
                        
                        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        print(f"\n[{timestamp}] 📈 PAPER BUY ORDER")
                        print(f"   Entry Price: ${current_price:.2f}")
                        print(f"   Position Size: {trade_size:.4f} {SYMBOL}")
                        print(f"   Trade Cost: ${trade_cost:.2f}")
                        print(f"   Stop Loss: ${stop_loss_price:.2f}")
                        print(f"   Virtual Capital: ${self.virtual_capital:.2f}")
                        
                        self.trades.append({
                            'time': timestamp,
                            'action': 'BUY',
                            'price': current_price,
                            'size': trade_size,
                            'cost': trade_cost,
                            'virtual_capital': self.virtual_capital
                        })
            
            elif signal == 'SELL' and self.position_open:
                # Close long position
                trade_value = self.position_size * current_price
                pnl = (current_price - self.entry_price) * self.position_size
                self.virtual_capital += trade_value  # Add back to virtual capital
                
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                print(f"\n[{timestamp}] 📉 PAPER SELL ORDER")
                print(f"   Exit Price: ${current_price:.2f}")
                print(f"   Entry Price: ${self.entry_price:.2f}")
                print(f"   Position Size: {self.position_size:.4f} {SYMBOL}")
                print(f"   Trade Value: ${trade_value:.2f}")
                print(f"   P&L: ${pnl:.2f} ({pnl/self.entry_price*100:.2f}%)")
                print(f"   Virtual Capital: ${self.virtual_capital:.2f}")
                
                self.trades.append({
                    'time': timestamp,
                    'action': 'SELL',
                    'entry_price': self.entry_price,
                    'exit_price': current_price,
                    'size': self.position_size,
                    'pnl': pnl,
                    'virtual_capital': self.virtual_capital
                })
                
                # Reset position
                self.position_open = False
                self.entry_price = 0.0
                self.position_size = 0.0
                self.stop_loss_price = 0.0
        
        except Exception as e:
            print(f"❌ Error executing paper order: {e}")
    
    def save_data_for_dashboard(self):
        """
        Save the current DataFrame with indicators to CSV for dashboard visualization.
        This is called after get_signal calculates the indicators.
        """
        try:
            if not self.df.empty:
                # Save DataFrame with all indicators to CSV
                self.df.to_csv('live_data_stream.csv', index=True, mode='w')
        except Exception as e:
            print(f"⚠️  Error saving data for dashboard: {e}")
    
    def save_performance_metrics(self):
        """
        Save current virtual performance metrics to a log file for dashboard display.
        """
        try:
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            # Calculate unrealized P&L if position is open
            unrealized_pnl = 0.0
            if self.position_open and len(self.df) > 0:
                current_price = self.df['close'].iloc[-1]
                unrealized_pnl = (current_price - self.entry_price) * self.position_size
            
            # Prepare performance metrics
            metrics = {
                'timestamp': timestamp,
                'VIRTUAL_CAPITAL': self.virtual_capital,
                'VIRTUAL_POSITION_SIZE': self.position_size if self.position_open else 0.0,
                'LAST_ENTRY_PRICE': self.entry_price if self.position_open else 0.0,
                'POSITION_OPEN': self.position_open,
                'UNREALIZED_PNL': unrealized_pnl,
                'TOTAL_TRADES': len(self.trades)
            }
            
            # Append to performance log file
            with open('performance_log.txt', 'a') as f:
                f.write(f"{timestamp}|{metrics['VIRTUAL_CAPITAL']}|{metrics['VIRTUAL_POSITION_SIZE']}|"
                       f"{metrics['LAST_ENTRY_PRICE']}|{metrics['POSITION_OPEN']}|"
                       f"{metrics['UNREALIZED_PNL']}|{metrics['TOTAL_TRADES']}\n")
            
            # Keep only last 1000 lines to prevent file from growing too large
            try:
                with open('performance_log.txt', 'r') as f:
                    lines = f.readlines()
                if len(lines) > 1000:
                    with open('performance_log.txt', 'w') as f:
                        f.writelines(lines[-1000:])
            except:
                pass  # Ignore errors in cleanup
                
        except Exception as e:
            print(f"⚠️  Error saving performance metrics: {e}")
    
    def check_stop_loss(self, current_price):
        """Check if stop loss should be triggered."""
        if not self.position_open:
            return False
        
        if current_price <= self.stop_loss_price:
            print(f"\n🛑 STOP LOSS TRIGGERED at ${current_price:.2f}")
            self.execute_paper_order('SELL', current_price)
            return True
        return False
    
    def load_historical_data(self, file_path='history.csv', num_rows=100):
        """
        Load historical data from history.csv to pre-populate the DataFrame.
        This prevents waiting for candles to accumulate on startup.
        
        :param file_path: Path to the history.csv file
        :param num_rows: Number of rows to load (default: 100)
        :return: True if data was loaded successfully, False otherwise
        """
        try:
            if not os.path.exists(file_path):
                print(f"⚠️  {file_path} not found. Starting with empty DataFrame.")
                return False
            
            # Load the CSV file
            df_historical = pd.read_csv(file_path, index_col='timestamp', parse_dates=True)
            
            if df_historical.empty:
                print(f"⚠️  {file_path} is empty. Starting with empty DataFrame.")
                return False
            
            # Get the last num_rows (or all if less than num_rows)
            rows_to_load = min(num_rows, len(df_historical))
            df_loaded = df_historical.tail(rows_to_load).copy()
            
            # Ensure we have the required columns
            required_columns = ['open', 'high', 'low', 'close', 'volume']
            if not all(col in df_loaded.columns for col in required_columns):
                print(f"⚠️  {file_path} missing required columns. Starting with empty DataFrame.")
                return False
            
            # Convert to the format expected by the bot
            # The DataFrame should have timestamp as index and OHLCV columns
            self.df = df_loaded.copy()
            
            print(f"✅ Successfully loaded {len(self.df)} historical candles from {file_path}")
            print(f"   Date range: {self.df.index[0]} to {self.df.index[-1]}")
            print(f"   Latest price: ${self.df['close'].iloc[-1]:,.2f}")
            
            return True
            
        except Exception as e:
            print(f"⚠️  Error loading historical data from {file_path}: {e}")
            print(f"   Starting with empty DataFrame.")
            return False
    
    def print_status(self, current_price, signal, sma_fast, ema_slow):
        """Print current trading status."""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        position_status = f"LONG {self.position_size:.4f} @ ${self.entry_price:.2f}" if self.position_open else "FLAT"
        unrealized_pnl = ""
        
        if self.position_open:
            unrealized = (current_price - self.entry_price) * self.position_size
            unrealized_pnl = f" | Unrealized P&L: ${unrealized:.2f}"
        
        print(f"[{timestamp}] Price: ${current_price:.2f} | "
              f"Fast MA: ${sma_fast:.2f} | Slow MA: ${ema_slow:.2f} | "
              f"Signal: {signal} | Position: {position_status}{unrealized_pnl} | "
              f"Virtual Capital: ${self.virtual_capital:.2f}")
    
    async def trading_loop(self):
        """Main trading loop."""
        print(f"\n🔄 Starting paper trading loop...")
        
        # Load historical data from history.csv before starting the loop
        print(f"📂 Loading historical context from history.csv...")
        historical_loaded = self.load_historical_data('history.csv', num_rows=100)
        
        if historical_loaded:
            if len(self.df) >= self.min_candles_needed:
                print(f"✅ Ready to trade! Have {len(self.df)} candles (need {self.min_candles_needed})")
            else:
                print(f"⚠️  Loaded {len(self.df)} candles, but need {self.min_candles_needed}. Will continue collecting...")
        else:
            print(f"⏳ Starting with empty DataFrame. Waiting for {self.min_candles_needed} candles to accumulate...")
        
        print()  # Empty line for readability
        
        while True:
            try:
                # Fetch latest candle
                candle = await self.fetch_latest_candle()
                if candle:
                    self.add_candle_to_df(candle)
                
                # Need enough candles for strategy
                if len(self.df) < self.min_candles_needed:
                    print(f"📊 Collected {len(self.df)}/{self.min_candles_needed} candles...")
                    await asyncio.sleep(60)  # Wait 1 minute
                    continue
                
                # Get current price
                current_price = self.df['close'].iloc[-1]
                
                # Check stop loss first
                if self.check_stop_loss(current_price):
                    await asyncio.sleep(60)
                    continue
                
                # Calculate signal (this also calculates and adds SMA_Fast, EMA_Slow, RSI to self.df)
                signal = get_signal(self.df, FAST_MA_PERIOD, SLOW_MA_PERIOD, RSI_OVERBOUGHT, RSI_OVERSOLD)
                
                # Save data to CSV for dashboard (after indicators are calculated)
                self.save_data_for_dashboard()
                
                # Save performance metrics for dashboard
                self.save_performance_metrics()
                
                # Get indicator values for display
                sma_fast = self.df['SMA_Fast'].iloc[-1] if 'SMA_Fast' in self.df.columns else np.nan
                ema_slow = self.df['EMA_Slow'].iloc[-1] if 'EMA_Slow' in self.df.columns else np.nan
                
                # Print status
                self.print_status(current_price, signal, sma_fast, ema_slow)
                
                # Execute paper trade if signal received
                if signal in ['BUY', 'SELL']:
                    self.execute_paper_order(signal, current_price)
                
                # Wait for next minute
                await asyncio.sleep(60)
            
            except KeyboardInterrupt:
                print("\n🛑 Paper trading stopped by user")
                self.print_final_summary()
                break
            except Exception as e:
                print(f"❌ Error in trading loop: {e}")
                await asyncio.sleep(5)
    
    def print_final_summary(self):
        """Print final trading summary."""
        print("\n" + "="*60)
        print("📊 Paper Trading Summary")
        print("="*60)
        print(f"Initial Virtual Capital: ${VIRTUAL_CAPITAL:,.2f}")
        print(f"Final Virtual Capital:   ${self.virtual_capital:,.2f}")
        
        total_pnl = self.virtual_capital - VIRTUAL_CAPITAL
        roi = (total_pnl / VIRTUAL_CAPITAL) * 100
        
        print(f"Total P&L:               ${total_pnl:,.2f}")
        print(f"ROI:                     {roi:.2f}%")
        print(f"Total Trades:            {len(self.trades)}")
        
        if self.trades:
            # Save trades to CSV
            trades_df = pd.DataFrame(self.trades)
            trades_df.to_csv('paper_trades.csv', index=False)
            print(f"\n-> Trade log saved to paper_trades.csv")
        
        print("="*60)


async def main():
    """Main entry point."""
    try:
        trader = PaperTrader()
        await trader.trading_loop()
    except Exception as e:
        print(f"❌ Fatal error: {e}")


if __name__ == '__main__':
    print("\n⚠️  REMINDER: This bot runs in PAPER TRADING MODE")
    print("   No real trades will be executed. All trading is simulated.\n")
    asyncio.run(main())
