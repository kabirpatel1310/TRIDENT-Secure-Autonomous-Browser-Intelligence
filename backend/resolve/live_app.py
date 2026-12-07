"""Composition helpers for the team's shared backend. No mock fallback.

Owners supply their real in-process ports. This module does not create a browser,
issue grants, or certify that an adapter is genuine. The team must verify those.
"""
from .api import build_router, install_handlers  # shared-backend integration helpers
from .brain import Brain
from .config import load_runtime_config, RuntimeConfig
from .llm import LLM
from .mocks import MockAegis, MockSentinel
from .service import ResolveService
from .skill import load_skill
from .store import Store
from ..contracts import AegisPort, SentinelPort


def build_live_service(aegis: AegisPort, sentinel: SentinelPort, *,
                       config: RuntimeConfig | None = None, store: Store | None = None,
                       llm=None) -> ResolveService:
    """Build RESOLVE using provided real ports and strict evidence settings.

    This is a composition point, not a standalone uvicorn app. Use a separate
    live database so mock task records cannot resume against real adapters.
    """
    if isinstance(aegis, MockAegis) or isinstance(sentinel, MockSentinel):
        raise ValueError("Live composition does not accept bundled mock adapters")
    if not all(callable(getattr(aegis, x, None)) for x in ("register_scope", "get_control")):
        raise TypeError("AEGIS port is incomplete")
    if not all(callable(getattr(sentinel, x, None)) for x in ("put_objective", "get_objective")):
        raise TypeError("SENTINEL port is incomplete")
    cfg = (config or load_runtime_config()).model_copy(deep=True)
    if not cfg.evidence.require_live:
        raise ValueError("Live composition requires live evidence")
    if store is None:
        p = cfg.db_path()
        store = Store(str(p.with_name(p.stem + "-live" + p.suffix)))
    skill = load_skill("warranty")
    brain = Brain(llm or LLM(config=cfg.model_dump()), skill, cfg.intelligence.max_prompt_chars) if cfg.intelligence.enabled else None
    return ResolveService(cfg, store, aegis, sentinel, skill, brain=brain)
