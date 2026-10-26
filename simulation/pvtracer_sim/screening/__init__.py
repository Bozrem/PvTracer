"""Adapter-based behavioral screening; a pass is not hardware qualification."""

__all__ = [
    "run_experiment",
    "reevaluate",
    "get_requirement_limit",
    "build_experiment_limits",
    "REQUIREMENT_LIMITS",
    "CHANNELS",
    "ACC_07_SCALING",
]


def run_experiment(*args, **kwargs):
    from .engine import run_experiment as implementation
    return implementation(*args, **kwargs)


def reevaluate(*args, **kwargs):
    from .engine import reevaluate as implementation
    return implementation(*args, **kwargs)


def get_requirement_limit(*args, **kwargs):
    from .limits import get_requirement_limit as implementation
    return implementation(*args, **kwargs)


def build_experiment_limits(*args, **kwargs):
    from .limits import build_experiment_limits as implementation
    return implementation(*args, **kwargs)

