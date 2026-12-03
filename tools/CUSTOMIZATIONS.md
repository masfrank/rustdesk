# Fork customizations

This repository is a fork of [rustdesk/rustdesk](https://github.com/rustdesk/rustdesk) that ships a
private-server build. Everything not listed here is upstream, unmodified.

The changes are deliberately kept small so a new upstream release can be re-based instead of merged.
`tools/apply-custom.py` re-applies all of them to a fresh upstream tree.

## What is customized

| Area | Change | Where |
| --- | --- | --- |
| Service ports | `21114-21119` → `31264-31269` | `tools/apply-custom.py` rewrites every literal in `src/`, `libs/base/`, `flutter/lib/` and `flutter/test/` |
| Rendezvous server, public key | read from `CUSTOM_RENDEZVOUS_SERVER` / `CUSTOM_RS_PUB_KEY` at build time | `libs/hbb_common` submodule (`masfrank/hbb_common`, branch `rolling`) |
| API server | read from `CUSTOM_API_SERVER` at build time | `src/common.rs`, `get_api_server_` |
| CI | the three `CUSTOM_*` settings come from repository secrets | `.github/workflows/ci.yml`, `flutter-build.yml` |
| Nightly | scheduled build disabled; it is dispatched by the monthly sync instead | `.github/workflows/flutter-nightly.yml` |
| Monthly | merge upstream, re-apply the patches, push, trigger the build | `.github/workflows/monthly-sync.yml`, `tools/sync-upstream.py` |
| UI | update card hidden, public-server setup hint hidden | `desktop_home_page.dart`, `connection_page.dart` |

`libs/hbb_common` is a **submodule pinned to `masfrank/hbb_common`**, not a vendored folder. Keep it
that way: upstream changes that pointer on almost every release, and a vendored folder conflicts on
every single sync.

Port literals that are only arbitrary test fixtures — for example the filename-sanitisation cases in
`libs/scrap/src/common/record.rs` — are intentionally left alone; the shift only matters where the
value is an actual service port.

## Branches

| Branch | Meaning |
| --- | --- |
| `master` | follows `upstream/master`; refreshed by the monthly sync |
| `upstream-1.5.3` | the released 1.5.3 build, frozen |

## Required repository secrets

| Secret | Used for |
| --- | --- |
| `CUSTOM_RENDEZVOUS_SERVER` | rendezvous/relay host baked into the binary |
| `CUSTOM_RS_PUB_KEY` | public key of the self-hosted server |
| `CUSTOM_API_SERVER` | API server URL, e.g. `https://api.example.com` |
| `SYNC_TOKEN` | PAT with `repo` + `workflow` scope, used by the monthly sync to push and to trigger the build |

The build fails on purpose when one of them is missing — `env!` is used instead of `option_env!` so a
misconfigured build can never silently fall back to the public RustDesk servers.

For local builds, export them first:

```sh
export CUSTOM_RENDEZVOUS_SERVER=rs.example.com
export CUSTOM_RS_PUB_KEY=...
export CUSTOM_API_SERVER=https://api.example.com
```

## Monthly sync (master)

`.github/workflows/monthly-sync.yml` runs at 03:00 UTC on the first of every month, and on demand.
It does exactly what `tools/sync-upstream.py` does locally:

1. merge `upstream/master`; **upstream wins every conflict**, because the custom part is rebuilt
   from scratch afterwards rather than preserved line by line;
2. rebase `masfrank/hbb_common@rolling` onto the commit the new upstream pins, re-apply
   `libs/hbb_common/tools/apply-custom.py`, force-push that branch;
3. run `tools/apply-custom.py` on the tree and commit;
4. push `master`, then dispatch `flutter-nightly.yml` so the build runs on the new commit.

A sync either completes or fails loudly: `apply-custom.py` refuses to run when upstream moved an
anchor it depends on (`buildHelpCards`, the `setupServerWidget` offstage guard, the
`admin.rustdesk.com` fallback). That failure is the signal to update the script, not to resolve a
merge by hand.

Run it locally with `python3 tools/sync-upstream.py` on a clean `master`.

## Syncing a release branch by hand

1. Pick the upstream tag, e.g. `1.5.3`, and create the branch:

   ```sh
   git fetch upstream --tags
   git checkout -b upstream-1.5.3 1.5.3
   ```

2. Bump the submodule to a commit of `masfrank/hbb_common` built on the commit that the new upstream
   tag pins (see that repo's `FORK.md`):

   ```sh
   git -C libs/hbb_common fetch origin
   git -C libs/hbb_common checkout custom-1.5.3
   ```

3. Re-apply the in-tree changes and verify:

   ```sh
   python3 tools/apply-custom.py
   ```

4. Review and commit:

   ```sh
   git diff --stat
   git add -A && git commit -m "sync: rustdesk 1.5.3 with custom server settings"
   ```

## Why the old history was abandoned

Merging `upstream/master` into the previous `master` produced well over a hundred conflicts, most of
them in `src/lang/*.rs`, because that history contained a squashed upstream sync git could not match
against the original commits. `master` was therefore rebuilt from `upstream/master` and now carries a
single custom commit on top, which the monthly sync keeps replacing. The old history is preserved as
tag `legacy-master`.
