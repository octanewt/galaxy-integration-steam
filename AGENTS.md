# AGENTS.md

GOG Galaxy 2.1 community plugin for Steam. Galaxy launches `src/plugin.py` as a subprocess and talks to it over a local socket (JSON-RPC, handled by `galaxy.plugin.api`). The plugin acts as a Steam client: it speaks Steam's protobuf protocol over a websocket to a Steam Connection Manager (CM) server.

## Environment

- **Python 3.13, 64-bit on Windows.** Galaxy 2.1 bundles 3.13 and runs plugins on it. Galaxy 2.0 used Python 3.7, and this branch doesn't run there.
- Supported platforms are Windows and macOS. `inv build` and `inv install` do not work on Linux.
- Dependencies are pinned on purpose. Runtime dependencies go in `requirements/app.txt`, which is what gets bundled into the plugin.

```
py -3.13 -m venv .venv
.venv\Scripts\activate          # macOS: source .venv/bin/activate
pip install -r requirements/dev.txt
```

## Commands

Run from the repo root with the venv active.

| Command | Effect |
| --- | --- |
| `inv build` | Bundles dependencies and `src/` into `output/` and generates `output/manifest.json`. Needs network access. |
| `inv build --ziparchive <file>` | Also zips the result. There is no `inv pack`. |
| `inv unit-tests` (`inv ut`) | Runs everything except the integration test. |
| `inv integration-tests` (`inv it`) | Tests the built plugin in `output/`. Run `inv build` first. |
| `inv all` | Unit tests, build, integration test. |
| `inv install` | **Deletes and replaces** the plugin in the user's local Galaxy install with the current `output/`. It does not build first. Galaxy must be closed. Don't run it unless asked. |

## Tests

All tests pass on this branch; treat any failure as a regression.

- The integration test starts `output/plugin.py` with whichever `python` is on `PATH`, so activate the venv. It is the best smoke test for import errors and packaging. Update its expected feature set if you add or remove a feature.
- pytest-asyncio runs in strict mode, so async tests need `@pytest.mark.asyncio`. Many async fixtures still use plain `@pytest.fixture`, and tests unwrap them with `resolve_async_fixture` from `tests/tests_steam_network/pytest_asyncio_helpers.py`. The deprecation warnings this causes are expected.
- `pytest.ini` collects every `*.py` file under `tests/`, not only `test_*.py`.
- Nothing automated covers live Steam login or traffic; the tests use mocks. Say so when you change those areas; they need a manual check in Galaxy.

## Architecture

Layers, top to bottom:

1. `src/plugin.py`: `SteamPlugin`, the Galaxy entry point. Handles local features itself (installed games, launch/install, local size, client shutdown) and delegates everything else to the backend.
2. `src/backend_steam_network.py`: `SteamNetworkBackend`, the only `BackendInterface` implementation. Drives the login steps and converts cached data to Galaxy types.
3. `src/steam_network/websocket_client.py`: connection lifecycle, CM server selection, reconnects, and the auth loop.
4. `src/steam_network/protocol_client.py`: turns requests into futures and writes responses into the caches.
5. `src/steam_network/protocol/protobuf_client.py`: builds, sends, parses and dispatches raw messages.

Local Steam state comes from `src/client.py` (VDF files, registry), `src/registry_monitor.py` and `src/uri_scheme_handler.py`, each with separate Windows and macOS branches.

### Data flow

- Caches in `src/steam_network/*_cache.py` are created by the backend and shared with the lower layers. Incoming messages fill them; Galaxy-facing methods wait for them to be ready (`wait_ready`) and then read.
- `prepare_*_context` methods must return quickly, because Galaxy times the call out after about 10 seconds. Achievements and game times return their cache as the context, and the per-game getters wait on it.
- To support a new Steam message: send it and dispatch the response in `protobuf_client.py` (`_process_message` by `EMsg`, or `_process_service_method_response` by job name), expose a `*_handler` attribute, assign it in `ProtocolClient.__init__`, and store the result in a cache.
- Stats, game-time and collection imports are queued on `ProtobufClient.job_list`. Game times and collections go to the front so that they don't wait behind hundreds of per-game stats jobs. `run()` deliberately sends only a couple at a time so that it keeps receiving; don't flush the whole list.
- The queue belongs to one connection and is lost when it drops. After the next login, `WebSocketClient._resume_imports` requests the stats and game times that are still pending in their caches. Collections are not resumed.
- `GamesCache` is ready when its sets of pending package and app IDs are empty. Steam also sends app info outside of an import, so don't go back to counting responses.

### Login

