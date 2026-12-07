"""The result shape every plugin returns."""

from dataclasses import dataclass, field

import pandas as pd


@dataclass
class PluginResult:
    plugin_id: str
    title: str
    note: str = ""
    rows: list = field(default_factory=list)
    table: pd.DataFrame | None = None
    skipped: str = ""
