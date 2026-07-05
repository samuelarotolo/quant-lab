"""Copilot: strategy-validation pipeline over an uploaded trade log.

Runs inside the sandbox as first-party code:

    python -m quantlab.copilot analyses/<id>/params.json

params.json: {"trades_path": ..., "out_path": ..., "seed": 42,
              "regime_symbol": "SPY", "n_sims": 5000,
              "ruleset": {account_size, eval_fee, profit_target,
                          max_daily_loss, trailing_max_drawdown,
                          min_trading_days, max_days, profit_split,
                          funded_horizon_days}}

The trades parquet needs `ts` (entry timestamp) and `pnl` (per-trade net
P&L); `exit_ts`, `side`, `size` enrich correlations when present. Writes a
single report.json — all downstream rendering happens in the web app.

Statistical honesty notes are embedded in the report: Monte Carlo resamples
the *observed* trades (it cannot manufacture unseen tail events), the
prop-firm simulator works at daily granularity (intraday loss-limit
breaches inside a winning day are invisible), and regime tags come from a
reference symbol, not the traded instruments.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

GRADE_WEIGHTS = {
    "edge": 0.25,        # profit factor
    "consistency": 0.25,  # daily Sharpe vs the user's 1.2 bar
    "drawdown": 0.20,    # recovery factor
    "tail": 0.10,        # worst loss vs typical loss
    "robustness": 0.20,  # MC fraction of profitable paths
}
GRADE_LETTERS = [(85, "A"), (70, "B"), (55, "C"), (40, "D")]

DEFAULT_RULESET = {
    "name": "50k Topstep-style eval",
    "account_size": 50_000,
    "eval_fee": 165.0,
    "profit_target": 3_000.0,
    "max_daily_loss": 1_000.0,
    "trailing_max_drawdown": 2_000.0,
    "min_trading_days": 2,
    "max_days": 120,
    "profit_split": 0.9,
    "funded_horizon_days": 120,
}


def _py(value):
    """numpy → JSON-safe."""
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        v = float(value)
        return None if np.isnan(v) or np.isinf(v) else v
    if isinstance(value, np.ndarray):
        return [_py(v) for v in value]
    if isinstance(value, dict):
        return {k: _py(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_py(v) for v in value]
    return value


def _percentiles(values: np.ndarray) -> dict:
    return {
        "p5": float(np.percentile(values, 5)),
        "p25": float(np.percentile(values, 25)),
        "p50": float(np.percentile(values, 50)),
        "p75": float(np.percentile(values, 75)),
        "p95": float(np.percentile(values, 95)),
    }


def _max_drawdown(cum: np.ndarray) -> float:
    return float((np.maximum.accumulate(cum) - cum).max()) if len(cum) else 0.0


# ── metrics & grade ─────────────────────────────────────────────────────────

def compute_metrics(trades: pd.DataFrame) -> dict:
    pnl = trades["pnl"].to_numpy(dtype=float)
    wins, losses = pnl[pnl > 0], pnl[pnl < 0]
    cum = pnl.cumsum()
    daily = trades.groupby(trades["ts"].dt.date)["pnl"].sum()
    sharpe = None
    if len(daily) >= 30 and daily.std(ddof=1) > 0:
        sharpe = float(daily.mean() / daily.std(ddof=1) * np.sqrt(252))
    gross_win = float(wins.sum()) if len(wins) else 0.0
    gross_loss = float(-losses.sum()) if len(losses) else 0.0
    max_dd = _max_drawdown(cum)
    return {
        "n_trades": int(len(pnl)),
        "n_days": int(daily.shape[0]),
        "span_days": int((trades["ts"].max() - trades["ts"].min()).days) if len(pnl) else 0,
        "total_pnl": float(pnl.sum()),
        "win_rate": float(len(wins) / len(pnl)) if len(pnl) else None,
        "profit_factor": (gross_win / gross_loss) if gross_loss > 0 else None,
        "avg_win": float(wins.mean()) if len(wins) else None,
        "avg_loss": float(losses.mean()) if len(losses) else None,
        "expectancy": float(pnl.mean()) if len(pnl) else None,
        "largest_loss": float(pnl.min()) if len(pnl) else None,
        "largest_win": float(pnl.max()) if len(pnl) else None,
        "max_drawdown": max_dd,
        "recovery_factor": (float(pnl.sum()) / max_dd) if max_dd > 0 else None,
        "daily_sharpe_annualized": sharpe,
        "best_day": float(daily.max()) if len(daily) else None,
        "worst_day": float(daily.min()) if len(daily) else None,
    }


def _scale(value: float | None, points: list[tuple[float, float]]) -> float:
    """Piecewise-linear score from anchor points [(x, score), ...]."""
    if value is None:
        return 50.0
    points = sorted(points)
    if value <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if value <= x1:
            return y0 + (y1 - y0) * (value - x0) / (x1 - x0)
    return points[-1][1]


def compute_grade(metrics: dict, mc_frac_profitable: float | None) -> dict:
    subscores = {
        "edge": _scale(
            metrics["profit_factor"], [(0.8, 0), (1.0, 35), (1.5, 70), (2.0, 90), (3.0, 100)]
        ),
        "consistency": _scale(
            metrics["daily_sharpe_annualized"],
            [(0.0, 10), (0.6, 40), (1.2, 70), (2.0, 90), (3.0, 100)],
        ),
        "drawdown": _scale(
            metrics["recovery_factor"], [(0.5, 10), (1.0, 35), (3.0, 70), (6.0, 90), (10.0, 100)]
        ),
        "tail": _scale(
            (metrics["largest_loss"] / metrics["avg_loss"])
            if metrics["largest_loss"] is not None and metrics["avg_loss"] not in (None, 0)
            else None,
            [(2.0, 100), (4.0, 75), (8.0, 45), (15.0, 15), (25.0, 0)],
        ),
        "robustness": (mc_frac_profitable * 100) if mc_frac_profitable is not None else 50.0,
    }
    score = sum(GRADE_WEIGHTS[k] * subscores[k] for k in GRADE_WEIGHTS)
    letter = next((letter for cut, letter in GRADE_LETTERS if score >= cut), "F")
    notes = []
    sharpe = metrics["daily_sharpe_annualized"]
    if sharpe is not None and sharpe < 1.2:
        notes.append("Below the Sharpe ≥ 1.2 bar — treat as not yet meeting the success criterion.")
    if metrics["n_trades"] < 100:
        notes.append("Fewer than 100 trades — every statistic here is noisy.")
    if metrics["span_days"] < 180:
        notes.append("Under 6 months of history — regime coverage is thin.")
    return {"letter": letter, "score": round(score, 1), "subscores": subscores, "notes": notes}


# ── Monte Carlo ─────────────────────────────────────────────────────────────

def mc_plain(pnl: np.ndarray, n_sims: int, rng: np.random.Generator) -> dict:
    n = len(pnl)
    draws = rng.choice(pnl, size=(n_sims, n), replace=True)
    totals = draws.sum(axis=1)
    max_dds = np.array([_max_drawdown(path.cumsum()) for path in draws])
    return {
        "method": "iid trade resample",
        "n_sims": n_sims,
        "horizon_trades": n,
        "total_pnl": _percentiles(totals),
        "max_drawdown": _percentiles(max_dds),
        "frac_profitable": float((totals > 0).mean()),
    }


def mc_regime_aware(
    daily: pd.Series, regimes_by_day: pd.Series | None, n_sims: int, rng: np.random.Generator
) -> dict:
    """Day-level bootstrap. With regime labels: first-order Markov chain over
    regimes, drawing each day's pnl from that regime's pool. Without: moving-
    block bootstrap (block=5 days) to preserve clustering."""
    values = daily.to_numpy(dtype=float)
    n = len(values)
    if regimes_by_day is not None and regimes_by_day.nunique() > 1:
        labels = regimes_by_day.reindex(daily.index).ffill().bfill()
        states = labels.unique().tolist()
        idx = {s: i for i, s in enumerate(states)}
        seq = labels.map(idx).to_numpy()
        k = len(states)
        counts = np.ones((k, k))  # +1 smoothing
        for a, b in zip(seq[:-1], seq[1:]):
            counts[a, b] += 1
        trans = counts / counts.sum(axis=1, keepdims=True)
        pools = [values[seq == i] for i in range(k)]
        totals = np.empty(n_sims)
        max_dds = np.empty(n_sims)
        for s in range(n_sims):
            state = int(rng.integers(k))
            path = np.empty(n)
            for d in range(n):
                pool = pools[state]
                path[d] = pool[rng.integers(len(pool))] if len(pool) else 0.0
                state = int(rng.choice(k, p=trans[state]))
            cum = path.cumsum()
            totals[s] = cum[-1]
            max_dds[s] = _max_drawdown(cum)
        method = f"Markov-regime day bootstrap ({k} regimes)"
    else:
        block = min(5, n)
        n_blocks = int(np.ceil(n / block))
        starts = rng.integers(0, max(n - block, 1), size=(n_sims, n_blocks))
        totals = np.empty(n_sims)
        max_dds = np.empty(n_sims)
        for s in range(n_sims):
            path = np.concatenate([values[a : a + block] for a in starts[s]])[:n]
            cum = path.cumsum()
            totals[s] = cum[-1]
            max_dds[s] = _max_drawdown(cum)
        method = "moving-block day bootstrap (block=5)"
    return {
        "method": method,
        "n_sims": n_sims,
        "horizon_days": n,
        "total_pnl": _percentiles(totals),
        "max_drawdown": _percentiles(max_dds),
        "frac_profitable": float((totals > 0).mean()),
    }


# ── regimes ─────────────────────────────────────────────────────────────────

def tag_regimes(trades: pd.DataFrame, symbol: str) -> tuple[pd.Series | None, dict | None]:
    """Label each trading day by reference-market regime: realized-vol tercile
    × trend direction. Returns (day→label, per-regime trade stats)."""
    try:
        import quantlab as ql

        start = (trades["ts"].min() - pd.Timedelta(days=90)).date().isoformat()
        end = (trades["ts"].max() + pd.Timedelta(days=1)).date().isoformat()
        bars = ql.ohlcv(symbol, granularity="1d", start=start, end=end)
    except Exception as exc:  # noqa: BLE001 — regimes are best-effort
        return None, {"error": f"regime data unavailable: {exc}"}

    close = bars["close"]
    returns = close.pct_change()
    vol20 = returns.rolling(20).std() * np.sqrt(252)
    sma50 = close.rolling(50).mean()
    terciles = vol20.quantile([1 / 3, 2 / 3])
    vol_label = pd.cut(
        vol20,
        [-np.inf, terciles.iloc[0], terciles.iloc[1], np.inf],
        labels=["low-vol", "mid-vol", "high-vol"],
    )
    trend_label = np.where(close > sma50, "uptrend", "downtrend")
    labels = pd.Series(
        [f"{v}/{t}" if isinstance(v, str) else None for v, t in zip(vol_label, trend_label)],
        index=pd.Index([ts.date() for ts in close.index], name="day"),
    ).dropna()

    trade_days = trades["ts"].dt.date
    tagged = trade_days.map(labels)
    stats = {}
    for regime, group in trades.assign(_regime=tagged).groupby("_regime", dropna=True):
        pnl = group["pnl"].to_numpy(dtype=float)
        losses = pnl[pnl < 0]
        wins = pnl[pnl > 0]
        stats[str(regime)] = {
            "n_trades": int(len(pnl)),
            "total_pnl": float(pnl.sum()),
            "win_rate": float((pnl > 0).mean()),
            "expectancy": float(pnl.mean()),
            "profit_factor": float(wins.sum() / -losses.sum()) if losses.sum() < 0 else None,
        }
    return labels, {"reference_symbol": symbol, "by_regime": stats}


# ── feature correlations ────────────────────────────────────────────────────

def feature_correlations(trades: pd.DataFrame) -> list[dict]:
    from scipy import stats as sps

    pnl = trades["pnl"].to_numpy(dtype=float)
    features: dict[str, np.ndarray] = {
        "hour_of_day": trades["ts"].dt.hour.to_numpy(dtype=float),
        "day_of_week": trades["ts"].dt.dayofweek.to_numpy(dtype=float),
        "prev_trade_won": np.concatenate([[0.0], (pnl[:-1] > 0).astype(float)]),
        "trade_index": np.arange(len(pnl), dtype=float),  # drift over time
    }
    if "exit_ts" in trades.columns and trades["exit_ts"].notna().all():
        features["duration_min"] = (
            (trades["exit_ts"] - trades["ts"]).dt.total_seconds().to_numpy(dtype=float) / 60
        )
    if "size" in trades.columns and trades["size"].notna().all():
        features["size"] = trades["size"].to_numpy(dtype=float)

    out = []
    for name, values in features.items():
        if np.std(values) == 0 or len(values) < 10:
            continue
        r, p = sps.pearsonr(values, pnl)
        out.append({"feature": name, "pearson_r": float(r), "p_value": float(p), "n": len(values)})
    return sorted(out, key=lambda d: abs(d["pearson_r"]), reverse=True)


# ── prop-firm simulator ─────────────────────────────────────────────────────

def prop_firm_sim(
    daily: pd.Series, ruleset: dict, n_sims: int, rng: np.random.Generator
) -> dict:
    """Bootstrap trading days through an eval (and funded phase) ruleset.

    Day-granularity approximations, stated plainly: intraday breaches of the
    daily loss limit inside a net-positive day are invisible, and the
    trailing drawdown ratchets on end-of-day equity."""
    days = daily.to_numpy(dtype=float)
    rs = {**DEFAULT_RULESET, **ruleset}
    target = float(rs["profit_target"])
    daily_loss = float(rs["max_daily_loss"])
    trail = float(rs["trailing_max_drawdown"])
    min_days = int(rs["min_trading_days"])
    max_days = int(rs["max_days"])
    split = float(rs["profit_split"])
    funded_horizon = int(rs["funded_horizon_days"])
    fee = float(rs["eval_fee"])

    passes = busts = timeouts = 0
    days_to_pass: list[int] = []
    payouts: list[float] = []

    for _ in range(n_sims):
        equity = hwm = 0.0
        outcome = "timeout"
        day_index = 0
        for day_index in range(1, max_days + 1):
            pnl = days[rng.integers(len(days))]
            if pnl <= -daily_loss:
                outcome = "bust"  # breach ends the day and the eval
                break
            equity += pnl
            hwm = max(hwm, equity)
            if equity <= hwm - trail:
                outcome = "bust"
                break
            if equity >= target and day_index >= min_days:
                outcome = "pass"
                break
        if outcome == "pass":
            passes += 1
            days_to_pass.append(day_index)
            # funded phase: fresh account, same rules, payout at horizon/bust
            f_equity = f_hwm = 0.0
            for _f in range(funded_horizon):
                pnl = days[rng.integers(len(days))]
                if pnl <= -daily_loss or (f_equity + pnl) <= f_hwm - trail:
                    break
                f_equity += pnl
                f_hwm = max(f_hwm, f_equity)
            payouts.append(max(f_equity, 0.0) * split)
        elif outcome == "bust":
            busts += 1
        else:
            timeouts += 1

    p_pass = passes / n_sims
    expected_payout = float(np.mean(payouts)) if payouts else 0.0
    return {
        "ruleset": rs,
        "n_sims": n_sims,
        "p_pass": p_pass,
        "p_bust": busts / n_sims,
        "p_timeout": timeouts / n_sims,
        "days_to_pass": _percentiles(np.array(days_to_pass)) if days_to_pass else None,
        "expected_payout_given_pass": expected_payout,
        "payout_given_pass": _percentiles(np.array(payouts)) if payouts else None,
        "ev_per_attempt": -fee + p_pass * expected_payout,
        "caveats": [
            "day-granularity: intraday daily-loss breaches inside net-positive days are invisible",
            "trailing drawdown evaluated on end-of-day equity",
            "funded payout = max(equity, 0) × split at horizon/bust — no interim withdrawals",
        ],
    }


# ── entrypoint ──────────────────────────────────────────────────────────────

def run(params_path: str) -> dict:
    params = json.loads(Path(params_path).read_text())
    seed = int(params.get("seed", 42))
    n_sims = int(params.get("n_sims", 5000))
    rng = np.random.default_rng(seed)

    trades = pd.read_parquet(params["trades_path"]).sort_values("ts").reset_index(drop=True)
    trades["ts"] = pd.to_datetime(trades["ts"], utc=True)
    if "exit_ts" in trades.columns:
        trades["exit_ts"] = pd.to_datetime(trades["exit_ts"], utc=True, errors="coerce")

    metrics = compute_metrics(trades)
    pnl = trades["pnl"].to_numpy(dtype=float)
    daily = trades.groupby(trades["ts"].dt.date)["pnl"].sum()

    plain = mc_plain(pnl, n_sims, rng)
    regime_labels, regime_stats = tag_regimes(trades, params.get("regime_symbol", "SPY"))
    regime_mc = mc_regime_aware(daily, regime_labels, n_sims, rng)
    grade = compute_grade(metrics, plain["frac_profitable"])
    correlations = feature_correlations(trades)
    prop = prop_firm_sim(daily, params.get("ruleset", {}), n_sims, rng)

    report = _py(
        {
            "version": 1,
            "seed": seed,
            "n_sims": n_sims,
            "metrics": metrics,
            "grade": grade,
            "regimes": regime_stats,
            "monte_carlo": {"plain": plain, "regime_aware": regime_mc},
            "correlations": correlations,
            "prop_firm": prop,
        }
    )
    out_path = Path(params.get("out_path", Path(params_path).parent / "report.json"))
    out_path.write_text(json.dumps(report))
    print(
        f"report written to {out_path} (grade {report['grade']['letter']}, "
        f"P(pass eval) {report['prop_firm']['p_pass']:.1%})"
    )
    return report


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python -m quantlab.copilot <params.json>", file=sys.stderr)
        sys.exit(2)
    run(sys.argv[1])
