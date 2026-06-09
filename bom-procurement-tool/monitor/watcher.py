"""文件夹监控模块：watchdog 监听新 BOM 文件，自动触发处理流水线。"""

import logging
import queue
import threading
import time
from pathlib import Path

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

logger = logging.getLogger("bom_tool")


class BomFileHandler(FileSystemEventHandler):
    """watchdog 事件处理器：新文件创建时推入处理队列。"""

    def __init__(self, task_queue: queue.Queue, allowed_extensions: set[str] | None = None):
        super().__init__()
        self.queue = task_queue
        self.extensions = allowed_extensions or {".xlsx", ".xls", ".csv", ".pdf"}

    def on_created(self, event):
        if event.is_directory:
            return
        ext = Path(event.src_path).suffix.lower()
        if ext in self.extensions:
            logger.info("New file detected: %s", event.src_path)
            # 等待 2 秒防文件写入锁
            time.sleep(2)
            self.queue.put(event.src_path)


class FolderWatcher:
    """文件夹监控服务。

    特性：
    - 运行在独立 daemon 线程，不阻塞主 UI
    - 新文件到达后等待 2 秒再处理
    - 支持启动/停止/状态查询
    """

    def __init__(self, watch_dir: str, process_callback, allowed_extensions: set[str] | None = None):
        """
        Args:
            watch_dir: 要监控的目录路径
            process_callback: 处理单个文件的回调函数，签名为 callback(file_path: str) -> None
            allowed_extensions: 监控的文件扩展名集合
        """
        self.watch_dir = watch_dir
        self.callback = process_callback
        self.queue: queue.Queue = queue.Queue()
        self.observer: Observer | None = None
        self._worker_thread: threading.Thread | None = None
        self._running = False
        self.processed_count = 0
        self.last_processed: str | None = None
        self.error_message: str | None = None
        self.allowed_extensions = allowed_extensions or {".xlsx", ".xls", ".csv", ".pdf"}

    def start(self):
        """启动监控（后台线程）。"""
        if self._running:
            return

        watch_path = Path(self.watch_dir)
        if not watch_path.exists():
            watch_path.mkdir(parents=True, exist_ok=True)

        self._running = True

        # 启动 watchdog observer
        self.observer = Observer()
        handler = BomFileHandler(self.queue, self.allowed_extensions)
        self.observer.schedule(handler, str(watch_path.absolute()), recursive=False)
        self.observer.start()

        # 启动工作线程：消费队列
        self._worker_thread = threading.Thread(target=self._process_loop, daemon=True)
        self._worker_thread.start()

        logger.info("Folder watcher started: %s", watch_path)

    def _process_loop(self):
        """工作线程主循环：从队列中取文件并调用处理回调。"""
        while self._running:
            try:
                file_path = self.queue.get(timeout=1)
            except queue.Empty:
                continue

            try:
                self.callback(file_path)
                self.processed_count += 1
                self.last_processed = time.strftime("%Y-%m-%d %H:%M:%S")
                self.error_message = None
            except Exception as e:
                self.error_message = str(e)
                logger.error("Failed to process %s: %s", file_path, e)

    def stop(self):
        """停止监控。"""
        self._running = False
        if self.observer:
            self.observer.stop()
            self.observer.join(timeout=3)
            self.observer = None
        if self._worker_thread:
            self._worker_thread.join(timeout=3)
            self._worker_thread = None
        logger.info("Folder watcher stopped")

    @property
    def is_running(self) -> bool:
        return self._running and (self.observer is not None and self.observer.is_alive())

    @property
    def status_text(self) -> str:
        if not self._running:
            return "🔴 监控已停止"
        if self.error_message:
            return f"⚠️ 监控异常: {self.error_message[:50]}"
        return (
            f"🟢 监控中 | 上次处理: {self.last_processed or '暂无'} "
            f"| 已处理: {self.processed_count} 个"
        )
