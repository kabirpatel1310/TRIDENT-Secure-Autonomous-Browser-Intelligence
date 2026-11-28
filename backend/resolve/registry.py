"""Explicit, read-only skill discovery. Actual execution remains in the task service.
Register additional implemented skill descriptors here; never infer authorization from a match.
"""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class SkillDescriptor:
    name: str
    subject: re.Pattern
    operation: re.Pattern
    intake_hint: str
    implemented: tuple[str, ...]
    pending: tuple[str, ...] = ()

    def matches(self, text: str) -> bool:
        return bool(self.subject.search(text) and self.operation.search(text))

    def describe_request(self, text: str) -> str:
        if re.match(r'^\s*(?:please\s+)?(?:file|submit|register)\b', text, re.I):
            return ('Claim filing requires POST /v1/tasks with goal file_claim and exact-action authorization. '
                    'Filing orchestration requires a connected AEGIS authorization adapter and live SENTINEL; nothing has been submitted.')
        return self.intake_hint


REGISTRY = (
    SkillDescriptor('warranty', re.compile(r'\bwarrant(?:y|ies)\b', re.I),
                    re.compile(r'^\s*(?:please\s+)?(?:prepare|draft|file|submit|register|create|start|initiate)\b[^.!?]{0,150}\bclaim\b', re.I),
                    'Use POST /v1/tasks with goal prepare_draft. Filing requires a separate file_claim task and exact-action approval.',
                    ('prepare_draft', 'file_claim'), ()),
)


def match_execution_request(text: str):
    return next((skill for skill in REGISTRY if skill.matches(text)), None)


def capabilities() -> str:
    return ('I am RESOLVE, TRIDENT’s general-purpose planning and orchestration agent. '
            'I can answer questions, generate structured advisory plans, identify missing information and suggest alternatives across domains. '
            'This CLI is read-only: I cannot browse, purchase, submit forms or execute external actions here. '
            'The separate task API supports warranty draft orchestration, invoice extraction and evidence checks; '
            'filing orchestration is implemented but real AEGIS and SENTINEL integration is not yet verified. '
            'Other execution skills are not implemented. My local model can make mistakes and has no live knowledge feed.')
