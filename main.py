from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright


DOWNLOAD_BUTTON_SELECTOR = ".btn.btn-default.dlButton.addDownloadedBook"
MAX_LINKS = 10
MAX_ATTEMPTS = 3


def parse_links(text: str) -> list[str]:
    links = [line.strip() for line in text.splitlines() if line.strip()]
    if not links:
        raise ValueError("Informe pelo menos um link.")
    if len(links) > MAX_LINKS:
        raise ValueError("Informe no máximo 10 links, um por linha.")
    for link in links:
        if urlparse(link).scheme not in {"http", "https"} or not urlparse(link).netloc:
            raise ValueError(f"Link inválido: {link}")
    return links


class BookDownloaderApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Book Downloader")
        self.root.minsize(620, 560)

        self.messages: queue.Queue[tuple[str, object]] = queue.Queue()
        self.stop_event = threading.Event()
        self.wait_for_login: threading.Event | None = None
        self.is_running = False

        default_download_dir = Path.home() / "Downloads" / "BookDownloader"
        self.download_dir = tk.StringVar(value=str(default_download_dir))

        container = ttk.Frame(root, padding=16)
        container.pack(fill="both", expand=True)

        ttk.Label(container, text="Book Downloader", font=("TkDefaultFont", 18, "bold")).pack(
            anchor="w"
        )
        ttk.Label(
            container,
            text=(
                "Esta ferramenta baixa livros em fila a partir de uma página web "
                "à qual você tem acesso. Cole até 10 links, um por linha. "
                "Os downloads são feitos sequencialmente."
            ),
            wraplength=570,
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

        self.start_button = ttk.Button(
            container, text="Iniciar downloads", command=self.start_downloads
        )
        self.start_button.pack(anchor="w")

        ttk.Label(container, text="Links que falharam após 3 tentativas:").pack(
            anchor="w", pady=(14, 4)
        )
        failed_frame = ttk.Frame(container)
        failed_frame.pack(fill="both", expand=True)
        self.failed_links = tk.Listbox(failed_frame, height=6)
        failed_scrollbar = ttk.Scrollbar(
            failed_frame, orient="vertical", command=self.failed_links.yview
        )
        self.failed_links.configure(yscrollcommand=failed_scrollbar.set)
        self.failed_links.pack(side="left", fill="both", expand=True)
        failed_scrollbar.pack(side="right", fill="y")

        self.status = tk.StringVar(value="Pronto.")
        ttk.Label(container, textvariable=self.status, wraplength=570).pack(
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
            destination = Path(self.download_dir.get()).expanduser()
            destination.mkdir(parents=True, exist_ok=True)
        except (ValueError, OSError) as exc:
            messagebox.showerror("Não foi possível iniciar", str(exc))
            return

        self.failed_links.delete(0, "end")
        self.stop_event.clear()
        self.is_running = True
        self.start_button.configure(state="disabled")
        self.browse_button.configure(state="disabled")
        self.status.set("Abrindo navegador...")
        threading.Thread(
            target=self.download_queue,
            args=(links, destination),
            daemon=True,
        ).start()

    def download_queue(self, links: list[str], destination: Path) -> None:
        try:
            profile_dir = Path.home() / ".book_downloader" / "browser_profile"
            profile_dir.mkdir(parents=True, exist_ok=True)
            with sync_playwright() as playwright:
                context = playwright.chromium.launch_persistent_context(
                    user_data_dir=str(profile_dir),
                    headless=False,
                    accept_downloads=True,
                )
                page = context.pages[0] if context.pages else context.new_page()
                try:
                    page.goto(links[0], wait_until="domcontentloaded", timeout=60_000)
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

                failed: list[str] = []
                for index, link in enumerate(links, start=1):
                    if self.stop_event.is_set():
                        break
                    succeeded = False
                    for attempt in range(1, MAX_ATTEMPTS + 1):
                        if self.stop_event.is_set():
                            break
                        self.messages.put(
                            (
                                "status",
                                f"Livro {index}/{len(links)} — tentativa {attempt}/{MAX_ATTEMPTS}",
                            )
                        )
                        try:
                            page.goto(link, wait_until="domcontentloaded", timeout=60_000)
                            button = page.locator(DOWNLOAD_BUTTON_SELECTOR).first
                            button.wait_for(state="visible", timeout=30_000)
                            with page.expect_download(timeout=60_000) as download_info:
                                button.click()
                            download = download_info.value
                            file_path = self.unique_download_path(
                                destination, download.suggested_filename
                            )
                            download.save_as(str(file_path))
                            self.messages.put(("status", f"Baixado: {file_path.name}"))
                            succeeded = True
                            break
                        except Exception as exc:
                            self.messages.put(
                                (
                                    "status",
                                    f"Falha na tentativa {attempt}/{MAX_ATTEMPTS}: {exc}",
                                )
                            )
                    if not succeeded and not self.stop_event.is_set():
                        failed.append(link)
                        self.messages.put(("failed", link))
                context.close()
                if self.stop_event.is_set():
                    self.messages.put(("done", "Downloads interrompidos."))
                else:
                    self.messages.put(("done", f"Fila concluída. {len(failed)} link(s) falharam."))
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
                elif kind == "failed":
                    self.failed_links.insert("end", str(payload))
                elif kind in {"done", "fatal"}:
                    self.status.set(str(payload))
                    self.is_running = False
                    self.start_button.configure(state="normal")
                    self.browse_button.configure(state="normal")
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
