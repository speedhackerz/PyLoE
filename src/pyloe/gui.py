from __future__ import annotations

from pathlib import Path
import threading
import traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from pyloe.config.schema import BuildSpec, TargetSpec, CompressionMode, ObfuscationLevel, IconSpec, MergeSpec, SUPPORTED_TARGETS
from pyloe.pipeline.builder import BuildPipeline


class PyloeGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PyLoaderOnEverything")
        self.geometry("980x720")
        self._build_vars()
        self._build_ui()

    def _build_vars(self):
        self.entry_var = tk.StringVar(value="app.py")
        self.output_var = tk.StringVar(value="dist")
        self.name_var = tk.StringVar(value="")
        self.icon_var = tk.StringVar(value="")
        self.jobs_var = tk.StringVar(value="0")
        self.compression_var = tk.StringVar(value="zstd")
        self.obf_var = tk.StringVar(value="0")
        self.onefile_var = tk.BooleanVar(value=True)
        self.stdlib_var = tk.BooleanVar(value=True)
        self.merge_target_var = tk.StringVar(value="")
        self.merge_own_var = tk.BooleanVar(value=False)
        self.merge_order_var = tk.StringVar(value="payload_then_target")
        self.target_vars: dict[str, tk.BooleanVar] = {}

    def _build_ui(self):
        frm = ttk.Frame(self, padding=12)
        frm.pack(fill=tk.BOTH, expand=True)
        row = 0
        def add_row(label, var, browse=None):
            nonlocal row
            ttk.Label(frm, text=label).grid(row=row, column=0, sticky="w")
            ttk.Entry(frm, textvariable=var, width=80).grid(row=row, column=1, sticky="we", padx=6)
            if browse:
                ttk.Button(frm, text="Browse", command=browse).grid(row=row, column=2)
            row += 1
        add_row("Entry", self.entry_var, lambda: self._pick_file(self.entry_var))
        add_row("Output", self.output_var, lambda: self._pick_dir(self.output_var))
        add_row("Name", self.name_var)
        add_row("Icon", self.icon_var, lambda: self._pick_file(self.icon_var))
        add_row("Jobs (0=auto multiplex)", self.jobs_var)
        add_row("Merge target", self.merge_target_var, lambda: self._pick_file(self.merge_target_var))

        opts = ttk.Frame(frm)
        opts.grid(row=row, column=0, columnspan=3, sticky="w", pady=6)
        ttk.Checkbutton(opts, text="Onefile", variable=self.onefile_var).pack(side=tk.LEFT, padx=4)
        ttk.Checkbutton(opts, text="Include stdlib", variable=self.stdlib_var).pack(side=tk.LEFT, padx=4)
        ttk.Checkbutton(opts, text="I own merge binary", variable=self.merge_own_var).pack(side=tk.LEFT, padx=4)
        ttk.Label(opts, text="Compression").pack(side=tk.LEFT)
        ttk.Combobox(opts, textvariable=self.compression_var, values=["none", "zstd", "lzma"], width=8).pack(side=tk.LEFT, padx=4)
        ttk.Label(opts, text="Obfuscation").pack(side=tk.LEFT)
        ttk.Combobox(opts, textvariable=self.obf_var, values=["0", "1", "2", "3"], width=4).pack(side=tk.LEFT, padx=4)
        ttk.Label(opts, text="Merge order").pack(side=tk.LEFT)
        ttk.Combobox(opts, textvariable=self.merge_order_var, values=["payload_then_target", "target_then_payload"], width=22).pack(side=tk.LEFT, padx=4)
        row += 1

        ttk.Label(frm, text="Targets").grid(row=row, column=0, sticky="nw")
        target_frame = ttk.Frame(frm)
        target_frame.grid(row=row, column=1, columnspan=2, sticky="we")
        for i, (os_name, arch, fmt) in enumerate(sorted(SUPPORTED_TARGETS)):
            t = f"{os_name}-{arch}-{fmt.value}"
            v = tk.BooleanVar(value=(t == "linux-x86_64-elf"))
            self.target_vars[t] = v
            ttk.Checkbutton(target_frame, text=t, variable=v).grid(row=i // 3, column=i % 3, sticky="w", padx=4, pady=1)
        row += 1

        ttk.Button(frm, text="Build", command=self._on_build).grid(row=row, column=0, pady=8, sticky="w")
        row += 1
        ttk.Label(frm, text="Log").grid(row=row, column=0, sticky="nw")
        self.log = tk.Text(frm, height=18)
        self.log.grid(row=row, column=1, columnspan=2, sticky="nsew")
        frm.columnconfigure(1, weight=1)
        frm.rowconfigure(row, weight=1)

    def _pick_file(self, var):
        p = filedialog.askopenfilename()
        if p: var.set(p)

    def _pick_dir(self, var):
        p = filedialog.askdirectory()
        if p: var.set(p)

    def _log(self, msg):
        self.log.insert(tk.END, msg + "\n")
        self.log.see(tk.END)

    def _on_build(self):
        threading.Thread(target=self._build, daemon=True).start()

    def _build(self):
        try:
            targets = [TargetSpec.parse(t) for t, v in self.target_vars.items() if v.get()]
            if not targets:
                messagebox.showerror("PyLOE", "Select at least one target")
                return
            merge = None
            mt = self.merge_target_var.get().strip()
            if mt:
                merge = MergeSpec(target_binary=Path(mt), i_own_this_binary=self.merge_own_var.get(), run_order=self.merge_order_var.get())
            spec = BuildSpec(
                entry=Path(self.entry_var.get()),
                targets=targets,
                output_dir=Path(self.output_var.get()),
                name=self.name_var.get().strip() or None,
                onefile=self.onefile_var.get(),
                compression=CompressionMode(self.compression_var.get()),
                obfuscation=ObfuscationLevel(int(self.obf_var.get())),
                include_stdlib=self.stdlib_var.get(),
                icon=IconSpec(path=Path(self.icon_var.get())) if self.icon_var.get().strip() else IconSpec(),
                merge=merge,
                jobs=int(self.jobs_var.get() or 0),
            )
            self._log(f"Building {len(targets)} targets, jobs={spec.resolved_jobs()}...")
            report = BuildPipeline().build(spec)
            for r in report.results:
                self._log(f"{'OK' if r.success else 'FAIL'} {r.target} -> {r.output_path or r.error}")
            self._log(f"Report: {spec.output_dir / 'build-report.json'}")
        except Exception as e:
            self._log(traceback.format_exc())
            messagebox.showerror("PyLOE build failed", str(e))


def app_main():
    app = PyloeGUI()
    app.mainloop()


if __name__ == "__main__":
    app_main()
