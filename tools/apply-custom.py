#!/usr/bin/env python3
"""Re-apply the masfrank/rustdesk customizations onto a fresh upstream tree.

Usage (from the repository root):

    python3 tools/apply-custom.py            # apply everything, then verify
    python3 tools/apply-custom.py --check    # verify only, non-zero exit when incomplete

What it covers:

  1. Service ports move off the public 21114-21119 range to 31264-31269, everywhere
     in this tree (Rust, Dart, the legacy Sciter UI and the translations).
  2. The default API server comes from the build-time CUSTOM_API_SERVER.
  3. The CUSTOM_* server settings are injected into the CI workflows.
  4. The update card and the public-server setup hint are hidden.
  5. The nightly schedule is dropped.

Not covered here: libs/hbb_common is a submodule pinned to masfrank/hbb_common, which
carries the rendezvous server / public key / port constants itself. See that repo's
FORK.md before bumping the pointer.
"""

import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PORT_MAP = {
    "21114": "31264",
    "21115": "31265",
    "21116": "31266",
    "21117": "31267",
    "21118": "31268",
    "21119": "31269",
}
PORT_RE = re.compile(r"2111[4-9]")

# Directories walked for port literals. libs/hbb_common is a submodule and is skipped.
SCAN_DIRS = ["src", "libs/base", "flutter/lib", "flutter/test"]
SCAN_EXTS = {".rs", ".dart", ".tis"}
SKIP_DIRS = {"target", "build", ".dart_tool", ".git", "node_modules", "hbb_common"}

API_FILE = "src/common.rs"
API_OLD = '    "https://admin.rustdesk.com".to_owned()\n'
API_NEW = (
    "    // Custom API server, injected at build time from GitHub Actions secrets\n"
    '    env!("CUSTOM_API_SERVER").to_owned()\n'
)


WORKFLOWS = [".github/workflows/ci.yml", ".github/workflows/flutter-build.yml"]
ENV_BLOCK = (
    "  # Custom server configuration\n"
    '  CUSTOM_RENDEZVOUS_SERVER: "${{ secrets.CUSTOM_RENDEZVOUS_SERVER }}"\n'
    '  CUSTOM_RS_PUB_KEY: "${{ secrets.CUSTOM_RS_PUB_KEY }}"\n'
    '  CUSTOM_API_SERVER: "${{ secrets.CUSTOM_API_SERVER }}"\n'
)

NIGHTLY = ".github/workflows/flutter-nightly.yml"
NIGHTLY_RE = re.compile(r"^  schedule:\n(?:^ {4}.*\n)*", re.M)

HOME_PAGE = "flutter/lib/desktop/pages/desktop_home_page.dart"
HOME_ANCHOR = re.compile(r"^([ \t]*)Widget buildHelpCards\(String updateUrl\) \{\n", re.M)
HOME_MARK = "updateUrl = '';"

CONN_PAGE = "flutter/lib/desktop/pages/connection_page.dart"
CONN_RE = re.compile(
    r"([ \t]*)offstage: !\(!_svcStopped\.value &&\s*\n"
    r"\s*stateGlobal\.svcStatus\.value == SvcStatus\.ready &&\s*\n"
    r"\s*_svcIsUsingPublicServer\.value\),"
)


def read(path):
    """Return the file text with newlines normalized to \\n."""
    with open(path, encoding="utf-8", newline="") as f:
        raw = f.read()
    return raw.replace("\r\n", "\n")


def write(path, text, newline=None):
    if newline is None:
        with open(path, "rb") as f:
            newline = "\r\n" if b"\r\n" in f.read(4096) else "\n"
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text.replace("\n", newline))


def rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


def walk_files():
    for top in SCAN_DIRS:
        base = os.path.join(ROOT, top)
        for root, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for name in files:
                if os.path.splitext(name)[1] in SCAN_EXTS:
                    yield os.path.join(root, name)


def apply_ports():
    changed = 0
    for path in walk_files():
        src = read(path)
        new, n = PORT_RE.subn(lambda m: PORT_MAP[m.group(0)], src)
        if n:
            write(path, new)
            changed += n
    return changed


