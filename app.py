"""NoteForge AI desktop application.

Tkinter frontend with page-based navigation, topic study cards, quick revision,
and source-grounded MCQ quiz mode. PDF and PowerPoint analysis run in a worker thread so the UI stays responsive.
"""

from __future__ import annotations

import queue
import threading
import sys
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from noteforge.document_loader import extract_document_pages, clean_document_text
from noteforge.summarizer import generate_summaries
from noteforge.quiz import generate_quiz as create_quiz


# ----------------------------- THEME -----------------------------

BG = "#F4F6FA"
SIDEBAR = "#172033"
WHITE = "#FFFFFF"
ACCENT = "#6558D3"
ACCENT_HOVER = "#5145B5"
TEXT = "#202A3B"
SECONDARY = "#788397"
BORDER = "#E3E7EF"
SUCCESS = "#21865B"
SUCCESS_BG = "#E8F6EE"
ERROR = "#D14343"
ERROR_BG = "#FFF0F0"
CARD_TINT = "#F0EEFF"
SOFT_TINT = "#F7F8FC"
ACCENT_SOFT = "#EEEAFE"
ACCENT_LINE = "#D8D2FF"
SIDEBAR_LINE = "#2B3650"
MUTED_WHITE = "#C3CBDA"


# ----------------------------- BRANDING -----------------------------

APP_DIR = Path(__file__).resolve().parent
ASSET_DIR = APP_DIR / "assets"
SPLASH_BG = "#0B0D24"
SPLASH_PANEL = "#111432"
SPLASH_ACCENT = "#8B5CF6"


def apply_app_icon(window: tk.Misc) -> None:
    """Apply the NoteForge icon to a Tk window, with a PNG fallback."""
    ico_path = ASSET_DIR / "noteforge.ico"
    png_path = ASSET_DIR / "favicon-64.png"

    if ico_path.exists():
        try:
            window.iconbitmap(str(ico_path))
        except tk.TclError:
            pass

    if png_path.exists():
        try:
            icon_image = tk.PhotoImage(file=str(png_path))
            window.iconphoto(True, icon_image)
            # Keep a reference alive; Tk otherwise may clear the image.
            window._noteforge_icon_image = icon_image  # type: ignore[attr-defined]
        except tk.TclError:
            pass


