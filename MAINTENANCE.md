# Maintaining Dataset Version Differences

How the Dataset Version Differences tool of MLSToolbox is built from several repositories, how to install it, and how
to update it when something changes upstream, without breaking MLSToolbox.

> Placeholders such as `<server>` or `/path/to/...` stand for values of your own machine. No real server names,
> users or tokens are written in this file on purpose.

---

## 1. How the pieces fit

```
JoanFerrer99/hf-dataset-version-analysis      (original project: eligibility, versions, table engine)
        │  git merge (only when we decide to)
        ▼
MLEvol/DSDifferences                          (fork; branch mlevol/mlstoolbox, folder mlevol/un_par)
        │  git tag mlstoolbox-vN              (a fixed, tested version of the core)
        ▼
MLSToolbox/mls_dataset_differences            (Flask service + Dockerfile; DSD_REF=mlstoolbox-vN)
        │  /api/dsd/*  on port 5070, Docker network mls-network
        ▼
MLSToolbox/mls_toolbox_server                 (gateway: SERVICES and ROUTES in app/config.py)
        │  /api/dsd/*  on port 5000
        ▼
MLSToolbox/mls_toolbox_client                 (Angular page /dataset_differences)
```

**The key rule: the service is pinned to a tag of the fork (`DSD_REF`).** Nothing that happens in Joan's repository
or in the fork reaches MLSToolbox until someone changes `DSD_REF` to a new tag and rebuilds the image. Every update
is therefore a deliberate, tested step, and going back is just setting the previous tag again.

