#!/usr/bin/env python3
"""Sync this fork with the latest rustdesk upstream and re-apply the customizations.

Run from the repository root, on the branch you want to advance (normally `master`).

The merge is deliberately one-sided: when upstream and this fork touch the same lines,
upstream wins and `tools/apply-custom.py` re-applies the customization afterwards. That is
what makes the sync unattended - there is nothing to resolve by hand, because the script
reconstructs the custom part from scratch and fails loudly if upstream moved an anchor it
depends on.

Environment:
    SYNC_TOKEN   optional, token with push access to the hbb_common fork (CI only)
"""

import os
import re
import subprocess
import sys

UPSTREAM_URL = "https://github.com/rustdesk/rustdesk"
UPSTREAM_BRANCH = "master"
HBB = "libs/hbb_common"
HBB_BRANCH = "rolling"
# Files the hbb_common fork carries on top of upstream; preserved across rebases.
HBB_EXTRA = ["tools", "FORK.md"]

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(cmd, cwd=ROOT, check=True, capture=True):
    r = subprocess.run(
        cmd,
        cwd=cwd,
        shell=isinstance(cmd, str),
        text=True,
        capture_output=capture,
    )
    if check and r.returncode != 0:
        out = (r.stdout or "") + (r.stderr or "")
        raise SystemExit("command failed: %s\n%s" % (cmd, out.strip()))
    return r


def out(cmd, cwd=ROOT):
    return run(cmd, cwd=cwd).stdout.strip()


def ensure_upstream_remote():
    remotes = out("git remote").split()
    if "upstream" not in remotes:
        run(["git", "remote", "add", "upstream", UPSTREAM_URL])
    run(["git", "fetch", "upstream", UPSTREAM_BRANCH])


def merge_upstream():
    """Merge upstream, taking upstream's side on every conflict. Returns True if it merged."""
    head = out("git rev-parse HEAD")
    target = out("git rev-parse upstream/" + UPSTREAM_BRANCH)
    if head == target:
        print("upstream is identical to HEAD, nothing to merge")
        return False
    base = run(["git", "merge-base", "HEAD", target]).stdout.strip()
    if base == target:
        print("upstream/%s is already contained in HEAD" % UPSTREAM_BRANCH)
        return False

    r = run(["git", "merge", "--no-commit", "--no-ff", "upstream/" + UPSTREAM_BRANCH], check=False)
    if r.returncode == 0:
        print("merged cleanly")
        return True

    conflicts = [
        p
        for p in run(["git", "diff", "--name-only", "--diff-filter=U"]).stdout.splitlines()
        if p.strip()
    ]
    print("resolving %d conflict(s) in favour of upstream" % len(conflicts))
    for path in conflicts:
        if path == HBB:
            continue
        taken = run(["git", "checkout", "--theirs", "--", path], check=False)
        if taken.returncode != 0:
            run(["git", "rm", "-q", "-f", "--ignore-unmatch", path], check=False)
        run(["git", "add", "--", path])

    # The submodule gitlink is handled explicitly below, never through a conflict checkout.
    pinned = out("git rev-parse upstream/%s:%s" % (UPSTREAM_BRANCH, HBB))
    run(["git", "update-index", "--add", "--cacheinfo", "160000,%s,%s" % (pinned, HBB)])
    return True


def sync_submodule():
    """Point libs/hbb_common at a patched commit of the fork, built on upstream's pin."""
    pinned = out("git rev-parse upstream/%s:%s" % (UPSTREAM_BRANCH, HBB))
    hbb = os.path.join(ROOT, HBB)
    if not os.path.isdir(hbb):
        run(["git", "submodule", "update", "--init", "--recursive", HBB])

    if run(["git", "fetch", "origin", pinned], cwd=hbb, check=False).returncode != 0:
        run(["git", "fetch", "origin"], cwd=hbb, check=False)
    if run(["git", "cat-file", "-e", pinned], cwd=hbb, check=False).returncode != 0:
        raise SystemExit("%s: upstream pin %s not found in the fork" % (HBB, pinned))

    remote = run(["git", "rev-parse", "origin/" + HBB_BRANCH], cwd=hbb, check=False)
    remote_tip = remote.stdout.strip() if remote.returncode == 0 else ""
    if remote_tip and run(["git", "merge-base", "--is-ancestor", pinned, remote_tip], cwd=hbb, check=False).returncode == 0:
        # The fork branch already sits on top of this pin: reuse it instead of rebuilding.
        run(["git", "checkout", "-B", HBB_BRANCH, remote_tip], cwd=hbb)
    else:
        run(["git", "checkout", "-B", HBB_BRANCH, pinned], cwd=hbb)
        # Carry the fork's own tooling forward; it is not part of upstream.
        for extra in HBB_EXTRA:
            run(["git", "checkout", "origin/" + HBB_BRANCH, "--", extra], cwd=hbb, check=False)

    patch = os.path.join(hbb, "tools", "apply-custom.py")
    if os.path.isfile(patch):
        r = run([sys.executable, patch], cwd=hbb, check=False)
        print(r.stdout.strip())
        if r.returncode != 0:
            raise SystemExit("hbb_common customization failed: " + (r.stderr or "").strip())
    else:
        raise SystemExit("%s: tools/apply-custom.py missing in the fork" % HBB)

    upstream = out("git rev-parse --short upstream/" + UPSTREAM_BRANCH)
    if out("git status --porcelain", cwd=hbb):
        run(["git", "add", "-A"], cwd=hbb)
        run(
            [
                "git",
                "commit",
                "-q",
                "-m",
                "custom: env-based servers and 312xx ports for rustdesk %s" % upstream,
            ],
            cwd=hbb,
        )
    head = out("git rev-parse HEAD", cwd=hbb)
    if not remote_tip or remote_tip != head:
        run(["git", "push", "-q", "-f", "origin", HBB_BRANCH], cwd=hbb)
        print("%s: pushed %s -> %s" % (HBB, head[:9], HBB_BRANCH))
    else:
        print("%s: %s already on %s" % (HBB, head[:9], HBB_BRANCH))

    run(["git", "add", HBB])
    return head


def main():
    branch = out("git rev-parse --abbrev-ref HEAD")
    if branch in ("HEAD", ""):
        raise SystemExit("detached HEAD: check out a branch before syncing")

    ensure_upstream_remote()
    merged = merge_upstream()

    hbb_head = sync_submodule()

    r = run([sys.executable, os.path.join(ROOT, "tools", "apply-custom.py")], check=False)
    print(r.stdout.strip())
    if r.returncode != 0:
        raise SystemExit("in-tree customization failed: " + (r.stderr or "").strip())

    if not out("git status --porcelain"):
        print("nothing to commit")
        return 0

    upstream = out("git rev-parse --short upstream/" + UPSTREAM_BRANCH)
    msg = "sync: upstream %s" % upstream
    if merged:
        msg = "sync: merge upstream %s and re-apply customizations" % upstream
    run(["git", "add", "-A"])
    run(["git", "commit", "-q", "-m", msg, "-m", "%s pins %s @ %s" % (HBB, HBB_BRANCH, hbb_head[:9])])
    print("committed on %s: %s" % (branch, msg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
