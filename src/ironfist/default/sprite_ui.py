import json
import os
import tkinter as tk
from tkinter import filedialog

from drop_target import IS_WINDOWS, make_drop_target
from file_types import OUTPUT_FORMATS

INTERFACE_CHOICES = (
    ("default", "Default"),
    ("roland", "Roland (Good)"),
    ("archibald", "Archibald (Evil)"),
)

_VARIANT_DIRECTORIES = {
    "roland": "Roland",
    "archibald": "Archibald",
}

_REQUIRED_COLORS = {
    "background",
    "panel",
    "panel_alt",
    "foreground",
    "muted",
    "accent",
    "accent_active",
    "input_bg",
    "input_fg",
    "log_bg",
    "log_fg",
    "select_bg",
    "select_fg",
    "button_text",
}

_REQUIRED_IMAGES = {
    "header",
    "logo",
    "interface",
    "drop",
    "section",
    "button",
    "button_pressed",
    "button_wide",
    "button_wide_pressed",
    "button_small",
    "button_small_pressed",
}


def interface_label(interface_id):
    for value, label in INTERFACE_CHOICES:
        if value == interface_id:
            return label
    raise ValueError(f"Unknown interface: {interface_id}")


def load_interface(interface_id):
    if interface_id == "default":
        return None
    if interface_id not in _VARIANT_DIRECTORIES:
        raise ValueError(f"Unknown interface: {interface_id}")
    ironfist_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    directory = os.path.join(ironfist_dir, _VARIANT_DIRECTORIES[interface_id])
    manifest_path = os.path.join(directory, "interface.json")
    with open(manifest_path, "r", encoding="utf-8") as manifest_file:
        manifest = json.load(manifest_file)
    if manifest.get("id") != interface_id:
        raise ValueError(f"Interface manifest id mismatch: {manifest_path}")
    if not _REQUIRED_COLORS.issubset(manifest.get("colors", {})):
        raise ValueError(f"Incomplete interface colors: {manifest_path}")
    if not _REQUIRED_IMAGES.issubset(manifest.get("images", {})):
        raise ValueError(f"Incomplete interface images: {manifest_path}")
    base = os.path.realpath(directory)
    image_paths = {}
    for key, filename in manifest["images"].items():
        path = os.path.realpath(os.path.join(base, filename))
        if os.path.commonpath((base, path)) != base:
            raise ValueError(f"Interface asset leaves its directory: {filename}")
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        image_paths[key] = path
    manifest["image_paths"] = image_paths
    return manifest


def load_images(master, manifest):
    return {
        key: tk.PhotoImage(master=master, file=path)
        for key, path in manifest["image_paths"].items()
    }


class SpriteButton(tk.Button):
    def __init__(self, parent, released_image, pressed_image, **kwargs):
        self._released_image = released_image
        self._pressed_image = pressed_image
        super().__init__(parent, image=released_image, **kwargs)
        self.bind("<ButtonPress-1>", self._show_pressed)
        self.bind("<ButtonRelease-1>", self._show_released)
        self.bind("<Leave>", self._show_released)

    def _show_pressed(self, _event=None):
        if self.cget("state") != "disabled":
            self.configure(image=self._pressed_image)

    def _show_released(self, _event=None):
        self.configure(image=self._released_image)


class SpriteDropZone(tk.Frame):
    def __init__(self, parent, on_files_added, manifest, images):
        super().__init__(parent, bg=manifest["colors"]["panel"], highlightthickness=0)
        self.on_files_added = on_files_added
        self.drop_target = None
        colors = manifest["colors"]
        family = manifest["font_family"]
        self._normal_color = colors["foreground"]
        self._active_color = colors["accent"]
        self.canvas = tk.Canvas(
            self,
            width=420,
            height=140,
            bg=colors["panel"],
            highlightthickness=0,
            cursor="hand2",
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_image(0, 0, anchor="nw", image=images["drop"])
        drop_text = "Drop files or folders here\nor click to browse"
        if not IS_WINDOWS:
            drop_text = "Click to browse for files or folders"
        self.text_id = self.canvas.create_text(
            282,
            70,
            text=drop_text,
            fill=colors["foreground"],
            font=(family, 12, "bold"),
            justify="center",
            width=245,
        )
        for widget in (self, self.canvas):
            widget.bind("<Button-1>", self._on_click)
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)

    def register_drop_target(self):
        self.drop_target = make_drop_target(self.canvas, self.on_files_added)

    def cleanup(self):
        if self.drop_target:
            self.drop_target.cleanup()
            self.drop_target = None

    def _on_click(self, _event):
        self._browse()

    def _on_enter(self, _event):
        self.canvas.itemconfigure(self.text_id, fill=self._active_color)

    def _on_leave(self, _event):
        self.canvas.itemconfigure(self.text_id, fill=self._normal_color)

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


