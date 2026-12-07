import httpx
from pathlib import Path

import yaml
from pydantic import BaseModel, ValidationError


CONFIG_DIR = Path(__file__).resolve().parent / "config"

# One model request in flight across RESOLVE and SENTINEL (they import the same gate).
from ..inference import INFERENCE_GATE  # noqa: E402  (single shared slot; SENTINEL imports the same object)
GATE_WAIT_SECONDS = 300


class LLMError(RuntimeError):
    """Base class. Subclasses distinguish model/transport failures from invalid outputs."""


class LLMTransportError(LLMError):
    """Ollama unreachable, timed out or errored."""


class LLMInvalidOutputError(LLMError):
    """The model answered, but not with valid JSON for the schema."""


class LLMBusyError(LLMError):
    """Could not obtain the shared inference slot in time."""


class LLM:
    def __init__(self, config: dict | None = None, client=None, gate=None):
        if config is None:
            with open(CONFIG_DIR / "runtime.yaml", encoding="utf-8") as file:
                config = yaml.safe_load(file)
        self.config = config
        self.model_config = self.config["model"]
        self.model = self.model_config["name"]
        if client is None:
            from ollama import Client
            client = Client(
                host=self.model_config["base_url"],
                timeout=self.model_config["timeout_seconds"]
            )
        self.client = client
        self.gate = gate or INFERENCE_GATE
        # first_attempt_valid / calls is the honest first-attempt validation rate.
        self.stats = {"calls": 0, "attempts": 0, "first_attempt_valid": 0, "retries": 0,
                      "invalid_outputs": 0, "transport_errors": 0, "failures": 0}

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[BaseModel]
    ):
        return self._generate(system_prompt, user_prompt, schema=schema)

    def generate_text(self, system_prompt: str, user_prompt: str, validate=None):
        """Natural-language inference without a JSON grammar; same shared gate and limits."""
        return self._generate(system_prompt, user_prompt, schema=None, validate=validate)

    def _generate(self, system_prompt, user_prompt, *, schema, validate=None):
        parameters = self.model_config["parameters"].copy()
        think = parameters.pop("think", False)
        # Standalone Qwen succeeded with reasoning enabled. Use that setting
        # only for prose, not structured plans or the executable workflow.
        if schema is None and self.model.lower().startswith("qwen3:"):
            think = True
            parameters["num_predict"] = max(parameters.get("num_predict", 1024), 2048)

        if not self.gate.acquire(timeout=GATE_WAIT_SECONDS):
            raise LLMBusyError("Inference slot busy")
        try:
            self.stats["calls"] += 1
            last_error: Exception | None = None
            repair_hint = ""
            for attempt in range(self.model_config["max_retries"] + 1):
                self.stats["attempts"] += 1
                if attempt:
                    self.stats["retries"] += 1
                try:
                    response = self.client.chat(
                        model=self.model,
                        messages=[
                            {"role": "system", "content": system_prompt + repair_hint},
                            {"role": "user", "content": user_prompt}
                        ],
                        **({"format": schema.model_json_schema()} if schema is not None else {}),
                        options=parameters,
                        think=think,
                        keep_alive=self.model_config["keep_alive"]
                    )
                except Exception as error:
                    self.stats["transport_errors"] += 1
                    last_error = LLMTransportError(f"Model request failed: {error}")
                    last_error.__cause__ = error
                    if isinstance(error, (TimeoutError, httpx.TimeoutException)) or getattr(error, "status_code", 0) in (400,401,403,404):
                        break
                    continue
                try:
                    if schema is None:
                        result = response.message.content.strip()
                        if not result or len(result) > 8000:
                            raise ValueError("Empty or oversized answer")
                        if validate is not None:
                            validate(result)
                    else:
                        result = schema.model_validate_json(response.message.content)
                except (ValidationError, ValueError, TypeError, AttributeError) as error:
                    self.stats["invalid_outputs"] += 1
                    last_error = LLMInvalidOutputError(f"Invalid model output: {error}")
                    last_error.__cause__ = error
                    # Locations and type codes only; never echo rejected model text as instructions.
                    fields = schema.model_fields if schema is not None else {}
                    problems = []
                    if isinstance(error, ValidationError):
                        for item in error.errors(include_input=False)[:3]:
                            path = ".".join(str(k) for k in item["loc"] if k in fields or isinstance(k, int))
                            problems.append(f"{path or 'response'} ({item['type']})")
                    repair_hint = ("\nAnswer the current question directly in ordinary prose, not JSON, a test message or a promise. Do not claim external execution." if schema is None else
                                   "\nPrevious response failed validation: " + ", ".join(problems or ["invalid JSON"]) + ". Return a corrected complete response.")
                    continue
                if attempt == 0:
                    self.stats["first_attempt_valid"] += 1
                return result
            self.stats["failures"] += 1
            raise type(last_error)(f"Model generation failed: {last_error}") from last_error
        finally:
            self.gate.release()  # release the slot as soon as the call returns
