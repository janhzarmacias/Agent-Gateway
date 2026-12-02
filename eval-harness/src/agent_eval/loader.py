"""Resolve `module:attribute` references for agents and judges."""

from __future__ import annotations

import importlib
import inspect
import os
import sys
from typing import Any


def load_object(spec: str) -> Any:
    """Import `package.module:name`. Classes are instantiated; anything else is returned as is.

    The current working directory is searched first so project-local adapters work.
    """
    if ":" not in spec:
        raise ValueError(f"expected 'module:attribute', got '{spec}'")
    module_name, attr = spec.split(":", 1)
    cwd = os.getcwd()
    if cwd not in sys.path:
        sys.path.insert(0, cwd)
    obj = getattr(importlib.import_module(module_name), attr)
    return obj() if inspect.isclass(obj) else obj
