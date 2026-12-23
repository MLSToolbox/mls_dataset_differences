# mls_dvd_taxonomy

> This repository was called `mls_dsdifferences` before; GitHub redirects the old name to this one.

MLSToolbox service that shows the **differences between two versions of a dataset**. The user uploads two zip files
(version A = the old one, version B = the new one) and gets a table of differences in English: one row per
difference, with 7 columns (`code`, `difference`, `perspective`, `column_or_file`, `value_a`, `value_b`, `detail`),
classified with the taxonomy of the fork (its version comes from the core, `GET /api/dsd/taxonomy`). The table can also be downloaded as CSV.

The comparison is done by the core `mlevol.un_par` of the DSDifferences fork
([MLEvol/DSDifferences](https://github.com/MLEvol/DSDifferences), branch `mlevol/mlstoolbox`). The fork is **not
copied** into this repository: the service imports it from `DSD_PATH` (a local checkout, or `/opt/dsd` in the Docker
image, cloned at build time).

- **No language model.** Tables are compared with the table engine of the original project and metadata with the
  rules of the mlevol agent without a model. Every rule is described in the fork:
  [`mlevol/un_par/RULES.md`](https://github.com/MLEvol/DSDifferences/blob/mlstoolbox-v3/mlevol/un_par/RULES.md).
- **No network.** Nothing is downloaded: no Hugging Face, no Ollama (`HF_HUB_OFFLINE=1`; the core also blocks every
  Hugging Face call during a comparison).

Within MLSToolbox the client (`mls_toolbox_client`) calls the gateway (`mls_toolbox_server`, port 5000), which
forwards each `/api/dsd/...` route, with the same path, to this service (container `mls_dvd_taxonomy`,
port 5070, network `mls-network`). The gateway only forwards the routes listed in `ROUTES` of its `app/config.py`:
a new route of this service must be added there too.

## Routes

Every JSON answer is `{"success": true, "data": ...}` or, on error, `{"success": false, "error": "message"}` with the
right HTTP status. Through the gateway, use port 5000 instead of 5070 (same paths). The gateway cuts requests at
300 s; a comparison of a small pair takes a few seconds.

| Method and path | What it does | Errors |
|---|---|---|
| `GET /api/dsd/health` | `{"status": "ok", "fork_version": "...", "llm": false}` | |
| `GET /api/dsd/dictionary` | Meaning of every header field, status, column and perspective, and the official definition of every code (`codes`): `mlevol.un_par.diccionario()` of the fork, that is the texts of `mlevol/un_par/dictionary_en.json` plus what the core computes from its taxonomy: the definitions of the dimensions (`perspective_values`) and codes (`codes`) and `taxonomy_tree` (name, parent, dimension and path of every code). The single source; the client asks for it here. | |
| `GET /api/dsd/taxonomy` | The taxonomy exactly as the core gives it (`mlevol.un_par.taxonomia()`): `version`, `document`, `about`, `dimensions` (`name`, `definition`) and `nodes` in the order of the tree, each with `code`, `name`, `text_name`, `parent`, `dimension`, `level`, `is_leaf`, `path`, `definition`, `examples`, `note` (how the tool shows the code) and, in the 22 leaf codes, `detected_by` (`tables`, `metadata`, `both` or `not_shown`). The service writes no name of the taxonomy. | 501 the core is too old to provide it |
| `POST /api/dsd/upload` | Multipart with `file_a` and `file_b` (zips) and optional `name_a`, `name_b`. Creates a session, extracts the zips safely and returns `session_id` and, per version, its name (default: the zip name without `.zip`), number of files and the list of paths (at most 200; `truncated` tells if there are more). Status 201. | 400 missing file, not a zip, unsafe zip (paths with `..`, links, too large once uncompressed, too many files…); 413 upload too large |
| `POST /api/dsd/compare/<session_id>` | Runs the comparison and returns `{"header": {...}, "differences": [...]}` as the core gives it (see the fork's `mlevol/un_par/README.md`). The result is kept in the session. | 400 invalid id; 404 session not found or expired; 500 the comparison failed |
| `GET /api/dsd/report/<session_id>` | The differences as CSV (UTF-8 with BOM, so that Excel on Windows shows accents correctly; CRLF line ends; header row, the 7 columns), as an attachment `differences_<version_a>_vs_<version_b>.csv` (names sanitized). | 400 invalid id; 404 session not found, expired or not compared yet |

Examples (from the root of the fork checkout, with the synthetic pair of its tests):

```bash
curl http://localhost:5070/api/dsd/health
# {"success": true, "data": {"status": "ok", "fork_version": "mlstoolbox-v3", "llm": false}}

curl http://localhost:5070/api/dsd/dictionary

curl http://localhost:5070/api/dsd/taxonomy
# {"success": true, "data": {"version": "...", "document": "...", "about": "...", "dimensions": [...],
#   "nodes": [{"code": "C000", "name": "Context Information", "level": 1, "is_leaf": true, ...}, ...]}}

curl -F file_a=@mlevol/tests/fixtures/un_par/version_a.zip \
     -F file_b=@mlevol/tests/fixtures/un_par/version_b.zip \
     --form-string name_a=v1 --form-string name_b=v2 \
     http://localhost:5070/api/dsd/upload
# {"success": true, "data": {"session_id": "3f2b...", "version_a": {"name": "v1", "n_files": 2,
#   "files": ["README.md", "data/people.csv"], "truncated": false}, "version_b": {...}}}

curl -X POST http://localhost:5070/api/dsd/compare/<session_id>
# {"success": true, "data": {"header": {"version_a": "v1", ..., "n_differences": 4}, "differences": [...]}}

curl -OJ http://localhost:5070/api/dsd/report/<session_id>
# saves differences_v1_vs_v2.csv
```

```
code,difference,perspective,column_or_file,value_a,value_b,detail
C000,Context Information,Related Information,README.md,mit,apache-2.0,The declared license changed (README YAML header: license).
C222,Absent column,Schema,legacy_code,legacy_code,,Column 'legacy_code' was removed.
C223,Renamed column,Schema,city,city,town,Column 'city' was renamed to 'town'.
C421,Extra row,Instances,,30,36,6 new rows were added (30 → 36).
```

Note for the web client: a browser on another origin cannot read `Content-Disposition` from a `fetch`/XHR response
(the gateway does not expose it in CORS). Either download the report by navigation (a link to the route) or build the
file name from `header.version_a` and `header.version_b`.

### Sessions

Each upload creates a folder `<DSD_SESSIONS_DIR>/<session_id>/` with the zips, the extracted versions and, once
compared, the result. Sessions older than `SESSION_TTL_HOURS` are treated as missing and are removed when a new
session is created. Only folders named by a UUID are ever removed, and session ids are only accepted in the canonical
UUID form, so a path in the URL cannot leave the sessions folder.

## Configuration

There is one example file per environment, as in the other MLSToolbox repositories:
[`.env.local.example`](.env.local.example), [`.env.development.example`](.env.development.example) and
[`.env.production.example`](.env.production.example). Copy the one you need without `.example` (the copy is never
committed). They only differ in `ENVIRONMENT`, `IMAGE_TAG` and `CONTAINER_NAME`. Without Docker, the service does not
read these files: export the variables you need.

Environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `5070` | Port of the service. |
| `DSD_PATH` | (required) | Root of the DSDifferences fork (the folder that contains `mlevol/un_par`). `/opt/dsd` in Docker. |
| `DSD_VERSION` | empty | `fork_version` shown by `/health` and in the header. Empty: `git describe` of `DSD_PATH`. Docker: the `DSD_REF` of the build. |
| `MAX_ZIP_MB` | `500` | Limit of each zip once uncompressed, in MB. The whole upload (two zips) may be up to `2 × MAX_ZIP_MB`. |
| `MAX_FILES` | `5000` | Limit of files in each zip. |
| `SESSION_TTL_HOURS` | `2` | Lifetime of a session. |
| `DSD_SESSIONS_DIR` | `<system temp>/mls_dvd_taxonomy_sessions` | Folder of the sessions (`/tmp/dsd_sessions` in Docker). |
| `HF_TOKEN` | `sin_conexion` | Placeholder (never a real token): parts of the fork expect it. |
| `HF_HUB_OFFLINE` | `1` | Keeps `huggingface_hub` offline. |

Waitress also limits a request body to 1 GiB by default (`python -m app.server` raises it to `2 × MAX_ZIP_MB`); the
gateway has the same 1 GiB default.

## Run locally (without Docker)

Python 3.12. One virtual environment for the service and the fork, outside the repositories, for example
`venv_dsd` next to the `mls_dvd_taxonomy` folder:

```bash
cd /path/to/workspace                               # the folder that contains mls_dvd_taxonomy
python -m venv venv_dsd
DSD_PATH=/path/to/DSDifferences                     # a checkout of the fork (branch mlevol/mlstoolbox)
venv_dsd/Scripts/python -m pip install -r "$DSD_PATH/requirements.txt" -r "$DSD_PATH/mlevol/requirements.txt" \
                                       -r mls_dvd_taxonomy/requirements.txt
# (on Linux/macOS: venv_dsd/bin/python)
```

Run the service and the tests from `mls_dvd_taxonomy/`:

```bash
cd mls_dvd_taxonomy
export DSD_PATH=/path/to/DSDifferences
../venv_dsd/Scripts/python -m app.server                       # port 5070 (PORT)
../venv_dsd/Scripts/waitress-serve --port=5070 --call app.server:create_app       # the same, as in Docker
../venv_dsd/Scripts/python -m pytest tests -q                  # tests (they read the synthetic zips from DSD_PATH)
```

To go through the gateway as well, run it with `DSDIFFERENCES_URL=http://localhost:5070` and call port 5000.

## Run with Docker

```bash
docker network create mls-network            # once, if the gateway has not created it yet
cp .env.local.example .env.local             # or development / production
docker compose --env-file .env.local up -d --build      # clones the fork at DSD_REF (default mlstoolbox-v3)
docker compose --env-file .env.local run --rm dsdifferences python -m pytest tests -q -p no:cacheprovider
docker compose --env-file .env.local exec dsdifferences python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:5070/api/dsd/health').read().decode())"
```

The container is called `mls_dvd_taxonomy` (`mls_dvd_taxonomy_dev` in development) and is only on
`mls-network` (the gateway reaches it at `http://<container name>:5070`); no port is published on the host (see the comment in
`docker-compose.yml`). The image runs as an unprivileged user. `./app` is mounted read only over the copy in the image,
so after a change in `app/` it is enough to restart the container; `DSD_REF`, `requirements.txt`, `Dockerfile` and
`tests/` need `--build`. If the fork repository is private, the `git clone` of the
build needs credentials.

## How to update the fork version

This section is the short recipe for a deployment. The whole process (when a change in the original project is
needed, how a new tag of the fork is made and tested, how to go back) is in [MAINTENANCE.md](MAINTENANCE.md).

The version of the core is the build argument `DSD_REF` (a tag or a branch of `MLEvol/DSDifferences`); the image
sets `DSD_VERSION` to it, so `/api/dsd/health` and every result show it in `fork_version`.

1. Choose the new reference, preferably a tag (a branch moves, and Docker caches the clone layer):
   `DSD_REF=<tag>` in the `.env.<environment>` you use. The commands below need `--env-file .env.<environment>` after
   `docker compose`.
2. Rebuild: `docker compose build --no-cache` (`--no-cache` is needed when `DSD_REF` is a branch whose name did
   not change).
3. Run the tests in the new image: `docker compose run --rm dsdifferences python -m pytest tests -q -p no:cacheprovider`.
4. Restart: `docker compose up -d`, and check `fork_version` in `GET /api/dsd/health`.

Locally: update the checkout in `DSD_PATH`, reinstall its requirements in `venv_dsd` if they changed, and run the
tests.

## One comparison at a time per process

The core takes a lock: within one process, comparisons run **one at a time** (the agent keeps its cache in module-level
variables). Waitress threads only queue them; the uploads, the dictionary and the reports are not blocked. To compare
in parallel, run several processes (several containers behind a load balancer).

## Files

| File | What it does |
|---|---|
| `app/server.py` | `create_app()` (Flask app, JSON errors, upload limit; it calls `precargar()` of the core, so that the first comparison does not wait for pandas, the engine and the agent to load) and `python -m app.server` (waitress). |
| `app/config.py` | Environment variables; imports `mlevol.un_par` from `DSD_PATH`. |
| `app/routes.py` | The six routes. |
| `app/sessions.py` | Session folders: creation, validation of ids, expiry. |
| `tests/` | pytest with the Flask test client and the synthetic pair of the fork. |

## Contributors

- **Carlos Daniel Solis Aguilar**: design and development of this service, of the core `mlevol/un_par` in the
  DSDifferences fork and of the Dataset Version Differences page of MLSToolbox (research stay in the MLEvol project,
  UPC, 2026).
- **AI assistance:** parts of the code with the help of Claude
  (Anthropic), an AI assistant. Everything was reviewed and tested by the author.
- **Builds on:** the table engine of [hf-dataset-version-analysis](https://github.com/JoanFerrer99/hf-dataset-version-analysis)
  (Joan Ferrer) and the dataset-change taxonomy (A. Abelló, C. Gómez, L. López and C. Ayala).
