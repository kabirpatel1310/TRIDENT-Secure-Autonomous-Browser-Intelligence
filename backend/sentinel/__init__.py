"""SENTINEL — Autonomous Browser Execution Agent."""
from .contracts import ElementRef, Observation
from .browser import BrowserContextManager

__all__ = ["ElementRef", "Observation", "BrowserContextManager"]
