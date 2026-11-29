"""Bridge HTTP controls to the single thread that owns synchronous Playwright."""
from dataclasses import dataclass, field
import logging
from threading import Event, RLock, Thread

from .lifecycle import Denied


@dataclass
class _Binding:
    queued: dict = field(default_factory=dict)
    closing: bool = False


class RunnerAdapter:
    """owner.submit must schedule callbacks on the browser's Playwright thread."""
    def __init__(self, approvals, owner):
        self.life = approvals.life
        self.owner = owner
        self._lock = RLock()
        self._tasks = {}
        self._stop = Event()
        self._watch = Thread(target=self._monitor, name="aegis-cleanup", daemon=True)
        self._watch.start()

    def register(self, task):
        with self._lock:
            self._tasks[task] = _Binding()

    def unregister(self, task):
        with self._lock:
            binding = self._tasks.pop(task, None)
            if binding:
                for future in list(binding.queued):
                    future.cancel()

    def enqueue(self, task, operation, *args):
        """Queue a trusted runner callback. Pause/resume invalidates the queue generation."""
        with self._lock:
            if operation not in ("dispatch", "prepare", "submit"):
                raise ValueError("Unknown runner operation")
            phase, generation = self.life.current(task.runner.task_id)
            binding = self._tasks.get(task)
            if phase != "active" or not binding or binding.closing:
                raise Denied("TASK_NOT_ACTIVE")

            def execute():
                if self.life.current(task.runner.task_id) != ("active", generation):
                    raise Denied("QUEUED_WORK_CANCELLED")
                return getattr(task, operation)(*args)

            future = self.owner.submit(execute)
            binding.queued[future] = generation

            def finished(done):
                with self._lock:
                    binding.queued.pop(done, None)

            future.add_done_callback(finished)
            return future

    def _monitor(self):
        while not self._stop.wait(0.05):
            try:
                self._poll()
            except Exception:
                logging.getLogger(__name__).exception("Task cleanup monitor could not poll")

    def _poll(self):
        with self._lock:
            for task, binding in list(self._tasks.items()):
                phase, generation = self.life.current(task.runner.task_id)
                for future, queued_generation in list(binding.queued.items()):
                    if phase != "active" or queued_generation != generation:
                        future.cancel()
                if phase == "stopping" and not binding.closing:
                    binding.closing = True
                    try:
                        task.interrupt_forwarding()
                        self.owner.submit(self._cleanup, task)
                    except Exception:
                        self.life.failed(task.lease)
        self.life.acknowledge_drained()

    def _cleanup(self, task):
        try:
            task.close()
        except Exception:
            self.life.failed(task.lease)

    def close(self):
        """Stop the monitor after closing its browser tasks on the owner thread."""
        with self._lock:
            if self._tasks:
                raise RuntimeError("Runner still owns browser contexts")
            self._stop.set()
        self._watch.join()
