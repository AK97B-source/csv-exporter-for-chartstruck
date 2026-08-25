"""
Cache -> CSV exporter, core logic.

Scope, deliberately narrow: opens a pickled stock_screener_cache file, writes
one CSV per ticker, hashes source and output. Nothing else.

Does not import from the screener or any detection module. No pivots, no
gates, no constants, no detection, no charts. If a question about pivot
indices, tuple stability, or reconciling a ticker across cache directories
comes up while using this tool, that is a different tool's problem --
report it, don't solve it here.

Both the CLI (cli.py) and the tkinter UI (gui.py) call the functions in this
module directly. Neither re-implements the conversion.
"""
import csv
import glob
import hashlib
import os
import pickle
from datetime import datetime, timezone

SCHEMA_VERSION = 1

REQUIRED_OHLCV_COLUMNS = ['Open', 'High', 'Low', 'Close', 'Volume']

MANIFEST_COLUMNS = [
    'ticker', 'cache_category', 'source_pickle_filename', 'source_pickle_sha256',
    'csv_filename', 'csv_sha256', 'row_count', 'first_date', 'last_date',
    'export_timestamp', 'schema_version', 'status', 'error_message',
]

MANIFEST_README_TEXT = """This directory's manifest.csv lists every CSV this tool has exported, one
row per ticker/cache-category pair, including rows for tickers that failed
to export (status=error, error_message set) -- nothing is dropped silently.

CROSS-DIRECTORY INDEX WARNING

Each cache_category directory under stock_screener_cache/ (e.g. nasdaq_1d,
nyse_1d, snp_1d) was downloaded at a DIFFERENT time. A later download with
the same fixed lookback shifts the whole date window forward, so the same
row/candle INDEX POSITION points at a DIFFERENT calendar date in a different
cache_category. Row indices are therefore NOT comparable across
cache_category values -- use the `date` column, never a row position, to
compare or align data across categories.

Measured example: the same index position landed 25 trading days apart in
two directories pulled a few weeks apart, identically at both ends of a
multi-week span checked -- not a one-off, the whole span was offset.

VERIFIABILITY

source_pickle_sha256 makes "the cache is frozen" a checkable claim rather
than a phrase: re-run this tool against the same pickle file and confirm
the hash recorded in manifest.csv has not changed.
"""


def compute_sha256(path, chunk_size=1 << 20):
    """SHA-256 of a file's bytes, streamed so large pickles don't need to
    fit twice in memory."""
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b''):
            h.update(chunk)
    return h.hexdigest()


def resolve_cache_file(cache_dir_or_file):
    """
    Accepts either a direct path to a .pkl file, or a directory containing
    exactly one .pkl file. A directory with more than one .pkl is an error
    -- this tool never guesses "latest"; a cache pickle is meant to be
    referenced by its exact filename.
    """
    path = os.path.abspath(cache_dir_or_file)
    if os.path.isfile(path):
        if not path.lower().endswith('.pkl'):
            raise ValueError(f"Not a .pkl file: {path}")
        return path
    if os.path.isdir(path):
        candidates = sorted(glob.glob(os.path.join(path, '*.pkl')))
        if not candidates:
            raise FileNotFoundError(f"No .pkl files found in directory: {path}")
        if len(candidates) > 1:
            names = '\n  '.join(os.path.basename(c) for c in candidates)
            raise ValueError(
                f"{path} contains {len(candidates)} .pkl files -- point at one "
                f"specific file, not the directory (never 'latest'):\n  {names}"
            )
        return candidates[0]
    raise FileNotFoundError(f"No such file or directory: {path}")


def cache_category_for(pickle_path):
    """The cache_category is the pickle's containing directory name, e.g.
    'nyse_1d' -- matching the naming convention the parent project's own
    cache downloader uses, read from the directory layout itself rather
    than assumed."""
    return os.path.basename(os.path.dirname(os.path.abspath(pickle_path)))


