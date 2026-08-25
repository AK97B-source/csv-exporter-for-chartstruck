"""
Cache -> CSV exporter, tkinter UI.

Wraps exporter.py -- every button here calls the same functions the CLI
(cli.py) calls. No conversion logic lives in this file.

Styling (Arial for labels/buttons, Consolas for the log, ttk widgets,
messagebox for errors, os.startfile to open folders) loosely follows the
parent project's own screener GUI so this doesn't look grafted on, without
importing anything from it -- this tool does not import from the screener
or any detection module in the parent project.
"""
import os
import sys
import platform
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk, scrolledtext, filedialog, messagebox

if __package__ in (None, ''):
    # Bare script (`python gui.py`), no package context. Import the sibling
    # module directly rather than assuming the containing folder is named
    # any particular thing -- that assumption breaks the moment this
    # directory is cloned under a different name.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from exporter import (
        find_cache_files, probe_cache_file, export_cache_to_csv,
        write_manifest, write_manifest_readme,
    )
else:
    from .exporter import (
        find_cache_files, probe_cache_file, export_cache_to_csv,
        write_manifest, write_manifest_readme,
    )

# Every default below is resolved relative to THIS FILE's own directory,
# never by walking up a fixed number of parent levels. This tool makes no
# assumption about living inside a larger project -- it is standalone, and
# a path built from "N levels up from here" breaks the moment the number
# of levels between this file and wherever it's cloned changes, which is
# exactly what happened when this directory was extracted from its
# original parent project: the old arithmetic pointed at a directory that
# never existed in a plain clone.
MODULE_DIR = Path(__file__).resolve().parent
LOGO_PATH = MODULE_DIR / 'assets' / 'chartstruck_logo_mark.png'
LOGO_TARGET_HEIGHT = 100  # px, header logo height target

# Bundled fixture, committed with the repo (see tools/make_sample.py) so a
# fresh clone has something to show immediately instead of an empty list.
# Not real market data -- three fictional tickers, synthetic prices.
DEFAULT_SAMPLE_CACHE = str(MODULE_DIR / 'sample_cache')
DEFAULT_OUT_DIR = str(MODULE_DIR / 'csv_export')


def _load_logo():
    """
    Load the header logo via tkinter's own PhotoImage -- PNG is natively
    supported, so no Pillow dependency is needed for this tool.

    Scaled with subsample(factor, factor): the SAME integer factor on both
    axes, so the aspect ratio cannot drift, only the size can step down in
    whole-number increments. Coarser than Pillow's smooth resampling but
    keeps this tool dependency-free.

    Never raises. Returns None on any failure (missing file, corrupt
    image, anything) -- the caller must still build a working window
    without a logo. An exporter that won't start because an image is
    missing is worse than one without a logo.
    """
    if not LOGO_PATH.exists():
        print(f"  Header: no logo found at {LOGO_PATH} -- continuing without it")
        return None
    try:
        image = tk.PhotoImage(file=str(LOGO_PATH))
        src_h = image.height()
        if src_h > LOGO_TARGET_HEIGHT:
            factor = max(1, round(src_h / LOGO_TARGET_HEIGHT))
            image = image.subsample(factor, factor)
        return image
    except Exception as e:
        print(f"  Header: could not load logo -- {type(e).__name__}: {e} -- continuing without it")
        return None


def _open_in_file_browser(path):
    """Best-effort cross-platform 'open this folder' -- os.startfile is the
    primary path since this tool targets Windows, with a fallback for other
    platforms."""
    try:
        if platform.system() == 'Windows':
            os.startfile(path)  # noqa: S606 -- local folder open, not user input
        elif platform.system() == 'Darwin':
            subprocess.Popen(['open', path])
        else:
            subprocess.Popen(['xdg-open', path])
    except Exception as e:
        messagebox.showerror("Open Folder Error", f"Could not open:\n{path}\n\n{e}")


