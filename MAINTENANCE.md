# Maintaining Dataset Version Differences

How the Dataset Version Differences tool of MLSToolbox is built from several repositories, how to install it, and how
to update it when something changes upstream, without breaking MLSToolbox.

> The service repository, `mls_dvd_taxonomy`, was called `mls_dsdifferences` before; GitHub redirects the old name.
>
> Placeholders such as `<server>` or `/path/to/...` stand for values of your own machine. No real server names,
> users or tokens are written in this file on purpose.

---

## 1. How the pieces fit

```
JoanFerrer99/hf-dataset-version-analysis      (original project: eligibility, versions, table engine)
        │  git merge (only when we decide to)
        ▼
MLEvol/DSDifferences                          (fork; branch mlevol/mlstoolbox, folder mlevol/un_par)
        │  git tag mlstoolbox-vN               (a fixed, tested version of the core)
        ▼
MLSToolbox/mls_dvd_taxonomy                  (Flask service + Dockerfile; DSD_REF=mlstoolbox-vN)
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
| `MLEvol/DSDifferences` | `mlevol/mlstoolbox` | The core of the tool (`mlevol/un_par`), the metadata rules, `mlevol/taxonomia.json` | MLEvol. Tags `mlstoolbox-v1`, `mlstoolbox-v2`, `mlstoolbox-v3`, … |
| `MLEvol/DSDifferences` | `mlevol/integracion` | The research pipeline (large samples for Joan's warehouse). **Independent of MLSToolbox.** | MLEvol |
| `MLSToolbox/mls_dvd_taxonomy` | `main` / `develop` | HTTP service: safe zip upload, sessions, compare, CSV report | MLSToolbox |
| `MLSToolbox/mls_toolbox_server` | `develop` | Gateway routes `/api/dsd/*` | MLSToolbox (pull request) |
| `MLSToolbox/mls_toolbox_client` | `develop` | The page, the Taxonomy and Dictionary windows, the Overview charts | MLSToolbox (pull request) |

The service routes are: `GET /api/dsd/health`, `GET /api/dsd/dictionary`, `GET /api/dsd/taxonomy`,
`POST /api/dsd/upload`, `POST /api/dsd/compare/<session_id>` and `GET /api/dsd/report/<session_id>`.
`/api/dsd/health` returns `fork_version`, the tag the running service was built from.

---

## 2. Installation

### 2.1 With Docker (normal deployment)

1. Clone `MLSToolbox/mls_dvd_taxonomy` and copy the `.example` file of the environment
   (for example `.env.development.example` to `.env.development`). Every variable is explained in the
   README ("Configuration"). The important ones:
   - `DSD_REF`: the fork tag to build from (today `mlstoolbox-v3`);
   - `PORT` (5070), `MAX_ZIP_MB`, `MAX_FILES`, `SESSION_TTL_HOURS`;
   - `HF_TOKEN=sin_conexion` and `HF_HUB_OFFLINE=1`: placeholders. Parts of the fork expect the variable, but the
     tool never connects to Hugging Face. **Never put a real token there.**
2. Build and start the container (README, "Run with Docker"): `docker network create mls-network` once, then
   `docker compose --env-file .env.<environment> up -d --build`. It joins `mls-network` as `mls_dvd_taxonomy`
   (`mls_dvd_taxonomy_dev` in development) and publishes no port on the host. With the team's script, see section 2.3. The Dockerfile clones `MLEvol/DSDifferences` at `DSD_REF` (public, no credentials
   needed) and installs its requirements.
3. In `mls_toolbox_server`, the service must be registered in `SERVICES` and its routes in `ROUTES`
   (`app/config.py`). Restart the gateway.
4. Check: `curl http://<server>:5000/api/dsd/health` (5001 in development) must answer with `fork_version: mlstoolbox-v3`.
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

### 2.3 Deploying with the team's update script

The team's script (`update_project.sh`) treats every component in the same way: it updates `$HOME/<repository>` on the
branch `develop` and uses the image `<repository>:development` and the container `<repository>_dev`. This service follows
the same names.

**Lines to add to `update_project.sh`**

```bash
# in CONTAINERS
[mls_dvd_taxonomy]="mls_dvd_taxonomy_dev"
# in IMAGES
[mls_dvd_taxonomy]="mls_dvd_taxonomy:development"
# in PROJECTS, one more element
mls_dvd_taxonomy
```

**Before the first deployment**

1. Clone the repository in `$HOME` and create its environment file:
   ```bash
   cd "$HOME"
   git clone -b develop https://github.com/MLSToolbox/mls_dvd_taxonomy.git
   cd mls_dvd_taxonomy
   cp .env.development.example .env.development
   ```
2. Create the container. The first time a restart is not enough, because the container does not exist yet:
   ```bash
   docker network inspect mls-network >/dev/null 2>&1 || docker network create mls-network
   docker compose --env-file .env.development up -d --build
   ```
   The first build takes longer than the next ones: it clones the fork at `DSD_REF` and installs its requirements.
3. In the `.env.development` of the gateway on the server (`git pull` does not change that file) there must be:
   ```bash
   DSDIFFERENCES_URL=http://mls_dvd_taxonomy_dev:5070
   ```
4. The gateway must have `develop` up to date and be restarted, so that it registers the routes `/api/dsd/*`. After a
   change in its `.env.development`, `docker restart` is not enough (it keeps the old variables); recreate it, in the
   folder of the gateway:
   ```bash
   git pull
   docker compose --env-file .env.development up -d --force-recreate
   ```

**Test**

```bash
# from the container of the gateway to the service
docker exec mls_toolbox_server_dev wget -qO- http://mls_dvd_taxonomy_dev:5070/api/dsd/health
# from the server, through the gateway (5001 is its port in development)
curl http://localhost:5001/api/dsd/health
```

**What each change needs afterwards**

- `app/`: `git pull` and `docker restart mls_dvd_taxonomy_dev`. The folder `./app` is mounted over the copy in the image.
- `DSD_REF`, `requirements.txt`, `Dockerfile` or `tests/`: `docker compose --env-file .env.development up -d --build`. The
  core (`/opt/dsd`) is inside the image, so a new `DSD_REF` always needs a build.
- Other variables of `.env.development`, or `docker-compose.yml`: `docker compose --env-file .env.development up -d`.

`./app` is mounted read only (`:ro`): the service never writes there, so nothing in the container can change the code of
the clone.

The service runs as the unprivileged user `dsd` (uid 10001), which must be able to read `./app`. To check it:

```bash
docker exec mls_dvd_taxonomy_dev sh -c 'id -un; cat app/*.py >/dev/null && echo readable'
```

If it answers "Permission denied", the clone was made with a restrictive `umask`: run `chmod -R a+rX app` in the clone and
restart the container.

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
python -m pytest mlevol/tests -q                             # our tests, including test_un_par_*.py (zip, synthetic, equivalence, taxonomy)
```

`comprobar_upstream.py` prints one line per name: `OK`, `FALTA` (missing) or `CAMBIA` (changed signature). If
something fails, the table in `mlevol/SINCRONIZAR.md` says which of our files to adapt. **Never edit Joan's files**:
all our code lives in `mlevol/`.

Finally, compare the synthetic pair with the new core and check that it still gives the same 4 differences:

```bash
python -m mlevol.un_par --a mlevol/tests/fixtures/un_par/version_a.zip \
                        --b mlevol/tests/fixtures/un_par/version_b.zip --salida /path/to/output
# writes differences.json and differences.csv
```

Then go to **case B, step 3** (new tag).

### Case B: a change in our own core or rules

For example a new metadata rule, a fix in `mlevol/un_par`, or new names in `mlevol/taxonomia.json`.

1. Change it on branch `mlevol/mlstoolbox` of the fork, only inside `mlevol/`.
2. Run `python -m pytest mlevol/tests -q` and compare the synthetic pair (`python -m mlevol.un_par --a … --b … --salida …`).
3. Commit, create the next tag and push both:
   ```bash
   git tag -a mlstoolbox-vN -m "What changed"
   git push origin mlevol/mlstoolbox mlstoolbox-vN
   ```
   **A tag is never moved or reused.** If a tag has a bug, the fix is the next tag.
4. Go to **case C**.

### Case C: put a new tag into MLSToolbox

This is the only step that changes what MLSToolbox users see.

1. In `mls_dvd_taxonomy`, in a branch, replace the old tag with the new one in **every** place it appears: the
   three `.env.*.example`, `docker-compose.yml`, the `Dockerfile` (two places) and the README (the links to `RULES.md` and
   the examples). `grep -rn "mlstoolbox-v"` lists them. This changes the **default** of the repository; a single
   deployment can also try a tag without a commit, with `DSD_REF=<tag>` in its `.env.<environment>`. The files
   already copied on the server keep the old tag until someone changes them.
2. Rebuild the image, run the tests inside it and restart it:
   ```bash
   docker compose --env-file .env.<environment> build --no-cache
   docker compose --env-file .env.<environment> run --rm dsdifferences python -m pytest tests -q -p no:cacheprovider
   docker compose --env-file .env.<environment> up -d
   ```
3. Check `GET /api/dsd/health` (`fork_version` must be the new tag) and run one comparison in the page.
4. Merge it with a pull request as usual.

**To go back:** set `DSD_REF` to the previous tag and rebuild. The old tag is still in the fork, untouched.

### Case D: a change in the service API

If a route is added or renamed in `mls_dvd_taxonomy`, the gateway must know it (`ROUTES` in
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
| The taxonomy changes (names, codes, version) | Names in the page, Taxonomy window | See section 6; the client reads everything from the service |
| A new tag is not in every file of `mls_dvd_taxonomy` | `/api/dsd/health` shows another version | `grep -rn "mlstoolbox-v"` and fix the missing place |
| The first comparison is slow | A few seconds after a restart | The service preloads the core at start; if it is still slow, run one comparison to warm it up |

---

## 5. Checklist for an update

- [ ] Do we really need the change in MLSToolbox? (Case A: only table engine or core changes.)
- [ ] Merge on `mlevol/mlstoolbox` (not on `mlevol/integracion`), never rebase.
- [ ] `comprobar_upstream.py` all `OK`; Joan's tests and `mlevol/tests` pass.
- [ ] The synthetic pair of the fork gives the expected 4 differences.
- [ ] New tag `mlstoolbox-vN+1` pushed (never move an old tag).
- [ ] `DSD_REF` changed in every file of `mls_dvd_taxonomy`, image rebuilt.
- [ ] `/api/dsd/health` shows the new tag; one comparison in the page works with no console errors.
- [ ] Pull requests to `develop`; the previous tag written down for a rollback.

---

## 6. Changing the taxonomy or the dictionary

Both are served by the API (`GET /api/dsd/taxonomy` and `GET /api/dsd/dictionary`). The client has no name, definition,
status text or version of the taxonomy written by hand: it shows what the API gives, so a new text or a new version
needs no change in the client, the gateway or the code of this service.

All the files below are in the fork, on branch `mlevol/mlstoolbox`:

| What you want to change | What to touch |
|---|---|
| A name, a definition, an example or a note | Only `mlevol/taxonomia.json` (the block that `ingles.py` reads, see below) |
| A text of the dictionary or of a comparison status | Only `mlevol/un_par/dictionary_en.json`. A status has a text (`comparison_status_values`), a short label (`comparison_status_labels`) and the words shown when there are no rows × columns (`comparison_status_sizes`). Write `{version}` where the version of the taxonomy goes, never the number |
| **Add a code** | See the list below |
| **A new version of the taxonomy** (for example v0.3) | See the list below |

**To add a code:**

1. The node in `mlevol/taxonomia.json`, in its place in the tree, with `detectado_por`. The metadata rules still read
   the older tree of the same file (`arbol_v01`), and a test checks that both have the same codes.
2. The rule that finds it, and its English `detail` in `mlevol/un_par/ingles.py`. Read `mlevol/un_par/RULES.md` first
   and add the rule there too.
3. `dictionary_en.json`, if a text lists codes or dimensions (the definition of the code is added by itself).
4. The tests: `mlevol/tests/test_un_par_*.py` in the fork, and the number of nodes and leaves in `tests/test_routes.py`
   of this service.

**For a new version of the taxonomy:**

1. A new block in `mlevol/taxonomia.json` (for example `taxonomia_v03`) with the same keys as `taxonomia_v02`,
   including its own `version` and `documento`. Keep the old block.
2. The function `_taxonomia()` of `mlevol/un_par/ingles.py`, which returns `TAXONOMIA["taxonomia_v02"]`. It is the only
   line of code that chooses the block.
3. The tests `mlevol/tests/test_un_par_taxonomia_*.py` and `test_un_par_sintetico.py`, which name the block and the
   version, and the comments and documents of `mlevol/un_par` that mention it.
4. Nothing in the client: it shows the new version by itself.

In **every** case the change reaches MLSToolbox with a new tag of the fork (case B) and a new `DSD_REF` (case C).

---

## 7. Deployment checklist (for the team)

**Before starting**

- [ ] The tag in `DSD_REF` is pushed to `MLEvol/DSDifferences`; without it the image cannot be built.
- [ ] The tag that is running now is written down, for a rollback (`fork_version` in `/api/dsd/health`).

**Pull requests to `develop`, in this order**

- [ ] 1. `mls_dvd_taxonomy` (service)
- [ ] 2. `mls_toolbox_server` (gateway)
- [ ] 3. `mls_toolbox_client` (client)

**Environments**

Development and production run on the same server and on the same Docker network, so the names and the ports must be
different:

| | local | development | production |
|---|---|---|---|
| Branch | your own | `develop` | `main` |
| File (copy of its `.example`) | `.env.local` | `.env.development` | `.env.production` |
| Service container | `mls_dvd_taxonomy` | `mls_dvd_taxonomy_dev` | `mls_dvd_taxonomy` |
| Gateway container | `mls_toolbox_server` | `mls_toolbox_server_dev` | `mls_toolbox_server` |
| Client container | `mls_toolbox_client` | `mls_toolbox_client_dev` | `mls_toolbox_client` |
| Service port (only inside the network) | 5070 | 5070 | 5070 |
| Gateway port on the host | 5000 | 5001 | 5000 |
| Client port on the host | 4200 | 4201 | 4200 |
| Command (service and gateway) | `docker compose --env-file .env.local up -d --build` | `docker compose --env-file .env.development up -d --build` | `docker compose --env-file .env.production up -d --build` |

- [ ] Each repository has its `.env.<environment>`, copied from the `.example` of the same branch.
- [ ] `DSDIFFERENCES_URL` of the gateway is `http://<service container>:5070`, with the name of the table.
- [ ] Development and production use separate clones **and** separate Compose projects. By default the project is the
      name of the folder: two clones in folders with the same name are the same project, and starting one environment
      replaces the container of the other. Check with `docker compose ls`; to separate them, use different folder names
      or set `COMPOSE_PROJECT_NAME` in the `.env.<environment>`.

**Build and start, in this order**

- [ ] The network exists: `docker network ls | grep mls-network`. If it does not, `docker network create mls-network`.
- [ ] 1. Service: the command of the table, and then its tests (case C, step 2).
- [ ] 2. Gateway: the command of the table.
- [ ] 3. Client: `--build` does not compile it (its container only serves the `dist` folder), so compile it first:
      `docker compose --env-file .env.<environment> --profile build run --rm client-build`, and then
      `docker compose --env-file .env.<environment> up -d client`.

**Checks**

- [ ] From inside the network, the gateway reaches the service:
      ```bash
      # development
      docker exec mls_toolbox_server_dev wget -qO- http://mls_dvd_taxonomy_dev:5070/api/dsd/health
      # production
      docker exec mls_toolbox_server wget -qO- http://mls_dvd_taxonomy:5070/api/dsd/health
      ```
- [ ] Through the gateway, on the server: `curl http://localhost:5001/api/dsd/health` (development) or
      `curl http://localhost:5000/api/dsd/health` (production). `fork_version` must be the `DSD_REF` of that environment.
- [ ] In the page `/dataset_differences`, the synthetic pair of the fork (section 2.2) gives 4 differences and the
      status "Compared"; "Tool version", at the end of the side bar, shows the new tag.
- [ ] The Taxonomy and Dictionary windows open and the CSV downloads.
- [ ] The browser console has no errors.

**If something fails**

| What you see | Usual cause | What to do |
|---|---|---|
| The gateway of development does not reach the service | The service was started without `.env.development`, so its container has no `_dev` | `docker ps`; start it again with `--env-file .env.development` |
| `DSDIFFERENCES_URL` is right in the `.env` file but the gateway uses another address (for example, development answers with the service of production) | The variable is not in `environment:` of its `docker-compose.yml`, so the container does not receive it and uses the default of `app/config.py` | `docker exec <gateway container> env \| grep DSDIFFERENCES_URL`; add it to `environment:` |
| `/api/dsd/health` shows an old tag after an update | The `.env.<environment>` of the server still has the old `DSD_REF`, which wins over the default of the repository | Change it there too, and build again with `--no-cache` |
| Development and production show different versions | `DSD_REF` is different in their files. It can be on purpose while a new tag is tested | Compare the two files |
| The build stops at `git clone` with "Remote branch ... not found" | The tag of the fork is not published | Push the tag, or use the previous one |
| Starting one environment stops the other | Both are the same Compose project | See "Environments" above |

**To go back**

- [ ] Only the core: set `DSD_REF` to the previous tag in the `.env.<environment>` of the service, then
      `docker compose --env-file .env.<environment> build --no-cache` and `docker compose --env-file .env.<environment> up -d`. The client still works with an older core: it shows the code of the status when the
      core has no label for it.
- [ ] The page or the gateway: revert the pull request, then build and start that repository again.

---

## 8. Versions

| Tag | Commit | What it brought |
|---|---|---|
| `mlstoolbox-v1` | `7637c50` | First version: two zips, table engine + metadata rules, dictionary for the end user, row counts in C421/C422 |
| `mlstoolbox-v2` | `bf694ce` | Taxonomy v0.2 (names, definitions, "detected by") and `GET /taxonomy` for the Taxonomy window |
| `mlstoolbox-v3` | `76c36e1` | Clearer texts for the comparison status, with a short label and a text for missing row and column counts. Same rules, same result format |

Planned for `mlstoolbox-v4`:

- the version date and the commits stop counting as C000 (decision of 8 December), and the matching rule for the dates
  declared in Croissant;
- a notice for columns called `Unnamed: N` (usually the row index that pandas saved in the CSV).

---

## 9. Tip: avoid pushing by mistake

In a local clone you only read from, you can block `git push` for a remote while keeping `fetch`:

```bash
git remote set-url --push upstream NO_PUSH
```

`git push` to that remote then fails at once. To push on purpose, remove it for that one command and put it back:

```bash
git config --unset remote.origin.pushurl && git push origin <branch> ; git config remote.origin.pushurl NO_PUSH
```
