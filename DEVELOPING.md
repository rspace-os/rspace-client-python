## Development

Python 3.10 or later is required. We aim to support only active versions of Python.

### Setup

Create a virtual environment with Python 3.10 or later. With `conda`, this creates one with Python 3.12:

```
conda env create -f environment.yaml
conda activate rspace-client
``` 

We use `poetry` (2.3 or later) for dependency management. [Install Poetry](https://python-poetry.org/docs/#installation)

From this directory, run 

`poetry install` 

to install all project dependencies, including the dev tools below, into your virtual environment.

### Linting, formatting and type checking

We use [ruff](https://docs.astral.sh/ruff/) for linting and formatting, and [mypy](https://mypy-lang.org/) for type checking.

```
poetry run ruff check rspace_client examples tools
poetry run ruff format rspace_client examples tools
poetry run mypy rspace_client
```

To run these checks on every commit, install the [pre-commit](https://pre-commit.com/) hooks:

```
poetry run pre-commit install
```

### Running tests

Tests are a mixture of plain unit tests and integration tests that make calls to a live RSpace server.

#### Unit tests only

```
poetry run pytest -m "not integration"
```

#### Integration tests

Integration tests require credentials for a live RSpace instance. Create a `.env` file in the project root:

```
RSPACE_URL=https://<your-rspace-domain>
RSPACE_API_KEY=<your-api-key>
```

Then run:

```
poetry run pytest -m integration
```

Integration tests should be run with a new RSpace account that does not belong to any groups.

#### How CI runs integration tests

CI doesn't use a long-lived RSpace deployment or your credentials. Each run builds `rspace-web` from source and starts it fresh (Maven/Jetty, seeded database). That gives a known built-in `sysadmin1` account and API key (seeded by rspace-web's own dev/test fixtures), but authenticating purely via API key without ever logging in hits a lazy-initialization bug on that account's first write (its home folder isn't created yet). So CI does one plain HTTP login first (`.github/scripts/warmup_sysadmin.py`), which runs the same initialization correctly, then uses the account's API key directly for the whole suite. See `.github/workflows/codeql-and-tests.yml`.

If you want to reproduce this locally against your own from-source RSpace build (rather than any existing account), log in once as `sysadmin1` / `sysWisc23!` (e.g. run `warmup_sysadmin.py` against your instance) before pointing `RSPACE_API_KEY` at `abcdefghijklmnop12` in your `.env` - otherwise the first document-creation call will 500.
 
### Writing Tests
 
All top-level methods for use by client code should be unit-tested.

RSpace can be run on Docker on a developer machine, providing access to a sandbox environment.

#### Galaxy's RSpace file source

Galaxy ships an `rspace` file source built on this library's deprecated `rspace_client.eln.fs.GalleryFilesystem`, so changes here can break Galaxy. `rspace_client/tests/galaxy_plugin_contract_test.py` pins what it relies on and runs with the normal suite; a failure there is a release blocker. [tools/galaxy/README.md](tools/galaxy/README.md) shows how to drive Galaxy's real plugin without a Galaxy server, and how to try the fsspec file source proposed for Galaxy. Why the contract looks the way it does is in [docs/fsspec-filesystem-design.md](docs/fsspec-filesystem-design.md), section 8.

 
### Making a release

Releases are made on `main`. PRs are squash-merged, so a commit tagged on a PR branch never
reaches `main`, and the release workflow refuses any tag that isn't on `main`.

- Merge everything for the release into `main`, then check out `main` and pull.
- Get a clean test run.
- Make sure `CHANGELOG.md` has exactly one `## Unreleased` section, and that it names the required
  RSpace version.
- Run `./release.sh <new-version>`, for example `./release.sh 2.8.0`. The version must be `X.Y.Z`,
  and the tag `v<new-version>` must not exist locally or on `origin`. The script also refuses to
  run unless you are on `main`, with no uncommitted changes and level with `origin/main`. It renames
  `## Unreleased` to the version and date, sets the version with `poetry version` (`pyproject.toml`
  is the only file that holds it), commits, and creates the tag `v<new-version>`. Nothing is pushed
  yet, so you can still undo it with `git tag -d v<new-version> && git reset --hard HEAD~1`.
- Push the commit and the tag: `git push origin main && git push origin v<new-version>`.
- The tag push starts `.github/workflows/release.yml`. Its build job stops if the tag isn't on
  `main`, runs ruff, mypy and the unit tests, stops if the tag doesn't match the `pyproject.toml`
  version, and builds the sdist and wheel. Its publish job runs in the `pypi` GitHub environment and
  uploads them to PyPI with [Trusted Publishing](https://docs.pypi.org/trusted-publishers/), so you
  don't need an API token. If the environment requires reviewers, approve the run in the Actions tab.

One-time setup, done by a repository admin before the first release from this workflow:

- In GitHub, create the `pypi` environment (Settings > Environments). Add required reviewers and
  limit deployments to tags matching `v*`.
- On PyPI, add a GitHub trusted publisher to `rspace-client` (Manage > Publishing) with owner
  `rspace-os`, repository `rspace-client-python`, workflow `release.yml` and environment `pypi`.