def apply_api_server():
    path = os.path.join(ROOT, API_FILE)
    src = read(path)
    if API_NEW in src:
        return 0
    n = src.count(API_OLD)
    if n != 1:
        raise SystemExit(
            "%s: expected exactly one %r line, found %d - upstream changed shape"
            % (API_FILE, API_OLD.strip(), n)
        )
    write(path, src.replace(API_OLD, API_NEW))
    return 1


def apply_workflows():
    changed = 0
    for name in WORKFLOWS:
        path = os.path.join(ROOT, name)
        src = read(path)
        if "CUSTOM_RENDEZVOUS_SERVER" in src:
            continue
        lines = src.splitlines(True)
        for i, line in enumerate(lines):
            if line.rstrip("\n") == "env:":
                lines.insert(i + 1, ENV_BLOCK)
                write(path, "".join(lines))
                changed += 1
                break
        else:
            raise SystemExit("%s: no top-level env: block found - upstream changed shape" % name)
    return changed


def apply_nightly():
    path = os.path.join(ROOT, NIGHTLY)
    src = read(path)
    new, n = NIGHTLY_RE.subn("", src)
    if n:
        write(path, new)
    return n


def apply_ui():
    changed = 0

    path = os.path.join(ROOT, HOME_PAGE)
    src = read(path)
    if HOME_MARK not in src:
        m = HOME_ANCHOR.search(src)
        if not m:
            raise SystemExit("%s: buildHelpCards anchor not found - upstream changed shape" % HOME_PAGE)
        indent = m.group(1)
        insert = "%s  // fork: never show the update card\n%s  %s\n" % (indent, indent, HOME_MARK)
        src = src[: m.end()] + insert + src[m.end() :]
        write(path, src)
        changed += 1

    path = os.path.join(ROOT, CONN_PAGE)
    src = read(path)
    new, n = CONN_RE.subn(lambda m: m.group(1) + "// fork: hide the public-server setup guide\n" + m.group(1) + "offstage: true,", src)
    if n:
        write(path, new)
        changed += 1
    elif "offstage: true," not in src:
        raise SystemExit("%s: setupServerWidget offstage guard not found - upstream changed shape" % CONN_PAGE)

    return changed


def check():
    problems = []

    leftovers = []
    for path in walk_files():
        for num, line in enumerate(read(path).splitlines(), 1):
            if PORT_RE.search(line):
                leftovers.append("%s:%d" % (rel(path), num))
    if leftovers:
        problems.append("old port literals remain: " + ", ".join(leftovers[:10]))

    if API_NEW not in read(os.path.join(ROOT, API_FILE)):
        problems.append("%s: custom API server fallback missing" % API_FILE)

    for name in WORKFLOWS:
        if "CUSTOM_RENDEZVOUS_SERVER" not in read(os.path.join(ROOT, name)):
            problems.append("%s: CUSTOM_* env missing" % name)

    if HOME_MARK not in read(os.path.join(ROOT, HOME_PAGE)):
        problems.append("%s: update card not hidden" % HOME_PAGE)

    if "offstage: true," not in read(os.path.join(ROOT, CONN_PAGE)):
        problems.append("%s: setup hint not hidden" % CONN_PAGE)

    if "cron:" in read(os.path.join(ROOT, NIGHTLY)):
        problems.append("%s: nightly schedule still active" % NIGHTLY)

    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="verify only, do not modify files")
    args = ap.parse_args()

    if not args.check:
        print("ports: %d literals rewritten" % apply_ports())
        print("api server: %d file patched" % apply_api_server())
        print("workflows: %d files patched" % apply_workflows())
        print("nightly: %d schedule removed" % apply_nightly())
        print("ui: %d files patched" % apply_ui())

    problems = check()
    if problems:
        for p in problems:
            print("FAIL " + p, file=sys.stderr)
        return 1
    print("OK: customizations complete")
    return 0


if __name__ == "__main__":
    sys.exit(main())
