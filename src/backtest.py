import pandas as pd

def ema_backtest(df, fast, slow, capital, qty, cost_bps):
    out = df.copy()
    f = out["close"].ewm(span=fast, adjust=False).mean()
    s = out["close"].ewm(span=slow, adjust=False).mean()
    signal = (f > s).astype(int)
    position = signal.shift(1).fillna(0)
    out["position"] = position
    changes = position.diff().fillna(position)
    out["trade_event"] = ""
    out.loc[changes > 0, "trade_event"] = "BUY"
    out.loc[changes < 0, "trade_event"] = "EXIT"
    gross = out["close"].diff().fillna(0) * position * qty
    costs = changes.abs() * out["close"] * qty * (cost_bps / 10000.0)
    out["bar_pnl"] = gross - costs
    out["equity"] = capital + out["bar_pnl"].cumsum()
    return out

def performance_stats(result, capital):
    equity, pnl = result["equity"], result["bar_pnl"]
    trades, active, wins = [], 0.0, 0
    for _, row in result.iterrows():
        active += float(row["bar_pnl"])
        if row["trade_event"] == "EXIT":
            trades.append(active); active = 0.0
    peak = equity.cummax()
    dd = (equity / peak - 1.0) * 100
    net = float(equity.iloc[-1] - capital)
    return {"net_pnl":net, "return_pct":net/capital*100 if capital else 0,
            "win_rate":sum(x>0 for x in trades)/len(trades)*100 if trades else 0,
            "max_drawdown":float(dd.min()) if len(dd) else 0, "trades":len(trades)}
