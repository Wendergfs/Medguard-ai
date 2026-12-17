import logging
import threading

from app.services.workflow import run_research

log = logging.getLogger("medguard.worker")


def process_one(store, settings, researcher=run_research):
    job = store.claim(settings.medguard_mode)
    if not job:
        return False

    def progress(stage, n, total):
        store.progress(job["id"], job["lease"], stage, n, total)

    try:
        report = researcher(job["names"], settings, progress=progress)
    except Exception as exc:
        log.error("Research job failed: %s", type(exc).__name__)
        store.finish(job["id"], job["lease"])
    else:
        store.finish(job["id"], job["lease"], report)
    return True


def start_worker(store, settings):
    stop = threading.Event()

    def run():
        while not stop.is_set():
            try:
                if not process_one(store, settings):
                    stop.wait(0.5)
            except Exception:
                log.error("Worker queue operation failed.")
                stop.wait(3)

    thread = threading.Thread(target=run, daemon=True, name="medguard-worker")
    thread.start()
    return stop, thread
