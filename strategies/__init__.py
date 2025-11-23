"""
Trading strategies module
"""
from .volatility_breakout import (
    VolatilityBreakoutStrategy,
    StrategyConfig,
    get_signal_breakout
)

__all__ = [
    'VolatilityBreakoutStrategy',
    'StrategyConfig',
    'get_signal_breakout'
]