class NoteForgeSplash:
    """Short branded startup window shown before the main Tkinter interface."""

    def __init__(self, root: tk.Tk, on_finished):
        self.root = root
        self.on_finished = on_finished
        self.progress_value = 0
        self.window = tk.Toplevel(root)
        self.window.title("NoteForge AI")
        self.window.overrideredirect(True)
        self.window.configure(bg=SPLASH_BG)
        self.window.resizable(False, False)
        apply_app_icon(self.window)

        width, height = 650, 410
        x = max(0, (self.window.winfo_screenwidth() - width) // 2)
        y = max(0, (self.window.winfo_screenheight() - height) // 2)
        self.window.geometry(f"{width}x{height}+{x}+{y}")

        # Subtle border and dark panel keep the splash consistent with the app.
        border = tk.Frame(self.window, bg="#4B3A91", padx=1, pady=1)
        border.pack(fill="both", expand=True)
        panel = tk.Frame(border, bg=SPLASH_BG, padx=30, pady=24)
        panel.pack(fill="both", expand=True)

        logo_path = ASSET_DIR / "noteforge-logo-light.png"
        self.logo_image = None
        if logo_path.exists():
            try:
                original = tk.PhotoImage(file=str(logo_path))
                # The source is 1120 x 300; half-size fits the splash cleanly.
                self.logo_image = original.subsample(2, 2)
                tk.Label(panel, image=self.logo_image, bg=SPLASH_BG).pack(pady=(18, 10))
            except tk.TclError:
                self.logo_image = None

        if self.logo_image is None:
            tk.Label(
                panel,
                text="NoteForge AI",
                font=("Segoe UI", 30, "bold"),
                fg=WHITE,
                bg=SPLASH_BG,
            ).pack(pady=(45, 16))

        tk.Label(
            panel,
            text="Turn your lecture notes into understanding.",
            font=("Segoe UI", 11),
            fg="#C4C3E4",
            bg=SPLASH_BG,
        ).pack(pady=(4, 24))

        features = tk.Frame(panel, bg=SPLASH_BG)
        features.pack(pady=(0, 26))
        for index, feature in enumerate(("SUMMARIZE", "QUIZ", "STUDY CARDS", "PROGRESS")):
            tk.Label(
                features,
                text=feature,
                font=("Segoe UI", 8, "bold"),
                fg="#C9B8FF",
                bg=SPLASH_BG,
            ).pack(side="left", padx=10)
            if index < 3:
                tk.Label(
                    features,
                    text="•",
                    font=("Segoe UI", 9),
                    fg="#6654A8",
                    bg=SPLASH_BG,
                ).pack(side="left")

        self.status_label = tk.Label(
            panel,
            text="Preparing your study workspace...",
            font=("Segoe UI", 9),
            fg="#AAA9CC",
            bg=SPLASH_BG,
        )
        self.status_label.pack(pady=(8, 10))

        self.progress_canvas = tk.Canvas(
            panel,
            width=460,
            height=12,
            bg=SPLASH_BG,
            highlightthickness=0,
            bd=0,
        )
        self.progress_canvas.pack()
        self.progress_canvas.create_rectangle(
            1, 1, 459, 11, fill="#24264B", outline="#514783", width=1
        )
        self.progress_fill = self.progress_canvas.create_rectangle(
            2, 2, 2, 10, fill=SPLASH_ACCENT, outline=""
        )
        self.window.after(50, self._animate_progress)

    def _animate_progress(self):
        if not self.window.winfo_exists():
            return
        self.progress_value = min(100, self.progress_value + 4)
        fill_width = 456 * self.progress_value / 100
        self.progress_canvas.coords(self.progress_fill, 2, 2, 2 + fill_width, 10)
        if self.progress_value >= 100:
            self.window.after(160, self._finish)
        else:
            self.window.after(42, self._animate_progress)

    def _finish(self):
        if self.window.winfo_exists():
            self.window.destroy()
        self.on_finished()


class NoteForgeApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("NoteForge AI")
        self.root.geometry("1180x780")
        self.root.minsize(980, 680)
        self.root.configure(bg=BG)
        apply_app_icon(self.root)

        self.selected_file: Path | None = None
        self.current_page = "upload"
        self.result_queue: queue.Queue = queue.Queue()
        self.is_processing = False
        self.processing_after_id = None
        self.processing_stage = 0

        # Study-deck state
        self.summary_result = None
        self.summary_cards: list[dict] = []
        self.revision_cards: list[dict] = []
        self.summary_index = 0
        self.revision_index = 0
        self.revision_revealed = False
        self.understood_topics: set[int] = set()

        # Quiz state: answers are saved by question index, not by navigation count.
        self.quiz_questions: list[dict] = []
        self.quiz_index = 0
        self.quiz_answers: dict[int, str] = {}
        self.quiz_checked: set[int] = set()
        self.quiz_option_buttons: list[tuple[tk.Button, str]] = []
        self.latest_quiz_score = None
        self.quiz_review_mode = False
        self.nav_buttons: dict[str, tk.Button] = {}
        self.nav_active_key = "upload"

        self._setup_styles()
        self._build_shell()
        self.show_upload_page()

    # ----------------------------- BASE UI -----------------------------

    def _setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "NoteForge.Horizontal.TProgressbar",
            troughcolor="#E8EAF2",
            background=ACCENT,
            thickness=8,
            bordercolor="#E8EAF2",
            lightcolor=ACCENT,
            darkcolor=ACCENT,
        )
        style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(0, 0, 0, 0))
        style.configure(
            "TNotebook.Tab",
            background="#E9EAF2",
            foreground=SECONDARY,
            padding=[22, 11],
            font=("Segoe UI", 10, "bold"),
            borderwidth=0,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", WHITE), ("active", "#F0EEFF")],
            foreground=[("selected", ACCENT), ("active", TEXT)],
        )

    def _build_shell(self):
        sidebar = tk.Frame(self.root, bg=SIDEBAR, width=242)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        # A restrained violet accent at the edge makes the navigation feel intentional.
        tk.Frame(sidebar, bg=ACCENT, width=3).place(relx=1.0, rely=0, relheight=1.0, anchor="ne")

        brand_row = tk.Frame(sidebar, bg=SIDEBAR)
        brand_row.pack(anchor="w", padx=18, pady=(28, 2))
        self.sidebar_logo_image = None
        sidebar_icon_path = ASSET_DIR / "noteforge-icon-512.png"
        if sidebar_icon_path.exists():
            try:
                sidebar_icon = tk.PhotoImage(file=str(sidebar_icon_path))
                self.sidebar_logo_image = sidebar_icon.subsample(10, 10)
                tk.Label(
                    brand_row, image=self.sidebar_logo_image, bg=SIDEBAR, bd=0
                ).pack(side="left")
            except tk.TclError:
                self.sidebar_logo_image = None

        tk.Label(
            brand_row,
            text="NoteForge",
            font=("Segoe UI", 20, "bold"),
            fg=WHITE,
            bg=SIDEBAR,
        ).pack(side="left", padx=(9, 0))

        tk.Label(
            sidebar,
            text="AI STUDY ASSISTANT  •  OFFLINE",
            font=("Segoe UI", 8, "bold"),
            fg="#9EAAC0",
            bg=SIDEBAR,
        ).pack(anchor="w", padx=27, pady=(0, 25))

        tk.Frame(sidebar, bg=SIDEBAR_LINE, height=1).pack(fill="x", padx=18, pady=(0, 18))
        tk.Label(
            sidebar,
            text="YOUR WORKSPACE",
            font=("Segoe UI", 8, "bold"),
            fg="#7787A4",
            bg=SIDEBAR,
        ).pack(anchor="w", padx=25, pady=(0, 8))

        self.nav_buttons = {}
        self._sidebar_button(sidebar, "▣   Upload Notes", self.show_upload_page, "upload")
        self._sidebar_button(sidebar, "▤   Summary Workspace", self.open_summary_workspace, "summary")
        self._sidebar_button(sidebar, "✓   Quiz Mode", self.show_quiz_page, "quiz")
        self._sidebar_button(sidebar, "▥   Progress", self.show_progress_page, "progress")
        self._set_active_nav("upload")

        footer = tk.Frame(sidebar, bg="#202B42", highlightbackground=SIDEBAR_LINE, highlightthickness=1)
        footer.pack(side="bottom", fill="x", padx=16, pady=20)
        status_row = tk.Frame(footer, bg="#202B42")
        status_row.pack(anchor="w", padx=12, pady=(11, 4))
        tk.Label(status_row, text="●", font=("Segoe UI", 9), fg="#55C99A", bg="#202B42").pack(side="left")
        tk.Label(status_row, text="  LOCAL WORKSPACE", font=("Segoe UI", 8, "bold"), fg="#D5DDF0", bg="#202B42").pack(side="left")
        tk.Label(
            footer,
            text="Your documents stay on this device.",
            font=("Segoe UI", 8),
            fg="#96A4BC",
            bg="#202B42",
            wraplength=175,
            justify="left",
        ).pack(anchor="w", padx=13, pady=(0, 11))

        self.main_area = tk.Frame(self.root, bg=BG)
        self.main_area.pack(side="left", fill="both", expand=True, padx=34, pady=25)

    def _sidebar_button(self, parent, text, command, key):
        button = tk.Button(
            parent,
            text=text,
            command=command,
            font=("Segoe UI", 10, "bold"),
            anchor="w",
            padx=17,
            pady=13,
            relief="flat",
            bd=0,
            cursor="hand2",
            bg=SIDEBAR,
            fg="#C6D0E0",
            activebackground="#2A3550",
            activeforeground=WHITE,
            highlightthickness=0,
        )
        button.pack(fill="x", padx=12, pady=3)
        self.nav_buttons[key] = button

    def _set_active_nav(self, key: str):
        self.nav_active_key = key
        for name, button in getattr(self, "nav_buttons", {}).items():
            active = name == key
            button.configure(
                bg="#2D3156" if active else SIDEBAR,
                fg=WHITE if active else "#C6D0E0",
                activebackground="#353B69" if active else "#2A3550",
                highlightbackground=ACCENT if active else SIDEBAR,
                highlightcolor=ACCENT if active else SIDEBAR,
                highlightthickness=2 if active else 0,
            )

    def _accent_rule(self, parent):
        rule = tk.Canvas(parent, height=3, bg=BG, highlightthickness=0, bd=0)
        rule.pack(fill="x", pady=(0, 14))
        colors = ("#6558D3", "#8172E8", "#B5A9FF", "#DCD6FF")
        def draw(event=None):
            rule.delete("all")
            width = max(rule.winfo_width(), 1)
            for index, color in enumerate(colors):
                x0 = width * index / len(colors)
                x1 = width * (index + 1) / len(colors)
                rule.create_rectangle(x0, 0, x1 + 1, 3, fill=color, outline=color)
        rule.bind("<Configure>", draw)
        return rule

    def _clear_main(self):
        for widget in self.main_area.winfo_children():
            widget.destroy()

    def _page_chrome(self):
        """Draw restrained geometric detailing around the workspace edges.

        The decoration stays in the outer gutters, behind page widgets, so it
        adds visual identity without competing with study content.
        """
        canvas = tk.Canvas(self.main_area, bg=BG, highlightthickness=0, bd=0)
        canvas.place(x=0, y=0, relwidth=1, relheight=1)
        canvas.tk.call("lower", canvas._w)

        def draw(event=None):
            canvas.delete("chrome")
            width = max(canvas.winfo_width(), 1)
            height = max(canvas.winfo_height(), 1)
            # Hairline perimeter with a stronger NoteForge violet on the right.
            canvas.create_line(2, 2, width - 3, 2, fill="#E4E7F0", width=1, tags="chrome")
            canvas.create_line(width - 3, 2, width - 3, height - 3, fill="#E1DDF8", width=2, tags="chrome")
            canvas.create_line(2, height - 3, width - 3, height - 3, fill="#E7E9F1", width=1, tags="chrome")
            # Upper-right technical corner: open bracket + three signal dots.
            x = width - 38
            canvas.create_line(x - 24, 15, x, 15, fill="#C8C1F4", width=2, tags="chrome")
            canvas.create_line(x, 15, x, 39, fill="#C8C1F4", width=2, tags="chrome")
            for i, color in enumerate(("#6558D3", "#A59BEF", "#C8E8EF")):
                canvas.create_oval(x - 17 + i * 8, 48, x - 12 + i * 8, 53,
                                   fill=color, outline="", tags="chrome")
            # Bottom-left registration marks, kept small and low contrast.
            canvas.create_line(12, height - 18, 38, height - 18,
                               fill="#D8DCEF", width=1, tags="chrome")
            canvas.create_line(12, height - 18, 12, height - 40,
                               fill="#D8DCEF", width=1, tags="chrome")
            canvas.create_oval(43, height - 21, 49, height - 15,
                               fill="#B9B0F0", outline="", tags="chrome")

        canvas.bind("<Configure>", draw)
        self._page_chrome_canvas = canvas
        draw()
        canvas.tk.call("lower", canvas._w)

    def _header(self, title: str, subtitle: str):
        self._page_chrome()
        self._accent_rule(self.main_area)
        top = tk.Frame(self.main_area, bg=BG)
        top.pack(fill="x")
        tk.Label(
            top,
            text="NOTEFORGE  /  LEARNING DESK",
            font=("Segoe UI", 8, "bold"),
            fg=ACCENT,
            bg=BG,
        ).pack(side="left", anchor="s")
        status = tk.Label(
            top,
            text="●  OFFLINE MODE",
            font=("Segoe UI", 8, "bold"),
            fg=SUCCESS,
            bg=SUCCESS_BG,
            padx=10,
            pady=5,
        )
        status.pack(side="right")
        tk.Label(
            self.main_area,
            text=title,
            font=("Segoe UI", 25, "bold"),
            fg=TEXT,
            bg=BG,
        ).pack(anchor="w", pady=(8, 0))
        tk.Label(
            self.main_area,
            text=subtitle,
            font=("Segoe UI", 10),
            fg=SECONDARY,
            bg=BG,
            wraplength=900,
            justify="left",
        ).pack(anchor="w", pady=(5, 18))

    def _button(self, parent, text, command, primary=False, **kwargs):
        return tk.Button(
            parent,
            text=text,
            command=command,
            font=("Segoe UI", 10, "bold"),
            bg=ACCENT if primary else "#E9EAF2",
            fg=WHITE if primary else TEXT,
            activebackground=ACCENT_HOVER if primary else "#DEE2EC",
            activeforeground=WHITE if primary else TEXT,
            relief="flat",
            bd=0,
            padx=18,
            pady=10,
            cursor="hand2",
            **kwargs,
        )

    def _upload_card(self, description: str):
        panel = tk.Frame(
            self.main_area,
            bg=WHITE,
            highlightbackground=ACCENT_LINE,
            highlightthickness=1,
        )
        panel.pack(fill="x", pady=(0, 17))
        tk.Frame(panel, bg=ACCENT, height=4).pack(fill="x")

        heading = tk.Frame(panel, bg=WHITE)
        heading.pack(fill="x", padx=22, pady=(16, 2))
        tk.Label(
            heading,
            text="01",
            font=("Segoe UI", 9, "bold"),
            fg=ACCENT,
            bg=ACCENT_SOFT,
            padx=9,
            pady=5,
        ).pack(side="left", padx=(0, 10))
        tk.Label(
            heading,
            text="Upload your study material",
            font=("Segoe UI", 14, "bold"),
            fg=TEXT,
            bg=WHITE,
        ).pack(side="left")

        tk.Label(
            panel,
            text=description,
            font=("Segoe UI", 9),
            fg=SECONDARY,
            bg=WHITE,
        ).pack(anchor="w", padx=22, pady=(2, 12))

        row = tk.Frame(panel, bg=SOFT_TINT, highlightbackground=BORDER, highlightthickness=1)
        row.pack(fill="x", padx=22, pady=(0, 18))
        file_icon = tk.Label(
            row,
            text="↑",
            font=("Segoe UI", 18, "bold"),
            fg=ACCENT,
            bg=ACCENT_SOFT,
            width=3,
            pady=5,
        )
        file_icon.pack(side="left", padx=(10, 12), pady=9)
        filename = self.selected_file.name if self.selected_file else "No study material selected"
        self.file_label = tk.Label(
            row,
            text=filename,
            font=("Segoe UI", 10, "bold" if self.selected_file else "normal"),
            fg=TEXT if self.selected_file else SECONDARY,
            bg=SOFT_TINT,
            anchor="w",
        )
        self.file_label.pack(side="left", fill="x", expand=True, pady=14)

        formats = tk.Label(row, text="PDF  •  PPTX", font=("Segoe UI", 8, "bold"), fg=SECONDARY, bg=SOFT_TINT)
        formats.pack(side="right", padx=15)
        self.upload_button = self._button(
            row, "Choose File  →", self.choose_file, primary=True
        )
        self.upload_button.pack(side="right", padx=(0, 10), pady=10)

    def _compact_file_bar(self):
        """Smaller source selector while a quiz is active, preserving screen space."""
        panel = tk.Frame(self.main_area, bg=WHITE, highlightbackground=BORDER, highlightthickness=1)
        panel.pack(fill="x", pady=(0, 10))
        tk.Frame(panel, bg=ACCENT, height=3).pack(fill="x")
        row = tk.Frame(panel, bg=WHITE)
        row.pack(fill="x", padx=14, pady=9)
        tk.Label(row, text="SOURCE FILE", font=("Segoe UI", 8, "bold"), fg=ACCENT, bg=WHITE).pack(side="left", padx=(0, 12))
        filename = self.selected_file.name if self.selected_file else "No study material selected"
        self.file_label = tk.Label(row, text=filename, font=("Segoe UI", 9, "bold"), fg=TEXT, bg=WHITE, anchor="w")
        self.file_label.pack(side="left", fill="x", expand=True)
        self._button(row, "Change file", self.choose_file).pack(side="right", padx=(8, 0))
        self._button(row, "↻ New quiz", self.start_quiz_generation, primary=True).pack(side="right")

    def _status_label(self, parent, text):
        label = tk.Label(
            parent,
            text=text,
            font=("Segoe UI", 9),
            fg=SECONDARY,
            bg=BG,
            wraplength=850,
            justify="left",
        )
        label.pack(anchor="w", pady=(0, 10))
        return label

    # ----------------------------- UPLOAD / PROCESSING -----------------------------

    def show_upload_page(self):
        if self.is_processing:
            return
        self.current_page = "upload"
        self._set_active_nav("upload")
        self._clear_main()
        self._header(
            "Your Study Workspace",
            "Bring your lecture material in. NoteForge turns it into a structured study and revision workflow.",
        )
        self._upload_card(
            "Choose a text-based PDF or PowerPoint (.pptx). Your source is processed locally on this device."
        )

        actions = tk.Frame(self.main_area, bg=BG)
        actions.pack(fill="x", pady=(0, 8))
        self.generate_button = self._button(
            actions,
            "Generate Study Cards  →",
            self.start_summary_generation,
            primary=True,
        )
        self.generate_button.pack(side="left")
        self.status_label = tk.Label(
            actions,
            text="Ready when you are",
            font=("Segoe UI", 9),
            fg=SECONDARY,
            bg=BG,
        )
        self.status_label.pack(side="left", padx=14)

        showcase = tk.Frame(
            self.main_area,
            bg=WHITE,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        showcase.pack(fill="both", expand=True, pady=(10, 0))
        tk.Frame(showcase, bg="#DCD7FF", height=3).pack(fill="x")

        intro = tk.Frame(showcase, bg=WHITE)
        intro.pack(fill="x", padx=22, pady=(18, 12))
        tk.Label(
            intro,
            text="A smarter study routine",
            font=("Segoe UI", 15, "bold"),
            fg=TEXT,
            bg=WHITE,
        ).pack(anchor="w")
        tk.Label(
            intro,
            text="Move from reading notes to actively recalling what you learned.",
            font=("Segoe UI", 9),
            fg=SECONDARY,
            bg=WHITE,
        ).pack(anchor="w", pady=(3, 0))

        features = [
            ("01", "STUDY CARDS", "Learn one topic at a time, with source points and examples.", "▤"),
            ("02", "QUICK REVISION", "Recall key ideas before revealing the answer.", "↻"),
            ("03", "PRACTICE QUIZ", "Check your understanding with source-based MCQs.", "✓"),
            ("04", "LEARNING PROGRESS", "Track topics understood and your latest quiz score.", "▥"),
        ]
        grid = tk.Frame(showcase, bg=WHITE)
        grid.pack(fill="both", expand=True, padx=18, pady=(0, 12))
        for index, (number, title, detail, glyph) in enumerate(features):
            row, col = divmod(index, 2)
            tile = tk.Frame(grid, bg=SOFT_TINT, highlightbackground=BORDER, highlightthickness=1)
            tile.grid(row=row, column=col, sticky="nsew", padx=5, pady=5)
            tile.grid_columnconfigure(1, weight=1)
            tk.Label(tile, text=glyph, font=("Segoe UI Symbol", 18, "bold"), fg=ACCENT, bg=ACCENT_SOFT, width=3, pady=6).grid(row=0, column=0, rowspan=2, padx=12, pady=12, sticky="n")
            tk.Label(tile, text=f"{number}  /  {title}", font=("Segoe UI", 8, "bold"), fg=ACCENT, bg=SOFT_TINT).grid(row=0, column=1, sticky="w", pady=(13, 2))
            tk.Label(tile, text=detail, font=("Segoe UI", 9), fg=TEXT, bg=SOFT_TINT, wraplength=350, justify="left").grid(row=1, column=1, sticky="w", pady=(0, 12), padx=(0, 10))
        grid.grid_columnconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=1)
        grid.grid_rowconfigure(0, weight=1)
        grid.grid_rowconfigure(1, weight=1)

        bottom = tk.Frame(showcase, bg=WHITE)
        bottom.pack(fill="x", padx=22, pady=(0, 14))
        tk.Frame(bottom, bg=BORDER, height=1).pack(fill="x", pady=(0, 10))
        tk.Label(
            bottom,
            text="SUPPORTED INPUTS   PDF  •  POWERPOINT (.PPTX)      |      PRIVATE BY DESIGN   LOCAL PROCESSING",
            font=("Segoe UI", 8, "bold"),
            fg=SECONDARY,
            bg=WHITE,
        ).pack(anchor="w")

        if self.selected_file:
            self.status_label.config(
                text=f"Selected: {self.selected_file.name}", fg=ACCENT
            )

    def choose_file(self):
        if self.is_processing:
            return
        path = filedialog.askopenfilename(
            title="Select lecture notes",
            filetypes=[("Supported study files", "*.pdf *.pptx"), ("PDF files", "*.pdf"), ("PowerPoint presentations", "*.pptx")],
        )
        if not path:
            return

        self.selected_file = Path(path)
        self.summary_result = None
        self.summary_cards = []
        self.revision_cards = []
        self.summary_index = 0
        self.revision_index = 0
        self.revision_revealed = False
        self.understood_topics.clear()
        self.quiz_questions = []
        self.quiz_answers.clear()
        self.quiz_checked.clear()
        self.quiz_index = 0
        self.latest_quiz_score = None

        if self.current_page == "upload":
            self.file_label.config(text=self.selected_file.name, fg=TEXT)
            self.status_label.config(
                text="Study material selected. Generate your study cards when ready.",
                fg=ACCENT,
            )
        elif self.current_page == "quiz":
            self.file_label.config(text=self.selected_file.name, fg=TEXT)
            self.quiz_status.config(
                text="New study material selected. Generate a new quiz.", fg=ACCENT
            )
            self._show_quiz_start_placeholder()

    def _show_processing_page(self, task_type: str):
        self.current_page = "processing"
        self._clear_main()
        self._header(
            "Preparing your study material" if task_type == "summary" else "Building your quiz",
            "Your study material is being processed locally. This may take a little while for large files.",
        )

        panel = tk.Frame(
            self.main_area,
            bg=WHITE,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        panel.pack(fill="both", expand=True, pady=(8, 0))
        tk.Frame(panel, bg=ACCENT, height=4).pack(fill="x")

        tk.Label(
            panel,
            text="✦",
            font=("Segoe UI Symbol", 36, "bold"),
            fg=ACCENT,
            bg=WHITE,
        ).pack(pady=(78, 2))
        tk.Label(
            panel,
            text="NoteForge is working on your study material",
            font=("Segoe UI", 18, "bold"),
            fg=TEXT,
            bg=WHITE,
        ).pack(pady=(8, 12))

        self.processing_message = tk.Label(
            panel,
            text="Opening the document",
            font=("Segoe UI", 11),
            fg=SECONDARY,
            bg=WHITE,
        )
        self.processing_message.pack(pady=5)

        self.processing_progress = ttk.Progressbar(
            panel,
            mode="indeterminate",
            length=330,
            style="NoteForge.Horizontal.TProgressbar",
        )
        self.processing_progress.pack(pady=22)
        self.processing_progress.start(12)

        self.processing_stage = 0
        self._animate_processing_message()

    def _animate_processing_message(self):
        if self.current_page != "processing" or not self.is_processing:
            return
        stages = [
            "Reading pages and extracting text",
            "Finding headings and related content",
            "Organizing topics into study cards",
            "Preparing quick-revision prompts",
        ]
        message = stages[self.processing_stage % len(stages)]
        dots = "." * ((self.processing_stage % 3) + 1)
        self.processing_message.config(text=message + dots)
        self.processing_stage += 1
        self.processing_after_id = self.root.after(650, self._animate_processing_message)

    def _start_processing(self, task_type: str):
        if self.is_processing:
            return
        if not self.selected_file:
            messagebox.showwarning("No study material selected", "Choose a PDF or PowerPoint file first.")
            return
        if not self.selected_file.is_file():
            messagebox.showerror("File not found", "The selected study material could not be found.")
            return

        self.is_processing = True
        self._show_processing_page(task_type)
        worker = threading.Thread(
            target=self._process_document,
            args=(self.selected_file, task_type),
            daemon=True,
        )
        worker.start()
        self.root.after(120, self._poll_result)

    def start_summary_generation(self):
        self._start_processing("summary")

    # ----------------------------- STUDY DECK PAGE -----------------------------

    def open_summary_workspace(self):
        if self.is_processing:
            return
        if self.summary_cards:
            self.show_study_deck()
        else:
            self.show_upload_page()

    def show_study_deck(self):
        if self.is_processing or not self.summary_cards:
            return

        self.current_page = "study_deck"
        self._set_active_nav("summary")
        self._clear_main()
        self._page_chrome()
        self._accent_rule(self.main_area)

        top = tk.Frame(self.main_area, bg=BG)
        top.pack(fill="x")

        self._button(top, "← Back to Upload", self.show_upload_page).pack(side="left")
        self._button(top, "Open Quiz Mode", self.show_quiz_page, primary=True).pack(side="right")

        document_title = self.summary_result.get("document_title")
        if not document_title or document_title == "Study Notes":
            document_title = self.selected_file.stem if self.selected_file else "Study Notes"
        tk.Label(
            self.main_area,
            text=document_title,
            font=("Segoe UI", 22, "bold"),
            fg=TEXT,
            bg=BG,
            wraplength=850,
            justify="left",
        ).pack(anchor="w", pady=(18, 3))

        subtitle = self.selected_file.name if self.selected_file else "Study deck"
        tk.Label(
            self.main_area,
            text=f"Study one topic at a time  •  {subtitle}",
            font=("Segoe UI", 10),
            fg=SECONDARY,
            bg=BG,
        ).pack(anchor="w", pady=(0, 4))
        tk.Label(
            self.main_area,
            text=self.summary_result.get("notes", "Organized from your uploaded study material."),
            font=("Segoe UI", 8),
            fg=SECONDARY,
            bg=BG,
            wraplength=860,
            justify="left",
        ).pack(anchor="w", pady=(0, 10))

        deck_overview = tk.Frame(self.main_area, bg=WHITE, highlightbackground=BORDER, highlightthickness=1)
        deck_overview.pack(fill="x", pady=(0, 10))
        deck_header = tk.Frame(deck_overview, bg=WHITE)
        deck_header.pack(fill="x", padx=15, pady=(10, 2))
        tk.Label(deck_header, text="YOUR STUDY DECK", font=("Segoe UI", 8, "bold"), fg=ACCENT, bg=WHITE).pack(side="left")
        self.deck_progress_text = tk.Label(deck_header, text="0% completed", font=("Segoe UI", 8, "bold"), fg=SECONDARY, bg=WHITE)
        self.deck_progress_text.pack(side="right")
        self.deck_progressbar = ttk.Progressbar(deck_overview, maximum=100, value=0, style="NoteForge.Horizontal.TProgressbar")
        self.deck_progressbar.pack(fill="x", padx=15, pady=(5, 12))

        self.deck_notebook = ttk.Notebook(self.main_area)
        self.deck_notebook.pack(fill="both", expand=True)

        study_tab = tk.Frame(self.deck_notebook, bg=BG)
        revision_tab = tk.Frame(self.deck_notebook, bg=BG)
        self.deck_notebook.add(study_tab, text="Study Cards")
        self.deck_notebook.add(revision_tab, text="Quick Revision")

        # Topic study-card area.
        self.study_card_area = tk.Frame(study_tab, bg=BG)
        self.study_card_area.pack(fill="both", expand=True, pady=(12, 4))

        nav = tk.Frame(study_tab, bg=BG)
        nav.pack(fill="x", pady=(5, 12))
        self.study_previous_button = self._button(
            nav, "← Previous", self.previous_study_card
        )
        self.study_previous_button.pack(side="left")
        self.study_counter = tk.Label(
            nav, text="", font=("Segoe UI", 9, "bold"), fg=SECONDARY, bg=BG
        )
        self.study_counter.pack(side="left", expand=True)
        self.study_next_button = self._button(
            nav, "Next Topic →", self.next_study_card, primary=True
        )
        self.study_next_button.pack(side="right")

        # Revision area.
        self.revision_card_area = tk.Frame(revision_tab, bg=BG)
        self.revision_card_area.pack(fill="both", expand=True, pady=(12, 4))
        rev_nav = tk.Frame(revision_tab, bg=BG)
        rev_nav.pack(fill="x", pady=(5, 12))
        self.revision_previous_button = self._button(
            rev_nav, "← Previous", self.previous_revision_card
        )
        self.revision_previous_button.pack(side="left")
        self.revision_counter = tk.Label(
            rev_nav, text="", font=("Segoe UI", 9, "bold"), fg=SECONDARY, bg=BG
        )
        self.revision_counter.pack(side="left", expand=True)
        self.revision_next_button = self._button(
            rev_nav, "Next →", self.next_revision_card, primary=True
        )
        self.revision_next_button.pack(side="right")

        self.render_study_card()
        self.render_revision_card()

    def render_study_card(self):
        for widget in self.study_card_area.winfo_children():
            widget.destroy()

        if not self.summary_cards:
            return

        data = self.summary_cards[self.summary_index]
        total = len(self.summary_cards)
        understood = self.summary_index in self.understood_topics

        outer = tk.Frame(
            self.study_card_area,
            bg=WHITE,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        outer.pack(fill="both", expand=True)
        tk.Frame(outer, bg=ACCENT, height=4).pack(fill="x")

        # Scrollable card body for smaller laptop screens and longer topics.
        canvas = tk.Canvas(outer, bg=WHITE, highlightthickness=0, borderwidth=0)
        scrollbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        content = tk.Frame(canvas, bg=WHITE)
        content.bind(
            "<Configure>",
            lambda _event: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        window_id = canvas.create_window((0, 0), window=content, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.bind(
            "<Configure>",
            lambda event: canvas.itemconfigure(window_id, width=event.width),
        )
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        tk.Label(
            content,
            text=f"TOPIC {self.summary_index + 1:02d}  /  {total:02d}",
            font=("Segoe UI", 9, "bold"),
            fg=ACCENT,
            bg=WHITE,
        ).pack(anchor="w", padx=27, pady=(22, 6))

        tk.Label(
            content,
            text=data.get("title", "Study Topic"),
            font=("Segoe UI", 21, "bold"),
            fg=TEXT,
            bg=WHITE,
            wraplength=850,
            justify="left",
        ).pack(anchor="w", padx=27, pady=(0, 5))

        pages = data.get("source_pages", [])
        page_label = (
            "Source pages/slides: " + ", ".join(map(str, pages[:10]))
            + (" …" if len(pages) > 10 else "")
            if pages else "Source page/slide not identified"
        )
        tk.Label(
            content,
            text=page_label,
            font=("Segoe UI", 8),
            fg=SECONDARY,
            bg=WHITE,
        ).pack(anchor="w", padx=27, pady=(0, 4))

        if data.get("unit"):
            tk.Label(
                content,
                text=data["unit"],
                font=("Segoe UI", 9, "bold"),
                fg=SECONDARY,
                bg=WHITE,
                wraplength=850,
                justify="left",
            ).pack(anchor="w", padx=27, pady=(0, 12))
        else:
            tk.Frame(content, bg=WHITE, height=8).pack()

        overview_box = tk.Frame(content, bg=CARD_TINT)
        overview_box.pack(fill="x", padx=27, pady=(0, 17))
        tk.Label(
            overview_box,
            text="START WITH THIS SOURCE POINT",
            font=("Segoe UI", 9, "bold"),
            fg=ACCENT,
            bg=CARD_TINT,
        ).pack(anchor="w", padx=16, pady=(13, 5))
        tk.Label(
            overview_box,
            text=data.get("overview", data.get("explanation", "")),
            font=("Segoe UI", 11),
            fg=TEXT,
            bg=CARD_TINT,
            wraplength=820,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 14))

        tk.Label(
            content,
            text="KEY POINTS",
            font=("Segoe UI", 10, "bold"),
            fg=TEXT,
            bg=WHITE,
        ).pack(anchor="w", padx=27, pady=(0, 8))

        for point in data.get("key_points", []):
            row = tk.Frame(content, bg=WHITE)
            row.pack(fill="x", padx=29, pady=5)
            tk.Label(
                row,
                text="•",
                font=("Segoe UI", 13, "bold"),
                fg=ACCENT,
                bg=WHITE,
            ).pack(side="left", anchor="n", padx=(0, 9))
            tk.Label(
                row,
                text=point,
                font=("Segoe UI", 10),
                fg=TEXT,
                bg=WHITE,
                wraplength=815,
                justify="left",
            ).pack(side="left", fill="x", expand=True, anchor="w")

        examples = data.get("examples", [])
        if examples:
            example_box = tk.Frame(content, bg=SOFT_TINT)
            example_box.pack(fill="x", padx=27, pady=(14, 7))
            tk.Label(
                example_box,
                text="EXAMPLE / SUPPORTING DETAIL FROM THE SOURCE",
                font=("Segoe UI", 9, "bold"),
                fg=TEXT,
                bg=SOFT_TINT,
            ).pack(anchor="w", padx=14, pady=(11, 5))
            for example in examples:
                tk.Label(
                    example_box,
                    text="• " + example,
                    font=("Segoe UI", 9),
                    fg=SECONDARY,
                    bg=SOFT_TINT,
                    wraplength=820,
                    justify="left",
                ).pack(anchor="w", padx=14, pady=3)
            tk.Frame(example_box, bg=SOFT_TINT, height=8).pack()

        self_check = tk.Frame(content, bg="#F7F8FC")
        self_check.pack(fill="x", padx=27, pady=(15, 12))
        tk.Label(
            self_check,
            text="PAUSE & RECALL",
            font=("Segoe UI", 9, "bold"),
            fg=SECONDARY,
            bg="#F7F8FC",
        ).pack(anchor="w", padx=14, pady=(10, 3))
        tk.Label(
            self_check,
            text=data.get("self_check", "Can you explain this topic in your own words?"),
            font=("Segoe UI", 10, "italic"),
            fg=TEXT,
            bg="#F7F8FC",
            wraplength=820,
            justify="left",
        ).pack(anchor="w", padx=14, pady=(0, 10))

        self.mark_understood_button = self._button(
            content,
            "✓ Understood" if understood else "Mark this topic as understood",
            self.toggle_understood,
            primary=understood,
        )
        self.mark_understood_button.pack(anchor="w", padx=27, pady=(2, 18))

        self.study_counter.config(
            text=f"Topic {self.summary_index + 1} of {total}  •  {len(self.understood_topics)} understood"
        )
        completion = round((len(self.understood_topics) / max(total, 1)) * 100)
        if hasattr(self, "deck_progressbar") and self.deck_progressbar.winfo_exists():
            self.deck_progressbar.configure(value=completion)
            self.deck_progress_text.config(text=f"{completion}% completed")
        self.study_previous_button.config(
            state="normal" if self.summary_index > 0 else "disabled"
        )
        self.study_next_button.config(
            text="Finish Deck" if self.summary_index == total - 1 else "Next Topic →",
            state="normal",
        )

    def toggle_understood(self):
        if self.summary_index in self.understood_topics:
            self.understood_topics.remove(self.summary_index)
        else:
            self.understood_topics.add(self.summary_index)
        self.render_study_card()

    def previous_study_card(self):
        if self.summary_index > 0:
            self.summary_index -= 1
            self.render_study_card()

    def next_study_card(self):
        if self.summary_index < len(self.summary_cards) - 1:
            self.summary_index += 1
            self.render_study_card()
        else:
            messagebox.showinfo(
                "Study deck completed",
                f"You marked {len(self.understood_topics)} of {len(self.summary_cards)} topics as understood.",
            )

    # ----------------------------- QUICK REVISION -----------------------------

    def render_revision_card(self):
        for widget in self.revision_card_area.winfo_children():
            widget.destroy()

        if not self.revision_cards:
            tk.Label(
                self.revision_card_area,
                text="No revision cards could be created from this source.",
                font=("Segoe UI", 12),
                fg=SECONDARY,
                bg=BG,
            ).pack(pady=80)
            return

        data = self.revision_cards[self.revision_index]
        total = len(self.revision_cards)
        card = tk.Frame(
            self.revision_card_area,
            bg=WHITE,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        card.pack(fill="both", expand=True)
        tk.Frame(card, bg=ACCENT, height=4).pack(fill="x")

        tk.Label(
            card,
            text=f"QUICK RECALL  {self.revision_index + 1} / {total}",
            font=("Segoe UI", 9, "bold"),
            fg=ACCENT,
            bg=WHITE,
        ).pack(pady=(55, 15))
        tk.Label(
            card,
            text=data.get("title", "Key concept"),
            font=("Segoe UI", 21, "bold"),
            fg=TEXT,
            bg=WHITE,
            wraplength=820,
            justify="center",
        ).pack(padx=30, pady=(0, 16))
        tk.Label(
            card,
            text=data.get("prompt", "What is one important point from this topic?"),
            font=("Segoe UI", 12),
            fg=SECONDARY,
            bg=WHITE,
            wraplength=800,
            justify="center",
        ).pack(padx=35, pady=(0, 22))

        self.revision_answer_label = tk.Label(
            card,
            text=(
                data.get("answer", data.get("fact", ""))
                if self.revision_revealed
                else "Try to recall the answer before revealing it."
            ),
            font=("Segoe UI", 12),
            fg=TEXT if self.revision_revealed else SECONDARY,
            bg=CARD_TINT if self.revision_revealed else WHITE,
            wraplength=800,
            justify="center",
            padx=24,
            pady=17,
        )
        self.revision_answer_label.pack(fill="x", padx=45, pady=(0, 20))

        self._button(
            card,
            "Hide answer" if self.revision_revealed else "Reveal answer",
            self.toggle_revision_reveal,
            primary=True,
        ).pack(pady=5)

        pages = data.get("source_pages", [])
        if pages:
            tk.Label(
                card,
                text="Source page(s)/slide(s): " + ", ".join(map(str, pages)),
                font=("Segoe UI", 8),
                fg=SECONDARY,
                bg=WHITE,
            ).pack(pady=(12, 5))

        self.revision_counter.config(text=f"Card {self.revision_index + 1} of {total}")
        self.revision_previous_button.config(
            state="normal" if self.revision_index > 0 else "disabled"
        )
        self.revision_next_button.config(
            text="Finish Revision" if self.revision_index == total - 1 else "Next →",
            state="normal",
        )

    def toggle_revision_reveal(self):
        self.revision_revealed = not self.revision_revealed
        self.render_revision_card()

    def previous_revision_card(self):
        if self.revision_index > 0:
            self.revision_index -= 1
            self.revision_revealed = False
            self.render_revision_card()

    def next_revision_card(self):
        if self.revision_index < len(self.revision_cards) - 1:
            self.revision_index += 1
            self.revision_revealed = False
            self.render_revision_card()
        else:
            messagebox.showinfo("Revision completed", "You have reached the end of your revision deck.")

    # ----------------------------- QUIZ PAGE -----------------------------

    def show_quiz_page(self):
        if self.is_processing:
            return
        self.current_page = "quiz"
        self._set_active_nav("quiz")
        self._clear_main()
        self._header(
            "Quiz Mode",
            "Answer questions generated from your uploaded study material. Your answers are saved as you move between questions.",
        )
        if self.quiz_questions:
            self._compact_file_bar()
        else:
            self._upload_card("Choose a PDF or PowerPoint (.pptx), then generate source-based MCQs.")

        if self.quiz_questions:
            # Keep a status object for the file-change handler, but save vertical
            # space for the active question and its navigation controls.
            self.quiz_status = tk.Label(
                self.main_area, text="", font=("Segoe UI", 9), fg=SECONDARY, bg=BG
            )
        else:
            self.generate_quiz_button = self._button(
                self.main_area,
                "Generate MCQ Quiz  →",
                self.start_quiz_generation,
                primary=True,
            )
            self.generate_quiz_button.pack(anchor="w", pady=(0, 8))
            self.quiz_status = self._status_label(
                self.main_area,
                "Choose a PDF or PowerPoint file to generate a quiz.",
            )
            if self.selected_file:
                self.quiz_status.config(
                    text=f"Selected: {self.selected_file.name}", fg=ACCENT
                )

        self.quiz_container = tk.Frame(self.main_area, bg=BG)
        self.quiz_container.pack(fill="both", expand=True, pady=(8, 0))

        self.progress = ttk.Progressbar(
            self.main_area,
            mode="indeterminate",
            length=260,
            style="NoteForge.Horizontal.TProgressbar",
        )

        if self.quiz_questions:
            self.display_quiz_question()
        else:
            self._show_quiz_start_placeholder()

    def _show_quiz_start_placeholder(self):
        if not hasattr(self, "quiz_container") or not self.quiz_container.winfo_exists():
            return
        for widget in self.quiz_container.winfo_children():
            widget.destroy()
        panel = tk.Frame(
            self.quiz_container,
            bg=WHITE,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        panel.pack(fill="both", expand=True)
        tk.Label(
            panel,
            text="Your quiz deck will appear here",
            font=("Segoe UI", 16, "bold"),
            fg=TEXT,
            bg=WHITE,
        ).pack(pady=(65, 10))
        tk.Label(
            panel,
            text="Choose a PDF or PowerPoint file and generate MCQs to begin.",
            font=("Segoe UI", 10),
            fg=SECONDARY,
            bg=WHITE,
        ).pack()

    def start_quiz_generation(self):
        self._start_processing("quiz")

    def display_quiz_question(self):
        for widget in self.quiz_container.winfo_children():
            widget.destroy()
        self.quiz_option_buttons = []

        if not self.quiz_questions:
            self._show_quiz_start_placeholder()
            return

        question = self.quiz_questions[self.quiz_index]
        already_checked = self.quiz_index in self.quiz_checked
        saved_answer = self.quiz_answers.get(self.quiz_index, "")
        total = len(self.quiz_questions)
        answered = len(self.quiz_checked)

        card = tk.Frame(
            self.quiz_container,
            bg=WHITE,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        card.pack(fill="both", expand=True)
        tk.Frame(card, bg=ACCENT, height=4).pack(fill="x")

        tk.Label(
            card,
            text=f"QUESTION {self.quiz_index + 1} OF {total}    •    ANSWERED {answered}/{total}",
            font=("Segoe UI", 9, "bold"),
            fg=ACCENT,
            bg=WHITE,
        ).pack(anchor="w", padx=25, pady=(22, 9))

        # Progress bar across the quiz.
        progress_value = (answered / total) * 100 if total else 0
        question_progress = ttk.Progressbar(
            card,
            maximum=100,
            value=progress_value,
            style="NoteForge.Horizontal.TProgressbar",
        )
        question_progress.pack(fill="x", padx=25, pady=(0, 20))

        parts = question.get("question", "").split("\n\n", 1)
        prompt = parts[0]
        body = parts[1] if len(parts) > 1 else ""

        tk.Label(
            card,
            text=prompt,
            font=("Segoe UI", 14, "bold"),
            fg=TEXT,
            bg=WHITE,
            wraplength=850,
            justify="left",
        ).pack(anchor="w", padx=25, pady=(0, 8))
        if body:
            tk.Label(
                card,
                text=body,
                font=("Segoe UI", 11),
                fg=TEXT,
                bg=WHITE,
                wraplength=850,
                justify="left",
            ).pack(anchor="w", padx=25, pady=(0, 15))

        self.quiz_selected_var = tk.StringVar(value=saved_answer)
        options_area = tk.Frame(card, bg=WHITE)
        options_area.pack(fill="x", padx=25, pady=(0, 8))

        for option_index, option in enumerate(question.get("options", []), start=1):
            selected = option == saved_answer
            option_button = tk.Button(
                options_area,
                text=f"{'●' if selected else '○'}   {option_index}.   {option}",
                command=lambda value=option: self.select_quiz_option(value),
                font=("Segoe UI", 10),
                anchor="w",
                justify="left",
                wraplength=820,
                bg=CARD_TINT if selected else SOFT_TINT,
                fg=ACCENT if selected else TEXT,
                activebackground=CARD_TINT,
                activeforeground=ACCENT,
                relief="solid",
                bd=1,
                highlightthickness=1,
                highlightbackground=ACCENT if selected else BORDER,
                highlightcolor=ACCENT,
                padx=15,
                pady=12,
                cursor="hand2" if not already_checked else "arrow",
                state="disabled" if already_checked else "normal",
            )
            option_button.pack(fill="x", pady=5)
            self.quiz_option_buttons.append((option_button, option))

        self.quiz_feedback = tk.Label(
            card,
            text="",
            font=("Segoe UI", 10, "bold"),
            fg=SUCCESS,
            bg=WHITE,
            wraplength=850,
            justify="left",
        )
        self.quiz_feedback.pack(anchor="w", padx=25, pady=(10, 3))

        self.quiz_explanation = tk.Label(
            card,
            text="",
            font=("Segoe UI", 9),
            fg=SECONDARY,
            bg=WHITE,
            wraplength=850,
            justify="left",
        )
        self.quiz_explanation.pack(anchor="w", padx=25, pady=(0, 12))

        if already_checked:
            correct_answer = question["answer"]
            if saved_answer == correct_answer:
                self.quiz_feedback.config(text="Correct!", fg=SUCCESS)
            else:
                self.quiz_feedback.config(
                    text=f"Not quite. Correct answer: {correct_answer}",
                    fg=ERROR,
                )
            self.quiz_explanation.config(
                text="Explanation: " + question.get("explanation", "")
            )

        nav = tk.Frame(card, bg=WHITE)
        nav.pack(side="bottom", anchor="w", padx=25, pady=(0, 12))
        self._button(
            nav,
            "← Previous",
            self.previous_quiz_question,
        ).pack(side="left", padx=(0, 9), ipady=4)

        self.quiz_check_button = self._button(
            nav,
            "Answer Checked" if already_checked else "Check Answer",
            self.check_quiz_answer,
            primary=True,
        )
        self.quiz_check_button.pack(side="left", padx=(0, 9), ipady=4)
        if already_checked or self.quiz_review_mode:
            self.quiz_check_button.config(state="disabled")

        next_text = "View Results" if self.quiz_index == total - 1 else "Next Question →"
        self.quiz_next_button = self._button(
            nav,
            next_text,
            self.next_quiz_question,
        )
        self.quiz_next_button.pack(side="left", ipady=4)
        if not already_checked:
            self.quiz_next_button.config(state="disabled")

    def select_quiz_option(self, value: str):
        if self.quiz_index in self.quiz_checked or self.quiz_review_mode:
            return
        self.quiz_answers[self.quiz_index] = value
        self.display_quiz_question()

    def check_quiz_answer(self):
        if self.quiz_index in self.quiz_checked or self.quiz_review_mode:
            return
        selected = self.quiz_answers.get(self.quiz_index, "")
        if not selected:
            messagebox.showwarning("Select an answer", "Choose an option before checking your answer.")
            return

        self.quiz_checked.add(self.quiz_index)
        self.display_quiz_question()

    def previous_quiz_question(self):
        if self.quiz_index > 0:
            self.quiz_index -= 1
            self.display_quiz_question()

    def next_quiz_question(self):
        if self.quiz_index not in self.quiz_checked and not self.quiz_review_mode:
            return
        if self.quiz_index < len(self.quiz_questions) - 1:
            self.quiz_index += 1
            self.display_quiz_question()
        elif self.quiz_review_mode:
            self.quiz_review_mode = False
            self.display_quiz_results()
        else:
            self.display_quiz_results()

    def display_quiz_results(self):
        for widget in self.quiz_container.winfo_children():
            widget.destroy()

        total = len(self.quiz_questions)
        correct = sum(
            1
            for index, question in enumerate(self.quiz_questions)
            if self.quiz_answers.get(index) == question.get("answer")
        )
        incorrect = total - correct
        unanswered = total - len(self.quiz_checked)
        percentage = round((correct / total) * 100) if total else 0
        self.latest_quiz_score = {
            "correct": correct,
            "incorrect": incorrect,
            "unanswered": unanswered,
            "total": total,
            "percentage": percentage,
        }

        card = tk.Frame(
            self.quiz_container,
            bg=WHITE,
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        card.pack(fill="both", expand=True)
        tk.Frame(card, bg=ACCENT, height=4).pack(fill="x")
        tk.Label(
            card,
            text="QUIZ COMPLETED",
            font=("Segoe UI", 11, "bold"),
            fg=ACCENT,
            bg=WHITE,
        ).pack(pady=(45, 12))
        tk.Label(
            card,
            text=f"{correct} / {total}",
            font=("Segoe UI", 38, "bold"),
            fg=TEXT,
            bg=WHITE,
        ).pack(pady=4)
        tk.Label(
            card,
            text=f"Your score: {percentage}%",
            font=("Segoe UI", 16, "bold"),
            fg=ACCENT,
            bg=WHITE,
        ).pack(pady=(0, 12))
        tk.Label(
            card,
            text=f"Correct: {correct}     Incorrect: {incorrect}     Unanswered: {unanswered}",
            font=("Segoe UI", 10),
            fg=SECONDARY,
            bg=WHITE,
        ).pack(pady=(0, 20))
        self._button(
            card,
            "Review Answers",
            self.review_quiz_answers,
        ).pack(pady=5)
        self._button(
            card,
            "Generate Another Quiz",
            self.start_quiz_generation,
            primary=True,
        ).pack(pady=5)
        self._button(
            card,
            "Back to Study Cards",
            self.show_study_deck if self.summary_cards else self.show_upload_page,
        ).pack(pady=5)

    def review_quiz_answers(self):
        self.quiz_review_mode = True
        self.quiz_index = 0
        self.display_quiz_question()

    # ----------------------------- PROGRESS PAGE -----------------------------

    def show_progress_page(self):
        if self.is_processing:
            return
        self.current_page = "progress"
        self._set_active_nav("progress")
        self._clear_main()
        self._header(
            "Learning Progress",
            "See what you have studied, what you have mastered, and how you performed in your latest quiz.",
        )

        total_topics = len(self.summary_cards)
        understood = len(self.understood_topics)
        score = self.latest_quiz_score
        score_value = f"{score['percentage']}%" if score else "—"
        score_caption = f"{score['correct']} of {score['total']} correct" if score else "No quiz completed yet"

        stats = tk.Frame(self.main_area, bg=BG)
        stats.pack(fill="x", pady=(2, 15))
        tiles = [
            ("STUDY TOPICS", str(total_topics), "Generated from your source", "▤"),
            ("UNDERSTOOD", str(understood), "Topics marked by you", "✓"),
            ("LATEST QUIZ", score_value, score_caption, "▥"),
        ]
        for index, (heading, value, caption, glyph) in enumerate(tiles):
            tile = tk.Frame(stats, bg=WHITE, highlightbackground=BORDER, highlightthickness=1)
            tile.grid(row=0, column=index, sticky="nsew", padx=(0 if index == 0 else 7, 0 if index == 2 else 7))
            tile.grid_columnconfigure(1, weight=1)
            tk.Label(tile, text=glyph, font=("Segoe UI Symbol", 19, "bold"), fg=ACCENT, bg=ACCENT_SOFT, width=3, pady=8).grid(row=0, column=0, rowspan=2, padx=13, pady=14, sticky="n")
            tk.Label(tile, text=heading, font=("Segoe UI", 8, "bold"), fg=SECONDARY, bg=WHITE).grid(row=0, column=1, sticky="w", pady=(14, 1))
            tk.Label(tile, text=value, font=("Segoe UI", 23, "bold"), fg=TEXT, bg=WHITE).grid(row=1, column=1, sticky="w")
            tk.Label(tile, text=caption, font=("Segoe UI", 8), fg=SECONDARY, bg=WHITE).grid(row=2, column=1, sticky="w", pady=(0, 14))
        for index in range(3):
            stats.grid_columnconfigure(index, weight=1, uniform="stats")

        panel = tk.Frame(self.main_area, bg=WHITE, highlightbackground=BORDER, highlightthickness=1)
        panel.pack(fill="x", pady=(0, 14))
        tk.Frame(panel, bg=ACCENT, height=4).pack(fill="x")
        tk.Label(panel, text="Study deck completion", font=("Segoe UI", 14, "bold"), fg=TEXT, bg=WHITE).pack(anchor="w", padx=22, pady=(18, 4))
        if total_topics:
            completion = round((understood / total_topics) * 100)
            progress_text = f"{understood} of {total_topics} topics understood  •  {completion}% complete"
        else:
            completion = 0
            progress_text = "Generate a study deck to start tracking completed topics."
        tk.Label(panel, text=progress_text, font=("Segoe UI", 10), fg=SECONDARY, bg=WHITE).pack(anchor="w", padx=22, pady=(0, 12))
        bar = ttk.Progressbar(panel, maximum=100, value=completion, style="NoteForge.Horizontal.TProgressbar")
        bar.pack(fill="x", padx=22, pady=(0, 18))

        note = tk.Frame(self.main_area, bg=SOFT_TINT, highlightbackground=ACCENT_LINE, highlightthickness=1)
        note.pack(fill="x", pady=(0, 12))
        tk.Label(note, text="YOUR NEXT STEP", font=("Segoe UI", 8, "bold"), fg=ACCENT, bg=SOFT_TINT).pack(anchor="w", padx=16, pady=(12, 4))
        if not total_topics:
            next_step = "Upload a lecture PDF or PPTX and generate your first study deck."
        elif understood < total_topics:
            next_step = "Continue through your study cards and mark each topic only when you can explain it without looking."
        elif not score:
            next_step = "Your study deck is complete. Open Quiz Mode and test your recall."
        elif score["percentage"] < 70:
            next_step = "Review the questions you missed, revisit those topics, then try another quiz."
        else:
            next_step = "Good progress. Revisit quick-revision cards later to strengthen long-term recall."
        tk.Label(note, text=next_step, font=("Segoe UI", 10), fg=TEXT, bg=SOFT_TINT, wraplength=850, justify="left").pack(anchor="w", padx=16, pady=(0, 13))

        self._button(self.main_area, "← Back to Upload", self.show_upload_page).pack(anchor="w", pady=4)

    # ----------------------------- BACKEND -----------------------------

    def _process_document(self, document_path: Path, task_type: str):
        try:
            raw_pages = extract_document_pages(document_path)
            cleaned_pages = [clean_document_text(page) for page in raw_pages]
            if not any(page.strip() for page in cleaned_pages):
                raise ValueError(
                    "No selectable text was found. This file may be scanned or image-only."
                )

            if task_type == "summary":
                result = generate_summaries(
                    cleaned_pages,
                    detailed_count=250,
                    revision_count=200,
                    max_points_per_card=6,
                )
                if not result.get("detailed"):
                    raise ValueError(
                        "NoteForge could not identify readable topics in this file. Try a text-based PDF or PPTX."
                    )
            else:
                result = create_quiz(cleaned_pages, num_questions=10)
                if not result:
                    raise ValueError(
                        "This file did not contain enough clear, source-supported concept definitions to build a reliable quiz. NoteForge will not invent questions just to fill the quiz."
                    )

            self.result_queue.put((task_type, "success", (document_path, result)))
        except Exception as error:
            self.result_queue.put((task_type, "error", str(error)))

    def _poll_result(self):
        try:
            task_type, status, data = self.result_queue.get_nowait()
        except queue.Empty:
            self.root.after(120, self._poll_result)
            return

        self.is_processing = False
        if self.processing_after_id is not None:
            try:
                self.root.after_cancel(self.processing_after_id)
            except tk.TclError:
                pass
            self.processing_after_id = None

        if self.current_page == "processing" and hasattr(self, "processing_progress"):
            self.processing_progress.stop()

        if status == "error":
            self.show_upload_page() if task_type == "summary" else self.show_quiz_page()
            messagebox.showerror("Processing error", data)
            return

        document_path, result = data
        if task_type == "summary":
            self.summary_result = result
            self.summary_cards = result.get("detailed", [])
            self.revision_cards = result.get("quick_revision", [])
            self.summary_index = 0
            self.revision_index = 0
            self.revision_revealed = False
            self.understood_topics.clear()
            self.show_study_deck()
        else:
            self.quiz_questions = result
            self.quiz_index = 0
            self.quiz_answers = {}
            self.quiz_checked = set()
            self.quiz_review_mode = False
            self.show_quiz_page()
            self.quiz_status.config(
                text=f"Generated {len(result)} questions from {document_path.name}.",
                fg=SUCCESS,
            )

    def on_close(self):
        if self.processing_after_id is not None:
            try:
                self.root.after_cancel(self.processing_after_id)
            except tk.TclError:
                pass
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    root.title("NoteForge AI")
    apply_app_icon(root)
    root.withdraw()

    def launch_main_window():
        app = NoteForgeApp(root)
        root.protocol("WM_DELETE_WINDOW", app.on_close)
        root.deiconify()

    splash = NoteForgeSplash(root, launch_main_window)
    root.mainloop()
