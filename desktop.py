from __future__ import annotations

import os
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import pystray
from PIL import Image, ImageDraw, ImageTk

from app import build_services
from config import Settings, update_runtime_env
from core.media_probe import FFprobe
from core.project_service import ProjectService
from core.worker import WorkerState
from db import Database


STATUS_VI = {
    "queued": "Đang chờ", "processing": "Đang xử lý", "paused": "Tạm dừng",
    "completed": "Hoàn thành", "completed_with_warnings": "Xong có cảnh báo",
    "retry_wait": "Chờ thử lại", "failed": "Thất bại", "cancelled": "Đã hủy",
}
STEP_VI = {
    "probe": "Kiểm tra video", "extract_audio": "Trích âm thanh",
    "transcribe": "Nhận dạng lời nói", "translate": "Dịch",
    "build_subtitles": "Tạo phụ đề", "plan_segments": "Lập đoạn cắt",
    "cut": "Cắt video", "render": "Chèn phụ đề", "finalize": "Hoàn tất",
}


class VideoProcessorDesktop(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Video Processor")
        self.geometry("1120x720")
        self.minsize(920, 600)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._stop_event = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._services = None
        self._tray_icon: pystray.Icon | None = None
        self._is_exiting = False
        self._build_style()
        self._build_ui()
        self._start_tray_icon()
        self._load_settings()
        self._initialize_services()
        self.after(700, self._refresh_dashboard)

    def _build_style(self) -> None:
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Title.TLabel", font=("Segoe UI", 18, "bold"))
        style.configure("Stat.TLabel", font=("Segoe UI", 11, "bold"), padding=8)
        style.configure("Treeview", rowheight=28, font=("Segoe UI", 9))
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))

    def _build_ui(self) -> None:
        header = ttk.Frame(self, padding=(18, 14))
        header.pack(fill="x")
        ttk.Label(header, text="Video Processor", style="Title.TLabel").pack(side="left")
        self.status_text = tk.StringVar(value="Sẵn sàng")
        ttk.Label(header, textvariable=self.status_text).pack(side="right")

        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        self.dashboard = ttk.Frame(self.tabs, padding=12)
        self.configuration = ttk.Frame(self.tabs, padding=18)
        self.tabs.add(self.dashboard, text="Tổng quan")
        self.tabs.add(self.configuration, text="Cấu hình")
        self._build_dashboard()
        self._build_configuration()

    def _build_dashboard(self) -> None:
        stats = ttk.Frame(self.dashboard)
        stats.pack(fill="x", pady=(0, 10))
        self.stat_vars = {key: tk.StringVar(value=f"{label}: 0") for key, label in (
            ("queued", "Đang chờ"), ("processing", "Đang chạy"),
            ("completed", "Hoàn thành"), ("failed", "Có lỗi"),
        )}
        for variable in self.stat_vars.values():
            ttk.Label(stats, textvariable=variable, style="Stat.TLabel").pack(side="left", padx=(0, 12))

        actions = ttk.Frame(self.dashboard)
        actions.pack(fill="x", pady=(0, 10))
        self.start_button = ttk.Button(actions, text="▶ Bắt đầu tự động", command=self._start_worker)
        self.start_button.pack(side="left", padx=(0, 6))
        ttk.Button(actions, text="■ Dừng sau bước hiện tại", command=self._stop_worker).pack(side="left", padx=6)
        ttk.Button(actions, text="Thêm video", command=self._add_video).pack(side="left", padx=6)
        ttk.Button(actions, text="Thử lại", command=self._retry_selected).pack(side="left", padx=6)
        ttk.Button(actions, text="Tạm dừng", command=self._pause_selected).pack(side="left", padx=6)
        ttk.Button(actions, text="Tiếp tục", command=self._resume_selected).pack(side="left", padx=6)
        ttk.Button(actions, text="Mở thư mục", command=self._open_output).pack(side="right")

        columns = ("id", "title", "status", "step", "progress", "language", "created")
        self.tree = ttk.Treeview(self.dashboard, columns=columns, show="headings", selectmode="browse")
        headings = {
            "id": "ID", "title": "Video", "status": "Trạng thái", "step": "Công đoạn",
            "progress": "Tiến độ", "language": "Ngôn ngữ", "created": "Thời điểm",
        }
        widths = {"id": 50, "title": 300, "status": 115, "step": 145, "progress": 80, "language": 90, "created": 145}
        for key in columns:
            self.tree.heading(key, text=headings[key])
            self.tree.column(key, width=widths[key], anchor="center" if key != "title" else "w")
        scroll = ttk.Scrollbar(self.dashboard, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._show_error)
        self.error_text = tk.StringVar(value="")
        ttk.Label(self.dashboard, textvariable=self.error_text, foreground="#a51d1d", wraplength=1040).pack(
            fill="x", pady=(8, 0)
        )

    def _build_configuration(self) -> None:
        self.input_var = tk.StringVar()
        self.output_var = tk.StringVar()
        self.auto_var = tk.BooleanVar(value=True)
        self.split_var = tk.BooleanVar(value=True)
        self.seconds_var = tk.IntVar(value=30)
        self.process_subtitles_var = tk.BooleanVar(value=True)
        self.translate_var = tk.BooleanVar(value=False)
        self.target_var = tk.StringVar(value="vi")
        self.subtitle_var = tk.StringVar(value="both")
        self.model_var = tk.StringVar(value="small")

        form = ttk.Frame(self.configuration)
        form.pack(fill="x")
        self._path_row(form, 0, "Thư mục video nguồn", self.input_var, self._choose_input)
        self._path_row(form, 1, "Thư mục thành phẩm", self.output_var, self._choose_output)
        ttk.Checkbutton(form, text="Tự động xử lý video mới", variable=self.auto_var).grid(
            row=2, column=1, sticky="w", pady=8
        )
        ttk.Checkbutton(form, text="Cắt video thành các đoạn nhỏ", variable=self.split_var).grid(
            row=3, column=1, sticky="w", pady=8
        )
        ttk.Label(form, text="Thời lượng mỗi đoạn (giây)").grid(row=4, column=0, sticky="w", pady=8)
        ttk.Spinbox(form, from_=5, to=3600, textvariable=self.seconds_var, width=12).grid(
            row=4, column=1, sticky="w", pady=8
        )
        ttk.Checkbutton(form, text="Xử lý lời nói và phụ đề", variable=self.process_subtitles_var).grid(
            row=5, column=1, sticky="w", pady=8
        )
        ttk.Checkbutton(form, text="Dịch phụ đề", variable=self.translate_var).grid(
            row=6, column=1, sticky="w", pady=8
        )
        ttk.Label(form, text="Ngôn ngữ đích").grid(row=7, column=0, sticky="w", pady=8)
        ttk.Combobox(
            form, textvariable=self.target_var, state="readonly", width=18,
            values=("vi", "en", "zh", "ja", "ko", "es", "fr", "de", "th", "id"),
        ).grid(row=7, column=1, sticky="w", pady=8)
        ttk.Label(form, text="Chế độ phụ đề").grid(row=8, column=0, sticky="w", pady=8)
        ttk.Combobox(
            form, textvariable=self.subtitle_var, state="readonly", width=18,
            values=("sidecar", "burn_in", "both"),
        ).grid(row=8, column=1, sticky="w", pady=8)
        ttk.Label(form, text="Model Whisper").grid(row=9, column=0, sticky="w", pady=8)
        ttk.Combobox(
            form, textvariable=self.model_var, state="readonly", width=18,
            values=("tiny", "base", "small", "medium", "large-v3"),
        ).grid(row=9, column=1, sticky="w", pady=8)
        ttk.Button(form, text="Lưu cấu hình", command=self._save_settings).grid(
            row=10, column=1, sticky="w", pady=(20, 0)
        )
        ttk.Label(
            form,
            text="CPU mặc định dùng int8. Cấu hình được lưu tại %LOCALAPPDATA%\\VideoProcessor\\.env.",
            foreground="#555",
        ).grid(row=11, column=0, columnspan=3, sticky="w", pady=(18, 0))
        form.columnconfigure(1, weight=1)

    @staticmethod
    def _path_row(parent, row, label, variable, command) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=8, padx=(0, 16))
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", pady=8)
        ttk.Button(parent, text="Chọn…", command=command).grid(row=row, column=2, padx=(8, 0), pady=8)

    def _load_settings(self) -> None:
        settings = Settings.load()
        self.input_var.set(";".join(str(path) for path in settings.input_dirs))
        self.output_var.set(str(settings.output_dir))
        self.auto_var.set(settings.auto_process)
        self.split_var.set(settings.split_enabled)
        self.seconds_var.set(settings.segment_target_seconds)
        self.process_subtitles_var.set(settings.subtitle_enabled)
        self.translate_var.set(settings.translate_enabled)
        self.target_var.set(settings.target_language)
        self.subtitle_var.set(settings.subtitle_mode)
        self.model_var.set(settings.whisper_model)

    def _save_settings(self) -> None:
        if self._worker_thread and self._worker_thread.is_alive():
            messagebox.showwarning("Đang xử lý", "Hãy dừng worker trước khi lưu cấu hình.")
            return
        if not self.input_var.get().strip() or not self.output_var.get().strip():
            messagebox.showerror("Thiếu thông tin", "Vui lòng chọn thư mục nguồn và thành phẩm.")
            return
        try:
            seconds = max(1, int(self.seconds_var.get()))
        except (ValueError, tk.TclError):
            messagebox.showerror("Không hợp lệ", "Thời lượng phải là số nguyên dương.")
            return
        update_runtime_env({
            "INPUT_DIRS": self.input_var.get().strip(),
            "OUTPUT_DIR": self.output_var.get().strip(),
            "AUTO_PROCESS_NEW_FILES": str(self.auto_var.get()).lower(),
            "SPLIT_ENABLED": str(self.split_var.get()).lower(),
            "SEGMENT_TARGET_SECONDS": str(seconds),
            "SUBTITLE_ENABLED": str(self.process_subtitles_var.get()).lower(),
            "TRANSLATE_ENABLED": str(
                self.translate_var.get() and self.process_subtitles_var.get()
            ).lower(),
            "TARGET_LANGUAGE": self.target_var.get(),
            "SUBTITLE_MODE": self.subtitle_var.get(),
            "WHISPER_MODEL": self.model_var.get(),
            "WHISPER_DEVICE": "cpu", "WHISPER_COMPUTE_TYPE": "int8",
        })
        self._initialize_services()
        self.status_text.set("Đã lưu cấu hình")
        messagebox.showinfo("Thành công", "Đã lưu cấu hình.")

    def _initialize_services(self) -> None:
        try:
            self._services = build_services()
            self.status_text.set("Sẵn sàng")
        except Exception as exc:
            self._services = None
            self.status_text.set(f"Lỗi khởi tạo: {exc}")

    def _start_worker(self) -> None:
        if self._worker_thread and self._worker_thread.is_alive():
            return
        if not self._services:
            self._initialize_services()
        if not self._services or not self._services[0].input_dirs:
            self.tabs.select(self.configuration)
            messagebox.showwarning("Chưa cấu hình", "Vui lòng chọn thư mục video nguồn.")
            return
        self._stop_event.clear()
        self._worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker_thread.start()
        self.status_text.set("Đang chạy tự động")

    def _stop_worker(self) -> None:
        self._stop_event.set()
        self.status_text.set("Sẽ dừng sau bước hiện tại")

    def _worker_loop(self) -> None:
        settings, scanner, phase2, phase3 = self._services
        while not self._stop_event.is_set():
            try:
                scanner.scan_once()
                processed = phase2.process_next()
                executor = phase2
                if not processed:
                    processed = phase3.process_next()
                    executor = phase3
                if executor.last_error:
                    self.after(0, self.status_text.set, f"Có lỗi: {executor.last_error}")
                if processed:
                    continue
            except Exception as exc:
                self.after(0, self.status_text.set, f"Có lỗi: {exc}")
            self._stop_event.wait(settings.scan_interval_seconds)
        self.after(0, self.status_text.set, "Đã dừng")

    def _refresh_dashboard(self) -> None:
        try:
            settings = Settings.load()
            database = Database(settings.database_path)
            database.migrate()
            with database.connect() as connection:
                projects = connection.execute(
                    "SELECT * FROM processing_projects ORDER BY created_at DESC,id DESC"
                ).fetchall()
            selected = self._selected_id()
            self.tree.delete(*self.tree.get_children())
            counts = {key: 0 for key in self.stat_vars}
            for row in projects:
                if row["status"] in counts:
                    counts[row["status"]] += 1
                self.tree.insert("", "end", iid=str(row["id"]), values=(
                    row["id"], row["title"] or Path(row["source_path"]).name,
                    STATUS_VI.get(row["status"], row["status"]),
                    STEP_VI.get(row["current_step"], row["current_step"] or ""),
                    f"{float(row['progress_percent']):.0f}%", row["source_language"] or "auto",
                    row["created_at"],
                ), tags=(row["error_message"] or "", row["output_dir"] or ""))
            labels = {"queued": "Đang chờ", "processing": "Đang chạy", "completed": "Hoàn thành", "failed": "Có lỗi"}
            for key, variable in self.stat_vars.items():
                variable.set(f"{labels[key]}: {counts[key]}")
            if selected and self.tree.exists(str(selected)):
                self.tree.selection_set(str(selected))
        except Exception as exc:
            self.status_text.set(f"Không đọc được dữ liệu: {exc}")
        self.after(1500, self._refresh_dashboard)

    def _selected_id(self) -> int | None:
        selection = self.tree.selection() if hasattr(self, "tree") else ()
        return int(selection[0]) if selection else None

    def _selected_row(self):
        project_id = self._selected_id()
        if project_id is None:
            messagebox.showinfo("Chọn video", "Vui lòng chọn một video trong danh sách.")
            return None
        database = Database(Settings.load().database_path)
        with database.connect() as connection:
            return connection.execute("SELECT * FROM processing_projects WHERE id=?", (project_id,)).fetchone()

    def _retry_selected(self) -> None:
        row = self._selected_row()
        if row:
            WorkerState(Database(Settings.load().database_path)).retry(row["id"])

    def _pause_selected(self) -> None:
        row = self._selected_row()
        if row:
            WorkerState(Database(Settings.load().database_path)).pause(row["id"])

    def _resume_selected(self) -> None:
        row = self._selected_row()
        if row:
            WorkerState(Database(Settings.load().database_path)).resume(row["id"])

    def _open_output(self) -> None:
        row = self._selected_row()
        path = Path(row["output_dir"]) if row else Settings.load().output_dir
        path.mkdir(parents=True, exist_ok=True)
        os.startfile(path)

    def _show_error(self, _event=None) -> None:
        row = self._selected_row()
        self.error_text.set(row["error_message"] or "" if row else "")

    def _add_video(self) -> None:
        filename = filedialog.askopenfilename(
            title="Chọn video", filetypes=(("Video", "*.mp4 *.mkv *.webm *.mov"), ("Tất cả", "*.*")),
        )
        if not filename:
            return
        try:
            settings = Settings.load()
            database = Database(settings.database_path)
            database.migrate()
            metadata = FFprobe(settings.ffprobe_path).probe(Path(filename))
            result = ProjectService(database, settings).create_from_file(Path(filename), metadata)
            self.status_text.set("Đã thêm video" if result.created else "Video đã tồn tại")
        except Exception as exc:
            messagebox.showerror("Không thể thêm video", str(exc))

    def _choose_input(self) -> None:
        path = filedialog.askdirectory(title="Chọn thư mục video nguồn")
        if path:
            self.input_var.set(path)

    def _choose_output(self) -> None:
        path = filedialog.askdirectory(title="Chọn thư mục thành phẩm")
        if path:
            self.output_var.set(path)

    @staticmethod
    def _create_tray_image() -> Image.Image:
        image = Image.new("RGBA", (64, 64), "#1769aa")
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((3, 3, 61, 61), radius=13, fill="#1769aa")
        draw.polygon(((24, 17), (24, 47), (48, 32)), fill="white")
        draw.rectangle((13, 17, 18, 47), fill="#8fd3ff")
        return image

    def _start_tray_icon(self) -> None:
        image = self._create_tray_image()
        self._window_icon = ImageTk.PhotoImage(image)
        self.iconphoto(True, self._window_icon)
        menu = pystray.Menu(
            pystray.MenuItem("Mở ứng dụng", self._tray_show, default=True),
            pystray.MenuItem("Thoát hoàn toàn", self._tray_exit),
        )
        self._tray_icon = pystray.Icon("video_processor", image, "Video Processor", menu)
        self._tray_icon.run_detached()

    def _tray_show(self, icon=None, item=None) -> None:
        self.after(0, self._show_window)

    def _show_window(self) -> None:
        self.deiconify()
        self.state("normal")
        self.lift()
        self.focus_force()

    def _tray_exit(self, icon=None, item=None) -> None:
        self.after(0, self._exit_application)

    def _exit_application(self) -> None:
        if self._is_exiting:
            return
        self._is_exiting = True
        self._stop_event.set()
        if self._tray_icon is not None:
            self._tray_icon.stop()
            self._tray_icon = None
        self.destroy()

    def _close(self) -> None:
        if self._is_exiting:
            return
        self.withdraw()
        if self._tray_icon is not None:
            try:
                self._tray_icon.notify(
                    "Video Processor vẫn đang chạy. Chọn “Thoát hoàn toàn” ở icon khay hệ thống để dừng.",
                    "Đang chạy nền",
                )
            except Exception:
                pass


def main() -> None:
    VideoProcessorDesktop().mainloop()


if __name__ == "__main__":
    main()
