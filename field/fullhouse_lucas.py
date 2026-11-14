"""Compatibility entry point for the packaged Fullhouse finalist."""

import importlib.util
from pathlib import Path


source = Path(__file__).resolve().parents[1] / 'packaging' / 'lucas_bot_packaged.py'
spec = importlib.util.spec_from_file_location('lucas_bot_packaged', source)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
Agent = module.Agent
EQUITY_BACKEND = module.EQUITY_BACKEND