def find_cache_files(cache_root):
    """All *.pkl files found under cache_root: either directly inside it,
    or one level down in category subdirectories (matching a layout like
    stock_screener_cache/<category>/<file>.pkl). Both are supported so a
    single flat directory of pickles works the same as a multi-category
    root -- callers should not have to know which shape they're pointed
    at. Returns a list of absolute paths, sorted."""
    root = os.path.abspath(cache_root)
    flat = glob.glob(os.path.join(root, '*.pkl'))
    nested = glob.glob(os.path.join(root, '*', '*.pkl'))
    return sorted(flat + nested)


def probe_cache_file(pickle_path):
    """
    Load a cache file fully (there is no partial-pickle read) and return
    summary metadata for a picker UI: category, filename, ticker_count,
    row_count (sum of per-ticker rows), status/timestamp if present, and
    the sha256 of the pickle bytes. Never raises -- a failed probe is
    reported in the returned dict instead.
    """
    info = {
        'path': pickle_path,
        'filename': os.path.basename(pickle_path),
        'cache_category': cache_category_for(pickle_path),
        'ticker_count': 0,
        'row_count': 0,
        'pickle_status': '',
        'pickle_timestamp': '',
        'sha256': '',
        'error': '',
    }
    try:
        info['sha256'] = compute_sha256(pickle_path)
    except Exception as e:
        info['error'] = f"hash failed: {type(e).__name__}: {e}"
        return info

    try:
        with open(pickle_path, 'rb') as fh:
            cache_data = pickle.load(fh)
        data_map = cache_data.get('data_map', {})
        info['ticker_count'] = len(data_map)
        info['row_count'] = sum(len(df) for df in data_map.values())
        ts = cache_data.get('timestamp')
        info['pickle_timestamp'] = ts.strftime('%Y-%m-%d %H:%M:%S') if hasattr(ts, 'strftime') else str(ts or '')
        info['pickle_status'] = str(cache_data.get('status', ''))
    except Exception as e:
        info['error'] = f"load failed: {type(e).__name__}: {e}"
    return info


def _blank_manifest_row(cache_category, source_filename, source_sha256, export_timestamp):
    return {
        'ticker': '', 'cache_category': cache_category,
        'source_pickle_filename': source_filename, 'source_pickle_sha256': source_sha256,
        'csv_filename': '', 'csv_sha256': '', 'row_count': '', 'first_date': '',
        'last_date': '', 'export_timestamp': export_timestamp,
        'schema_version': SCHEMA_VERSION, 'status': '', 'error_message': '',
    }


def _export_one_ticker(ticker, df, cache_category, source_filename, source_sha256,
                        out_dir, export_timestamp):
    row = _blank_manifest_row(cache_category, source_filename, source_sha256, export_timestamp)
    row['ticker'] = ticker
    try:
        frame = df
        if hasattr(frame.columns, 'nlevels') and frame.columns.nlevels > 1:
            frame = frame.copy()
            frame.columns = [c[0] if isinstance(c, tuple) else c for c in frame.columns]

        missing = [c for c in REQUIRED_OHLCV_COLUMNS if c not in frame.columns]
        if missing:
            raise ValueError(f"missing column(s): {missing}")

        # Dates as ISO YYYY-MM-DD from the index exactly as stored -- no
        # reindexing, no timezone conversion, just formatting.
        dates = frame.index.strftime('%Y-%m-%d')

        out_name = f"{ticker}__{cache_category}.csv"
        out_path = os.path.join(out_dir, out_name)
        with open(out_path, 'w', newline='', encoding='utf-8') as fh:
            writer = csv.writer(fh)
            writer.writerow(['date', 'open', 'high', 'low', 'close', 'volume', 'cache_category'])
            o = frame['Open']; h = frame['High']; l = frame['Low']
            c = frame['Close']; v = frame['Volume']
            for i, date_str in enumerate(dates):
                writer.writerow([date_str, o.iloc[i], h.iloc[i], l.iloc[i], c.iloc[i], v.iloc[i],
                                  cache_category])

        row['csv_filename'] = out_name
        row['csv_sha256'] = compute_sha256(out_path)
        row['row_count'] = len(frame)
        row['first_date'] = dates[0] if len(dates) else ''
        row['last_date'] = dates[-1] if len(dates) else ''
        row['status'] = 'ok'
    except Exception as e:
        row['status'] = 'error'
        row['error_message'] = f"{type(e).__name__}: {e}"
    return row


