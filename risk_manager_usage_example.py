"""
Risk Manager Usage Examples
============================

This file demonstrates how to integrate the RiskManager class into your trading bot.
"""

from risk_manager import RiskManager, RECOMMENDED_RISK_PARAMS

# ============================================================================
# EXAMPLE 1: Basic Initialization
# ============================================================================

print("=" * 80)
print("EXAMPLE 1: Basic Initialization")
print("=" * 80)

# Use recommended parameters for $1000 account
rm = RiskManager(**RECOMMENDED_RISK_PARAMS)

print(f"✓ RiskManager initialized")
print(f"  Capital: ${rm.current_capital:,.2f}")
print(f"  Max Risk Per Trade: {rm.max_risk_per_trade*100}%")
print(f"  Max Daily Drawdown: {rm.max_daily_drawdown*100}%")
print(f"  Max Total Drawdown: {rm.max_total_drawdown*100}%")
print(f"  Max Leverage: {rm.max_leverage}x")

# ============================================================================
# EXAMPLE 2: Calculate Position Size for a Trade
# ============================================================================

print("\n" + "=" * 80)
print("EXAMPLE 2: Calculate Position Size")
print("=" * 80)

# Scenario: BTC long at $95,000 with 2% stop loss
entry_price = 95000
stop_loss_price = 93100  # 2% below entry
atr = 1900  # Example ATR value

decision = rm.calculate_position_size(
    entry_price=entry_price,
    stop_loss_price=stop_loss_price,
    direction='long',
    atr=atr,
    use_taker_fee=True
)

print(f"\nTrade Setup:")
print(f"  Direction: LONG BTC")
print(f"  Entry: ${entry_price:,}")
print(f"  Stop Loss: ${stop_loss_price:,} ({((stop_loss_price/entry_price - 1)*100):.2f}%)")
print(f"  ATR: ${atr:,}")

print(f"\nRisk Decision:")
print(f"  Approved: {decision.approved}")
print(f"  Position Size (USD): ${decision.position_size_usd:,.2f}")
print(f"  Position Size (BTC): {decision.position_size_units:.6f}")
print(f"  Effective Leverage: {decision.effective_leverage:.2f}x")
print(f"  Risk Amount: ${decision.risk_amount:.2f} ({decision.risk_pct*100:.2f}%)")
print(f"  Liquidation Price: ${decision.liquidation_price:,.2f}")

if decision.warnings:
    print(f"\n  Warnings:")
    for warning in decision.warnings:
        print(f"    - {warning}")

# ============================================================================
# EXAMPLE 3: Check if Trade Can Be Taken (Circuit Breakers)
# ============================================================================

print("\n" + "=" * 80)
print("EXAMPLE 3: Check Circuit Breakers")
print("=" * 80)

can_trade, reason = rm.can_take_trade(decision)

print(f"Can Take Trade: {can_trade}")
if not can_trade:
    print(f"Rejection Reason: {reason}")
else:
    print(f"✓ All risk checks passed")

# ============================================================================
# EXAMPLE 4: Record a Completed Trade
# ============================================================================

print("\n" + "=" * 80)
print("EXAMPLE 4: Record a Winning Trade")
print("=" * 80)

# Simulate a winning trade
exit_price = 96500  # +1.58% gain
position_size_usd = decision.position_size_usd
position_size_btc = decision.position_size_units

# Calculate P&L
price_change_pct = (exit_price - entry_price) / entry_price
gross_pnl = position_size_usd * price_change_pct

# Calculate fees (entry + exit)
fees_paid = position_size_usd * rm.taker_fee * 2

# Estimate funding (assume 4 hours = 0.5 * 8h funding)
funding_paid = position_size_usd * rm.funding_rate_per_8h * 0.5

# Net P&L
net_pnl = gross_pnl - fees_paid - funding_paid

print(f"Trade Execution:")
print(f"  Entry: ${entry_price:,}")
print(f"  Exit: ${exit_price:,} (+{price_change_pct*100:.2f}%)")
print(f"  Position Size: ${position_size_usd:,.2f}")
print(f"  Gross P&L: ${gross_pnl:,.2f}")
print(f"  Fees: ${fees_paid:.2f}")
print(f"  Funding: ${funding_paid:.2f}")
print(f"  Net P&L: ${net_pnl:+,.2f}")

# Record the trade
rm.current_positions = 1  # Open position
rm.record_trade(
    entry_price=entry_price,
    exit_price=exit_price,
    position_size_usd=position_size_usd,
    direction='long',
    pnl=net_pnl,
    fees_paid=fees_paid,
    funding_paid=funding_paid,
    is_winner=True,
    trade_duration_hours=4.0
)
rm.current_positions = 0  # Close position

print(f"\n✓ Trade recorded")
print(f"  New Capital: ${rm.current_capital:,.2f}")
print(f"  Total Trades: {rm.metrics.total_trades}")
print(f"  Win Rate: {rm.metrics.win_rate*100:.1f}%")

# ============================================================================
# EXAMPLE 5: Triggering Circuit Breaker
# ============================================================================

print("\n" + "=" * 80)
print("EXAMPLE 5: Circuit Breaker Trigger")
print("=" * 80)

# Create a fresh risk manager for this example
rm_circuit = RiskManager(
    initial_capital=1000.0,
    max_daily_drawdown=0.05,  # 5% daily limit
    max_total_drawdown=0.15,  # 15% total limit
    state_file='risk_manager_circuit_test.json'
)

