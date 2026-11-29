"""Stock direction predictor (educational): will the price close UP tomorrow?

Run:
    pip install -r requirements.txt
    python predictor.py AAPL
    python predictor.py TCS.NS --years 8 --plot     # Indian stocks use .NS / .BO

Steps: download prices -> build features -> train a Random Forest on the past
-> test on the most recent unseen data -> compare against simple baselines.

This is a learning project, not financial advice. Markets are very hard to
predict, and an honest result is often close to a coin flip.
"""
import argparse
import sys

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

FEATURES = [
    "ret_1", "ret_2", "ret_3", "ret_4", "ret_5",   # last 5 daily returns
    "sma5_ratio", "sma10_ratio", "sma20_ratio",    # price vs moving averages
    "vol_10",                                      # recent volatility
    "rsi_14",                                      # momentum indicator
    "volume_chg",                                  # change in trading volume
]


# ---------- 1. Data ----------
def download(ticker, years):
    import yfinance as yf  # imported here so the rest works without it

    df = yf.download(ticker, period=f"{years}y", auto_adjust=True, progress=False)
    if df.empty:
        sys.exit(f"No data found for '{ticker}'. Check the symbol and your internet connection.")
    if isinstance(df.columns, pd.MultiIndex):  # newer yfinance versions
        df.columns = df.columns.get_level_values(0)
    return df[["Close", "Volume"]].dropna()


# ---------- 2. Features ----------
def rsi(close, period=14):
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    return 100 - 100 / (1 + gain / loss.replace(0, np.nan))


def build_features(df):
    """Every feature on day t uses only data available at the close of day t."""
    close = df["Close"]
    ret = close.pct_change()
    out = pd.DataFrame(index=df.index)
    for i in range(1, 6):
        out[f"ret_{i}"] = ret.shift(i - 1)
    for n in (5, 10, 20):
        out[f"sma{n}_ratio"] = close / close.rolling(n).mean() - 1
    out["vol_10"] = ret.rolling(10).std()
    out["rsi_14"] = rsi(close)
    out["volume_chg"] = df["Volume"].pct_change().replace([np.inf, -np.inf], np.nan)
    out["next_ret"] = ret.shift(-1)                     # what we try to predict
    out["target"] = (out["next_ret"] > 0).astype(int)   # 1 = up tomorrow
    return out


# ---------- 3. Train and evaluate ----------
def train_and_evaluate(data, test_fraction=0.2):
    latest = data[FEATURES].iloc[[-1]]                  # today: no answer yet
    labelled = data.dropna(subset=FEATURES).iloc[:-1]   # drop last row (no tomorrow)

    # Split by TIME, never randomly: training on the future would be cheating.
    split = int(len(labelled) * (1 - test_fraction))
    train, test = labelled.iloc[:split], labelled.iloc[split:]

    model = RandomForestClassifier(
        n_estimators=300, max_depth=5, min_samples_leaf=20,
        random_state=42, n_jobs=-1,
    )
    model.fit(train[FEATURES], train["target"])

    pred = model.predict(test[FEATURES])
    accuracy = float((pred == test["target"]).mean())
    # Baseline: always guess the direction that was most common in training.
    majority = int(train["target"].mean() >= 0.5)
    baseline = float((test["target"] == majority).mean())

    # Backtest: hold the stock on days the model says "up", otherwise stay in cash.
    strategy = pd.Series(pred, index=test.index) * test["next_ret"]
    buy_hold = test["next_ret"]
    curves = pd.DataFrame({
        "Model strategy": (1 + strategy).cumprod(),
        "Buy and hold": (1 + buy_hold).cumprod(),
    })

    prob_up = float(model.predict_proba(latest)[0][1])
    importance = pd.Series(model.feature_importances_, index=FEATURES).sort_values(ascending=False)
    return {
        "accuracy": accuracy, "baseline": baseline, "n_train": len(train), "n_test": len(test),
        "curves": curves, "prob_up": prob_up, "importance": importance,
        "test_start": test.index[0], "test_end": test.index[-1],
    }


# ---------- 4. Report ----------
def report(ticker, r, plot=False):
    final = r["curves"].iloc[-1] - 1
    print(f"\n{ticker}: trained on {r['n_train']} days, tested on {r['n_test']} unseen days "
          f"({r['test_start']:%Y-%m-%d} to {r['test_end']:%Y-%m-%d})")
    print(f"  Model accuracy:         {r['accuracy']:.1%}")
    print(f"  Baseline (always same): {r['baseline']:.1%}")
    print(f"  Strategy return:        {final['Model strategy']:+.1%}")
    print(f"  Buy-and-hold return:    {final['Buy and hold']:+.1%}   (no fees or taxes counted)")
    print("  Most used features:     " + ", ".join(r["importance"].head(3).index))
    lean = "UP" if r["prob_up"] >= 0.5 else "DOWN"
    print(f"\n  Next trading day: model leans {lean} ({r['prob_up']:.0%} probability of up)")
    if r["accuracy"] <= r["baseline"] + 0.02:
        print("  Note: the model is no better than the baseline, so treat this lean as noise.")
    print("  Educational only. This is not financial advice.\n")

    if plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        ax = r["curves"].plot(figsize=(9, 4), title=f"{ticker}: backtest on unseen data")
        ax.set_ylabel("Growth of 1 unit")
        plt.tight_layout()
        path = f"{ticker.replace('.', '_')}_backtest.png"
        plt.savefig(path, dpi=120)
        print(f"  Chart saved to {path}")


def main():
    parser = argparse.ArgumentParser(description="Predict next-day stock direction with ML.")
    parser.add_argument("ticker", help="stock symbol, e.g. AAPL or RELIANCE.NS")
    parser.add_argument("--years", type=int, default=5, help="years of history (default 5)")
    parser.add_argument("--plot", action="store_true", help="save a backtest chart as PNG")
    args = parser.parse_args()

    ticker = args.ticker.upper()
    data = build_features(download(ticker, args.years))
    if len(data.dropna(subset=FEATURES)) < 300:
        sys.exit("Not enough history to train. Try a larger --years value.")
    report(ticker, train_and_evaluate(data), plot=args.plot)


if __name__ == "__main__":
    main()
