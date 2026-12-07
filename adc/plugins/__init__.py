"""Plugin runtime (the honest version of the spec's §16).

The document describes a marketplace of sandboxed containers with human review.
That needs isolation infrastructure this project does not have on a free tier,
so what is built here is the part that is real today: a plugin is a Python
module with a manifest and one entry function, it gets a read-only copy of the
cleaned frame plus the detected column roles, and it returns a result the app
renders like any other section. A plugin that raises cannot take the report
down with it.

Manifest keys: id, name_ar, name_en, version, needs (role names it requires),
outputs, why (the shop problem it answers).
"""

import pandas as pd

from .base import PluginResult
from . import rfm


REGISTRY = [rfm]


def installed() -> list[dict]:
    """The manifests of everything in this build."""
    return [module.MANIFEST for module in REGISTRY]


def run_all(frame: pd.DataFrame, roles: dict, lang: str = "ar") -> list[PluginResult]:
    """Run every installed plugin. One failure is contained to that plugin."""
    results = []
    for module in REGISTRY:
        manifest = module.MANIFEST
        title = manifest["name_ar"] if lang == "ar" else manifest["name_en"]
        missing = [role for role in manifest.get("needs", []) if not roles.get(role)]
        if missing:
            results.append(PluginResult(manifest["id"], title,
                                        skipped=("محتاج عمود " if lang == "ar" else "needs a ")
                                        + ", ".join(missing)))
            continue
        try:
            result = module.run(frame.copy(), roles, lang)
        except Exception as exc:  # a broken plugin must not break the report
            detail = f"{type(exc).__name__}: {exc}"
            results.append(PluginResult(manifest["id"], title, skipped=detail))
            continue
        result.plugin_id = manifest["id"]
        result.title = title
        results.append(result)
    return results
