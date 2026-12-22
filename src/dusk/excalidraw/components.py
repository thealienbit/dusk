"""Build self-contained HTML pages from a project's own UI components, to show inside a drawing.

A project keeps its UI next to its diagram modules:

    ui/tokens.css               colors, fonts and spacing, shared by every page
    ui/components/button.html   one component: HTML, plus its CSS in a <style> tag
    ui/screens/orders.html      one screen, built from components

A page reuses a component with `<use-component name="button" label="Save"></use-component>`. The
other attributes fill the placeholders in the component's file: `{{label}}` must be given, and
`{{variant|primary}}` has a default. HTML between the tags goes where the component has `{{content}}`.
An `id` goes on the component's first tag, unless the component has an `{{id}}` placeholder itself.
"""

from __future__ import annotations

import html
import re
from pathlib import Path

from dusk.core.vault import VaultError

# Excalidraw lets scripts run inside a live element. This stops them, and anything from the internet.
_POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; form-action 'none'"
# Without this base, a link such as href="#" would load Dusk itself inside the screen.
_HEAD = f'<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="{_POLICY}"><base href="about:srcdoc">'
_BASE_CSS = "*{box-sizing:border-box}body{margin:0;background:#fff}"

_SOURCE = re.compile(r"(screens|components)/([A-Za-z0-9][\w-]*)")
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_STYLE = re.compile(r"<style\b[^>]*>(.*?)</style\s*>\s*", re.DOTALL | re.IGNORECASE)
_USE = re.compile(r"""<use-component\b((?:"[^"]*"|'[^']*'|[^>"'])*)>|</use-component\s*>""", re.IGNORECASE)
_ATTRIBUTE = re.compile(r"""\s*([\w-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_PLACEHOLDER = re.compile(r"\{\{\s*([\w-]+)\s*(?:\|([^{}]*))?\}\}")
_FIRST_TAG = re.compile(r"\A<[A-Za-z][\w-]*")
_BLOCKED = (
    (re.compile(r"<script\b", re.IGNORECASE), "has a <script>, but scripts do not run in a drawing"),
    (
        re.compile(
            r"""<link\b|@import\b|<[^>]*\ssrc\s*=(?!\s*["']?data:)|url\((?!\s*["']?(?:data:|\#))""", re.IGNORECASE
        ),
        "loads another file, which a drawing cannot do; put CSS in <style>, and images in inline SVG or a data: URL",
    ),
)


def build_page(ui_dir: Path, source: str, values: dict[str, str] | None = None) -> str:
    """Return the complete HTML page for `screens/<name>` or `components/<name>`."""
    match = _SOURCE.fullmatch(source)
    if match is None:
        raise VaultError(f"unknown UI source {source!r}; use 'screens/<name>' or 'components/<name>'")
    builder = _PageBuilder(ui_dir)
    chain = (match[2],) if match[1] == "components" else ()
    body = builder.build(source, values or {}, "", chain, used_by="the diagram")
    tokens = ui_dir / "tokens.css"
    css = "\n".join([_BASE_CSS, tokens.read_text(encoding="utf-8") if tokens.is_file() else "", *builder.styles])
    page = f"<!doctype html><html><head>{_HEAD}<style>{css}</style></head><body>{body}</body></html>"
    for pattern, problem in _BLOCKED:
        if pattern.search(page):
            raise VaultError(f"{source} {problem}")
    return page


