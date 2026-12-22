"""Find Chrome, and use it to measure where elements are in an HTML page."""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from dusk.core.vault import VaultError

# Each page gets a frame of its own size. Its scripts stay off, but this page may look inside.
_MEASURE_PAGE = """<!doctype html><meta charset="utf-8"><body><script src="pages.js"></script><script>
Promise.all(PAGES.map(([html, w, h, ids]) => new Promise((done) => {
  const frame = document.createElement('iframe');
  frame.setAttribute('sandbox', 'allow-same-origin');
  frame.style.cssText = `position:absolute;border:0;width:${w}px;height:${h}px`;
  frame.onload = () => {
    const page = frame.contentDocument;
    // Skip to the end of animations, so that nothing is measured halfway. Endless ones cannot finish.
    for (const animation of page.getAnimations()) { try { animation.finish(); } catch {} }
    done(ids.map((id) => {
      const box = page.getElementById(id)?.getBoundingClientRect();
      return box ? [box.x, box.y, box.width, box.height] : null;
    }));
  };
  frame.srcdoc = html;
  document.body.append(frame);
}))).then((found) => { document.body.innerHTML = '<pre></pre>'; document.body.firstChild.textContent = JSON.stringify(found); });
</script>"""


class PageQuery(NamedTuple):
    page: str
    w: float
    h: float
    ids: tuple[str, ...]


Box = tuple[float, float, float, float]


def find_chrome() -> str | None:
    env = os.environ.get("CHROME_PATH")
    if env and Path(env).exists():
        return env
    mac_chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if mac_chrome.exists():
        return str(mac_chrome)
    for binary in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(binary)
        if found:
            return found
    return None


@lru_cache(maxsize=32)
def measure(queries: tuple[PageQuery, ...]) -> list[dict[str, Box | None]]:
    """Return x, y, width and height of each element id per page, or None for an id that is not there.

    The result is kept, because checking, rendering and building a drawing ask for the same pages.
    """
    chrome = find_chrome()
    if chrome is None:
        raise VaultError(
            "finding an element inside a screen needs Google Chrome; install it, set CHROME_PATH, "
            "or leave out `from` so that the arrow starts at the screen"
        )
    with tempfile.TemporaryDirectory(prefix="dusk-measure-") as tmpdir:
        tmp = Path(tmpdir)
        (tmp / "pages.js").write_text("PAGES=" + json.dumps(queries), encoding="utf-8")
        (tmp / "measure.html").write_text(_MEASURE_PAGE, encoding="utf-8")
        command = [chrome, "--headless=new", "--disable-gpu", "--virtual-time-budget=10000", "--dump-dom"]
        try:
            run = subprocess.run(
                [*command, f"file://{tmp / 'measure.html'}"],
                capture_output=True, encoding="utf-8", check=False, timeout=60,
            )  # fmt: skip
        except subprocess.TimeoutExpired as error:
            raise VaultError("Chrome took too long to measure the screens") from error
    result = re.search(r"<pre>(.*?)</pre>", run.stdout, re.DOTALL)
    if result is None:
        raise VaultError(f"Chrome could not measure the screens: {run.stderr.strip()[-300:]}")
    boxes = json.loads(html.unescape(result[1]))
    return [
        {name: tuple(box) if box else None for name, box in zip(query.ids, found)}
        for query, found in zip(queries, boxes)
    ]
