"""
Execution Utilities Module
Contains Hyperliquid order execution functions for REAL trading (not paper trading).

EXTRACTED FROM: execution.py
PURPOSE: Keep useful order placement code for future upgrade from paper trading to real trading.

IMPORTANT: This module is for FUTURE USE when transitioning from paper trading to live trading.
          Currently, live_trader.py uses PAPER TRADING ONLY and does not call these functions.
"""

import os
from dotenv import load_dotenv
from hyperliquid.info import Info
from hyperliquid.utils import constants
from hyperliquid.exchange import Exchange
from eth_account import Account

# Load environment variables
load_dotenv()


class HyperliquidExecutor:
    """Handles real trade execution with Hyperliquid exchange (for FUTURE use)."""

    def __init__(self, testnet=True):
        """
        Initialize the Hyperliquid executor.

        Args:
            testnet: Use testnet (default: True) for safety
        """
        self.testnet = testnet
        self.api_url = constants.TESTNET_API_URL if testnet else constants.MAINNET_API_URL

        # Get credentials from environment
        self.account_address = os.getenv("HL_ACCOUNT_ADDRESS")
        self.private_key = os.getenv("HL_PRIVATE_KEY")

        if not self.account_address or not self.private_key:
            raise ValueError("Please set HL_ACCOUNT_ADDRESS and HL_PRIVATE_KEY in your .env file")

        # Validate credentials are not placeholders
        if "your_testnet" in self.private_key.lower() or "your_testnet" in self.account_address.lower():
            raise ValueError("Please replace the placeholder values in your .env file with actual Hyperliquid credentials")

        # Create wallet from private key
        try:
            private_key_clean = self.private_key.strip()
            private_key_no_prefix = private_key_clean.replace('0x', '') if private_key_clean.startswith('0x') else private_key_clean

            # Validate hex string
            if not all(c in '0123456789abcdefABCDEF' for c in private_key_no_prefix):
                raise ValueError(f"Invalid private key format. Expected hexadecimal string.")

            # Validate length (64 characters = 32 bytes in hex)
            if len(private_key_no_prefix) != 64:
                raise ValueError(f"Invalid private key length. Expected 64 hex characters (32 bytes), got {len(private_key_no_prefix)}")

            self.wallet = Account.from_key(private_key_clean)
        except ValueError as e:
            raise
        except Exception as e:
            raise ValueError(f"Failed to create wallet from private key: {str(e)}")

        # Initialize exchange and info objects
        self.exchange = Exchange(self.wallet, base_url=self.api_url)
        self.info = Info(self.api_url, skip_ws=True)

    def get_current_price(self, symbol):
        """
        Get current market price for a symbol.

        Args:
            symbol: Trading symbol (e.g., "BTC")

        Returns:
            float: Current price or None if error
        """
        try:
            trades = self.info.recent_trades(symbol)
            if trades and len(trades) > 0:
                return float(trades[0].get('px', trades[0].get('price', 0)))
            return None
        except Exception as e:
            print(f"Error getting current price: {e}")
            return None

    def place_market_order(self, symbol, is_buy, size):
        """
        Place a market order.

        Args:
            symbol: Trading symbol (e.g., "BTC")
            is_buy: True for buy, False for sell
            size: Position size (e.g., 0.01 for BTC)

        Returns:
            dict: Order result
        """
        try:
            order_result = self.exchange.market_order(
                symbol=symbol,
                is_buy=is_buy,
                sz=size
            )
            return order_result
        except Exception as e:
            print(f"Error placing market order: {e}")
            return {"status": "error", "error": str(e)}

    def place_limit_order(self, symbol, is_buy, size, limit_price, reduce_only=False):
        """
        Place a limit order (used for stop loss and take profit).

        Args:
            symbol: Trading symbol (e.g., "BTC")
            is_buy: True for buy, False for sell
            size: Position size
            limit_price: Limit price for the order
            reduce_only: If True, order can only reduce position (for SL/TP)

        Returns:
            dict: Order result
        """
        try:
            order_result = self.exchange.order(
                symbol=symbol,
                is_buy=is_buy,
                limit_px=limit_price,
                sz=size,
                order_type={"limit": {"tif": "Gtc"}},  # Good-til-cancelled
                reduce_only=reduce_only
            )
            return order_result
        except Exception as e:
            print(f"Error placing limit order: {e}")
            return {"status": "error", "error": str(e)}

    def execute_trade_with_sl_tp(self, side, size, symbol="BTC", stop_loss_pct=1.0, take_profit_pct=2.0):
        """
        Execute a market order with stop loss and take profit orders.
        This is the FULL execution flow for real trading.

        Args:
            side: "BUY" or "SELL"
            size: Position size (e.g., 0.01 for BTC)
            symbol: Trading symbol (default: "BTC")
            stop_loss_pct: Stop loss percentage (default: 1.0%)
            take_profit_pct: Take profit percentage (default: 2.0%)

        Returns:
            dict: Execution results with order details
        """
        try:
            # Get current price
            current_price = self.get_current_price(symbol)
            if not current_price:
                return {"success": False, "error": "Could not fetch current price"}

            print(f"Current {symbol} Price: ${current_price:,.2f}")
            print(f"Executing {side} order for {size} {symbol}...")

            # Determine order side
            is_buy = side.upper() == "BUY"

            # Place market order
            order_result = self.place_market_order(symbol, is_buy, size)

            if order_result.get("status") == "ok":
                print(f"Market order placed successfully!")

                # Calculate stop loss and take profit prices
                if is_buy:
                    stop_loss_price = current_price * (1 - stop_loss_pct / 100)
                    take_profit_price = current_price * (1 + take_profit_pct / 100)
                else:
                    stop_loss_price = current_price * (1 + stop_loss_pct / 100)
                    take_profit_price = current_price * (1 - take_profit_pct / 100)

                # Place stop loss order (reduce-only, opposite side)
                print(f"Placing Stop Loss at ${stop_loss_price:,.2f} ({stop_loss_pct}% away)...")
                stop_result = self.place_limit_order(
                    symbol=symbol,
                    is_buy=not is_buy,  # Opposite side
                    size=size,
                    limit_price=stop_loss_price,
                    reduce_only=True
                )

                # Place take profit order (reduce-only, opposite side)
                print(f"Placing Take Profit at ${take_profit_price:,.2f} ({take_profit_pct}% away)...")
                tp_result = self.place_limit_order(
                    symbol=symbol,
                    is_buy=not is_buy,  # Opposite side
                    size=size,
                    limit_price=take_profit_price,
                    reduce_only=True
                )

                return {
                    "success": True,
                    "order": order_result,
                    "entry_price": current_price,
                    "stop_loss_price": stop_loss_price,
                    "take_profit_price": take_profit_price,
                    "stop_loss_order": stop_result,
                    "take_profit_order": tp_result
                }
            else:
                error_msg = order_result.get("response", {}).get("data", "Unknown error")
                print(f"Order failed: {error_msg}")
                return {"success": False, "error": error_msg}

        except Exception as e:
            print(f"Execution error: {str(e)}")
            return {"success": False, "error": str(e)}


