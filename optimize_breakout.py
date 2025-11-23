#!/usr/bin/env python3
"""
Genetic Algorithm Optimizer for Volatility Breakout Strategy

Uses DEAP library to optimize strategy parameters:
- squeeze_threshold
- breakout_multiplier
- volume_multiplier
- trail_multiplier
- profit_target_multiplier

Fitness function balances:
- Sharpe ratio (risk-adjusted returns)
- Maximum drawdown (risk control)
- Win rate (consistency)
- Total trades (avoid overfitting to few trades)
"""

import pandas as pd
import numpy as np
import random
from deap import base, creator, tools, algorithms
import sys
from io import StringIO
from typing import Dict, Tuple

# Import strategy components
from strategies.volatility_breakout import VolatilityBreakoutStrategy, StrategyConfig
from backtester import run_backtest_breakout, INITIAL_CAPITAL, load_data, DATA_FILE

# Suppress warnings
import warnings
warnings.filterwarnings('ignore')


# === PARAMETER SEARCH SPACE ===
PARAM_BOUNDS = {
    'squeeze_threshold': (0.015, 0.050),      # 1.5% to 5% BB width
    'breakout_multiplier': (1.1, 1.8),        # ATR multiplier
    'volume_multiplier': (1.0, 1.5),          # Volume surge threshold
    'trail_multiplier': (2.0, 4.0),           # Trailing stop distance
    'profit_target_multiplier': (3.0, 6.0),   # Take profit distance
}

# Fixed parameters (not optimized)
FIXED_PARAMS = {
    'bb_period': 20,
    'bb_std': 2.0,
    'atr_period': 14,
    'atr_ma_period': 20,
    'ema_period': 20,
    'rsi_period': 14,
    'stop_loss_pct': 0.02,
    'rsi_bullish_min': 50.0,
    'rsi_bullish_max': 70.0,
    'rsi_bearish_min': 30.0,
    'rsi_bearish_max': 50.0,
}


def evaluate_strategy(individual) -> Tuple[float]:
    """
    Evaluate a parameter set and return fitness score.

    Args:
        individual: List of [squeeze_threshold, breakout_multiplier, volume_multiplier,
                            trail_multiplier, profit_target_multiplier]

    Returns:
        Tuple with single fitness value (higher is better)
    """
    # Unpack individual
    squeeze_thresh, breakout_mult, volume_mult, trail_mult, profit_mult = individual

    # Create config with these parameters
    config = StrategyConfig(
        **FIXED_PARAMS,
        squeeze_threshold=squeeze_thresh,
        breakout_multiplier=breakout_mult,
        volume_multiplier=volume_mult,
        trail_multiplier=trail_mult,
        profit_target_multiplier=profit_mult
    )

    # Suppress backtest output
    old_stdout = sys.stdout
    sys.stdout = StringIO()

    try:
        # Run backtest
        result = run_backtest_breakout(global_data, config)

        if result is None or result['trades'] is None:
            return (-1000.0,)  # Penalty for failed backtest

        # Calculate metrics
        roi = result['roi']
        trades = result['trades']

        # Extract completed trades (close signals)
        completed_trades = [t for t in trades if 'CLOSE' in t.get('action', '')]
        num_trades = len(completed_trades)

        # Require minimum trades to avoid overfitting
        if num_trades < 3:
            return (-500.0,)  # Penalty for too few trades

        # Calculate win rate
        winners = sum(1 for t in completed_trades if t.get('pnl_net', 0) > 0)
        win_rate = winners / num_trades if num_trades > 0 else 0

        # Calculate drawdown
        capital_curve = [INITIAL_CAPITAL]
        for trade in completed_trades:
            capital_curve.append(capital_curve[-1] + trade.get('pnl_net', 0))

        max_capital = capital_curve[0]
        max_dd = 0
        for capital in capital_curve:
            if capital > max_capital:
                max_capital = capital
            dd = (max_capital - capital) / max_capital
            if dd > max_dd:
                max_dd = dd

        # Calculate Sharpe-like ratio (returns / volatility)
        pnls = [t.get('pnl_net', 0) for t in completed_trades]
        avg_pnl = np.mean(pnls) if pnls else 0
        std_pnl = np.std(pnls) if len(pnls) > 1 else 1
        sharpe_like = (avg_pnl / std_pnl) if std_pnl > 0 else 0

        # Composite fitness function
        # Weights: 40% Sharpe, 30% Drawdown, 15% Win Rate, 10% ROI, 5% Trade Count
        sharpe_score = min(sharpe_like / 2.0, 1.0) * 100  # Cap at 100
        dd_score = (1 - max_dd) * 100 if max_dd < 1.0 else 0
        win_rate_score = win_rate * 100
        roi_score = min(roi / 20.0, 1.0) * 100  # Cap at 20% ROI = 100 score
        trade_penalty = -abs(num_trades - 10) * 2  # Prefer ~10 trades

        fitness = (
            0.40 * sharpe_score +
            0.30 * dd_score +
            0.15 * win_rate_score +
            0.10 * roi_score +
            0.05 * (100 + trade_penalty)
        )

        return (fitness,)

    except Exception as e:
        return (-1000.0,)  # Penalty for errors

    finally:
        sys.stdout = old_stdout