def export_cache_to_csv(cache_file_path, out_dir, tickers=None, log=None):
    """
    Read one pickled cache file and write one CSV per ticker into out_dir.

    tickers: optional iterable restricting the export; None exports every
      ticker in the file's data_map.
    log: optional callable(str) for progress lines; defaults to a no-op so
      this function is silent when called from the UI's own log widget.

    Returns (manifest_rows, not_found_tickers). Never raises for a pickle
    that fails to load or a ticker whose frame is malformed -- both are
    reported as manifest rows with status='error' and the run continues.
    Only a bad cache_file_path/out_dir raises, before any work is done.
    """
    if log is None:
        log = lambda msg: None

    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)

    cache_file_path = os.path.abspath(cache_file_path)
    if not os.path.isfile(cache_file_path):
        raise FileNotFoundError(f"No such cache file: {cache_file_path}")

    source_filename = os.path.basename(cache_file_path)
    cache_category = cache_category_for(cache_file_path)
    export_timestamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

    try:
        source_sha256 = compute_sha256(cache_file_path)
    except Exception as e:
        log(f"ERROR hashing {source_filename}: {type(e).__name__}: {e}")
        source_sha256 = ''

    manifest_rows = []

    try:
        with open(cache_file_path, 'rb') as fh:
            cache_data = pickle.load(fh)
        data_map = cache_data['data_map']
    except Exception as e:
        msg = f"pickle load failed: {type(e).__name__}: {e}"
        log(f"ERROR loading {source_filename}: {msg} -- skipping this cache file")
        row = _blank_manifest_row(cache_category, source_filename, source_sha256, export_timestamp)
        row['status'] = 'error'
        row['error_message'] = msg
        manifest_rows.append(row)
        return manifest_rows, (sorted(set(tickers)) if tickers else [])

    if tickers:
        wanted = list(dict.fromkeys(tickers))  # de-dup, preserve order
        not_found = [t for t in wanted if t not in data_map]
    else:
        wanted = sorted(data_map.keys())
        not_found = []

    for ticker in wanted:
        if ticker not in data_map:
            continue
        row = _export_one_ticker(ticker, data_map[ticker], cache_category, source_filename,
                                  source_sha256, out_dir, export_timestamp)
        manifest_rows.append(row)
        status_tag = row['status'].upper()
        detail = row['csv_filename'] or row['error_message']
        log(f"  [{status_tag:5s}] {ticker} ({cache_category}) -> {detail}")

    return manifest_rows, not_found


def write_manifest(manifest_rows, out_dir):
    """Append rows to out_dir/manifest.csv, writing the header only if the
    file doesn't already exist -- so multiple export runs (e.g. one per
    cache category) accumulate into one manifest instead of overwriting."""
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, 'manifest.csv')
    file_exists = os.path.exists(path)
    with open(path, 'a', newline='', encoding='utf-8') as fh:
        writer = csv.DictWriter(fh, fieldnames=MANIFEST_COLUMNS)
        if not file_exists:
            writer.writeheader()
        for row in manifest_rows:
            writer.writerow(row)
    return path


def write_manifest_readme(out_dir):
    """Write (or overwrite -- the text is static) manifest_README.txt
    alongside manifest.csv, stating the cross-directory index warning."""
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, 'manifest_README.txt')
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(MANIFEST_README_TEXT)
    return path
