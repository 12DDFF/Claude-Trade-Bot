"""
Production-Grade Risk Management System for Crypto Trading Bot

This module implements comprehensive risk controls including:
- Circuit breakers (daily/total drawdown limits)
- Dynamic position sizing based on risk per trade
- Leverage controls and validation
- Fee/funding rate tracking
- Trading halt mechanisms
- State persistence and recovery
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional
import json
import os
from dataclasses import dataclass, asdict
import logging

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('risk_manager.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


@dataclass
class RiskMetrics:
    """Tracks all risk-related metrics for the trading system"""

    # Capital tracking
    initial_capital: float
    current_capital: float
    peak_capital: float

    # Drawdown tracking
    current_drawdown: float = 0.0
    max_drawdown: float = 0.0
    daily_pnl: float = 0.0

    # Trade statistics
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    total_pnl: float = 0.0
    total_fees_paid: float = 0.0
    total_funding_paid: float = 0.0

    # Performance metrics
    win_rate: float = 0.0
    profit_factor: float = 0.0
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0

    # Risk metrics
    average_win: float = 0.0
    average_loss: float = 0.0
    largest_win: float = 0.0
    largest_loss: float = 0.0

    # Timestamps
    last_trade_time: Optional[str] = None
    last_reset_time: Optional[str] = None

    def to_dict(self) -> Dict:
        """Convert metrics to dictionary for serialization"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> 'RiskMetrics':
        """Create RiskMetrics from dictionary"""
        return cls(**data)


@dataclass
class TradeRiskDecision:
    """Result of trade risk assessment"""

    approved: bool
    position_size_usd: float
    position_size_units: float
    effective_leverage: float
    risk_amount: float
    risk_pct: float
    stop_loss_price: float
    liquidation_price: float
    warnings: List[str]
    rejection_reason: Optional[str] = None

    def to_dict(self) -> Dict:
        """Convert decision to dictionary"""
        return asdict(self)


