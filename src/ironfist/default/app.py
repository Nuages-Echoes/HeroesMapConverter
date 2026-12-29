"""HeroesMapConverter UI — default variant.

Two-panel layout:
  Left:  drop zone for files/directories (click to browse) + file list
  Right: interface + output format selectors + convert button + log

Run from the repo root:
    python src/ironfist/default/app.py
"""

import os
import sys
import tkinter as tk
from tkinter import filedialog, ttk

_DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
_DATA_DIR = os.path.abspath(_DATA_DIR)
if _DATA_DIR not in sys.path:
    sys.path.insert(0, _DATA_DIR)

from file_types import OUTPUT_FORMATS, FORMAT_ALL, is_supported_file
from converter import convert_file, ConversionError
from drop_target import make_drop_target, IS_WINDOWS
from themes import INTERFACE_CHOICES, load_interface_colors


class DropZone(tk.Frame):
    """A clickable area that opens a file/directory browser.

    On Windows, also accepts OS-level file drag-and-drop.
    """

    def __init__(self, parent, on_files_added, colors, **kwargs):
        super().__init__(parent, **kwargs)
        self.on_files_added = on_files_added
        self.colors = colors
        self.drop_target = None
        self.configure(
            bg=colors["drop"],
            highlightbackground=colors["dropBorder"],
            highlightthickness=2,
            highlightcolor=colors["accent"],
            bd=1,
            relief="groove",
            cursor="hand2",
        )

        drop_text = "Drop files or folders here\nor click to browse"
        if not IS_WINDOWS:
            drop_text = "Click to browse for files or folders"

        self.label = tk.Label(
            self,
            text=drop_text,
            bg=colors["drop"],
            fg=colors["dropText"],
            font=("Segoe UI", 12),
            justify="center",
        )
        self.label.pack(expand=True, fill="both", padx=20, pady=40)

        for widget in (self, self.label):
            widget.bind("<Button-1>", self._on_click)
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)

    def apply_theme(self, colors):
        self.colors = colors
        self.configure(
            bg=colors["drop"],
            highlightbackground=colors["dropBorder"],
            highlightcolor=colors["accent"],
        )
        self.label.configure(bg=colors["drop"], fg=colors["dropText"])

    def register_drop_target(self):
        """Register OS-level drag-and-drop (Windows only). Call after the
        widget is mapped (e.g. via after_idle) so winfo_id() is valid."""
        self.drop_target = make_drop_target(self, self.on_files_added)
        if self.drop_target is None:
            return
        self.label.drop_target = make_drop_target(self.label, self.on_files_added)

    def cleanup(self):
        if self.drop_target:
            self.drop_target.cleanup()
        if getattr(self.label, "drop_target", None):
            self.label.drop_target.cleanup()

    def _on_click(self, event):
        self._browse()

    def _on_enter(self, event):
        self.configure(bg=self.colors["dropHover"], highlightcolor=self.colors["accent"])
        self.label.configure(bg=self.colors["dropHover"])

    def _on_leave(self, event):
        self.configure(bg=self.colors["drop"], highlightcolor=self.colors["dropBorder"])
        self.label.configure(bg=self.colors["drop"])

    def _browse(self):
        paths = filedialog.askopenfilenames(
            title="Select map files",
            filetypes=[
                ("Map files", "*.h3m *.fh2m *.mp2 *.map"),
                ("All files", "*.*"),
            ],
        )
        if paths:
            self.on_files_added(list(paths))
            return

        directory = filedialog.askdirectory(title="Or select a directory")
        if directory:
            self.on_files_added([directory])


class HeroesMapConverterApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("HeroesMapConverter")
        self.geometry("800x500")
        self.minsize(600, 400)

        self.file_paths = []
        self.output_dir = os.path.join(os.getcwd(), "output")
        self._listbox_drop_target = None
        self.interface_var = tk.StringVar(value=INTERFACE_CHOICES[0][0])
        self.colors = load_interface_colors(INTERFACE_CHOICES[0][1])

        self._build_layout()
        self._apply_colors(self)

        # Register OS-level drop targets once widgets are mapped
        self.after_idle(self._register_drop_targets)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _register_drop_targets(self):
        self.drop_zone.register_drop_target()
        self._listbox_drop_target = make_drop_target(
            self.file_listbox, self._add_paths
        )

    def _on_close(self):
        self.drop_zone.cleanup()
        if self._listbox_drop_target:
            self._listbox_drop_target.cleanup()
        self.destroy()

    def _build_layout(self):
        main = tk.PanedWindow(self, orient="horizontal", sashwidth=4)
        main.pack(fill="both", expand=True, padx=8, pady=8)

        left = tk.Frame(main, padx=4, pady=4)
        right = tk.Frame(main, padx=8, pady=4)
        main.add(left, minsize=300)
        main.add(right, minsize=250)

        self._build_left_panel(left)
        self._build_right_panel(right)

    def _build_left_panel(self, parent):
        tk.Label(parent, text="Input files", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(0, 4))

        self.drop_zone = DropZone(
            parent, on_files_added=self._add_paths, colors=self.colors, height=120
        )
        self.drop_zone.pack(fill="x", pady=(0, 8))

        list_frame = tk.Frame(parent)
        list_frame.pack(fill="both", expand=True)

        scrollbar = tk.Scrollbar(list_frame)
        scrollbar.pack(side="right", fill="y")

        self.file_listbox = tk.Listbox(
            list_frame,
            yscrollcommand=scrollbar.set,
            font=("Consolas", 10),
            selectmode="extended",
        )
        self.file_listbox.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.file_listbox.yview)

        btn_frame = tk.Frame(parent)
        btn_frame.pack(fill="x", pady=(8, 0))

        tk.Button(btn_frame, text="Add files...", command=self._browse_files).pack(side="left", padx=(0, 4))
        tk.Button(btn_frame, text="Add folder...", command=self._browse_folder).pack(side="left", padx=(0, 4))
        tk.Button(btn_frame, text="Remove selected", command=self._remove_selected).pack(side="left", padx=(0, 4))
        tk.Button(btn_frame, text="Clear all", command=self._clear_all).pack(side="left")

    def _build_right_panel(self, parent):
        interface_frame = tk.Frame(parent)
        interface_frame.pack(fill="x", pady=(0, 12))
        tk.Label(
            interface_frame, text="Interface", font=("Segoe UI", 11, "bold")
        ).pack(side="left")
        self.interface_menu = tk.OptionMenu(
            interface_frame,
            self.interface_var,
            *[label for label, _directory in INTERFACE_CHOICES],
            command=self._on_interface_change,
        )
        self.interface_menu.pack(side="left", padx=(8, 0))

        tk.Label(parent, text="Output format", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(0, 4))

        format_frame = tk.LabelFrame(parent, text="Convert to", padx=8, pady=8)
        format_frame.pack(fill="x", pady=(0, 12))

        self.format_var = tk.StringVar(value=FORMAT_ALL)
        for value, label in OUTPUT_FORMATS:
            rb = tk.Radiobutton(
                format_frame,
                text=label,
                variable=self.format_var,
                value=value,
                anchor="w",
            )
            rb.pack(fill="x", pady=2)

        out_frame = tk.LabelFrame(parent, text="Output directory", padx=8, pady=8)
        out_frame.pack(fill="x", pady=(0, 12))

        self.output_dir_var = tk.StringVar(value=self.output_dir)
        out_entry = tk.Entry(out_frame, textvariable=self.output_dir_var, font=("Consolas", 9))
        out_entry.pack(side="left", fill="x", expand=True, padx=(0, 4))
        tk.Button(out_frame, text="...", width=3, command=self._browse_output_dir).pack(side="left")

        self.convert_btn = tk.Button(
            parent,
            text="Convert",
            font=("Segoe UI", 11, "bold"),
            bg="#0078d7",
            fg="white",
            activebackground="#0063b1",
            activeforeground="white",
            command=self._on_convert,
            height=2,
        )
        self.convert_btn.pack(fill="x", pady=(0, 12))

        tk.Label(parent, text="Log", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(0, 4))

        log_frame = tk.Frame(parent)
        log_frame.pack(fill="both", expand=True)

        log_scroll = tk.Scrollbar(log_frame)
        log_scroll.pack(side="right", fill="y")

        self.log_text = tk.Text(
            log_frame,
            yscrollcommand=log_scroll.set,
            font=("Consolas", 9),
            wrap="word",
            state="disabled",
            bg="#1e1e1e",
            fg="#d4d4d4",
            insertbackground="white",
        )
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll.config(command=self.log_text.yview)

    def _on_interface_change(self, label):
        directory = dict(INTERFACE_CHOICES)[label]
        self.colors = load_interface_colors(directory)
        self._apply_colors(self)

    def _apply_colors(self, widget):
        colors = self.colors
        if isinstance(widget, DropZone):
            widget.apply_theme(colors)
            return

        if widget is self:
            widget.configure(bg=colors["window"])
        elif isinstance(widget, tk.Text):
            widget.configure(
                bg=colors["log"],
                fg=colors["logForeground"],
                insertbackground=colors["logInsert"],
                selectbackground=colors["select"],
                selectforeground=colors["selectForeground"],
            )
        elif isinstance(widget, tk.Listbox):
            widget.configure(
                bg=colors["input"],
                fg=colors["inputForeground"],
                selectbackground=colors["select"],
                selectforeground=colors["selectForeground"],
            )
        elif isinstance(widget, tk.Entry):
            widget.configure(
                bg=colors["input"],
                fg=colors["inputForeground"],
                insertbackground=colors["inputForeground"],
                selectbackground=colors["select"],
                selectforeground=colors["selectForeground"],
            )
        elif isinstance(widget, tk.Radiobutton):
            widget.configure(
                bg=colors["panel"],
                fg=colors["foreground"],
                activebackground=colors["panel"],
                activeforeground=colors["foreground"],
                selectcolor=colors["input"],
            )
        elif isinstance(widget, tk.Menubutton):
            widget.configure(
                bg=colors["button"],
                fg=colors["buttonForeground"],
                activebackground=colors["buttonActive"],
                activeforeground=colors["buttonForeground"],
            )
        elif isinstance(widget, tk.Button):
            if widget is self.convert_btn:
                widget.configure(
                    bg=colors["convert"],
                    fg=colors["convertForeground"],
                    activebackground=colors["convertActive"],
                    activeforeground=colors["convertForeground"],
                )
            else:
                widget.configure(
                    bg=colors["button"],
                    fg=colors["buttonForeground"],
                    activebackground=colors["buttonActive"],
                    activeforeground=colors["buttonForeground"],
                )
        elif isinstance(widget, tk.LabelFrame):
            widget.configure(bg=colors["panel"], fg=colors["foreground"])
        elif isinstance(widget, tk.Label):
            widget.configure(bg=colors["panel"], fg=colors["foreground"])
        elif isinstance(widget, (tk.Frame, tk.PanedWindow)):
            widget.configure(bg=colors["panel"])

        for child in widget.winfo_children():
            self._apply_colors(child)

    def _browse_files(self):
        paths = filedialog.askopenfilenames(
            title="Select map files",
            filetypes=[("Map files", "*.h3m *.fh2m *.mp2 *.map"), ("All files", "*.*")],
        )
        if paths:
            self._add_paths(list(paths))

    def _browse_folder(self):
        directory = filedialog.askdirectory(title="Select a directory")
        if directory:
            self._add_paths([directory])

    def _browse_output_dir(self):
        directory = filedialog.askdirectory(title="Select output directory")
        if directory:
            self.output_dir_var.set(directory)
            self.output_dir = directory

    def _add_paths(self, paths):
        added = 0
        for path in paths:
            if os.path.isdir(path):
                for root, _dirs, files in os.walk(path):
                    for f in sorted(files):
                        full = os.path.join(root, f)
                        if is_supported_file(full) and full not in self.file_paths:
                            self.file_paths.append(full)
                            added += 1
            elif is_supported_file(path) and path not in self.file_paths:
                self.file_paths.append(path)
                added += 1

        self._refresh_file_list()
        if added:
            self._log(f"Added {added} file(s).")
        else:
            self._log("No new supported files found.")

    def _remove_selected(self):
        selected = list(self.file_listbox.curselection())
        for index in reversed(selected):
            del self.file_paths[index]
        self._refresh_file_list()

    def _clear_all(self):
        self.file_paths.clear()
        self._refresh_file_list()

    def _refresh_file_list(self):
        self.file_listbox.delete(0, tk.END)
        for path in self.file_paths:
            self.file_listbox.insert(tk.END, path)

    def _log(self, message):
        self.log_text.configure(state="normal")
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.log_text.configure(state="disabled")

    def _on_convert(self):
        if not self.file_paths:
            self._log("No files to convert. Add files first.")
            return

        output_format = self.format_var.get()
        output_dir = self.output_dir_var.get()
        self.output_dir = output_dir

        self._log(f"\n=== Starting conversion ({output_format}) ===")
        self.convert_btn.configure(state="disabled")
        self.update_idletasks()

        total_ok = 0
        total_fail = 0
        for path in self.file_paths:
            name = os.path.basename(path)
            try:
                written, errors = convert_file(path, output_format, output_dir)
                for w in written:
                    self._log(f"  OK: {name} -> {os.path.basename(w)}")
                for err in errors:
                    self._log(f"  FAIL: {name} ({err})")
                if written:
                    total_ok += 1
                if errors and not written:
                    total_fail += 1
            except ConversionError as e:
                self._log(f"  FAIL: {name}: {e}")
                total_fail += 1
            except Exception as e:
                self._log(f"  ERROR: {name}: {e}")
                total_fail += 1

        self._log(f"=== Done: {total_ok} succeeded, {total_fail} failed ===\n")
        self.convert_btn.configure(state="normal")


def main():
    app = HeroesMapConverterApp()
    app.mainloop()


if __name__ == "__main__":
    main()
