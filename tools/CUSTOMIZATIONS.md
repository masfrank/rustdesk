# Fork customizations

This repository is a fork of [rustdesk/rustdesk](https://github.com/rustdesk/rustdesk) that ships a
private-server build. Everything not listed here is upstream, unmodified.

The changes are deliberately kept small so a new upstream release can be re-based instead of merged.
`tools/apply-custom.py` re-applies all of them to a fresh upstream tree.

## What is customized

| Area | Change | Where |
| --- | --- | --- |
| Service ports | `21114-21119` → `31264-31269` | `tools/apply-custom.py` rewrites every literal in `src/`, `libs/base/`, `flutter/lib/` and `flutter/test/` |
| Rendezvous server, public key | read from `CUSTOM_RENDEZVOUS_SERVER` / `CUSTOM_RS_PUB_KEY` at build time | `libs/hbb_common` submodule (see `masfrank/hbb_common`, branch `custom-*`) |
| API server | read from `CUSTOM_API_SERVER` at build time | `src/common.rs`, `get_api_server_` |
| CI | the three `CUSTOM_*` settings come from repository secrets | `.github/workflows/ci.yml`, `flutter-build.yml` |
| Nightly | scheduled build disabled | `.github/workflows/flutter-nightly.yml` |
| UI | update card hidden, public-server setup hint hidden | `desktop_home_page.dart`, `connection_page.dart` |

`libs/hbb_common` is a **submodule pinned to `masfrank/hbb_common`**, not a vendored folder. Keep it
that way: upstream changes that pointer on almost every release, and a vendored folder conflicts on
every single sync.

Port literals that are only arbitrary test fixtures — for example the filename-sanitisation cases in
`libs/scrap/src/common/record.rs` — are intentionally left alone; the shift only matters where the
value is an actual service port.

## Required repository secrets

| Secret | Used for |
| --- | --- |
| `CUSTOM_RENDEZVOUS_SERVER` | rendezvous/relay host baked into the binary |
| `CUSTOM_RS_PUB_KEY` | public key of the self-hosted server |
| `CUSTOM_API_SERVER` | API server URL, e.g. `https://api.example.com` |

The build fails on purpose when one of them is missing — `env!` is used instead of `option_env!` so a
misconfigured build can never silently fall back to the public RustDesk servers.

For local builds, export them first:

```sh
export CUSTOM_RENDEZVOUS_SERVER=rs.example.com
export CUSTOM_RS_PUB_KEY=...
export CUSTOM_API_SERVER=https://api.example.com
```

## Syncing to a new upstream release

1. Pick the upstream tag, e.g. `1.5.3`, and create the branch:

   ```sh
   git fetch upstream --tags
   git checkout -b upstream-1.5.3 1.5.3
   ```

2. Bump the submodule to a `custom-*` commit of `masfrank/hbb_common` built on the commit that the
   new upstream tag pins (see that repo's `FORK.md`):

   ```sh
   git -C libs/hbb_common fetch origin
   git -C libs/hbb_common checkout custom-1.5.3
   ```

3. Re-apply the in-tree changes and verify:

   ```sh
   python3 tools/apply-custom.py
   ```

   The script fails loudly when upstream moved something it depends on (the `buildHelpCards` anchor,
   the `setupServerWidget` offstage guard, the `admin.rustdesk.com` fallback). Fix the script and the
   tree together in that case.

4. Review and commit:

   ```sh
   git diff --stat
   git add -A && git commit -m "sync: rustdesk 1.5.3 with custom server settings"
   ```

## Why not merge upstream?

`git merge upstream/master` on this fork produces well over a hundred conflicts, most of them in
`src/lang/*.rs`, because the fork's history contains a squashed upstream sync that git cannot match
against the original commits. Re-applying the patch set onto a clean upstream tree touches ~60 files
with no conflicts at all.