class RiskManager:
    """
    Production-grade risk management system for crypto trading.

    Implements multiple layers of protection:
    1. Position sizing based on risk per trade
    2. Circuit breakers for drawdown limits
    3. Leverage controls
    4. Fee and slippage accounting
    5. State persistence
    """

    def __init__(
        self,
        initial_capital: float,
        max_risk_per_trade: float = 0.02,
        max_daily_drawdown: float = 0.05,
        max_total_drawdown: float = 0.15,
        max_leverage: float = 3.0,
        max_positions: int = 1,
        high_volatility_leverage: float = 2.0,
        volatility_threshold_atr_multiplier: float = 1.5,
        maker_fee: float = 0.0002,
        taker_fee: float = 0.0005,
        funding_rate_per_8h: float = 0.0001,
        slippage_bps: float = 1.0,
        max_position_pct: float = 0.95,
        liquidation_buffer_pct: float = 0.15,
        state_file: str = 'risk_manager_state.json'
    ):
        """
        Initialize Risk Manager with comprehensive risk parameters.

        Args:
            initial_capital: Starting capital in USD
            max_risk_per_trade: Maximum risk per trade as fraction of capital (default: 2%)
            max_daily_drawdown: Maximum allowed daily drawdown (default: 5%)
            max_total_drawdown: Maximum allowed total drawdown (default: 15%)
            max_leverage: Maximum leverage allowed (default: 3x)
            max_positions: Maximum concurrent positions (default: 1)
            high_volatility_leverage: Reduced leverage during high volatility (default: 2x)
            volatility_threshold_atr_multiplier: ATR multiplier for volatility detection
            maker_fee: Maker fee rate (default: 0.02%)
            taker_fee: Taker fee rate (default: 0.05%)
            funding_rate_per_8h: Expected funding rate per 8h (default: 0.01%)
            slippage_bps: Expected slippage in basis points (default: 1 bps)
            max_position_pct: Max position size as % of capital (default: 95%)
            liquidation_buffer_pct: Buffer above liquidation price (default: 15%)
            state_file: Path to state persistence file
        """

        # Validate inputs
        assert initial_capital > 0, "Initial capital must be positive"
        assert 0 < max_risk_per_trade <= 0.1, "Risk per trade must be between 0% and 10%"
        assert 0 < max_daily_drawdown <= 0.5, "Daily drawdown must be between 0% and 50%"
        assert 0 < max_total_drawdown <= 0.5, "Total drawdown must be between 0% and 50%"
        assert max_leverage >= 1.0, "Leverage must be at least 1x"

        # Risk parameters
        self.initial_capital = initial_capital
        self.max_risk_per_trade = max_risk_per_trade
        self.max_daily_drawdown = max_daily_drawdown
        self.max_total_drawdown = max_total_drawdown
        self.max_leverage = max_leverage
        self.max_positions = max_positions
        self.high_volatility_leverage = high_volatility_leverage
        self.volatility_threshold_atr_multiplier = volatility_threshold_atr_multiplier

        # Fee parameters
        self.maker_fee = maker_fee
        self.taker_fee = taker_fee
        self.funding_rate_per_8h = funding_rate_per_8h
        self.slippage_bps = slippage_bps / 10000.0  # Convert to decimal

        # Position parameters
        self.max_position_pct = max_position_pct
        self.liquidation_buffer_pct = liquidation_buffer_pct

        # State file
        self.state_file = state_file

        # Initialize metrics
        self.metrics = RiskMetrics(
            initial_capital=initial_capital,
            current_capital=initial_capital,
            peak_capital=initial_capital,
            last_reset_time=datetime.now().isoformat()
        )

        # Current capital tracking
        self.current_capital = initial_capital

        # Trading state
        self.trading_halted = False
        self.halt_reason = None
        self.current_positions = 0

        # Trade history for performance metrics
        self.trade_history: List[Dict] = []
        self.daily_returns: List[float] = []

        # Try to load existing state
        self.load_state()

        logger.info(f"RiskManager initialized with ${initial_capital:.2f} capital")
        logger.info(f"Risk limits: {max_risk_per_trade*100:.1f}% per trade, "
                   f"{max_daily_drawdown*100:.1f}% daily DD, "
                   f"{max_total_drawdown*100:.1f}% total DD")

    def calculate_position_size(
        self,
        entry_price: float,
        stop_loss_price: float,
        direction: str = 'long',
        atr: Optional[float] = None,
        use_taker_fee: bool = True
    ) -> TradeRiskDecision:
        """
        Calculate optimal position size based on risk parameters.

        Args:
            entry_price: Intended entry price
            stop_loss_price: Stop loss price
            direction: 'long' or 'short'
            atr: Average True Range for volatility adjustment
            use_taker_fee: Whether to use taker or maker fee

        Returns:
            TradeRiskDecision with approved/rejected status and sizing details
        """

        warnings = []

        # Validate inputs
        if entry_price <= 0 or stop_loss_price <= 0:
            return TradeRiskDecision(
                approved=False,
                position_size_usd=0.0,
                position_size_units=0.0,
                effective_leverage=0.0,
                risk_amount=0.0,
                risk_pct=0.0,
                stop_loss_price=stop_loss_price,
                liquidation_price=0.0,
                warnings=[],
                rejection_reason="Invalid prices: prices must be positive"
            )

        # Validate stop loss direction
        if direction == 'long' and stop_loss_price >= entry_price:
            return TradeRiskDecision(
                approved=False,
                position_size_usd=0.0,
                position_size_units=0.0,
                effective_leverage=0.0,
                risk_amount=0.0,
                risk_pct=0.0,
                stop_loss_price=stop_loss_price,
                liquidation_price=0.0,
                warnings=[],
                rejection_reason="Invalid stop loss: must be below entry for long"
            )

        if direction == 'short' and stop_loss_price <= entry_price:
            return TradeRiskDecision(
                approved=False,
                position_size_usd=0.0,
                position_size_units=0.0,
                effective_leverage=0.0,
                risk_amount=0.0,
                risk_pct=0.0,
                stop_loss_price=stop_loss_price,
                liquidation_price=0.0,
                warnings=[],
                rejection_reason="Invalid stop loss: must be above entry for short"
            )

        # Calculate stop distance as percentage
        stop_distance_pct = abs(entry_price - stop_loss_price) / entry_price

        if stop_distance_pct < 0.005:  # Less than 0.5%
            warnings.append(f"Very tight stop loss: {stop_distance_pct*100:.2f}%")
        elif stop_distance_pct > 0.10:  # More than 10%
            warnings.append(f"Very wide stop loss: {stop_distance_pct*100:.2f}%")

        # Calculate risk amount in USD
        risk_usd = self.current_capital * self.max_risk_per_trade

        # Calculate base position size from risk
        position_size_usd = risk_usd / stop_distance_pct

        # Determine effective leverage limit (adjust for volatility if ATR provided)
        effective_max_leverage = self.max_leverage
        if atr is not None and atr > 0:
            # If ATR is high relative to price, reduce leverage
            atr_pct = atr / entry_price
            if atr_pct > self.volatility_threshold_atr_multiplier * stop_distance_pct:
                effective_max_leverage = self.high_volatility_leverage
                warnings.append(f"High volatility detected, leverage reduced to {effective_max_leverage}x")

        # Apply leverage cap
        max_with_leverage = self.current_capital * effective_max_leverage
        if position_size_usd > max_with_leverage:
            position_size_usd = max_with_leverage
            warnings.append(f"Position size capped by leverage limit ({effective_max_leverage}x)")

        # Apply max exposure cap
        max_exposure = self.current_capital * self.max_position_pct
        if position_size_usd > max_exposure:
            position_size_usd = max_exposure
            warnings.append(f"Position size capped at {self.max_position_pct*100:.0f}% of capital")

        # Account for fees and slippage
        fee_rate = self.taker_fee if use_taker_fee else self.maker_fee
        total_cost_pct = fee_rate + self.slippage_bps
        position_size_usd = position_size_usd * (1 - total_cost_pct)

        # Calculate position size in units
        position_size_units = position_size_usd / entry_price

        # Calculate effective leverage
        effective_leverage = position_size_usd / self.current_capital

        # Calculate liquidation price
        liquidation_price = self._calculate_liquidation_price(
            entry_price=entry_price,
            leverage=effective_leverage,
            direction=direction
        )

        # Validate stop loss is not beyond liquidation (only relevant if leveraged)
        if effective_leverage > 1.0:
            if direction == 'long':
                if liquidation_price > 0 and stop_loss_price <= liquidation_price:
                    return TradeRiskDecision(
                        approved=False,
                        position_size_usd=position_size_usd,
                        position_size_units=position_size_units,
                        effective_leverage=effective_leverage,
                        risk_amount=risk_usd,
                        risk_pct=self.max_risk_per_trade,
                        stop_loss_price=stop_loss_price,
                        liquidation_price=liquidation_price,
                        warnings=warnings,
                        rejection_reason=f"Stop loss (${stop_loss_price:.2f}) below liquidation (${liquidation_price:.2f})"
                    )

                # Check buffer
                if liquidation_price > 0:
                    buffer = (stop_loss_price - liquidation_price) / liquidation_price
                    if buffer < self.liquidation_buffer_pct:
                        warnings.append(f"Stop loss close to liquidation (buffer: {buffer*100:.1f}%)")

            else:  # short
                if liquidation_price < float('inf') and stop_loss_price >= liquidation_price:
                    return TradeRiskDecision(
                        approved=False,
                        position_size_usd=position_size_usd,
                        position_size_units=position_size_units,
                        effective_leverage=effective_leverage,
                        risk_amount=risk_usd,
                        risk_pct=self.max_risk_per_trade,
                        stop_loss_price=stop_loss_price,
                        liquidation_price=liquidation_price,
                        warnings=warnings,
                        rejection_reason=f"Stop loss (${stop_loss_price:.2f}) above liquidation (${liquidation_price:.2f})"
                    )

                # Check buffer
                if liquidation_price < float('inf'):
                    buffer = (liquidation_price - stop_loss_price) / liquidation_price
                    if buffer < self.liquidation_buffer_pct:
                        warnings.append(f"Stop loss close to liquidation (buffer: {buffer*100:.1f}%)")

        # Calculate actual risk percentage based on final position size
        actual_risk_usd = position_size_usd * stop_distance_pct
        actual_risk_pct = actual_risk_usd / self.current_capital

        # Final approval
        return TradeRiskDecision(
            approved=True,
            position_size_usd=position_size_usd,
            position_size_units=position_size_units,
            effective_leverage=effective_leverage,
            risk_amount=actual_risk_usd,
            risk_pct=actual_risk_pct,
            stop_loss_price=stop_loss_price,
            liquidation_price=liquidation_price,
            warnings=warnings
        )

    def can_take_trade(self, trade_decision: TradeRiskDecision) -> Tuple[bool, Optional[str]]:
        """
        Check if trade can be taken based on circuit breakers and risk limits.

        Args:
            trade_decision: TradeRiskDecision from calculate_position_size()

        Returns:
            Tuple of (can_trade: bool, reason: Optional[str])
        """

        # Check if trading is halted
        if self.trading_halted:
            return False, f"Trading halted: {self.halt_reason}"

        # Check if trade was approved by position sizing
        if not trade_decision.approved:
            return False, trade_decision.rejection_reason

        # Check maximum positions
        if self.current_positions >= self.max_positions:
            return False, f"Maximum positions reached ({self.max_positions})"

        # Check daily drawdown limit
        daily_dd_pct = abs(self.metrics.daily_pnl) / self.initial_capital
        if daily_dd_pct >= self.max_daily_drawdown:
            reason = f"Daily drawdown limit reached: {daily_dd_pct*100:.2f}% >= {self.max_daily_drawdown*100:.2f}%"
            self.halt_trading(reason)
            return False, reason

        # Check total drawdown limit
        if self.metrics.current_drawdown >= self.max_total_drawdown:
            reason = f"Total drawdown limit reached: {self.metrics.current_drawdown*100:.2f}% >= {self.max_total_drawdown*100:.2f}%"
            self.halt_trading(reason)
            return False, reason

        # Check if we have enough capital for the trade
        if trade_decision.position_size_usd > self.current_capital * self.max_position_pct:
            return False, f"Insufficient capital for position size"

        # All checks passed
        return True, None

    def record_trade(
        self,
        entry_price: float,
        exit_price: float,
        position_size_usd: float,
        direction: str,
        pnl: float,
        fees_paid: float,
        funding_paid: float = 0.0,
        is_winner: bool = None,
        trade_duration_hours: float = 0.0
    ) -> None:
        """
        Record a completed trade and update all metrics.

        Args:
            entry_price: Entry price
            exit_price: Exit price
            position_size_usd: Position size in USD
            direction: 'long' or 'short'
            pnl: Profit/loss in USD (net of fees)
            fees_paid: Total fees paid
            funding_paid: Funding paid (positive = paid, negative = received)
            is_winner: Whether trade was profitable (auto-calculated if None)
            trade_duration_hours: Duration of trade in hours
        """

        if is_winner is None:
            is_winner = pnl > 0

        # Update capital
        self.current_capital += pnl
        self.metrics.current_capital = self.current_capital

        # Update peak capital and drawdown
        if self.current_capital > self.metrics.peak_capital:
            self.metrics.peak_capital = self.current_capital

        self.metrics.current_drawdown = (
            (self.metrics.peak_capital - self.current_capital) / self.metrics.peak_capital
        )

        if self.metrics.current_drawdown > self.metrics.max_drawdown:
            self.metrics.max_drawdown = self.metrics.current_drawdown

        # Update daily P&L
        self.metrics.daily_pnl += pnl

        # Update trade statistics
        self.metrics.total_trades += 1
        self.metrics.total_pnl += pnl
        self.metrics.total_fees_paid += fees_paid
        self.metrics.total_funding_paid += funding_paid

        if is_winner:
            self.metrics.winning_trades += 1
            if pnl > self.metrics.largest_win:
                self.metrics.largest_win = pnl
        else:
            self.metrics.losing_trades += 1
            if pnl < self.metrics.largest_loss:
                self.metrics.largest_loss = pnl

        # Update win rate
        if self.metrics.total_trades > 0:
            self.metrics.win_rate = self.metrics.winning_trades / self.metrics.total_trades

        # Update average win/loss
        if self.metrics.winning_trades > 0:
            winning_trades_pnl = sum(t['pnl'] for t in self.trade_history if t.get('is_winner', False))
            self.metrics.average_win = (winning_trades_pnl + (pnl if is_winner else 0)) / (
                self.metrics.winning_trades
            )

        if self.metrics.losing_trades > 0:
            losing_trades_pnl = sum(t['pnl'] for t in self.trade_history if not t.get('is_winner', True))
            self.metrics.average_loss = (losing_trades_pnl + (pnl if not is_winner else 0)) / (
                self.metrics.losing_trades
            )

        # Update profit factor
        gross_profit = sum(t['pnl'] for t in self.trade_history if t.get('pnl', 0) > 0) + (pnl if pnl > 0 else 0)
        gross_loss = abs(sum(t['pnl'] for t in self.trade_history if t.get('pnl', 0) < 0) + (pnl if pnl < 0 else 0))

        if gross_loss > 0:
            self.metrics.profit_factor = gross_profit / gross_loss
        else:
            self.metrics.profit_factor = float('inf') if gross_profit > 0 else 0.0

        # Store trade in history
        trade_record = {
            'timestamp': datetime.now().isoformat(),
            'entry_price': entry_price,
            'exit_price': exit_price,
            'position_size_usd': position_size_usd,
            'direction': direction,
            'pnl': pnl,
            'pnl_pct': (pnl / position_size_usd) * 100 if position_size_usd > 0 else 0,
            'fees_paid': fees_paid,
            'funding_paid': funding_paid,
            'is_winner': is_winner,
            'duration_hours': trade_duration_hours,
            'capital_after': self.current_capital
        }
        self.trade_history.append(trade_record)

        # Update daily returns for Sharpe/Sortino calculation
        daily_return = pnl / self.initial_capital
        self.daily_returns.append(daily_return)

        # Update Sharpe and Sortino ratios
        self.metrics.sharpe_ratio = self.calculate_sharpe_ratio()
        self.metrics.sortino_ratio = self.calculate_sortino_ratio()

        # Update last trade time
        self.metrics.last_trade_time = datetime.now().isoformat()

        # Log trade
        logger.info(f"Trade recorded: {direction.upper()} ${position_size_usd:.2f} | "
                   f"P&L: ${pnl:+.2f} ({trade_record['pnl_pct']:+.2f}%) | "
                   f"Capital: ${self.current_capital:.2f} | "
                   f"Win Rate: {self.metrics.win_rate*100:.1f}%")

        # Check circuit breakers after recording trade
        self.check_drawdown_limits()

        # Save state
        self.save_state()

    def check_drawdown_limits(self) -> None:
        """Check if drawdown limits are breached and halt trading if necessary"""

        # Check daily drawdown
        daily_dd_pct = abs(self.metrics.daily_pnl) / self.initial_capital
        if daily_dd_pct >= self.max_daily_drawdown and not self.trading_halted:
            reason = f"Daily drawdown limit breached: {daily_dd_pct*100:.2f}% (limit: {self.max_daily_drawdown*100:.2f}%)"
            self.halt_trading(reason)
            self._send_alert(reason, level='CRITICAL')
            return

        # Check total drawdown
        if self.metrics.current_drawdown >= self.max_total_drawdown and not self.trading_halted:
            reason = f"Total drawdown limit breached: {self.metrics.current_drawdown*100:.2f}% (limit: {self.max_total_drawdown*100:.2f}%)"
            self.halt_trading(reason)
            self._send_alert(reason, level='CRITICAL')
            return

        # Warning thresholds (80% of limit)
        if daily_dd_pct >= self.max_daily_drawdown * 0.8:
            warning = f"Daily drawdown at {daily_dd_pct*100:.2f}% (80% of limit)"
            logger.warning(warning)
            self._send_alert(warning, level='WARNING')

        if self.metrics.current_drawdown >= self.max_total_drawdown * 0.8:
            warning = f"Total drawdown at {self.metrics.current_drawdown*100:.2f}% (80% of limit)"
            logger.warning(warning)
            self._send_alert(warning, level='WARNING')

    def halt_trading(self, reason: str) -> None:
        """
        Halt all trading activity.

        Args:
            reason: Reason for halting trading
        """
        self.trading_halted = True
        self.halt_reason = reason
        logger.critical(f"TRADING HALTED: {reason}")
        self.save_state()

    def resume_trading(self, manual_override: bool = False) -> bool:
        """
        Resume trading after halt (requires manual override).

        Args:
            manual_override: Must be True to resume trading

        Returns:
            True if trading resumed, False otherwise
        """
        if not manual_override:
            logger.warning("Trading resume requires manual_override=True")
            return False

        self.trading_halted = False
        old_reason = self.halt_reason
        self.halt_reason = None
        logger.warning(f"Trading manually resumed (was halted: {old_reason})")
        self.save_state()
        return True

    def reset_daily_metrics(self) -> None:
        """Reset daily metrics (call at start of new trading day)"""
        logger.info(f"Resetting daily metrics. Previous daily P&L: ${self.metrics.daily_pnl:+.2f}")
        self.metrics.daily_pnl = 0.0
        self.metrics.last_reset_time = datetime.now().isoformat()
        self.save_state()

    def get_risk_metrics(self) -> Dict:
        """
        Get current risk metrics.

        Returns:
            Dictionary of all risk metrics
        """
        return self.metrics.to_dict()

    def calculate_sharpe_ratio(self, risk_free_rate: float = 0.0) -> float:
        """
        Calculate Sharpe ratio from daily returns.

        Args:
            risk_free_rate: Annual risk-free rate (default: 0%)

        Returns:
            Sharpe ratio (annualized)
        """
        if len(self.daily_returns) < 2:
            return 0.0

        returns = np.array(self.daily_returns)
        excess_returns = returns - (risk_free_rate / 365)

        if np.std(returns) == 0:
            return 0.0

        sharpe = np.mean(excess_returns) / np.std(returns)
        # Annualize (assuming ~252 trading days)
        sharpe_annualized = sharpe * np.sqrt(252)

        return sharpe_annualized

    def calculate_sortino_ratio(self, risk_free_rate: float = 0.0) -> float:
        """
        Calculate Sortino ratio (uses downside deviation instead of total volatility).

        Args:
            risk_free_rate: Annual risk-free rate (default: 0%)

        Returns:
            Sortino ratio (annualized)
        """
        if len(self.daily_returns) < 2:
            return 0.0

        returns = np.array(self.daily_returns)
        excess_returns = returns - (risk_free_rate / 365)

        # Calculate downside deviation (only negative returns)
        downside_returns = returns[returns < 0]
        if len(downside_returns) == 0:
            return float('inf') if np.mean(excess_returns) > 0 else 0.0

        downside_dev = np.std(downside_returns)
        if downside_dev == 0:
            return 0.0

        sortino = np.mean(excess_returns) / downside_dev
        # Annualize
        sortino_annualized = sortino * np.sqrt(252)

        return sortino_annualized

    def _calculate_liquidation_price(
        self,
        entry_price: float,
        leverage: float,
        direction: str
    ) -> float:
        """
        Calculate liquidation price for a leveraged position.

        Args:
            entry_price: Entry price
            leverage: Effective leverage
            direction: 'long' or 'short'

        Returns:
            Liquidation price
        """
        # Simplified liquidation calculation
        # Liquidation occurs when loss = margin (1/leverage of position)
        # For long: liq_price = entry * (1 - 1/leverage)
        # For short: liq_price = entry * (1 + 1/leverage)

        if leverage <= 1.0:
            # No liquidation risk at 1x leverage
            return 0.0 if direction == 'long' else float('inf')

        margin_pct = 1.0 / leverage

        if direction == 'long':
            # Long position liquidates when price drops by margin %
            liquidation_price = entry_price * (1 - margin_pct * 0.9)  # 0.9 for safety
        else:
            # Short position liquidates when price rises by margin %
            liquidation_price = entry_price * (1 + margin_pct * 0.9)

        return liquidation_price

    def _send_alert(self, message: str, level: str = 'INFO') -> None:
        """
        Send alert (placeholder for email/SMS/webhook integration).

        Args:
            message: Alert message
            level: Alert level ('INFO', 'WARNING', 'CRITICAL')
        """
        # Placeholder for future alert integration
        # Could integrate with:
        # - Email (SMTP)
        # - SMS (Twilio)
        # - Slack/Discord webhooks
        # - Telegram bot

        alert_msg = f"[{level}] RISK ALERT: {message}"
        logger.log(
            logging.CRITICAL if level == 'CRITICAL' else
            logging.WARNING if level == 'WARNING' else
            logging.INFO,
            alert_msg
        )

    def save_state(self) -> None:
        """Save risk manager state to JSON file"""
        state = {
            'metrics': self.metrics.to_dict(),
            'current_capital': self.current_capital,
            'trading_halted': self.trading_halted,
            'halt_reason': self.halt_reason,
            'current_positions': self.current_positions,
            'trade_history': self.trade_history[-100:],  # Keep last 100 trades
            'daily_returns': self.daily_returns[-252:],  # Keep last year
            'saved_at': datetime.now().isoformat()
        }

        try:
            with open(self.state_file, 'w') as f:
                json.dump(state, f, indent=2)
            logger.debug(f"State saved to {self.state_file}")
        except Exception as e:
            logger.error(f"Failed to save state: {e}")

    def load_state(self) -> bool:
        """
        Load risk manager state from JSON file.

        Returns:
            True if state loaded successfully, False otherwise
        """
        if not os.path.exists(self.state_file):
            logger.info("No existing state file found, starting fresh")
            return False

        try:
            with open(self.state_file, 'r') as f:
                state = json.load(f)

            # Restore metrics
            self.metrics = RiskMetrics.from_dict(state['metrics'])
            self.current_capital = state['current_capital']
            self.trading_halted = state['trading_halted']
            self.halt_reason = state.get('halt_reason')
            self.current_positions = state.get('current_positions', 0)
            self.trade_history = state.get('trade_history', [])
            self.daily_returns = state.get('daily_returns', [])

            logger.info(f"State loaded from {self.state_file} (saved at: {state.get('saved_at', 'unknown')})")
            logger.info(f"Current capital: ${self.current_capital:.2f}, "
                       f"Total trades: {self.metrics.total_trades}, "
                       f"Win rate: {self.metrics.win_rate*100:.1f}%")

            if self.trading_halted:
                logger.warning(f"Trading is HALTED: {self.halt_reason}")

            return True

        except Exception as e:
            logger.error(f"Failed to load state: {e}")
            return False

    def get_performance_summary(self) -> str:
        """
        Get formatted performance summary.

        Returns:
            Formatted string with key performance metrics
        """
        summary = f"""
{'='*60}
RISK MANAGER PERFORMANCE SUMMARY
{'='*60}

CAPITAL:
  Initial Capital:     ${self.metrics.initial_capital:,.2f}
  Current Capital:     ${self.metrics.current_capital:,.2f}
  Peak Capital:        ${self.metrics.peak_capital:,.2f}
  Total P&L:           ${self.metrics.total_pnl:+,.2f} ({(self.metrics.total_pnl/self.metrics.initial_capital)*100:+.2f}%)
  Daily P&L:           ${self.metrics.daily_pnl:+,.2f}

DRAWDOWN:
  Current Drawdown:    {self.metrics.current_drawdown*100:.2f}%
  Max Drawdown:        {self.metrics.max_drawdown*100:.2f}%
  Daily DD Limit:      {self.max_daily_drawdown*100:.2f}%
  Total DD Limit:      {self.max_total_drawdown*100:.2f}%

TRADES:
  Total Trades:        {self.metrics.total_trades}
  Winning Trades:      {self.metrics.winning_trades}
  Losing Trades:       {self.metrics.losing_trades}
  Win Rate:            {self.metrics.win_rate*100:.2f}%

PERFORMANCE:
  Average Win:         ${self.metrics.average_win:+.2f}
  Average Loss:        ${self.metrics.average_loss:+.2f}
  Largest Win:         ${self.metrics.largest_win:+.2f}
  Largest Loss:        ${self.metrics.largest_loss:+.2f}
  Profit Factor:       {self.metrics.profit_factor:.2f}
  Sharpe Ratio:        {self.metrics.sharpe_ratio:.2f}
  Sortino Ratio:       {self.metrics.sortino_ratio:.2f}

COSTS:
  Total Fees Paid:     ${self.metrics.total_fees_paid:,.2f}
  Total Funding Paid:  ${self.metrics.total_funding_paid:+,.2f}

STATUS:
  Trading Halted:      {'YES - ' + str(self.halt_reason) if self.trading_halted else 'NO'}
  Current Positions:   {self.current_positions}
  Last Trade:          {self.metrics.last_trade_time or 'None'}
  Last Reset:          {self.metrics.last_reset_time or 'None'}

{'='*60}
"""
        return summary