# Test function (for future testing only)
def test_execution():
    """Test the execution engine with a very small order (USE WITH CAUTION)."""
    print("Testing Execution Engine...")
    print("WARNING: This will place a REAL order on Hyperliquid!")

    try:
        executor = HyperliquidExecutor(testnet=True)

        # Very small test order
        result = executor.execute_trade_with_sl_tp(
            side="BUY",
            size=0.001,  # Very small size
            symbol="BTC",
            stop_loss_pct=1.0,
            take_profit_pct=2.0
        )

        if result.get("success"):
            print("\nTest execution successful!")
            print(f"Entry: ${result['entry_price']:,.2f}")
            print(f"Stop Loss: ${result['stop_loss_price']:,.2f}")
            print(f"Take Profit: ${result['take_profit_price']:,.2f}")
        else:
            print(f"\nTest execution failed: {result.get('error')}")

    except Exception as e:
        print(f"Test failed: {str(e)}")


if __name__ == "__main__":
    print("\n" + "="*60)
    print("EXECUTION UTILITIES MODULE")
    print("="*60)
    print("This module contains real order execution functions.")
    print("It is extracted from execution.py and kept for FUTURE USE.")
    print("Current live_trader.py uses PAPER TRADING ONLY.")
    print("="*60)
    print("\nAvailable classes:")
    print("  - HyperliquidExecutor: Real order execution with SL/TP")
    print("\nTo test (USE WITH CAUTION): python execution_utils.py")
    print("="*60)
