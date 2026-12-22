from __future__ import annotations

import json
import os
import queue
import threading
import time
from dataclasses import dataclass
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import urlparse

PROJECT_DIR = Path(__file__).resolve().parent
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(PROJECT_DIR / ".playwright-browsers")

from playwright.sync_api import Download, Locator, Page, sync_playwright


DOWNLOAD_BUTTON_SELECTOR = ".btn.btn-default.dlButton.addDownloadedBook"
DOWNLOAD_LIMIT_SELECTOR = "section.download-limits-error"
MAX_ATTEMPTS = 3
DOWNLOAD_TIMEOUT_SECONDS = 60
PROGRESS_VERSION = 1
QUEUE_STATUSES = {
    "pending": "Pendente",
    "downloading": "Em progresso",
    "success": "Sucesso",
    "failed": "Falha",
    "limit_reached": "Limite atingido",
    "interrupted": "Interrompido",
}
QUEUE_STATUS_MARKERS = {
    "pending": "⚪",
    "downloading": "🔵",
    "success": "🟢",
    "failed": "🔴",
    "limit_reached": "⚫",
    "interrupted": "🟠",
}


@dataclass
class QueueItem:
    url: str
    status: str = "pending"


def parse_links(text: str) -> list[str]:
    links = [line.strip() for line in text.splitlines() if line.strip()]
    if not links:
        raise ValueError("Informe pelo menos um link.")
    for link in links:
        if urlparse(link).scheme not in {"http", "https"} or not urlparse(link).netloc:
            raise ValueError(f"Link inválido: {link}")
    return links


def wait_for_download_result(page: Page) -> bool:
    page.wait_for_function(
        """([limitSelector, buttonSelector]) => {
            if (document.querySelector(limitSelector) !== null) {
                return true;
            }
            return Array.from(document.querySelectorAll(buttonSelector)).some(
                button => button.getClientRects().length > 0
            );
        }""",
        arg=[DOWNLOAD_LIMIT_SELECTOR, DOWNLOAD_BUTTON_SELECTOR],
        timeout=30_000,
    )
    return page.locator(DOWNLOAD_LIMIT_SELECTOR).count() > 0


def click_and_wait_for_download_or_limit(
    page: Page,
    button: Locator,
    stop_event: threading.Event,
) -> tuple[Download | None, bool]:
    downloads: list[Download] = []

    def capture_download(download: Download) -> None:
        downloads.append(download)

    page.on("download", capture_download)
    try:
        button.click()
        deadline = time.monotonic() + DOWNLOAD_TIMEOUT_SECONDS
        while not downloads and not stop_event.is_set():
            if page.locator(DOWNLOAD_LIMIT_SELECTOR).count() > 0:
                return None, True
            if time.monotonic() >= deadline:
                raise TimeoutError("Tempo esgotado aguardando o download.")
            page.wait_for_timeout(100)
        if downloads:
            return downloads[0], False
        return None, False
    finally:
        page.remove_listener("download", capture_download)


def parse_progress(data: object) -> tuple[list[QueueItem], str]:
    if not isinstance(data, dict) or data.get("version") != PROGRESS_VERSION:
        raise ValueError("Arquivo de progresso inválido ou não suportado.")

    raw_items = data.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("O arquivo de progresso não contém uma fila válida.")

    items: list[QueueItem] = []
    for raw_item in raw_items:
        if not isinstance(raw_item, dict):
            raise ValueError("O arquivo de progresso contém um item inválido.")
        url = raw_item.get("url")
        status = raw_item.get("status")
        if not isinstance(url, str) or not isinstance(status, str):
            raise ValueError("O arquivo de progresso contém um item inválido.")
        if status not in QUEUE_STATUSES:
            raise ValueError(f"Status inválido no arquivo de progresso: {status}")
        normalized_url = parse_links(url)
        if len(normalized_url) != 1:
            raise ValueError("O arquivo de progresso contém uma URL inválida.")
        if status == "downloading":
            status = "interrupted"
        items.append(QueueItem(normalized_url[0], status))

    download_dir = data.get("download_dir")
    if not isinstance(download_dir, str) or not download_dir.strip():
        raise ValueError("O arquivo de progresso não contém uma pasta de destino válida.")
    return items, download_dir


class BookDownloaderApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Zlib Book Downloader")
        self.app_icon = tk.PhotoImage(file=str(PROJECT_DIR / "assets" / "zlib.png"))
        self.root.iconphoto(True, self.app_icon)
        self.root.minsize(760, 620)

        self.messages: queue.Queue[tuple[str, object]] = queue.Queue()
        self.stop_event = threading.Event()
        self.wait_for_login: threading.Event | None = None
        self.is_running = False
        self.queue_items: list[QueueItem] = []

        default_download_dir = Path.home() / "Downloads" / "BookDownloader"
        self.download_dir = tk.StringVar(value=str(default_download_dir))

        container = ttk.Frame(root, padding=16)
        container.pack(fill="both", expand=True)

        ttk.Label(
            container, text="Zlib Book Downloader", font=("Segoe UI", 18, "bold")
        ).pack(anchor="w")
        ttk.Label(
            container,
            text=(
                "Esta ferramenta serve para baixar livros do Zlib. Cole quantos "
                "links quiser, um por linha. Os downloads são feitos sequencialmente."
            ),
            wraplength=720,
            justify="left",
        ).pack(anchor="w", pady=(8, 12))

        ttk.Label(container, text="Links dos livros:").pack(anchor="w")
        self.links_text = tk.Text(container, height=9, wrap="word")
        self.links_text.pack(fill="x", expand=False, pady=(4, 10))

        directory_row = ttk.Frame(container)
        directory_row.pack(fill="x", pady=(0, 10))
        ttk.Label(directory_row, text="Salvar em:").pack(side="left")
        ttk.Entry(directory_row, textvariable=self.download_dir).pack(
            side="left", fill="x", expand=True, padx=8
        )
        self.browse_button = ttk.Button(
            directory_row, text="Escolher...", command=self.choose_directory
        )
        self.browse_button.pack(side="right")

        actions = ttk.Frame(container)
        actions.pack(fill="x", pady=(0, 10))
        self.start_button = ttk.Button(
            actions, text="Iniciar downloads", command=self.start_downloads
        )
        self.start_button.pack(side="left")
        self.save_progress_button = ttk.Button(
            actions, text="Salvar progresso", command=self.save_progress
        )
        self.save_progress_button.pack(side="left", padx=(8, 0))
        self.continue_button = ttk.Button(
            actions, text="Continuar", command=self.continue_progress
        )
        self.continue_button.pack(side="left", padx=(8, 0))

        ttk.Label(
            container, text="Fila de downloads", font=("Segoe UI", 11, "bold")
        ).pack(anchor="w", pady=(4, 8))
        queue_frame = ttk.Frame(container)
        queue_frame.pack(fill="both", expand=True)

        style = ttk.Style(self.root)
        style.configure(
            "Downloads.Treeview",
            background="#ffffff",
            fieldbackground="#ffffff",
            foreground="#1f2937",
            rowheight=36,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Downloads.Treeview.Heading",
            background="#f3f6fa",
            foreground="#526174",
            font=("Segoe UI", 9, "bold"),
            padding=(10, 9),
            relief="flat",
        )
        style.map(
            "Downloads.Treeview",
            background=[("selected", "#e7efff")],
            foreground=[("selected", "#1d4ed8")],
        )

        self.queue_table = ttk.Treeview(
            queue_frame,
            columns=("status", "url"),
            show="headings",
            selectmode="browse",
            style="Downloads.Treeview",
        )
        self.queue_table.heading("status", text="STATUS", anchor="w")
        self.queue_table.heading("url", text="LINK DO LIVRO", anchor="w")
        self.queue_table.column("status", width=190, minwidth=170, stretch=False)
        self.queue_table.column("url", width=620, minwidth=280, stretch=True)

        queue_scrollbar = ttk.Scrollbar(
            queue_frame, orient="vertical", command=self.queue_table.yview
        )
        queue_x_scrollbar = ttk.Scrollbar(
            queue_frame, orient="horizontal", command=self.queue_table.xview
        )
        self.queue_table.configure(
            yscrollcommand=queue_scrollbar.set,
            xscrollcommand=queue_x_scrollbar.set,
        )
        self.queue_table.grid(row=0, column=0, sticky="nsew")
        queue_scrollbar.grid(row=0, column=1, sticky="ns")
        queue_x_scrollbar.grid(row=1, column=0, sticky="ew")
        queue_frame.rowconfigure(0, weight=1)
        queue_frame.columnconfigure(0, weight=1)

        self.queue_table.tag_configure("status-pending", background="#f8fafc")
        self.queue_table.tag_configure("status-downloading", background="#eff6ff")
        self.queue_table.tag_configure("status-success", background="#f0fdf4")
        self.queue_table.tag_configure("status-failed", background="#fef2f2")
        self.queue_table.tag_configure("status-limit_reached", background="#f3f4f6")
        self.queue_table.tag_configure("status-interrupted", background="#fff7ed")

        self.status = tk.StringVar(value="Pronto.")
        ttk.Label(container, textvariable=self.status, wraplength=720).pack(
            anchor="w", pady=(8, 0)
        )

        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(100, self.process_messages)

    def choose_directory(self) -> None:
        selected = filedialog.askdirectory(
            initialdir=self.download_dir.get(), title="Escolha a pasta para os downloads"
        )
        if selected:
            self.download_dir.set(selected)

    def start_downloads(self) -> None:
        if self.is_running:
            return
        try:
            links = parse_links(self.links_text.get("1.0", "end"))
        except ValueError as exc:
            messagebox.showerror("Não foi possível iniciar", str(exc))
            return

        self.queue_items = [QueueItem(link) for link in links]
        self.refresh_queue()
        self.start_queue()

    def start_queue(self) -> None:
        if self.is_running:
            return
        pending = [
            (index, item.url)
            for index, item in enumerate(self.queue_items)
            if item.status != "success"
        ]
        if not pending:
            self.status.set("A fila já foi concluída.")
            return
        try:
            destination = Path(self.download_dir.get()).expanduser()
            destination.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            messagebox.showerror("Não foi possível iniciar", str(exc))
            return

        for index, _ in pending:
            self.set_item_status(index, "pending")
        self.stop_event.clear()
        self.is_running = True
        self.start_button.configure(state="disabled")
        self.browse_button.configure(state="disabled")
        self.continue_button.configure(state="disabled")
        self.status.set("Abrindo navegador...")
        threading.Thread(
            target=self.download_queue,
            args=(pending, len(self.queue_items), destination),
            daemon=True,
        ).start()

    def save_progress(self) -> None:
        if not self.queue_items:
            messagebox.showinfo("Salvar progresso", "Ainda não há uma fila para salvar.")
            return
        selected = filedialog.asksaveasfilename(
            title="Salvar progresso",
            defaultextension=".json",
            filetypes=[("Arquivo de progresso", "*.json"), ("Todos os arquivos", "*.*")],
            initialfile="book_downloader_progress.json",
        )
        if not selected:
            return
        data = {
            "version": PROGRESS_VERSION,
            "download_dir": self.download_dir.get(),
            "items": [
                {"url": item.url, "status": item.status} for item in self.queue_items
            ],
        }
        try:
            Path(selected).write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError as exc:
            messagebox.showerror("Não foi possível salvar", str(exc))
            return
        self.status.set(f"Progresso salvo em {selected}")

    def continue_progress(self) -> None:
        if self.is_running:
            return
        selected = filedialog.askopenfilename(
            title="Abrir progresso salvo",
            filetypes=[("Arquivo de progresso", "*.json"), ("Todos os arquivos", "*.*")],
        )
        if not selected:
            return
        try:
            data = json.loads(Path(selected).read_text(encoding="utf-8"))
            items, download_dir = parse_progress(data)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            messagebox.showerror("Não foi possível restaurar o progresso", str(exc))
            return

        self.queue_items = items
        self.download_dir.set(download_dir)
        self.links_text.delete("1.0", "end")
        self.links_text.insert("1.0", "\n".join(item.url for item in items))
        self.refresh_queue()
        self.start_queue()

    def refresh_queue(self) -> None:
        for item_id in self.queue_table.get_children():
            self.queue_table.delete(item_id)
        for index, item in enumerate(self.queue_items):
            self.queue_table.insert(
                "",
                "end",
                iid=f"queue-{index}",
                values=(
                    f"{QUEUE_STATUS_MARKERS[item.status]}  {QUEUE_STATUSES[item.status]}",
                    item.url,
                ),
                tags=(f"status-{item.status}",),
            )

    def set_item_status(self, index: int, status: str) -> None:
        self.queue_items[index].status = status
        self.queue_table.item(
            f"queue-{index}",
            values=(
                f"{QUEUE_STATUS_MARKERS[status]}  {QUEUE_STATUSES[status]}",
                self.queue_items[index].url,
            ),
            tags=(f"status-{status}",),
        )

    def download_queue(
        self,
        pending: list[tuple[int, str]],
        queue_size: int,
        destination: Path,
    ) -> None:
        try:
            profile_dir = PROJECT_DIR / ".book_downloader" / "browser_profile"
            profile_dir.mkdir(parents=True, exist_ok=True)
            with sync_playwright() as playwright:
                context = playwright.chromium.launch_persistent_context(
                    user_data_dir=str(profile_dir),
                    headless=False,
                    accept_downloads=True,
                )
                page = context.pages[0] if context.pages else context.new_page()
                try:
                    page.goto(pending[0][1], wait_until="domcontentloaded", timeout=60_000)
                except Exception as exc:
                    self.messages.put(
                        (
                            "status",
                            f"Não foi possível abrir o primeiro link para autenticação: {exc}. "
                            "Ele ainda será tentado na fila.",
                        )
                    )

                login_ready = threading.Event()
                self.wait_for_login = login_ready
                self.messages.put(("login_prompt", login_ready))
                while not login_ready.wait(timeout=0.2):
                    if self.stop_event.is_set():
                        context.close()
                        return
                self.wait_for_login = None

                failed_count = 0
                limit_reached = False
                for position, (queue_index, link) in enumerate(pending, start=1):
                    if self.stop_event.is_set():
                        break
                    succeeded = False
                    self.messages.put(("item_status", (queue_index, "downloading")))
                    for attempt in range(1, MAX_ATTEMPTS + 1):
                        if self.stop_event.is_set():
                            break
                        self.messages.put(
                            (
                                "status",
                                f"Livro {position}/{len(pending)} "
                                f"(fila {queue_index + 1}/{queue_size}) — "
                                f"tentativa {attempt}/{MAX_ATTEMPTS}",
                            )
                        )
                        try:
                            page.goto(link, wait_until="domcontentloaded", timeout=60_000)
                            if wait_for_download_result(page):
                                self.messages.put(
                                    ("item_status", (queue_index, "limit_reached"))
                                )
                                self.messages.put(
                                    (
                                        "status",
                                        f"Limite diário atingido no livro "
                                        f"{queue_index + 1}/{queue_size}. "
                                        "A fila foi pausada; salve o progresso e "
                                        "continue quando o limite for renovado.",
                                    )
                                )
                                limit_reached = True
                                break
                            button = page.locator(DOWNLOAD_BUTTON_SELECTOR).first
                            button.wait_for(state="visible", timeout=30_000)
                            download, limit_reached = click_and_wait_for_download_or_limit(
                                page, button, self.stop_event
                            )
                            if limit_reached:
                                self.messages.put(
                                    ("item_status", (queue_index, "limit_reached"))
                                )
                                self.messages.put(
                                    (
                                        "status",
                                        f"Limite diário atingido no livro "
                                        f"{queue_index + 1}/{queue_size}. "
                                        "A fila foi pausada; salve o progresso e "
                                        "continue quando o limite for renovado.",
                                    )
                                )
                                break
                            if self.stop_event.is_set():
                                break
                            if download is None:
                                raise RuntimeError("O clique não iniciou um download.")
                            file_path = self.unique_download_path(
                                destination, download.suggested_filename
                            )
                            download.save_as(str(file_path))
                            self.messages.put(("item_status", (queue_index, "success")))
                            self.messages.put(
                                ("status", f"Baixado: {file_path.name}")
                            )
                            succeeded = True
                            break
                        except Exception as exc:
                            self.messages.put(
                                (
                                    "status",
                                    f"Falha na tentativa {attempt}/{MAX_ATTEMPTS}: {exc}",
                                )
                            )
                    if limit_reached:
                        break
                    if not succeeded and not self.stop_event.is_set():
                        failed_count += 1
                        self.messages.put(("item_status", (queue_index, "failed")))
                    elif not succeeded and self.stop_event.is_set():
                        self.messages.put(("item_status", (queue_index, "interrupted")))
                if self.stop_event.is_set():
                    completion_message = "Downloads interrompidos."
                elif limit_reached:
                    completion_message = "Fila pausada por limite diário."
                else:
                    completion_message = (
                        f"Fila concluída. {failed_count} link(s) falharam."
                    )
                context.close()
                self.messages.put(("done", completion_message))
        except Exception as exc:
            self.messages.put(("fatal", str(exc)))

    @staticmethod
    def unique_download_path(destination: Path, filename: str) -> Path:
        safe_name = Path(filename.replace("\\", "/")).name
        target = destination / safe_name
        if not target.exists():
            return target
        stem, suffix = target.stem, target.suffix
        counter = 2
        while True:
            candidate = destination / f"{stem} ({counter}){suffix}"
            if not candidate.exists():
                return candidate
            counter += 1

    def process_messages(self) -> None:
        try:
            while True:
                kind, payload = self.messages.get_nowait()
                if kind == "login_prompt":
                    login_ready = payload
                    self.status.set(
                        "No navegador, entre na sua conta se necessário. Depois confirme para iniciar."
                    )
                    messagebox.showinfo(
                        "Autenticação",
                        "O navegador foi aberto no primeiro link. Se necessário, faça login "
                        "na página e depois clique em OK para iniciar a fila.",
                    )
                    if isinstance(login_ready, threading.Event):
                        login_ready.set()
                elif kind == "status":
                    self.status.set(str(payload))
                elif kind == "item_status":
                    if isinstance(payload, tuple) and len(payload) == 2:
                        index, item_status = payload
                        if (
                            isinstance(index, int)
                            and isinstance(item_status, str)
                            and 0 <= index < len(self.queue_items)
                            and item_status in QUEUE_STATUSES
                        ):
                            self.set_item_status(index, item_status)
                elif kind in {"done", "fatal"}:
                    self.status.set(str(payload))
                    self.is_running = False
                    self.start_button.configure(state="normal")
                    self.browse_button.configure(state="normal")
                    self.continue_button.configure(state="normal")
                    if kind == "fatal":
                        messagebox.showerror("Erro", str(payload))
        except queue.Empty:
            pass
        self.root.after(100, self.process_messages)

    def close(self) -> None:
        self.stop_event.set()
        if self.wait_for_login is not None:
            self.wait_for_login.set()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    BookDownloaderApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
