"""Startup validation of runtime.yaml. Unknown keys and unsafe values fail fast."""
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

CONFIG_DIR = Path(__file__).resolve().parent / "config"
REPO_ROOT = Path(__file__).resolve().parents[2]


class _Cfg(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelCfg(_Cfg):
    provider: str
    name: str
    base_url: str
    parameters: dict
    timeout_seconds: int = Field(gt=0)
    max_retries: int = Field(ge=0, le=5)
    keep_alive: str


class PlanningCfg(_Cfg):
    max_steps: int = Field(ge=1, le=12)
    max_replans: int = Field(ge=0, le=10)
    max_iterations: int = Field(ge=1, le=100)
    structured_output: bool
    validate_dependencies: bool


class ExecutionCfg(_Cfg):
    enabled: bool
    require_authorization: bool
    verify_outcomes: bool
    enabled_skills: list[str] = Field(default_factory=list)
    poll_interval_s: float = Field(default=1.0, gt=0, le=30)
    default_max_actions: int = Field(default=8, ge=1, le=50)
    default_timeout_s: int = Field(default=90, ge=1, le=600)

    @model_validator(mode="after")
    def _safety(self):
        if not self.require_authorization:
            raise ValueError("execution.require_authorization must stay true")
        if not self.verify_outcomes:
            raise ValueError("execution.verify_outcomes must stay true")
        return self


class SandboxCfg(_Cfg):
    allowed_origins: list[str] = Field(min_length=1)


class EvidenceCfg(_Cfg):
    require_live: bool = True


class DocumentsCfg(_Cfg):
    directory: str = "data/documents"
    max_bytes: int = Field(default=5_000_000, gt=0)
    max_pages: int = Field(default=5, ge=1, le=20)


class IntelligenceCfg(_Cfg):
    enabled: bool = True          # only used when a Brain is wired in; otherwise deterministic path
    max_prompt_chars: int = Field(default=2000, ge=200, le=3000)


class MemoryCfg(_Cfg):
    enabled: bool
    provider: str
    database_path: str

    @model_validator(mode="after")
    def _sqlite(self):
        if self.provider != "sqlite":
            raise ValueError("memory.provider must be sqlite")
        return self


class LoggingCfg(_Cfg):
    enabled: bool
    level: str


class DevCfg(_Cfg):
    debug: bool
    offline_inference: bool


class RuntimeConfig(_Cfg):
    model: ModelCfg
    planning: PlanningCfg
    execution: ExecutionCfg
    sandbox: SandboxCfg
    evidence: EvidenceCfg
    documents: DocumentsCfg
    intelligence: IntelligenceCfg
    memory: MemoryCfg
    logging: LoggingCfg
    development: DevCfg

    def documents_dir(self) -> Path:
        p = Path(self.documents.directory)
        return p if p.is_absolute() else REPO_ROOT / p

    def db_path(self) -> Path:
        p = Path(self.memory.database_path)
        return p if p.is_absolute() else REPO_ROOT / p


def load_runtime_config(path: Path | None = None) -> RuntimeConfig:
    with open(path or CONFIG_DIR / "runtime.yaml", encoding="utf-8") as fh:
        return RuntimeConfig.model_validate(yaml.safe_load(fh))
