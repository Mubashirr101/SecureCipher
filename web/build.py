"""Build the SecureCipher web app into web/dist (standard library only).

    python web/build.py [--version 2.2.0] [--out web/dist]

Produces:
  index.html          the whole app in one file (styles, scripts and images inlined)
  SecureCipher.html   the same file, for downloading and opening offline from disk
  sw.js, manifest.webmanifest, icons/   offline support and "install" on phones

Every inline script and style is pinned in a Content-Security-Policy by its SHA-256
hash, and connect-src is 'none': the page cannot send data anywhere.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "src"
ROOT = HERE.parent

EYE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#000" stroke-width="2" '
       'stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/>'
       '<circle cx="12" cy="12" r="3"/></svg>')
EYE_OFF = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#000" stroke-width="2" '
           'stroke-linecap="round" stroke-linejoin="round"><path d="M10.6 5.1A10.4 10.4 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-2.6 3.4"/>'
           '<path d="M6.6 6.6C3.9 8.4 2 12 2 12s3.6 7 10 7a9.7 9.7 0 0 0 5.4-1.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>'
           '<path d="m2 2 20 20"/></svg>')


def data_uri(mime: str, data: bytes) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def sha256_source(text: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"


def read_version() -> str:
    m = re.search(r'__version__\s*=\s*"([^"]+)"', (ROOT / "securecipher" / "__init__.py").read_text())
    return m.group(1) if m else "dev"


def build(out: Path, version: str) -> None:
    html = (SRC / "index.html").read_text(encoding="utf-8")

    def inline(m: re.Match) -> str:
        text = (SRC / m.group(1)).read_text(encoding="utf-8")
        if "</script" in text.lower() or "</style" in text.lower():
            sys.exit(f"{m.group(1)} contains a closing tag and can't be inlined")
        return text

    html = re.sub(r"/\*@inline ([\w./-]+)\*/", inline, html)
    html = html.replace("__VERSION__", version)

    # images used by the stylesheet become data URIs, so the single file needs nothing else
    css_vars = (":root{"
                f"--shield:url({data_uri('image/png', (SRC / 'icons/shield-mask.png').read_bytes())});"
                f"--eye:url({data_uri('image/svg+xml', EYE.encode())});"
                f"--eye-off:url({data_uri('image/svg+xml', EYE_OFF.encode())})"
                "}")
    html = html.replace("<style>", "<style>" + css_vars, 1)
    html = html.replace("__ICON_DATA__", data_uri("image/png", (SRC / "icons/favicon-64.png").read_bytes()))

    scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.S)
    styles = re.findall(r"<style>(.*?)</style>", html, flags=re.S)
    # check the markup only: library code may contain such text inside its own strings
    shell = re.sub(r"<script>.*?</script>", "", html, flags=re.S)
    if "<script " in shell or 'style="' in shell:
        sys.exit("external scripts or inline style attributes are not allowed by the CSP")
    csp = "; ".join([
        "default-src 'none'",
        "script-src " + " ".join(sha256_source(s) for s in scripts),
        "style-src " + " ".join(sha256_source(s) for s in styles),
        "img-src 'self' data: blob:",
        "manifest-src 'self'",
        "worker-src 'self'",
        "connect-src 'none'",
        "base-uri 'none'",
        "form-action 'none'",
        "object-src 'none'",
    ])
    html = html.replace("__CSP__", csp)
    leftover = re.findall(r"__[A-Z_]+__|/\*@inline", html)
    if leftover:
        sys.exit(f"unfilled placeholders: {leftover}")

    if out.exists():
        shutil.rmtree(out)
    (out / "icons").mkdir(parents=True)
    (out / "index.html").write_text(html, encoding="utf-8")
    (out / "SecureCipher.html").write_text(html, encoding="utf-8")
    build_id = hashlib.sha256(html.encode()).hexdigest()[:12]
    (out / "sw.js").write_text((SRC / "sw.js").read_text(encoding="utf-8").replace("__BUILD__", build_id), encoding="utf-8")
    shutil.copy(SRC / "manifest.webmanifest", out / "manifest.webmanifest")
    for name in ("icon-192.png", "icon-512.png", "maskable-512.png"):
        shutil.copy(SRC / "icons" / name, out / "icons" / name)
    (out / ".nojekyll").write_text("")
    print(f"Built SecureCipher web {version} -> {out} ({len(html) // 1024} KB, build {build_id})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", default=read_version())
    ap.add_argument("--out", type=Path, default=HERE / "dist")
    a = ap.parse_args()
    build(a.out.resolve(), a.version)


if __name__ == "__main__":
    main()
