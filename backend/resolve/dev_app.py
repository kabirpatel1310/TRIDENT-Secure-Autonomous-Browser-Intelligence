"""Standalone dev server with MOCK adapters:  uvicorn backend.resolve.dev_app:app --port 8100
Real integration replaces MockAegis/MockSentinel with the teammates' implementations of the ports."""
import logging
import os

from .api import build_app
from .brain import Brain
from .config import load_runtime_config
from .mocks import MockAegis, MockSentinel
from .llm import LLM
from .service import ResolveService
from .skill import load_skill
from .store import Store

logging.basicConfig(level=logging.INFO)
logging.getLogger("resolve").warning("RUNNING WITH MOCK ADAPTERS - results are NOT real browser evidence")

_cfg = load_runtime_config()
_cfg.evidence.require_live = False  # dev only, so mock fixtures can flow to the dashboard
_skill = load_skill("warranty")
# Optional real Qwen: set RESOLVE_USE_LLM=1 (needs Ollama running). Default = deterministic path.
_brain = Brain(LLM(), _skill, _cfg.intelligence.max_prompt_chars) if os.environ.get("RESOLVE_USE_LLM") == "1" else None
_service = ResolveService(_cfg, Store(_cfg.db_path()), MockAegis(), MockSentinel(), _skill, brain=_brain)
app = build_app(_service, supervise=True)
