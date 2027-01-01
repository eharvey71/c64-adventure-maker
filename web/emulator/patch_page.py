"""Prepares vc64web's page for the "Play on a C64" panel.

    python3 patch_page.py <vc64web index.html> <output index.html>

Four changes, each of which must apply or the build stops:
  - a content policy: scripts only from this site's own files, nothing run
    from text (no eval), no connections to other sites
  - host.js added as the first script (see that file)
  - the script that sends browsers without a WebAssembly feature to
    vc64web.github.io removed (host.js reports it to the editor instead)
  - the third-party visitor-statistics script removed
"""
import re
import sys

POLICY = "; ".join([
    "default-src 'self' data: blob:",
    # 'unsafe-inline': the page's own markup carries scripts and handlers.
    # 'wasm-unsafe-eval' lets the emulator's WebAssembly load; there is no
    # 'unsafe-eval', so text is never run as a script.
    "script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'",
    "style-src 'self' 'unsafe-inline'",
    "connect-src 'self' data: blob:",
    "worker-src 'self' blob:",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'none'",
])

HEAD = "<head><meta charset=utf-8>"
REDIRECT = re.compile(r"<script>try\{function supportsExnref\(\).*?</script>", re.S)
STATISTICS = re.compile(r"<script src=https://cloud\.umami\.is/[^>]*></script>")
OUTSIDE_SCRIPT = re.compile(r"<script[^>]*\ssrc=[\"']?(?:https?:)?//", re.I)


def patch(page):
    if page.count(HEAD) != 1:
        raise SystemExit("patch_page: the page's <head> is not where it was")
    page, n = REDIRECT.subn("", page)
    if n != 1:
        raise SystemExit("patch_page: the browser-check script was not found")
    page, n = STATISTICS.subn("", page)
    if n != 1:
        raise SystemExit("patch_page: the statistics script was not found")
    if OUTSIDE_SCRIPT.search(page):
        raise SystemExit("patch_page: the page still loads a script from another site")
    first = ('<meta http-equiv="Content-Security-Policy" content="%s">'
             "<script src=host.js></script>" % POLICY)
    return page.replace(HEAD, HEAD + first)


if __name__ == "__main__":
    source, target = sys.argv[1:3]
    with open(source, encoding="utf-8") as f:
        patched = patch(f.read())
    with open(target, "w", encoding="utf-8") as f:
        f.write(patched)
