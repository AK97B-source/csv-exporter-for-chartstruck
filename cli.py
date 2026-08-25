"""
CLI entry point for the cache -> CSV exporter.

Thin wrapper over exporter.py -- no conversion logic lives here.

Usage:
    python -m tools.cache_csv_export.cli --cache-dir stock_screener_cache/nyse_1d/nyse_1d_20250101_120000.pkl --out csv_export
    python -m tools.cache_csv_export.cli --cache-dir stock_screener_cache/nyse_1d/nyse_1d_20250101_120000.pkl --tickers AAPL,MSFT,NVDA --out csv_export
"""
import argparse
import os
import sys

if __package__ in (None, ''):
    # Bare script (`python cli.py`), no package context. Import the sibling
    # module directly rather than assuming the containing folder is named
    # any particular thing -- that assumption breaks the moment this
    # directory is cloned under a different name.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from exporter import (
        export_cache_to_csv, write_manifest, write_manifest_readme, resolve_cache_file,
    )
else:
    from .exporter import (
        export_cache_to_csv, write_manifest, write_manifest_readme, resolve_cache_file,
    )


def build_parser():
    parser = argparse.ArgumentParser(
        description="Export a pickled stock_screener_cache file to one CSV per ticker, "
                    "plus a manifest.csv with a SHA-256 of source and output.")
    parser.add_argument('--cache-dir', required=True,
                        help="Path to a .pkl cache file, or a directory containing exactly "
                             "one .pkl file (never 'latest' -- a directory with more than "
                             "one .pkl is an error; name the file explicitly).")
    parser.add_argument('--tickers', default=None,
                        help="Comma-separated tickers to export (case-insensitive, matched "
                             "against the cache's own keys uppercased). Default: all tickers "
                             "in the cache file.")
    parser.add_argument('--out', required=True,
                        help="Output directory for the CSVs and manifest.csv.")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)

    try:
        cache_file = resolve_cache_file(args.cache_dir)
    except (FileNotFoundError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    tickers = None
    if args.tickers:
        tickers = [t.strip().upper() for t in args.tickers.split(',') if t.strip()]

    print(f"Cache file: {cache_file}")
    print(f"Output dir: {os.path.abspath(args.out)}")
    if tickers:
        print(f"Tickers: {', '.join(tickers)}")
    else:
        print("Tickers: all")
    print()

    rows, not_found = export_cache_to_csv(cache_file, args.out, tickers=tickers, log=print)
    write_manifest_readme(args.out)
    manifest_path = write_manifest(rows, args.out)

    ok = sum(1 for r in rows if r['status'] == 'ok')
    err = sum(1 for r in rows if r['status'] == 'error')
    print(f"\n{ok} CSV(s) written, {err} error(s).")
    print(f"Manifest: {manifest_path}")
    if not_found:
        print(f"Not found in {os.path.basename(cache_file)}: {', '.join(not_found)}")

    return 0 if err == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