class _PageBuilder:
    """Expands components into plain HTML and collects the CSS of each one once."""

    def __init__(self, ui_dir: Path) -> None:
        self.ui_dir = ui_dir
        self.styles: list[str] = []

    def build(self, source: str, values: dict[str, str], content: str, chain: tuple[str, ...], used_by: str) -> str:
        """Fill in one file and expand the components inside it. `chain` is the components around it."""
        text = self._read(source, used_by)
        own_id = None
        if chain and "id" in values and "id" not in {match[1] for match in _PLACEHOLDER.finditer(text)}:
            own_id = values["id"]
            values = {name: value for name, value in values.items() if name != "id"}
        text = _fill(text, values, content, source)
        own_styles = [css.strip() for css in _STYLE.findall(text)]
        body = self._expand(_STYLE.sub("", text), chain, source).strip()
        if own_id is not None:
            body, added = _FIRST_TAG.subn(lambda tag: f'{tag[0]} id="{html.escape(own_id)}"', body, count=1)
            if not added:
                raise VaultError(f"{source} starts with text, so it has no tag to put the id {own_id!r} on")
        # Added after the components inside it, so that a page can override the styles of its parts.
        self.styles += [css for css in own_styles if css not in self.styles]
        return body

    def _read(self, source: str, used_by: str) -> str:
        path = self.ui_dir / f"{source}.html"
        if not path.is_file():
            known = sorted(p.stem for p in path.parent.glob("*.html"))
            raise VaultError(f"{used_by} uses {source}, but {path} does not exist; found: {', '.join(known) or 'none'}")
        return _COMMENT.sub("", path.read_text(encoding="utf-8"))

    def _expand(self, text: str, chain: tuple[str, ...], where: str) -> str:
        """Replace every outermost <use-component>; the ones inside it are handled when it is built."""
        out: list[str] = []
        done = depth = 0
        opening: re.Match[str] | None = None
        for tag in _USE.finditer(text):
            closes = tag[1] is None
            if depth == 0:
                if closes:
                    raise VaultError(f"{where} has a </use-component> without an opening tag")
                out.append(text[done : tag.start()])
                done = tag.end()
                if tag[1].rstrip().endswith("/"):
                    out.append(self._component(tag[1].rstrip()[:-1], "", chain, where))
                else:
                    opening, depth = tag, 1
            elif closes:
                depth -= 1
                if depth == 0 and opening is not None:
                    out.append(self._component(opening[1], text[opening.end() : tag.start()], chain, where))
                    done = tag.end()
            elif not tag[1].rstrip().endswith("/"):
                depth += 1
        if depth:
            raise VaultError(f"{where} has a <use-component> that is never closed")
        return "".join(out) + text[done:]

    def _component(self, attributes: str, inner: str, chain: tuple[str, ...], where: str) -> str:
        values = _attributes(attributes, where)
        name = values.pop("name", "")
        if not _SOURCE.fullmatch(f"components/{name}"):
            raise VaultError(f"{where} has a <use-component> without a valid name: {name!r}")
        if name in chain:
            raise VaultError(f"component {name} uses itself: {' -> '.join((*chain, name))}")
        content = self._expand(inner, chain, where).strip()
        return self.build(f"components/{name}", values, content, (*chain, name), used_by=where)


def _attributes(text: str, where: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for name, double, single in _ATTRIBUTE.findall(text):
        if name in values:
            hint = "; name picks the component, so call its placeholder something else" if name == "name" else ""
            raise VaultError(f"{where} has a <use-component> with {name} twice{hint}")
        values[name] = html.unescape(double or single)
    rest = _ATTRIBUTE.sub("", text).strip()
    if rest:
        raise VaultError(f'{where} has a <use-component> with an attribute not written as name="value": {rest}')
    return values


def _fill(text: str, values: dict[str, str], content: str, where: str) -> str:
    """Put values in the placeholders. A missing value, or one that has no placeholder, is an error."""
    names = {match[1] for match in _PLACEHOLDER.finditer(text)}
    unknown = sorted(set(values) - (names - {"content"}))
    if unknown:
        raise VaultError(f"{where} has no placeholder for {', '.join(unknown)}")
    if content and "content" not in names:
        raise VaultError(f"{where} is given HTML between its tags, but has no {{{{content}}}} placeholder")

    def value(match: re.Match[str]) -> str:
        name, default = match[1], match[2]
        if name == "content":
            return content or default or ""
        if name in values:
            return html.escape(str(values[name]))
        if default is None:
            raise VaultError(f"{where} needs a value for {name}; or give it a default: {{{{{name}|text}}}}")
        return html.escape(default)

    return _PLACEHOLDER.sub(value, text)
