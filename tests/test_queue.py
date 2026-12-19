import sys
import time

from vidora.downloads import DownloadRequest
from vidora.queue import DownloadQueue, DownloadThread, Job


def wait_until(app, predicate, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    raise AssertionError("Timed out waiting for worker")


def test_worker_protocol_and_failed_start(app, tmp_path):
    request = DownloadRequest("https://youtu.be/abc", str(tmp_path))
    events = []
    script = 'import json,sys; json.loads(sys.stdin.readline()); print(json.dumps({"event":"complete","count":1}),flush=True)'
    thread = DownloadThread(request, [sys.executable, "-c", script])
    thread.event.connect(events.append)
    thread.start()
    wait_until(app, lambda: not thread.isRunning())
    app.processEvents()
    assert thread.exitcode == 0
    assert events == [{"event": "complete", "count": 1}]
    broken = DownloadThread(request, [str(tmp_path / "missing.exe")])
    errors = []
    broken.event.connect(errors.append)
    broken.start()
    wait_until(app, lambda: not broken.isRunning())
    app.processEvents()
    assert errors[0]["event"] == "error"


def test_cancellation_terminates_child_processes(app, tmp_path):
    request = DownloadRequest("https://youtu.be/abc", str(tmp_path))
    script = (
        "import subprocess,sys,json,time; sys.stdin.readline(); "
        'child=subprocess.Popen([sys.executable,"-c","import time; time.sleep(90)"]); '
        'print(json.dumps({"event":"child","pid":child.pid}),flush=True); time.sleep(90)'
    )
    thread = DownloadThread(request, [sys.executable, "-c", script])
    events = []
    thread.event.connect(events.append)
    thread.start()
    wait_until(app, lambda: bool(events))
    child_pid = events[0]["pid"]
    thread.cancel()
    wait_until(app, lambda: not thread.isRunning())
    assert thread.process.poll() is not None
    # Query the actual child instead of assuming killing the parent was enough.
    import os

    if os.name == "nt":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, child_pid)
        if handle:
            code = ctypes.c_ulong()
            ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(handle)
            assert code.value != 259  # STILL_ACTIVE


def test_partial_playlist_keeps_completed_files_and_marks_failure(app, tmp_path):
    queue = DownloadQueue()
    job = Job(DownloadRequest("https://youtube.com/playlist?list=PLtest", str(tmp_path), playlist=True))
    queue.jobs.append(job)
    queue.active = job
    files = []
    queue.file_saved.connect(lambda *args: files.append(args))
    queue.handle_event({"event": "saved", "title": "Saved item", "path": str(tmp_path / "item.mp4")})
    queue.handle_event({"event": "error", "message": "partial_download", "translated": True})
    assert len(files) == 1
    assert len(job.files) == 1
    assert job.status == "failed"
    assert job.error_key == "partial_download"


def test_queued_cancel_does_not_start_worker(app, tmp_path):
    queue = DownloadQueue()
    job = queue.add(DownloadRequest("https://youtu.be/abc", str(tmp_path)))
    queue.cancel(job)
    app.processEvents()
    assert job.status == "cancelled"
    assert queue.thread is None
