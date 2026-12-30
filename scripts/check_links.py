#!/usr/bin/env python3
"""Check the links in the built site so a broken one cannot ship.

Internal links (pages, assets, #anchors) are checked across the whole site: it
is fast, offline, and catches a page whose rename breaks links elsewhere.
External links are checked only on the pages passed as arguments, so a PR is
not failed by a third-party site that went down on an untouched page.

Usage:  pnpm build && python3 scripts/check_links.py [src/content/docs/<page>.mdx ...]
Runs in CI on every pull request that touches the guide; see
.github/workflows/check-links.yml.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
DOCS = ROOT / "src" / "content" / "docs"
SITE = "https://docs.adaptionlabs.ai"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36"

# Hosts that block scripted requests or rate-limit them. These responses mean
# "could not check", not "dead", so they warn instead of failing.
UNCHECKABLE_STATUS = {401, 403, 429, 999}

# NOTE: @stainless-api/docs links each API resource page to a "#(resource) <name>"
# anchor it never renders. That is generator output, not ours to fix here.
IGNORED_ANCHOR = re.compile(r"^\(resource\) ")

# Edit-on-GitHub links point at main, where a page added by the PR does not
# exist yet.
IGNORED_URL = re.compile(r"^https://github\.com/adaptionlabs/adaption-api-docs/edit/")

# Colab answers 200 for any notebook path, and github.com rate-limits anonymous
# runners. Both are checked through the GitHub contents API instead.
GITHUB_FILE = re.compile(
    r"^https://(?:colab\.research\.google\.com/github|github\.com)/"
    r"([^/]+)/([^/]+)/(?:blob|tree)/([^/]+)/([^?#]+)"
)


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.ids: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        for key in ("id", "name"):
            if a.get(key):
                self.ids.add(a[key])
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        if tag in ("img", "source") and a.get("src"):
            self.links.append(a["src"])


def url_of(html: Path) -> str:
    return "/" + re.sub(r"index\.html$", "", html.relative_to(DIST).as_posix())


def load_pages() -> dict[str, Page]:
    pages = {}
    for html in DIST.rglob("*.html"):
        page = Page()
        page.feed(html.read_text(encoding="utf8"))
        pages[url_of(html)] = page
    return pages


def load_redirects() -> dict[str, str]:
    config = json.loads((ROOT / "vercel.json").read_text())
    return {
        r["source"].replace("{/}?", "").rstrip("/"): r["destination"]
        for r in config["redirects"]
    }


def resolve(path: str) -> str | None:
    """Return the page URL a path is served from, or None if nothing is."""
    file = DIST / urllib.parse.unquote(path).lstrip("/")
    for candidate in (file, file / "index.html", file.with_name(file.name + ".html")):
        if candidate.is_file():
            return url_of(candidate) if candidate.suffix == ".html" else path
    return None


def page_url(mdx: str) -> str:
    rel = Path(mdx).resolve().relative_to(DOCS).with_suffix("").as_posix()
    rel = re.sub(r"(^|/)index$", "", rel)
    return f"/{rel}/" if rel else "/"


def check_internal(pages: dict[str, Page], redirects: dict[str, str]) -> list[str]:
    errors = []
    for src, page in sorted(pages.items()):
        for href in page.links:
            url = urllib.parse.urlparse(urllib.parse.urljoin(SITE + src, href))
            if url.netloc != urllib.parse.urlparse(SITE).netloc:
                continue
            target = resolve(url.path)
            if target is None and url.path.rstrip("/") in redirects:
                target = resolve(redirects[url.path.rstrip("/")])
            if target is None:
                errors.append(f"{src}: {href} (not found)")
                continue
            anchor = urllib.parse.unquote(url.fragment)
            if (
                anchor
                and target in pages
                and anchor not in pages[target].ids
                and not IGNORED_ANCHOR.match(anchor)
            ):
                errors.append(f"{src}: {href} (no #{anchor} on {target})")
    return errors


def fetch(url: str, headers: dict[str, str]) -> int | str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, **headers})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception as e:  # DNS failure, refused connection, timeout, TLS
        return f"{type(e).__name__}: {e}"


def check_url(url: str) -> tuple[str, int | str]:
    gh = GITHUB_FILE.match(url)
    if gh:
        owner, repo, ref, path = gh.groups()
        api = f"https://api.github.com/repos/{owner}/{repo}/contents/{path.rstrip('/')}?ref={ref}"
        token = os.environ.get("GITHUB_TOKEN")
        return url, fetch(api, {"Authorization": f"Bearer {token}"} if token else {})
    status = fetch(url, {})
    if not isinstance(status, int) or status >= 500:
        status = fetch(url, {})  # one retry for a transient blip
    return url, status


def check_external(pages: dict[str, Page], changed: list[str]) -> tuple[list[str], list[str]]:
    sources: dict[str, set[str]] = {}
    for src in changed:
        if src not in pages:
            print(f"note: {src} was not built (draft?); skipping its external links")
            continue
        for href in pages[src].links:
            url = urllib.parse.urljoin(SITE + src, href).split("#")[0]
            if url.startswith("http") and not url.startswith(SITE) and not IGNORED_URL.match(url):
                sources.setdefault(url, set()).add(src)

    errors, warnings = [], []
    with ThreadPoolExecutor(16) as pool:
        for url, status in sorted(pool.map(check_url, sources)):
            where = ", ".join(sorted(sources[url]))
            if status in UNCHECKABLE_STATUS:
                warnings.append(f"{where}: {url} ({status}, could not verify)")
            elif not isinstance(status, int) or status >= 400:
                errors.append(f"{where}: {url} ({status})")
    return errors, warnings


def main(changed_files: list[str]) -> int:
    if not DIST.is_dir():
        sys.exit("dist/ not found; run `pnpm build` first")
    pages = load_pages()
    changed = [page_url(f) for f in changed_files if f.endswith((".md", ".mdx"))]

    errors = check_internal(pages, load_redirects())
    ext_errors, warnings = check_external(pages, changed)
    errors += ext_errors

    for w in warnings:
        print(f"::warning::{w}" if os.environ.get("GITHUB_ACTIONS") else f"warning: {w}")
    for e in errors:
        print(f"::error::{e}" if os.environ.get("GITHUB_ACTIONS") else f"error: {e}")
    print(
        f"{len(pages)} pages, internal links checked site-wide, "
        f"external links checked on {len(changed)} changed page(s): "
        f"{len(errors)} broken, {len(warnings)} unverifiable"
    )
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
