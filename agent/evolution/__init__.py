"""WPAgent evolution subsystem.

The evolution layer is deliberately separate from the runtime agent. It stores
evidence, produces candidate skills, evaluates them, and only publishes
changes that pass regression gates.
"""

from agent.evolution.controller import EvolutionController
from agent.evolution.distiller import ExperienceDistiller
from agent.evolution.skill_registry import SkillRegistry
from agent.evolution.trace_store import TraceRecorder, TraceStore

__all__ = [
    "EvolutionController",
    "ExperienceDistiller",
    "SkillRegistry",
    "TraceRecorder",
    "TraceStore",
]