class CacheCsvExportApp:
    def __init__(self, master):
        self.master = master
        master.title("Data Cache CSV Exporter for Chartstruck!")
        master.geometry("900x715")

        self.cache_files = []  # list of probe_cache_file() dicts, index-aligned with tree rows
        self.source_dir_var = tk.StringVar(master, value=DEFAULT_SAMPLE_CACHE)
        self.source_note_var = tk.StringVar(master, value="")
        self.out_dir_var = tk.StringVar(master, value=DEFAULT_OUT_DIR)
        self.tickers_var = tk.StringVar(master, value="")
        self.status_var = tk.StringVar(master, value="Ready.")

        # Loaded once, kept alive for the app's life on self.logo_image --
        # tkinter's PhotoImage is garbage collected the moment its last
        # Python reference drops, at which point it renders blank rather
        # than raising, so "it worked in _build_layout" is not enough.
        self.logo_image = _load_logo()
        if self.logo_image is not None:
            try:
                master.iconphoto(True, self.logo_image)
            except Exception as e:
                print(f"  Header: could not set window icon -- {type(e).__name__}: {e}")

        self._build_layout()
        self.refresh_cache_list()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------
    def _build_layout(self):
        style = ttk.Style()
        style.configure('W.TButton', font=('Arial', 10, 'bold'))

        # Logo header, above everything else -- text-only fallback if the
        # image failed to load (self.logo_image is None in that case).
        if self.logo_image is not None:
            logo_label = tk.Label(self.master, image=self.logo_image,
                                   borderwidth=0, highlightthickness=0)
            logo_label.image = self.logo_image  # second reference, belt and
            logo_label.pack(pady=(10, 0))        # braces against GC (see _load_logo)

        header = tk.Label(self.master, text="Data Cache CSV Exporter for Chartstruck!",
                           font=('Arial', 14, 'bold'))
        header.pack(pady=(10, 0))

        # Subtitle: smaller and visually subordinate to the title above it --
        # a byline, not a second heading. gray, no bold, tight padding so it
        # doesn't add meaningful height (log_text below is trimmed by two
        # rows to hold the window at its existing size, not grow past it).
        attribution = tk.Label(
            self.master,
            text="Developed by Antonio Karlo Liao in collaboration with Claude (Opus 5/Sonnet 5).",
            font=('Arial', 8), fg='#666666')
        attribution.pack(pady=(0, 2))

        self.source_note_label = tk.Label(self.master, textvariable=self.source_note_var,
                                           font=('Arial', 8, 'italic'), fg='#b06000')
        self.source_note_label.pack(pady=(0, 4))

        # --- Picker frame ---
        picker_frame = ttk.LabelFrame(self.master, text="Cache files found in the source folder")
        picker_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        columns = ('category', 'filename', 'tickers', 'rows', 'status')
        self.tree = ttk.Treeview(picker_frame, columns=columns, show='headings',
                                  selectmode='extended', height=10)
        headings = {
            'category': ('Category', 90),
            'filename': ('File', 300),
            'tickers': ('Tickers', 80),
            'rows': ('Rows', 90),
            'status': ('Status', 160),
        }
        for col, (text, width) in headings.items():
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor=tk.W)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(5, 0), pady=5)

        tree_scroll = ttk.Scrollbar(picker_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        tree_scroll.pack(side=tk.LEFT, fill=tk.Y, pady=5)

        picker_buttons = tk.Frame(picker_frame)
        picker_buttons.pack(side=tk.LEFT, fill=tk.Y, padx=8, pady=5)
        ttk.Button(picker_buttons, text="Refresh", command=self.refresh_cache_list).pack(fill=tk.X, pady=2)

        # --- Options frame ---
        options_frame = ttk.LabelFrame(self.master, text="Export options")
        options_frame.pack(fill=tk.X, padx=10, pady=5)

        # Source folder -- Browse is the only way a user can point this tool
        # at their own cache at all; there is no other control for it.
        # Selecting a new folder refreshes the picker table immediately
        # (see _browse_source_dir).
        tk.Label(options_frame, text="Source folder:",
                 font=('Arial', 9)).grid(row=0, column=0, sticky=tk.W, padx=5, pady=4)
        ttk.Entry(options_frame, textvariable=self.source_dir_var, width=60).grid(
            row=0, column=1, sticky=tk.W, padx=5, pady=4)
        ttk.Button(options_frame, text="Browse...", command=self._browse_source_dir).grid(
            row=0, column=2, sticky=tk.W, padx=5, pady=4)
        ttk.Button(options_frame, text="Show in Explorer",
                   command=self._open_source_dir).grid(row=0, column=3, sticky=tk.W, padx=5, pady=4)

        tk.Label(options_frame, text="Tickers (comma-separated, blank = all):",
                 font=('Arial', 9)).grid(row=1, column=0, sticky=tk.W, padx=5, pady=4)
        ttk.Entry(options_frame, textvariable=self.tickers_var, width=60).grid(
            row=1, column=1, sticky=tk.W, padx=5, pady=4)

        tk.Label(options_frame, text="Output folder:",
                 font=('Arial', 9)).grid(row=2, column=0, sticky=tk.W, padx=5, pady=4)
        out_entry = ttk.Entry(options_frame, textvariable=self.out_dir_var, width=60)
        out_entry.grid(row=2, column=1, sticky=tk.W, padx=5, pady=4)
        ttk.Button(options_frame, text="Browse...", command=self._browse_out_dir).grid(
            row=2, column=2, sticky=tk.W, padx=5, pady=4)
        ttk.Button(options_frame, text="Show in Explorer",
                   command=self._open_out_dir).grid(row=2, column=3, sticky=tk.W, padx=5, pady=4)

        # --- Action row ---
        action_frame = tk.Frame(self.master)
        action_frame.pack(fill=tk.X, padx=10, pady=5)
        self.convert_button = ttk.Button(action_frame, text="Convert to CSV", style='W.TButton',
                                          command=self._start_conversion)
        self.convert_button.pack(side=tk.LEFT)
        self.progress = ttk.Progressbar(action_frame, orient=tk.HORIZONTAL, mode='determinate')
        self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=10)
        tk.Label(action_frame, textvariable=self.status_var, font=('Arial', 9)).pack(side=tk.LEFT)

        # --- Log ---
        log_frame = ttk.LabelFrame(self.master, text="Log")
        log_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))
        self.log_text = scrolledtext.ScrolledText(log_frame, wrap=tk.WORD, height=8,
                                                    font=('Consolas', 9), state=tk.DISABLED)
        self.log_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

    # ------------------------------------------------------------------
    # Cache picker
    # ------------------------------------------------------------------
    def refresh_cache_list(self):
        source_dir = self.source_dir_var.get().strip() or DEFAULT_SAMPLE_CACHE
        self._update_source_note(source_dir)

        for item in self.tree.get_children():
            self.tree.delete(item)
        self.cache_files = []

        if not os.path.isdir(source_dir):
            self._log(f"No cache directory found at {source_dir}")
            return

        self.master.config(cursor="watch")
        self.master.update_idletasks()
        try:
            paths = find_cache_files(source_dir)
            for path in paths:
                info = probe_cache_file(path)
                self.cache_files.append(info)
                status = info['error'] if info['error'] else (info['pickle_status'] or 'ok')
                self.tree.insert('', tk.END, values=(
                    info['cache_category'], info['filename'],
                    info['ticker_count'], info['row_count'], status,
                ))
        finally:
            self.master.config(cursor="")

        self._log(f"Found {len(self.cache_files)} cache file(s) under {source_dir}")

    def _update_source_note(self, source_dir):
        """Make it obvious the bundled fixture is fixture data, not the
        user's own cache -- cleared the moment they point elsewhere."""
        try:
            is_sample = os.path.normcase(os.path.abspath(source_dir)) == \
                        os.path.normcase(os.path.abspath(DEFAULT_SAMPLE_CACHE))
        except Exception:
            is_sample = False
        self.source_note_var.set(
            "Showing bundled SAMPLE data (fictional tickers) -- Browse to use your own cache."
            if is_sample else "")

    def _selected_cache_infos(self):
        selected_ids = self.tree.selection()
        if not selected_ids:
            return []
        index_by_id = {iid: i for i, iid in enumerate(self.tree.get_children())}
        return [self.cache_files[index_by_id[iid]] for iid in selected_ids]

    # ------------------------------------------------------------------
    # Options
    # ------------------------------------------------------------------
    def _browse_source_dir(self):
        """The only way to point this tool at a real cache -- selecting a
        folder here refreshes the picker table immediately, same call the
        Refresh button makes."""
        chosen = filedialog.askdirectory(initialdir=self.source_dir_var.get() or str(MODULE_DIR),
                                          title="Select source folder")
        if chosen:
            self.source_dir_var.set(chosen)
            self.refresh_cache_list()

    def _open_source_dir(self):
        source_dir = self.source_dir_var.get().strip() or DEFAULT_SAMPLE_CACHE
        if not os.path.isdir(source_dir):
            messagebox.showerror("Folder Not Found", f"No such folder:\n{source_dir}")
            return
        _open_in_file_browser(source_dir)

    def _browse_out_dir(self):
        chosen = filedialog.askdirectory(initialdir=self.out_dir_var.get() or str(MODULE_DIR),
                                          title="Select output folder")
        if chosen:
            self.out_dir_var.set(chosen)

    def _open_out_dir(self):
        out_dir = self.out_dir_var.get().strip() or DEFAULT_OUT_DIR
        os.makedirs(out_dir, exist_ok=True)
        _open_in_file_browser(out_dir)

    # ------------------------------------------------------------------
    # Log helpers (thread-safe: always marshalled through master.after)
    # ------------------------------------------------------------------
    def _log(self, message):
        def do_log():
            self.log_text.configure(state=tk.NORMAL)
            self.log_text.insert(tk.END, message + "\n")
            self.log_text.see(tk.END)
            self.log_text.configure(state=tk.DISABLED)
        self.master.after(0, do_log)

    # ------------------------------------------------------------------
    # Conversion
    # ------------------------------------------------------------------
    def _start_conversion(self):
        infos = self._selected_cache_infos()
        if not infos:
            messagebox.showwarning("No selection", "Select one or more cache files in the list first.")
            return

        out_dir = self.out_dir_var.get().strip() or DEFAULT_OUT_DIR
        tickers_raw = self.tickers_var.get().strip()
        tickers = [t.strip().upper() for t in tickers_raw.split(',') if t.strip()] if tickers_raw else None

        self.convert_button.configure(state=tk.DISABLED)
        self.progress.configure(mode='determinate', maximum=max(len(infos), 1), value=0)
        self.status_var.set("Converting...")

        thread = threading.Thread(target=self._run_conversion, args=(infos, out_dir, tickers),
                                   daemon=True)
        thread.start()

    def _run_conversion(self, infos, out_dir, tickers):
        total_ok = 0
        total_err = 0
        all_not_found = []

        for i, info in enumerate(infos, 1):
            self._log(f"--- {info['filename']} ({info['cache_category']}) ---")
            try:
                rows, not_found = export_cache_to_csv(info['path'], out_dir, tickers=tickers,
                                                        log=self._log)
                write_manifest(rows, out_dir)
                total_ok += sum(1 for r in rows if r['status'] == 'ok')
                total_err += sum(1 for r in rows if r['status'] == 'error')
                all_not_found.extend(f"{t} ({info['cache_category']})" for t in not_found)
            except Exception as e:
                self._log(f"ERROR: {type(e).__name__}: {e}")
                total_err += 1

            self.master.after(0, lambda v=i: self.progress.configure(value=v))

        write_manifest_readme(out_dir)

        def finish():
            self.convert_button.configure(state=tk.NORMAL)
            self.status_var.set(f"Done: {total_ok} written, {total_err} error(s).")
            self._log(f"\n{total_ok} CSV(s) written, {total_err} error(s). "
                       f"Manifest: {os.path.join(out_dir, 'manifest.csv')}")
            if all_not_found:
                self._log(f"Not found: {', '.join(all_not_found)}")
            messagebox.showinfo("Conversion complete",
                                 f"{total_ok} CSV(s) written, {total_err} error(s).\n\n{out_dir}")
        self.master.after(0, finish)


def main():
    root = tk.Tk()
    CacheCsvExportApp(root)
    root.mainloop()


if __name__ == '__main__':
    main()
