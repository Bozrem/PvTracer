"""Adapter-based behavioral screening; a pass is not hardware qualification."""

__all__ = ["run_experiment", "reevaluate"]


def run_experiment(*args, **kwargs):
    from .engine import run_experiment as implementation
    return implementation(*args, **kwargs)


def reevaluate(*args, **kwargs):
    from .engine import reevaluate as implementation
    return implementation(*args, **kwargs)