# Recommended default configuration for $1k capital on Hyperliquid
RECOMMENDED_RISK_PARAMS = {
    'initial_capital': 1000.0,
    'max_risk_per_trade': 0.02,  # 2% per trade
    'max_daily_drawdown': 0.05,  # 5% daily
    'max_total_drawdown': 0.15,  # 15% total
    'max_leverage': 3.0,
    'max_positions': 1,
    'high_volatility_leverage': 2.0,
    'volatility_threshold_atr_multiplier': 1.5,
    'maker_fee': 0.0002,  # 0.02% Hyperliquid maker fee
    'taker_fee': 0.0005,  # 0.05% Hyperliquid taker fee
    'funding_rate_per_8h': 0.0001,  # 0.01% per 8h
    'slippage_bps': 1.0,  # 1 basis point
    'max_position_pct': 0.95,  # Use max 95% of capital
    'liquidation_buffer_pct': 0.15  # 15% buffer above liquidation
}


if __name__ == "__main__":
    """Example usage and testing"""

    print("=" * 80)
    print("RISK MANAGER - EXAMPLE USAGE")
    print("=" * 80)

    # Example 1: Initialize Risk Manager
    print("\n1. Initializing Risk Manager with $1000 capital...")
    rm = RiskManager(**RECOMMENDED_RISK_PARAMS)
    print(f"   ✓ Initialized with ${rm.current_capital:.2f}")

    # Example 2: Calculate position size for a trade
    print("\n2. Calculating position size for BTC long trade...")
    print("   Entry: $95,000 | Stop: $93,100 (2% stop)")

    decision = rm.calculate_position_size(
        entry_price=95000,
        stop_loss_price=93100,
        direction='long'
    )

    print(f"   Approved: {decision.approved}")
    print(f"   Position Size: ${decision.position_size_usd:.2f}")
    print(f"   Position Units: {decision.position_size_units:.6f} BTC")
    print(f"   Effective Leverage: {decision.effective_leverage:.2f}x")
    print(f"   Risk Amount: ${decision.risk_amount:.2f} ({decision.risk_pct*100:.2f}%)")
    print(f"   Liquidation Price: ${decision.liquidation_price:.2f}")
    if decision.warnings:
        print(f"   Warnings: {', '.join(decision.warnings)}")

    # Example 3: Check if we can take the trade
    print("\n3. Checking if trade can be taken...")
    can_trade, reason = rm.can_take_trade(decision)
    print(f"   Can Trade: {can_trade}")
    if reason:
        print(f"   Reason: {reason}")

    # Example 4: Simulate a winning trade
    print("\n4. Recording a winning trade (+$30 P&L)...")
    rm.current_positions = 1
    rm.record_trade(
        entry_price=95000,
        exit_price=96500,
        position_size_usd=decision.position_size_usd,
        direction='long',
        pnl=30.0,
        fees_paid=1.0,
        funding_paid=0.1,
        is_winner=True,
        trade_duration_hours=4.0
    )
    rm.current_positions = 0
    print(f"   ✓ Trade recorded. New capital: ${rm.current_capital:.2f}")

    # Example 5: Simulate a losing trade
    print("\n5. Recording a losing trade (-$20 P&L)...")
    decision2 = rm.calculate_position_size(
        entry_price=96500,
        stop_loss_price=94565,
        direction='long'
    )
    rm.current_positions = 1
    rm.record_trade(
        entry_price=96500,
        exit_price=94565,
        position_size_usd=decision2.position_size_usd,
        direction='long',
        pnl=-20.0,
        fees_paid=1.0,
        funding_paid=0.1,
        is_winner=False,
        trade_duration_hours=2.0
    )
    rm.current_positions = 0
    print(f"   ✓ Trade recorded. New capital: ${rm.current_capital:.2f}")

    # Example 6: Trigger circuit breaker
    print("\n6. Simulating circuit breaker trigger (large loss)...")
    decision3 = rm.calculate_position_size(
        entry_price=94500,
        stop_loss_price=92610,
        direction='long'
    )
    rm.current_positions = 1
    rm.record_trade(
        entry_price=94500,
        exit_price=92610,
        position_size_usd=decision3.position_size_usd,
        direction='long',
        pnl=-55.0,  # This should trigger daily drawdown limit
        fees_paid=1.0,
        funding_paid=0.1,
        is_winner=False,
        trade_duration_hours=1.0
    )
    rm.current_positions = 0

    if rm.trading_halted:
        print(f"   ✓ Circuit breaker TRIGGERED!")
        print(f"   Halt Reason: {rm.halt_reason}")

    # Example 7: Display performance summary
    print(rm.get_performance_summary())

    # Example 8: Save and load state
    print("\n7. Testing state persistence...")
    rm.save_state()
    print(f"   ✓ State saved to {rm.state_file}")

    rm2 = RiskManager(**RECOMMENDED_RISK_PARAMS)
    print(f"   ✓ State loaded. Capital: ${rm2.current_capital:.2f}, Trades: {rm2.metrics.total_trades}")

    print("\n" + "=" * 80)
    print("EXAMPLE USAGE COMPLETE")
    print("=" * 80)
