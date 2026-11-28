"""Static interface check of the teammates' REAL adapters against what RESOLVE calls.
Run this BEFORE changing any shared contract:

  python -m backend.resolve.conformance --aegis pkg.mod:make_aegis --sentinel pkg.mod:make_sentinel \
         [--sentinel-gate pkg.mod:GATE]

It inspects signatures only (no objectives, scopes or actions are created) and never starts a browser itself
(your factories might). It cannot prove an adapter is genuine; the live trace and AEGIS audit do that.
"""
import argparse
import importlib
import inspect
import sys
from dataclasses import dataclass

from ..inference import INFERENCE_GATE

# method -> positional dummy args exactly as RESOLVE calls them
AEGIS_REQUIRED = {"register_scope": 2, "get_control": 1}
AEGIS_FILING = {"get_submission_authorization": 2}
SENTINEL_REQUIRED = {"put_objective": 3, "get_objective": 2}
_MOCKY = ("mock", "fake", "stub", "fixture")


@dataclass
class Finding:
    level: str   # "error" | "warn"
    code: str
    message: str


def _looks_mock(obj) -> bool:
    cls = type(obj)
    return any(m in cls.__module__.lower() or m in cls.__name__.lower() for m in _MOCKY)


def _arity_ok(fn, n: int) -> bool:
    try:
        inspect.signature(fn).bind(*([object()] * n))
        return True
    except TypeError:
        return False


def check_adapter(role: str, obj, required: dict[str, int], optional: dict[str, int] | None = None) -> list[Finding]:
    out: list[Finding] = []
    if _looks_mock(obj):
        out.append(Finding("error", "mock_adapter", f"{role} adapter {type(obj).__module__}.{type(obj).__name__} looks like a mock/fake"))
    for name, n in required.items():
        fn = getattr(obj, name, None)
        if not callable(fn):
            out.append(Finding("error", "missing_method", f"{role}.{name} is missing"))
        elif not _arity_ok(fn, n):
            out.append(Finding("error", "bad_signature", f"{role}.{name} must accept {n} positional argument(s)"))
    for name, n in (optional or {}).items():
        fn = getattr(obj, name, None)
        if not callable(fn):
            out.append(Finding("warn", "optional_missing", f"{role}.{name} is missing: filing stays disabled (authorization_adapter_missing)"))
        elif not _arity_ok(fn, n):
            out.append(Finding("error", "bad_signature", f"{role}.{name} must accept {n} positional argument(s)"))
    return out


def check_gate(gate) -> list[Finding]:
    if gate is None:
        return [Finding("warn", "gate_unverified", "SENTINEL inference gate not supplied; cannot confirm one request in flight")]
    if gate is not INFERENCE_GATE:
        return [Finding("error", "separate_gate", "SENTINEL uses a different inference lock than backend.inference.INFERENCE_GATE")]
    return []


def run_checks(aegis, sentinel, sentinel_gate=None) -> list[Finding]:
    return (check_adapter("aegis", aegis, AEGIS_REQUIRED, AEGIS_FILING)
            + check_adapter("sentinel", sentinel, SENTINEL_REQUIRED) + check_gate(sentinel_gate))


def load_spec(spec: str):
    mod, _, attr = spec.partition(":")
    if not mod or not attr:
        raise ValueError(f"Expected 'module:attribute', got {spec!r}")
    return getattr(importlib.import_module(mod), attr)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--aegis", required=True, help="module:factory returning the AEGIS port")
    ap.add_argument("--sentinel", required=True, help="module:factory returning the SENTINEL port")
    ap.add_argument("--sentinel-gate", help="module:attribute of SENTINEL's inference lock")
    a = ap.parse_args(argv)
    findings = run_checks(load_spec(a.aegis)(), load_spec(a.sentinel)(),
                          load_spec(a.sentinel_gate) if a.sentinel_gate else None)
    for f in findings:
        print(f"[{f.level.upper()}] {f.code}: {f.message}")
    errors = [f for f in findings if f.level == "error"]
    print("RESULT:", "INCOMPATIBLE" if errors else "compatible (static check only)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
