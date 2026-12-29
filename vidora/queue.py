import json
import os
import signal
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from threading import Event
from uuid import uuid4

from PySide6.QtCore import QObject, QThread, QTimer, Signal

from .conversions import ConversionRequest, cleanup_work_dir, create_work_dir
from .downloads import DownloadRequest

TERMINAL = {"completed", "failed", "cancelled", "skipped"}


def terminate_tree(process):
    if process.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


class DownloadThread(QThread):
    event = Signal(dict)

    def __init__(self, request, command=None):
        super().__init__()
        self.request = request
        self.command = command
        self.process = None
        self.cancelled = Event()
        self.exitcode = -1
        self.work_dir = None

    def run(self):
        command = self.command or (
            [str(Path(sys.executable).with_name("VidoraWorker.exe"))]
            if getattr(sys, "frozen", False)
            else [
                str(Path(sys.executable).with_name("python.exe"))
                if Path(sys.executable).name.lower() == "pythonw.exe"
                else sys.executable,
                "-m",
                "vidora.worker",
            ]
        )
        flags = (
            {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
        )
        try:
            payload = asdict(self.request)
            if isinstance(self.request, ConversionRequest):
                self.work_dir = create_work_dir(self.request)
                payload["_work_dir"] = str(self.work_dir)
            self.process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(Path(__file__).resolve().parent.parent),
                **flags,
            )
            if self.cancelled.is_set():
                terminate_tree(self.process)
            else:
                self.process.stdin.write(json.dumps(payload) + "\n")
                self.process.stdin.flush()
            self.process.stdin.close()
            for line in self.process.stdout:
                try:
                    event = json.loads(line)
                    if isinstance(event, dict) and "event" in event:
                        self.event.emit(event)
                except ValueError:
                    if line.strip():
                        self.event.emit({"event": "warning", "message": line.strip()})
            self.exitcode = self.process.wait()
        except (OSError, ValueError) as error:
            self.event.emit({"event": "error", "message": str(error), "translated": False})
        finally:
            if self.process:
                terminate_tree(self.process)
                self.process.wait()
                if self.process.stdout:
                    self.process.stdout.close()
            if self.work_dir:
                cleanup_work_dir(self.request, self.work_dir)

    def cancel(self):
        self.cancelled.set()
        if self.process:
            terminate_tree(self.process)


@dataclass
class Job:
    request: DownloadRequest | ConversionRequest
    id: str = field(default_factory=lambda: uuid4().hex)
    title: str = ""
    status: str = "queued"
    progress: dict = field(default_factory=dict)
    files: list = field(default_factory=list)
    details: list = field(default_factory=list)
    error_key: str = ""


class DownloadQueue(QObject):
    changed = Signal(str)
    list_changed = Signal()
    file_saved = Signal(str, str, str)

    def __init__(self):
        super().__init__()
        self.jobs = []
        self.thread = None
        self.active = None
        self.closing = False

    def add(self, request):
        return self.add_many([request])[0]

    def add_many(self, requests):
        for request in requests:
            request.validate()
        jobs = [Job(request=request, title=request.title) for request in requests]
        self.jobs.extend(jobs)
        self.list_changed.emit()
        QTimer.singleShot(0, self.start_next)
        return jobs

    def start_next(self):
        if self.thread or self.closing:
            return
        job = next((x for x in self.jobs if x.status == "queued"), None)
        if not job:
            return
        self.active = job
        job.status = "converting" if isinstance(job.request, ConversionRequest) else "starting"
        self.changed.emit(job.id)
        self.thread = DownloadThread(job.request)
        self.thread.event.connect(self.handle_event)
        self.thread.finished.connect(self.finish)
        self.thread.start()

    def handle_event(self, data):
        job = self.active
        if not job or job.status in ("cancelled", "skipped"):
            return
        event = data.get("event")
        if event == "progress":
            job.progress = data
            job.title = data.get("title") or job.title
            if job.status != "failed":
                job.status = (
                    "converting"
                    if isinstance(job.request, ConversionRequest)
                    else "processing"
                    if data.get("processing")
                    else "downloading"
                )
        elif event == "processing":
            if job.status != "failed":
                job.status = "processing"
        elif event == "saved":
            job.files.append(data["path"])
            job.title = data.get("title") or job.title
            self.file_saved.emit(job.title, data["path"], job.request.kind)
        elif event in ("warning", "error"):
            if data.get("translated"):
                job.error_key = data["message"]
            else:
                job.details.append(str(data.get("message", ""))[:4000])
                job.details = job.details[-30:]
            if event == "error":
                job.status = "failed"
        elif event == "complete":
            if job.status != "failed":
                job.status = "completed"
        self.changed.emit(job.id)

    def finish(self):
        job = self.active
        if job.status not in TERMINAL or (job.status == "completed" and self.thread.exitcode != 0):
            job.status = "failed"
            job.error_key = job.error_key or "process_failed"
        self.thread.deleteLater()
        self.thread = None
        self.active = None
        self.changed.emit(job.id)
        QTimer.singleShot(0, self.start_next)

    def cancel(self, job):
        if job.status in TERMINAL:
            return
        job.status = "cancelled"
        if job is self.active and self.thread:
            self.thread.cancel()
        self.changed.emit(job.id)

    def skip(self, job):
        if job.status == "queued":
            job.status = "skipped"
            self.changed.emit(job.id)

    def clear_finished(self):
        self.jobs = [j for j in self.jobs if j.status not in TERMINAL or j is self.active]
        self.list_changed.emit()

    def shutdown(self):
        self.closing = True
        for job in self.jobs:
            self.cancel(job)
        if self.thread:
            self.thread.wait()
