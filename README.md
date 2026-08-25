<p align="center">
  <img src="assets/chartstruck_logo_mark.png" alt="Chartstruck" width="240">
</p>

# Data Cache CSV Exporter for Chartstruck

Converts a pickled OHLCV price cache into per-ticker CSV files, with a manifest that records where each file came from and hashes what was written.

Small tool. tkinter GUI, CLI, no dependencies beyond the standard library.

<p align="center">
  <img src="assets/gui_screenshot.png" alt="The exporter GUI" width="700">
</p>

---

## Usage

**GUI**

```
python gui.py
```

On first launch it lists whatever `.pkl` files it finds under the source
folder shown, defaulting to the bundled `sample_cache/` (see "Sample data"
below) so there's something to look at immediately. Browse next to the
source folder points it at your own cache instead -- picking a folder
refreshes the list right away. Pick a cache file, pick an output folder,
hit Convert. "Show in Explorer" next to either folder opens it in the OS
file browser; it doesn't change the folder, only reveals it.

**CLI**

```
python cli.py --cache-dir path/to/cache --out csv_export/
python cli.py --cache-dir path/to/cache --out csv_export/ --tickers AAPL,MSFT,NVDA
```

`--tickers` is optional; the default is everything in the file.

`--cache-dir` takes either a path straight to one cache file, or a directory
that holds exactly one. If the directory holds more than one snapshot, that's
an error, not a guess at which is newest — name the file you mean.

Both are thin wrappers over the same `export_cache_to_csv()` in `exporter.py`. The GUI is not a second implementation.

---

## Why the manifest exists

The CSV writing is the boring half. The manifest is the point.

This tool was written after a calibration bug that took most of a day to find. A price cache had been split across three directories — one per data source — and each had been downloaded at a different time. Same tickers, same format, same number of columns. But because each download pulled a fixed lookback from whenever it ran, the *windows were offset*:

| directory | first date | last date | rows |
|---|---|---|---|
| A | 2025-03-10 | 2025-11-03 | 166 |
| B | 2025-04-14 | 2025-12-05 | 164 |

Row 42 in the first is **2025-05-08**. Row 42 in the second is **2025-06-13**. Twenty-five trading sessions apart, and nothing about either file says so.

Downstream, a set of hand-made judgments had been recorded as *row indices* — "this pattern runs from row 42 to row 122." Those judgments turned out to point at completely different stretches of price history depending on which directory they were read against. Several months of careful annotation, quietly attached to the wrong data.

So this exporter records, for every file it writes:

- the **source file** it was read from, and that file's SHA-256
- the **SHA-256 of the CSV** it produced
- **row count, first date, last date**
- the **cache category** — both in the filename *and* as a column, because filenames get renamed and columns don't
- an **export timestamp** and a schema version

Which makes two claims checkable instead of assumed:

**"The dataset hasn't changed."** Re-hash and compare. Data providers revise history — splits and dividends adjust retroactively — and a frozen baseline that can't be verified isn't frozen, it's just old.

**"These two files are comparable."** Check the date ranges. Usually they aren't.

The lesson, generally: **row indices are not identifiers.** They are positions in one particular download. If a record needs to survive re-fetching the data, it has to be keyed on something the data itself carries — a date, a symbol — not on where something happened to sit in an array.

**The thirteen columns, one line each:**

| column | what it holds |
|---|---|
| `ticker` | the symbol this row is about |
| `cache_category` | which source directory the data came from (e.g. `nyse_1d`) |
| `source_pickle_filename` | the exact pickle file this row was read from |
| `source_pickle_sha256` | hash of that pickle — catches a silent change to the source |
| `csv_filename` | the file this row produced |
| `csv_sha256` | hash of the CSV written — catches a silent change to the output |
| `row_count` | candles in that CSV |
| `first_date` | earliest date in the CSV |
| `last_date` | latest date in the CSV |
| `export_timestamp` | when this row was written, UTC |
| `schema_version` | which version of this table's layout produced the row |
| `status` | `ok` or `error` |
| `error_message` | the exception, if `status` is `error` — blank otherwise |

---

## Output

One CSV per ticker per cache category:

```
csv_export/
├── AAPL__nasdaq_1d.csv
├── AAPL__snp_1d.csv
├── MSFT__nasdaq_1d.csv
├── manifest.csv
└── manifest_README.txt
```

Columns: `date, open, high, low, close, volume, cache_category`. Dates are ISO `YYYY-MM-DD`.

Nothing is reindexed, resampled, adjusted, filtered, deduplicated, or merged across directories. One source in, one CSV per ticker out, values unchanged. If you want the same ticker from two sources reconciled, that's a decision — and it isn't this tool's to make.

Files that fail to load are logged in the manifest with a status and the exception, and the run continues. A single unreadable file shouldn't cost you the other forty-three.

---

## Sample data

`sample_cache/` ships one small pickle so a fresh clone has something to
convert immediately instead of an empty picker. Three fictional tickers
(`DEMO1`, `DEMO2`, `DEMO3`), ~30 rows each, synthetic OHLCV -- no real
market data, no ticker from anywhere real. The GUI defaults to it on
startup and labels it clearly ("Showing bundled SAMPLE data...") so it's
never mistaken for real output; Browse to your own cache replaces it.

It's generated by `tools/make_sample.py`, committed and reproducible
rather than an opaque binary -- read that script to see exactly what's in
the fixture and how it was made, or re-run it (`python tools/make_sample.py`)
to regenerate the same file byte-for-byte (fixed seed, fixed dates, fixed
timestamp). Requires pandas and numpy; that's a dependency of the
generator only; the exporter itself needs neither.

---

## Notes

Pickles are coupled to the Python and pandas versions that wrote them. If a file won't load, that's usually why — and it's a decent argument for not keeping a long-lived baseline in that format, which is most of the reason this tool exists.

---

## Licence

MIT. Do what you like with it.