def _section_label(parent, text, manifest, images):
    colors = manifest["colors"]
    return tk.Label(
        parent,
        image=images["section"],
        text=text,
        compound="center",
        bg=colors["panel"],
        fg=colors["foreground"],
        font=(manifest["font_family"], 11, "bold"),
        bd=0,
        highlightthickness=0,
    )


def _sprite_button(parent, text, command, manifest, images, size="button"):
    colors = manifest["colors"]
    pressed_key = f"{size}_pressed" if size != "button" else "button_pressed"
    return SpriteButton(
        parent,
        images[size],
        images[pressed_key],
        text=text,
        compound="center",
        command=command,
        bg=colors["panel"],
        fg=colors["button_text"],
        activebackground=colors["panel_alt"],
        activeforeground=colors["button_text"],
        disabledforeground=colors["muted"],
        font=(manifest["font_family"], 10, "bold"),
        bd=0,
        highlightthickness=0,
        cursor="hand2",
        padx=0,
        pady=0,
    )


def _build_header(app):
    manifest = app.style
    colors = manifest["colors"]
    family = manifest["font_family"]
    header = tk.Canvas(
        app.content,
        width=1000,
        height=100,
        bg=colors["background"],
        highlightthickness=0,
    )
    header.pack(fill="x")
    header.create_image(0, 0, anchor="nw", image=app.images["header"])
    header.create_image(12, 14, anchor="nw", image=app.images["logo"])
    header.create_text(
        100,
        31,
        anchor="w",
        text="Heroes Map Converter",
        fill=colors["foreground"],
        font=(family, 22, "bold"),
    )
    header.create_text(
        100,
        65,
        anchor="w",
        text=manifest["label"],
        fill=colors["accent"],
        font=(family, 12, "bold"),
    )
    interface_image = header.create_image(900, 17, anchor="nw", image=app.images["interface"])

    def move_interface_image(event):
        header.coords(interface_image, max(700, event.width - 77), 17)

    header.bind("<Configure>", move_interface_image)


