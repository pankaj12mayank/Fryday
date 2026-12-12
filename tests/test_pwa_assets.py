"""Guard the service-worker precache against drifting from the real SPA assets."""

import posixpath
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"


def _precache() -> set[str]:
    source = (STATIC / "sw.js").read_text(encoding="utf-8")
    block = re.search(r"const PRECACHE = \[(.*?)\];", source, re.S)
    assert block, "PRECACHE list not found in sw.js"
    return set(re.findall(r'"([^"]+)"', block.group(1)))


def _module_graph() -> set[str]:
    seen: set[str] = set()

    def walk(rel: str) -> None:
        if rel in seen:
            return
        seen.add(rel)
        source = (STATIC / rel).read_text(encoding="utf-8")
        for match in re.finditer(r'from\s+["\'](\.[^"\']+)["\']', source):
            target = posixpath.normpath(posixpath.join(posixpath.dirname(rel), match.group(1)))
            if not target.endswith(".js"):
                target += ".js"
            walk(target)

    walk("js/app.js")
    return {f"/static/{path}" for path in seen}


def test_service_worker_precaches_the_full_module_graph():
    missing = sorted(_module_graph() - _precache())
    assert not missing, f"Missing from sw.js PRECACHE: {missing}"


def test_service_worker_precaches_index_entry_assets():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assets = {
        asset
        for asset in re.findall(r'(?:src|href)="(/static/[^"]+)"', html)
        if asset.endswith((".js", ".css"))
    }
    missing = sorted(assets - _precache())
    assert not missing, f"Entry assets missing from sw.js PRECACHE: {missing}"
