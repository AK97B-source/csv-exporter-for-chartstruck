"""
Generates sample_cache/ -- a test fixture, nothing more.

Not part of the shipping tool and not imported by it. Run this only to
regenerate the bundled sample data if its format ever needs to change:

    python tools/make_sample.py

It exists so the committed .pkl under sample_cache/ is reproducible rather
than an opaque binary someone has to trust -- read this file to see exactly
what is in it and how it was made, and re-run it to get byte-for-byte the
same values back (fixed seed, fixed dates, fixed timestamp).

Output matches the pickle layout the real exporter reads (cache_data =
{'data_map': {ticker: DataFrame}, 'timestamp', 'total_tickers',
'downloaded_tickers', 'status'}), written directly at
sample_cache/<category>_<timestamp>.pkl -- flat, not nested under a
category subdirectory. This is deliberate: resolve_cache_file() (the CLI's
--cache-dir) accepts a directory only if it holds exactly one .pkl
directly; a flat sample_cache/ lets `--cache-dir sample_cache` work
out of the box. find_cache_files() (the GUI's picker) supports both flat
and one-level-nested layouts, so the same folder also populates the GUI's
table when Browsed to or used as the bundled default. cache_category_for()
reads the category from the containing directory name, so this fixture's
category label is "sample_cache" itself -- expected and harmless for a
single-file demo.

Three FICTIONAL tickers (DEMO1, DEMO2, DEMO3), synthetic OHLCV, no real
market data, no ticker from any real screener or watchlist.

Requires pandas and numpy -- a build-time dependency of this fixture
generator only. The exporter itself needs neither; it only unpickles
DataFrame objects that already exist.
"""
import os
import pickle
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
SAMPLE_CACHE_DIR = os.path.join(REPO_ROOT, 'sample_cache')

CATEGORY = 'sample_1d'
# Fixed, not datetime.now() -- reproducibility means re-running this script
# produces the same filename and the same data every time.
TIMESTAMP = datetime(2026, 1, 15, 12, 0, 0)
TICKERS = ['DEMO1', 'DEMO2', 'DEMO3']
N_ROWS = 30
START_DATE = datetime(2026, 1, 2)  # a Friday; business-day range from here
SEED = 20260115


def make_ticker_frame(rng, start_price):
    """One synthetic OHLCV DataFrame: a mild random walk on the close,
    open/high/low derived from it with a small plausible spread, volume a
    loosely-correlated random integer. Nothing here models real price
    behaviour -- it only needs to look like a price series structurally."""
    dates = pd.bdate_range(start=START_DATE, periods=N_ROWS)

    daily_returns = rng.normal(loc=0.0005, scale=0.015, size=N_ROWS)
    close = start_price * np.cumprod(1 + daily_returns)

    open_ = close * (1 + rng.normal(0, 0.004, size=N_ROWS))
    intraday_spread = np.abs(rng.normal(0.01, 0.004, size=N_ROWS))
    high = np.maximum(open_, close) * (1 + intraday_spread)
    low = np.minimum(open_, close) * (1 - intraday_spread)
    volume = rng.integers(50_000, 500_000, size=N_ROWS)

    df = pd.DataFrame({
        'Open': open_.round(4),
        'High': high.round(4),
        'Low': low.round(4),
        'Close': close.round(4),
        'Volume': volume,
    }, index=pd.DatetimeIndex(dates, name='Date'))
    return df


def main():
    rng = np.random.default_rng(SEED)

    data_map = {}
    for ticker, start_price in zip(TICKERS, [42.00, 8.75, 130.00]):
        data_map[ticker] = make_ticker_frame(rng, start_price)

    cache_data = {
        'data_map': data_map,
        'timestamp': TIMESTAMP,
        'total_tickers': len(TICKERS),
        'downloaded_tickers': len(TICKERS),
        'status': 'Complete',
    }

    os.makedirs(SAMPLE_CACHE_DIR, exist_ok=True)
    filename = f"{CATEGORY}_{TIMESTAMP.strftime('%Y%m%d_%H%M%S')}.pkl"
    out_path = os.path.join(SAMPLE_CACHE_DIR, filename)

    with open(out_path, 'wb') as fh:
        pickle.dump(cache_data, fh)

    print(f"Wrote {out_path}")
    for ticker, df in data_map.items():
        print(f"  {ticker}: {len(df)} rows, {df.index[0].date()} .. {df.index[-1].date()}")


if __name__ == '__main__':
    main()