def _build_left_panel(app, parent):
    manifest = app.style
    colors = manifest["colors"]
    family = manifest["font_family"]
    _section_label(parent, "Input files", manifest, app.images).pack(anchor="w", pady=(0, 6))
    app.drop_zone = SpriteDropZone(parent, app._add_paths, manifest, app.images)
    app.drop_zone.pack(fill="x", pady=(0, 10))

    list_frame = tk.Frame(parent, bg=colors["panel"])
    list_frame.pack(fill="both", expand=True)
    scrollbar = tk.Scrollbar(
        list_frame,
        bg=colors["panel_alt"],
        troughcolor=colors["input_bg"],
        activebackground=colors["accent"],
    )
    scrollbar.pack(side="right", fill="y")
    app.file_listbox = tk.Listbox(
        list_frame,
        yscrollcommand=scrollbar.set,
        font=(family, 10),
        selectmode="extended",
        bg=colors["input_bg"],
        fg=colors["input_fg"],
        selectbackground=colors["select_bg"],
        selectforeground=colors["select_fg"],
        highlightbackground=colors["accent"],
        highlightcolor=colors["accent_active"],
        relief="flat",
    )
    app.file_listbox.pack(side="left", fill="both", expand=True)
    scrollbar.config(command=app.file_listbox.yview)

    button_frame = tk.Frame(parent, bg=colors["panel"])
    button_frame.pack(fill="x", pady=(10, 0))
    for column in (0, 1):
        button_frame.columnconfigure(column, weight=1)
    buttons = (
        ("Add files...", app._browse_files),
        ("Add folder...", app._browse_folder),
        ("Remove selected", app._remove_selected),
        ("Clear all", app._clear_all),
    )
    for index, (text, command) in enumerate(buttons):
        button = _sprite_button(button_frame, text, command, manifest, app.images)
        button.grid(row=index // 2, column=index % 2, padx=4, pady=4, sticky="ew")


def _build_right_panel(app, parent):
    manifest = app.style
    colors = manifest["colors"]
    family = manifest["font_family"]
    _section_label(parent, "Output format", manifest, app.images).pack(anchor="w", pady=(0, 6))
    format_frame = tk.LabelFrame(
        parent,
        text="Convert to",
        padx=8,
        pady=8,
        bg=colors["panel"],
        fg=colors["foreground"],
        font=(family, 10, "bold"),
        highlightbackground=colors["accent"],
        highlightthickness=1,
    )
    format_frame.pack(fill="x", pady=(0, 12))
    for value, label in OUTPUT_FORMATS:
        radio = tk.Radiobutton(
            format_frame,
            text=label,
            variable=app.format_var,
            value=value,
            anchor="w",
            bg=colors["panel"],
            fg=colors["foreground"],
            selectcolor=colors["input_bg"],
            activebackground=colors["panel_alt"],
            activeforeground=colors["foreground"],
            font=(family, 10),
        )
        radio.pack(fill="x", pady=2)

    _section_label(parent, "Output directory", manifest, app.images).pack(anchor="w", pady=(0, 6))
    output_frame = tk.Frame(parent, bg=colors["panel"])
    output_frame.pack(fill="x", pady=(0, 12))
    output_entry = tk.Entry(
        output_frame,
        textvariable=app.output_dir_var,
        font=("Consolas", 9),
        bg=colors["input_bg"],
        fg=colors["input_fg"],
        insertbackground=colors["input_fg"],
        highlightbackground=colors["accent"],
        highlightcolor=colors["accent_active"],
        relief="flat",
    )
    output_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
    _sprite_button(
        output_frame,
        "...",
        app._browse_output_dir,
        manifest,
        app.images,
        size="button_small",
    ).pack(side="left")

    app.convert_btn = _sprite_button(
        parent,
        "Convert",
        app._on_convert,
        manifest,
        app.images,
        size="button_wide",
    )
    app.convert_btn.configure(font=(family, 12, "bold"))
    app.convert_btn.pack(pady=(0, 12))

    _section_label(parent, "Log", manifest, app.images).pack(anchor="w", pady=(0, 6))
    log_frame = tk.Frame(parent, bg=colors["panel"])
    log_frame.pack(fill="both", expand=True)
    log_scroll = tk.Scrollbar(
        log_frame,
        bg=colors["panel_alt"],
        troughcolor=colors["log_bg"],
        activebackground=colors["accent"],
    )
    log_scroll.pack(side="right", fill="y")
    app.log_text = tk.Text(
        log_frame,
        yscrollcommand=log_scroll.set,
        font=("Consolas", 9),
        wrap="word",
        state="disabled",
        bg=colors["log_bg"],
        fg=colors["log_fg"],
        insertbackground=colors["log_fg"],
        highlightbackground=colors["accent"],
        relief="flat",
    )
    app.log_text.pack(side="left", fill="both", expand=True)
    log_scroll.config(command=app.log_text.yview)


def build_sprite_layout(app):
    _build_header(app)
    colors = app.style["colors"]
    main = tk.PanedWindow(
        app.content,
        orient="horizontal",
        sashwidth=6,
        sashrelief="flat",
        bg=colors["background"],
    )
    main.pack(fill="both", expand=True, padx=10, pady=10)
    left = tk.Frame(main, padx=10, pady=10, bg=colors["panel"])
    right = tk.Frame(main, padx=10, pady=10, bg=colors["panel"])
    main.add(left, minsize=440)
    main.add(right, minsize=330)
    _build_left_panel(app, left)
    _build_right_panel(app, right)