The backend and `WebSocketClient._all_auth_calls` run in separate tasks and communicate through `communication_queues` (`'websocket'` for requests, `'plugin'` for results). Requests carry an `AuthCall` mode; results are `UserActionRequired` values.

Sequence: RSA key and password, then Steam Guard code or mobile confirmation, then polling, then a final token login. Later starts use only the stored refresh token and fall back to the login page if it is rejected.

If the connection drops during a request, `WebSocketClient` keeps it in `_pending_auth_request` and retries it on the next CM server. After a successful login it logs on again by itself when it reconnects. Send requests from the backend with `_send_auth_request`, which first discards stale results.

Stored credentials are encrypted in `secure_credential_storage.py` with a key derived from the machine (`machine_id.py`). The current format is v4 (Windows `MachineGuid` and user name); macOS uses the v3 key material. Older formats must stay readable. Changing how an existing format derives its key logs every user out, so add a new format version instead.

The login page is `src/steam_network/custom_login/index.html`. Its `view` names and `*_finished` URLs must match `DisplayUriHelper` in `src/steam_network/enums.py`.

### Conventions and pitfalls

- `BackendInterface.features()` only sees methods defined directly on the backend class (`cls.__dict__`), not inherited ones. Defining a method such as `get_friends` is what advertises the feature to Galaxy.
- After changing `persistent_cache`, set `PersistentCacheState.modified = True`, or the change is never pushed to Galaxy.
- Everything runs on one asyncio loop. Put blocking work in `run_in_executor`, and keep `tick()` fast.
- Map Steam `EResult` failures to Galaxy errors with `translate_error` in `src/steam_network/utils.py`. The error type matters: `WebSocketClient.run` picks between retrying, switching server and dropping auth based on it.
- `src/` is the import root (`from http_client import HttpClient`). Inside `steam_network`, use relative imports for sibling modules.
- Never log passwords, tokens or Steam Guard codes; users attach their logs to public issues. Keep `LOG_SENSITIVE_DATA` in `protobuf_client.py` set to `False`.
- `cache.py` and `steam_network/websocket_cache_persistence.py` are not used by the running plugin.

## Protobuf files

`src/steam_network/protocol/messages/*_pb2.py` is generated from `protobuf_files/proto/*.proto`. Never edit it by hand.

```
inv install-protoc                # once; downloads protoc 25.1 into protoc/
inv generate-protobuf-messages    # deletes and regenerates messages/
```

- The generated code comes from protoc 25.1 and runs on the `protobuf` 6.33.0 package. The package must not be older than the generated code.
- `inv pull-protobuf-files` empties `protobuf_files/proto/` and fetches the latest upstream definitions, which can rename or drop fields. Review the diff.
- `protobuf_files/README_UPDATE_PROTOBUF_FILES.md` has the right task names but outdated versions (Python 3.7, protoc 3.19.4). Trust `tasks.py`.

## Releases

- `src/version.py` holds `__version__`, `__branch__` and `__changelog__`. There is no `src/manifest.json`; `inv build` generates the manifest from `version.py` and constants in `tasks.py`.
- This fork is released from `octanewt/galaxy-integration-steam` (`REPOSITORY` in `tasks.py`) and installed with Scoop from the `octanewt/scoop-galaxy` bucket. Its versions start at 9.0.0 so that they stay above upstream's.
- Leave `current_version.json` at upstream's v2.0. The manifest's `update_url` points to it, and Galaxy downloads any newer version listed there. Galaxy can't replace Scoop's link, so that install fails and the plugin doesn't start until the user clicks Retry.
- To release: bump `__version__`, run `inv build --ziparchive windows.zip`, and attach that exact file to a GitHub release tagged `v<version>`. Then update `bucket/galaxy-steam.json` in `octanewt/scoop-galaxy`; its `AGENTS.md` has the steps. Every build has a different hash, so don't replace the file of a published release.
- Never change `GUID` in `tasks.py`; it identifies the installed plugin.

## Branches

This file describes `galaxy-2.1`. Don't assume paths or patterns carry over between branches.

- `galaxy-2.1`: based on the branch of the same name in FriendsOfGalaxy's repo (version 2.0), plus its pull requests #190 and #191 and fixes for closing Steam, library readiness, duplicate licenses and interrupted imports.
- `master`: this fork's 1.0.8 for Galaxy 2.0 and Python 3.7. Its login rewrite is already part of `galaxy-2.1`.
- `origin/dev`: a divergent 2023 rewrite (1.2.0 beta: BetterProto, `src/local/`, `steam_network/caches/`). Port individual fixes by hand; don't merge it.