| Repository | Branch used | What lives there | Who changes it |
|---|---|---|---|
| `JoanFerrer99/hf-dataset-version-analysis` | `main` | Joan's pipeline and the table engine (`src/diffengine`) | Joan. Never push there. |
| `MLEvol/DSDifferences` | `mlevol/mlstoolbox` | The core of the tool (`mlevol/un_par`), the metadata rules, `mlevol/taxonomia.json` | MLEvol. Tags `mlstoolbox-v1`, `mlstoolbox-v2`, … |
| `MLEvol/DSDifferences` | `mlevol/integracion` | The research pipeline (large samples for Joan's warehouse). **Independent of MLSToolbox.** | MLEvol |
| `MLSToolbox/mls_dataset_differences` | `main` / `develop` | HTTP service: safe zip upload, sessions, compare, CSV report | MLSToolbox |
| `MLSToolbox/mls_toolbox_server` | `develop` | Gateway routes `/api/dsd/*` | MLSToolbox (pull request) |
| `MLSToolbox/mls_toolbox_client` | `develop` | The page, the Taxonomy and Dictionary windows, the Overview charts | MLSToolbox (pull request) |

The service routes are: `GET /api/dsd/health`, `GET /api/dsd/dictionary`, `GET /api/dsd/taxonomy`,
`POST /api/dsd/upload`, `POST /api/dsd/compare/<session_id>` and `GET /api/dsd/report/<session_id>`.
`/api/dsd/health` returns `fork_version`, the tag the running service was built from.

---

## 2. Installation

### 2.1 With Docker (normal deployment)

1. Clone `MLSToolbox/mls_dsdifferences` and copy `.env.example` to `.env`. Every variable is explained in the
   README ("Configuration"). The important ones:
   - `DSD_REF`: the fork tag to build from (today `mlstoolbox-v2`);
   - `PORT` (5070), `MAX_ZIP_MB`, `MAX_FILES`, `SESSION_TTL_HOURS`;
   - `HF_TOKEN=sin_conexion` and `HF_HUB_OFFLINE=1`: placeholders. Parts of the fork expect the variable, but the
     tool never connects to Hugging Face. **Never put a real token there.**
2. Build and start the container (README, "Run with Docker"): `docker network create mls-network` once, then
   `docker compose build` and `docker compose up -d`. It joins `mls-network` as `mls_toolbox_dsdifferences` and
   publishes no port on the host. The Dockerfile clones `MLEvol/DSDifferences` at `DSD_REF` (public, no credentials
   needed) and installs its requirements.
3. In `mls_toolbox_server`, the service must be registered in `SERVICES` and its routes in `ROUTES`
   (`app/config.py`). Restart the gateway.
4. Check: `curl http://<server>:5000/api/dsd/health` must answer with `fork_version: mlstoolbox-v2`.
5. Warm-up: the service preloads the core when it starts, but run one comparison with the synthetic pair before a
   presentation.

### 2.2 Locally, for development (without Docker)

- A clone of the fork **at the tag** (for example a separate worktree, so the research branch is not touched).
- **One** virtual environment for the fork and the service, with the requirements of both, and
  `DSD_PATH=/path/to/the/fork/clone` (README, "Run locally (without Docker)").
- The gateway on port 5000 and the client with `ng serve` on port 4200.
- Test with the synthetic pair of the fork, `mlevol/tests/fixtures/un_par/version_a.zip` and `version_b.zip`
  (a CSV and a README in each). The page must show 4 differences (C000, C222, C223, C421), the Overview, the
  Taxonomy and Dictionary windows and the CSV download, with no errors in the browser console.

---

## 3. Updating

First decide **what changed**. Each case has its own steps, and only case C touches MLSToolbox.

### Case A: Joan changes his code

Joan keeps improving his project. **MLSToolbox does not need every change.** It only needs one when the change fixes
or improves the table engine (`src/diffengine`) or something the core uses. Changes to his eligibility criterion,
his warehouse, his dashboard or his data runs **do not affect the tool**: it only compares two uploaded versions.

If the change is wanted, in the fork, on branch `mlevol/mlstoolbox`, with a clean `git status`:

```bash
git fetch upstream
git log --oneline HEAD..upstream/main          # what it brings
git diff --stat HEAD...upstream/main           # which files change
git merge --no-ff upstream/main                # never rebase, pull --rebase or "Sync fork"
```

There are no conflicts in `mlevol/`, because Joan never touches that folder. Then check that nothing we use broke:

```bash
pip install -r requirements.txt -r mlevol/requirements.txt   # in case Joan changed his requirements
python mlevol/comprobar_upstream.py                          # every function we use is still there, same signature
HF_TOKEN=ci-dummy-token python -m pytest tests -q             # Joan's tests (dbt must be in the PATH)
python -m pytest mlevol/tests -q                             # our tests, including test_un_par_*.py (zip, synthetic, equivalence, taxonomy v0.2)
```

`comprobar_upstream.py` prints one line per name: `OK`, `FALTA` (missing) or `CAMBIA` (changed signature). If
something fails, the table in `mlevol/SINCRONIZAR.md` says which of our files to adapt. **Never edit Joan's files**:
all our code lives in `mlevol/`.

Finally, compare the synthetic pair with the new core and check that it still gives the same 4 differences:

```bash
python -m mlevol.un_par --a mlevol/tests/fixtures/un_par/version_a.zip \
                        --b mlevol/tests/fixtures/un_par/version_b.zip --salida /path/to/output
# writes differences.json and differences.csv
``` Then go to **case B, step 3** (new tag).

### Case B: a change in our own core or rules

For example a new metadata rule, a fix in `mlevol/un_par`, or new names in `mlevol/taxonomia.json`.

1. Change it on branch `mlevol/mlstoolbox` of the fork, only inside `mlevol/`.
2. Run `python -m pytest mlevol/tests -q` and compare the synthetic pair (`python -m mlevol.un_par --a … --b … --salida …`).
3. Commit, create the next tag and push both:
   ```bash
   git tag -a mlstoolbox-v3 -m "What changed"
   git push origin mlevol/mlstoolbox mlstoolbox-v3
   ```
   **A tag is never moved or reused.** If v3 has a bug, the fix is v4.
4. Go to **case C**.

### Case C: put a new tag into MLSToolbox

This is the only step that changes what MLSToolbox users see.

1. In `mls_dsdifferences`, in a branch, replace the old tag with the new one in **every** place it appears: the
   `.env.example`, `docker-compose.yml`, the `Dockerfile` (two places) and the README (the links to `RULES.md` and
   the examples). `grep -rn "mlstoolbox-v"` lists them. This changes the **default** of the repository; a single
   deployment can also try a tag without a commit, with `DSD_REF=<tag>` in its `.env`.
2. Rebuild the image (`docker compose build --no-cache`), run the tests inside it
   (`docker compose run --rm dsdifferences python -m pytest tests -q -p no:cacheprovider`) and restart it
   (`docker compose up -d`).
3. Check `GET /api/dsd/health` (`fork_version` must be the new tag) and run one comparison in the page.
4. Merge it with a pull request as usual.

**To go back:** set `DSD_REF` to the previous tag and rebuild. The old tag is still in the fork, untouched.

### Case D: a change in the service API

If a route is added or renamed in `mls_dsdifferences`, the gateway must know it (`ROUTES` in
`mls_toolbox_server/app/config.py`) and the client must call it. Change the three repositories in `feature/...`
branches created from `develop`, and merge them with pull requests in this order: service, gateway, client.

### Case E: only the page or the gateway

Normal MLSToolbox flow: a `feature/...` branch from `develop`, then a pull request to `develop`. The core and the
service do not change.

---

## 4. What can break, and how you notice

| What changes | Where it shows | What to do |
|---|---|---|
| Joan renames or removes a function we use | `comprobar_upstream.py` says `FALTA` or `CAMBIA` | Adapt our call in `mlevol/` (see `mlevol/SINCRONIZAR.md`) |
| Joan changes `requirements.txt` (above all `huggingface_hub`) | Tests fail or the image does not build | Install, run all the tests, check the synthetic pair |
| Joan adds columns or codes to the table engine | New fields in the comparison result | Check `mlevol/un_par` and `dictionary_en.json` |
| The taxonomy changes (names, codes) | Names in the page, Taxonomy window | Update `mlevol/taxonomia.json` (case B); the client reads the names from the service |
| A new tag is not in every file of `mls_dsdifferences` | `/api/dsd/health` shows another version | `grep -rn "mlstoolbox-v"` and fix the missing place |
| The first comparison is slow | A few seconds after a restart | The service preloads the core at start; if it is still slow, run one comparison to warm it up |

---

## 5. Checklist for an update

- [ ] Do we really need the change in MLSToolbox? (Case A: only table engine or core changes.)
- [ ] Merge on `mlevol/mlstoolbox` (not on `mlevol/integracion`), never rebase.
- [ ] `comprobar_upstream.py` all `OK`; Joan's tests and `mlevol/tests` pass.
- [ ] The synthetic pair of the fork gives the expected 4 differences.
- [ ] New tag `mlstoolbox-vN+1` pushed (never move an old tag).
- [ ] `DSD_REF` changed in every file of `mls_dsdifferences`, image rebuilt.
- [ ] `/api/dsd/health` shows the new tag; one comparison in the page works with no console errors.
- [ ] Pull requests to `develop`; the previous tag written down for a rollback.

---

## 6. Versions

| Tag | Commit | What it brought |
|---|---|---|
| `mlstoolbox-v1` | `7637c50` | First version: two zips, table engine + metadata rules, dictionary for the end user, row counts in C421/C422 |
| `mlstoolbox-v2` | `bf694ce` | Taxonomy v0.2 (names, definitions, "detected by") and `GET /taxonomy` for the Taxonomy window |
| `mlstoolbox-v3` | `76c36e1` | Taxonomy v0.2 with some fixes |

Planned for `mlstoolbox-v4`: the version date and the commits stop counting as C000 (decision of 8 December), and the matching rule for the dates declared in Croissant.

---

## 7. Tip: avoid pushing by mistake

In a local clone you only read from, you can block `git push` for a remote while keeping `fetch`:

```bash
git remote set-url --push upstream NO_PUSH
```

`git push` to that remote then fails at once. To push on purpose, remove it for that one command and put it back:

```bash
git config --unset remote.origin.pushurl && git push origin <branch> ; git config remote.origin.pushurl NO_PUSH
```

| `mlstoolbox-v2` | `bf694ce` | Taxonomy v0.2 (names, definitions, "detected by") and `GET /taxonomy` for the Taxonomy window |
