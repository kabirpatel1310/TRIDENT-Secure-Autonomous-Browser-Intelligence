"""The ONE shared inference slot. RESOLVE and SENTINEL must both take it around every model request,
so a single Qwen request is in flight at a time. Approval, pause and kill never use this gate."""
import threading
from contextlib import contextmanager

INFERENCE_GATE = threading.Lock()


@contextmanager
def gated(timeout: float = 300.0, gate=None):
    """with gated(): client.chat(...)   -> raises TimeoutError if the slot is not free in time."""
    g = gate or INFERENCE_GATE
    if not g.acquire(timeout=timeout):
        raise TimeoutError("Inference slot busy")
    try:
        yield
    finally:
        g.release()
