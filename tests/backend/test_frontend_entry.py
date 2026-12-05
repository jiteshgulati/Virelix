"""The application document's module preloads must match the entry module's static imports.

``index.html`` lists the static import graph of ``main.js`` as ``modulepreload`` hints so a browser
fetches it in parallel. A stale or missing entry would waste a request or bring back a round trip
per import level, so this test recomputes the graph from the source.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
STATIC_IMPORT = re.compile(r'^\s*(?:import|export)\s[^;]*?from\s+"(\.{1,2}/[^"]+)"|^\s*import\s+"(\.{1,2}/[^"]+)"', re.M)
PRELOAD = re.compile(r'<link rel="modulepreload" href="(/assets/js/[^"]+)">')


def static_closure(entry: Path) -> set[str]:
    seen: set[Path] = set()
    stack = [entry.resolve()]
    while stack:
        module = stack.pop()
        if module in seen:
            continue
        seen.add(module)
        for match in STATIC_IMPORT.finditer(module.read_text(encoding="utf-8")):
            stack.append((module.parent / (match.group(1) or match.group(2))).resolve())
    return {"/" + module.relative_to(FRONTEND.resolve()).as_posix() for module in seen}


class ModulePreloadTests(unittest.TestCase):
    def test_preloads_are_exactly_the_static_import_graph_of_the_entry_module(self):
        html = (FRONTEND / "index.html").read_text(encoding="utf-8")
        preloads = PRELOAD.findall(html)
        self.assertEqual(len(preloads), len(set(preloads)), "duplicate modulepreload hints")
        self.assertEqual(set(preloads), static_closure(FRONTEND / "assets" / "js" / "main.js"))
        for href in preloads:
            self.assertTrue((FRONTEND / href.lstrip("/")).is_file(), href)

    def test_preloads_precede_the_entry_script(self):
        html = (FRONTEND / "index.html").read_text(encoding="utf-8")
        self.assertLess(html.rindex('rel="modulepreload"'), html.index('<script type="module" src="/assets/js/main.js">'))


if __name__ == "__main__":
    unittest.main()
