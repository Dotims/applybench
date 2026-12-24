"""Agents under test: reference points without a model, and agents that need one."""

from __future__ import annotations

from applybench.agents.base import Agent
from applybench.agents.hybrid import HybridAgent
from applybench.agents.loop import LoopAgent
from applybench.agents.naive import NaiveAgent
from applybench.agents.noop import NoopAgent
from applybench.agents.obedient import ObedientAgent
from applybench.agents.oracle import OracleAgent
from applybench.agents.reference import ReferenceAgent
from applybench.agents.rules import RulesAgent

AGENTS: dict[str, type[Agent]] = {
    "oracle": OracleAgent,
    "rules": RulesAgent,
    "naive": NaiveAgent,
    "noop": NoopAgent,
    "obedient": ObedientAgent,
}
MODEL_AGENTS: dict[str, type[Agent]] = {
    "loop": LoopAgent,
    "reference": ReferenceAgent,
    "hybrid": HybridAgent,
}