# Simulate multiple losing trades
print("\nSimulating multiple losing trades...")

for i in range(3):
    decision = rm_circuit.calculate_position_size(
        entry_price=95000 - (i * 100),
        stop_loss_price=93100 - (i * 100),
        direction='long'
    )

    # Simulate a -$20 loss
    rm_circuit.current_positions = 1
    rm_circuit.record_trade(
        entry_price=95000 - (i * 100),
        exit_price=93100 - (i * 100),
        position_size_usd=decision.position_size_usd,
        direction='long',
        pnl=-20.0,
        fees_paid=1.0,
        funding_paid=0.1,
        is_winner=False,
        trade_duration_hours=2.0
    )
    rm_circuit.current_positions = 0

    print(f"  Trade {i+1}: -$20.00 | Daily P&L: ${rm_circuit.metrics.daily_pnl:+.2f}")

    if rm_circuit.trading_halted:
        print(f"\n⚠️  CIRCUIT BREAKER TRIGGERED!")
        print(f"  Reason: {rm_circuit.halt_reason}")
        break

# Try to take another trade
print(f"\nAttempting to take trade after circuit breaker...")
test_decision = rm_circuit.calculate_position_size(
    entry_price=95000,
    stop_loss_price=93100,
    direction='long'
)

can_trade, reason = rm_circuit.can_take_trade(test_decision)
print(f"  Can Trade: {can_trade}")
print(f"  Reason: {reason}")

# Manually resume trading
print(f"\nManually resuming trading...")
resumed = rm_circuit.resume_trading(manual_override=True)
print(f"  Trading Resumed: {resumed}")

# ============================================================================
# EXAMPLE 6: Daily Reset
# ============================================================================

print("\n" + "=" * 80)
print("EXAMPLE 6: Daily Metrics Reset")
print("=" * 80)

print(f"Before reset:")
print(f"  Daily P&L: ${rm.metrics.daily_pnl:+.2f}")
print(f"  Last Reset: {rm.metrics.last_reset_time}")

rm.reset_daily_metrics()

print(f"\nAfter reset:")
print(f"  Daily P&L: ${rm.metrics.daily_pnl:+.2f}")
print(f"  Last Reset: {rm.metrics.last_reset_time}")

# ============================================================================
# EXAMPLE 7: Performance Summary
# ============================================================================

print("\n" + "=" * 80)
print("EXAMPLE 7: Performance Summary")
print("=" * 80)

print(rm.get_performance_summary())

# ============================================================================
# EXAMPLE 8: State Persistence
# ============================================================================

print("\n" + "=" * 80)
print("EXAMPLE 8: State Persistence")
print("=" * 80)

print("Saving state...")
rm.save_state()
print(f"✓ State saved to {rm.state_file}")

print("\nCreating new RiskManager and loading state...")
rm_loaded = RiskManager(**RECOMMENDED_RISK_PARAMS)

print(f"✓ State loaded from {rm_loaded.state_file}")
print(f"  Capital: ${rm_loaded.current_capital:,.2f}")
print(f"  Total Trades: {rm_loaded.metrics.total_trades}")
print(f"  Win Rate: {rm_loaded.metrics.win_rate*100:.1f}%")

# ============================================================================
# EXAMPLE 9: Integration with Live Trading Bot
# ============================================================================

print("\n" + "=" * 80)
print("EXAMPLE 9: Live Trading Bot Integration Pattern")
print("=" * 80)

print("""
# Pseudo-code for integrating RiskManager into your trading bot:

from risk_manager import RiskManager, RECOMMENDED_RISK_PARAMS

class TradingBot:
    def __init__(self):
        # Initialize risk manager
        self.risk_manager = RiskManager(**RECOMMENDED_RISK_PARAMS)

        # Your other initializations...
        self.exchange = HyperliquidExchange()
        self.strategy = MACrossoverStrategy()

    def execute_trade(self, signal):
        # Step 1: Calculate position size
        decision = self.risk_manager.calculate_position_size(
            entry_price=signal.entry_price,
            stop_loss_price=signal.stop_loss,
            direction=signal.direction,
            atr=self.strategy.current_atr
        )

        # Step 2: Check if trade can be taken
        can_trade, reason = self.risk_manager.can_take_trade(decision)

        if not can_trade:
            logger.warning(f"Trade rejected: {reason}")
            return None

        # Step 3: Execute the trade
        order = self.exchange.place_order(
            symbol='BTC',
            side=signal.direction,
            size=decision.position_size_units,
            price=signal.entry_price,
            stop_loss=signal.stop_loss
        )

        return order

    def on_trade_close(self, trade):
        # Step 4: Record the trade
        self.risk_manager.record_trade(
            entry_price=trade.entry_price,
            exit_price=trade.exit_price,
            position_size_usd=trade.size_usd,
            direction=trade.direction,
            pnl=trade.pnl,
            fees_paid=trade.fees,
            funding_paid=trade.funding,
            is_winner=trade.pnl > 0,
            trade_duration_hours=trade.duration_hours
        )

        # Step 5: Check circuit breakers
        self.risk_manager.check_drawdown_limits()

    def daily_reset(self):
        # Reset daily metrics at start of new day
        self.risk_manager.reset_daily_metrics()

    def get_status(self):
        # Get performance summary
        return self.risk_manager.get_performance_summary()

""")

print("✓ Integration pattern displayed above")

print("\n" + "=" * 80)
print("ALL EXAMPLES COMPLETE")
print("=" * 80)