def run_optimization(data: pd.DataFrame, population_size=50, generations=30):
    """
    Run genetic algorithm optimization.

    Args:
        data: Historical OHLCV data
        population_size: Number of individuals per generation
        generations: Number of generations to evolve

    Returns:
        Best individual and statistics
    """
    global global_data
    global_data = data

    # Create DEAP types
    creator.create("FitnessMax", base.Fitness, weights=(1.0,))
    creator.create("Individual", list, fitness=creator.FitnessMax)

    # Create toolbox
    toolbox = base.Toolbox()

    # Attribute generators
    toolbox.register("squeeze_threshold", random.uniform, *PARAM_BOUNDS['squeeze_threshold'])
    toolbox.register("breakout_multiplier", random.uniform, *PARAM_BOUNDS['breakout_multiplier'])
    toolbox.register("volume_multiplier", random.uniform, *PARAM_BOUNDS['volume_multiplier'])
    toolbox.register("trail_multiplier", random.uniform, *PARAM_BOUNDS['trail_multiplier'])
    toolbox.register("profit_target_multiplier", random.uniform, *PARAM_BOUNDS['profit_target_multiplier'])

    # Individual and population
    toolbox.register("individual", tools.initCycle, creator.Individual,
                     (toolbox.squeeze_threshold, toolbox.breakout_multiplier,
                      toolbox.volume_multiplier, toolbox.trail_multiplier,
                      toolbox.profit_target_multiplier), n=1)
    toolbox.register("population", tools.initRepeat, list, toolbox.individual)

    # Genetic operators
    toolbox.register("evaluate", evaluate_strategy)
    toolbox.register("mate", tools.cxBlend, alpha=0.5)
    toolbox.register("mutate", tools.mutGaussian, mu=0, sigma=0.2, indpb=0.2)
    toolbox.register("select", tools.selTournament, tournsize=3)

    # Bounds enforcement
    def check_bounds(min_vals, max_vals):
        def decorator(func):
            def wrapper(*args, **kwargs):
                offspring = func(*args, **kwargs)
                for child in offspring:
                    for i in range(len(child)):
                        if child[i] < min_vals[i]:
                            child[i] = min_vals[i]
                        elif child[i] > max_vals[i]:
                            child[i] = max_vals[i]
                return offspring
            return wrapper
        return decorator

    min_vals = [PARAM_BOUNDS[k][0] for k in ['squeeze_threshold', 'breakout_multiplier',
                                               'volume_multiplier', 'trail_multiplier',
                                               'profit_target_multiplier']]
    max_vals = [PARAM_BOUNDS[k][1] for k in ['squeeze_threshold', 'breakout_multiplier',
                                               'volume_multiplier', 'trail_multiplier',
                                               'profit_target_multiplier']]

    toolbox.decorate("mate", check_bounds(min_vals, max_vals))
    toolbox.decorate("mutate", check_bounds(min_vals, max_vals))

    # Statistics
    stats = tools.Statistics(lambda ind: ind.fitness.values)
    stats.register("avg", np.mean)
    stats.register("std", np.std)
    stats.register("min", np.min)
    stats.register("max", np.max)

    # Run optimization
    print("="*70)
    print("🧬 GENETIC ALGORITHM OPTIMIZATION - Volatility Breakout Strategy")
    print("="*70)
    print(f"Population Size: {population_size}")
    print(f"Generations: {generations}")
    print(f"Total Evaluations: {population_size * generations}")
    print(f"Parameter Space: {np.prod([b[1]-b[0] for b in PARAM_BOUNDS.values()]):.2e} combinations")
    print("="*70)
    print("")

    population = toolbox.population(n=population_size)

    # Run evolution
    population, logbook = algorithms.eaSimple(
        population, toolbox,
        cxpb=0.7,  # Crossover probability
        mutpb=0.2,  # Mutation probability
        ngen=generations,
        stats=stats,
        verbose=True
    )

    # Get best individual
    best_ind = tools.selBest(population, 1)[0]

    return best_ind, logbook


def main():
    """Main execution"""
    print("\n" + "="*70)
    print("🎯 VOLATILITY BREAKOUT STRATEGY OPTIMIZER")
    print("="*70)

    # Load data
    print("\n[1] Loading historical data...")
    df = load_data(DATA_FILE)
    if df.empty:
        print("ERROR: Failed to load data")
        return

    print(f"    ✓ Loaded {len(df)} candles")
    print(f"    Date range: {df.index[0]} to {df.index[-1]}")

    # Run optimization
    print("\n[2] Running Genetic Algorithm Optimization...")
    best_individual, logbook = run_optimization(df, population_size=40, generations=25)

    # Decode best parameters
    param_names = ['squeeze_threshold', 'breakout_multiplier', 'volume_multiplier',
                   'trail_multiplier', 'profit_target_multiplier']
    best_params = dict(zip(param_names, best_individual))

    # Display results
    print("\n" + "="*70)
    print("🏆 OPTIMIZATION COMPLETE")
    print("="*70)
    print("\n📊 Best Parameters Found:")
    print(f"  Squeeze Threshold:       {best_params['squeeze_threshold']:.4f}")
    print(f"  Breakout Multiplier:     {best_params['breakout_multiplier']:.2f}x")
    print(f"  Volume Multiplier:       {best_params['volume_multiplier']:.2f}x")
    print(f"  Trail Multiplier:        {best_params['trail_multiplier']:.2f}x")
    print(f"  Profit Target Mult:      {best_params['profit_target_multiplier']:.2f}x")
    print(f"\n  Fitness Score:           {best_individual.fitness.values[0]:.2f}")

    # Test best parameters
    print("\n[3] Testing best parameters on full dataset...")
    config = StrategyConfig(**FIXED_PARAMS, **best_params)
    results = run_backtest_breakout(df, config)

    if results:
        print("\n" + "="*70)
        print("💾 SAVE THESE PARAMETERS")
        print("="*70)
        print("\nAdd to strategies/volatility_breakout.py:")
        print("\n# Optimized Configuration")
        print("@dataclass")
        print("class OptimizedConfig(StrategyConfig):")
        for param, value in best_params.items():
            print(f"    {param}: float = {value:.4f}")
        print("\n" + "="*70)


if __name__ == '__main__':
    main()
