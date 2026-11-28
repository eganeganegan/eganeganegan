# Scientific workstation

The root README and themed assets are generated. Keep profile text in
`templates/README.md.j2` and project categories, molecule entries, camera settings,
and optional panel controls in `config.toml`.

## Local usage

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run:

```sh
uv sync
make check
make preview
uv run workstation
```

The preview uses the latest locally cached public snapshot or the bundled
2026-11-28 snapshot. Pass `--snapshot data/snapshots/bootstrap.json` to force the
bundled snapshot, `--tree radial` to change the dendrogram layout, or
`--pdb 1CRN` to render crambin. `--output /path/to/preview` keeps preview outputs
out of the repository. `--date YYYY-MM-DD` sets the UTC date for a fresh collection.
Snapshot dates drive render-time clocks during offline replay.

The bootstrap snapshot uses public default-branch revisions checked against
GitHub, then scans those exact Git objects. It omits API fields that were
unavailable during capture. The coordinate fixture is the deposited
[RCSB 1CRN mmCIF](https://www.rcsb.org/structure/1CRN), redistributed under the
[wwPDB data usage policy](https://www.wwpdb.org/about/usage-policies).

ProteinTTY 0.14.0 provides its authentic ASCII frame through
`ascii-protein --snapshot`. The workflow builds the exact upstream commit in
`scripts/build-proteintty.sh`. Locally, put that version of `ascii-protein` on
`PATH` or set `PROTEINTTY_BIN` to the binary path. Auto mode uses the independent
coordinate renderer if ProteinTTY is missing or a custom charset, subset of chains,
or flat depth mode is configured. Setting `backend = "proteintty"` requires the
native backend and its compatible options. Both support camera and dimensions.

## GitHub Actions

CI runs Ruff, Pytest, and a network-independent preview. The refresh workflow
runs daily at 09:23 UTC and supports manual dispatch on `main`. It stages only
the generated README and two theme directories and pushes a commit when their
contents change. If `main` requires pull requests, permit the workflow bot to
update generated assets or adapt the final step to open a pull request.

The workflow uses its built-in GitHub token. If cross-repository reads or
GraphQL are restricted, set `WORKSTATION_GITHUB_READ_TOKEN` to a credential
limited to public reads. The workstation excludes forks, the profile
repository itself, and any non-public repository. The contribution matrix
uses the visibility GitHub exposes in its public-profile calendar, with no
private repository records requested. Using a broader personal token can
change that visibility, so use a token with public access only.

Repository scope comes from the REST repository listing. The registry uses
the default-branch head's committer timestamp and GitHub's latest published
non-prerelease release. Activity counts cover all default-branch committers.
Workflow status reports the latest visible run for the project's configured
CI workflow or, where no CI workflow is configured, the default branch.
GitHub contribution counts use a separate GraphQL calendar and include the
activity types that GitHub places on that calendar. There is no per-language
contribution estimate.

Source scans are cached by analyzer version and exact revision. Archives are
read without extracting paths to disk. The scanner counts physical code,
comment, and blank lines with Pygments across recognized source files. A line
with code and a trailing comment counts as code. GitHub's separate language
bytes appear in the registry's source details when available. The dendrogram
uses GitHub language byte proportions when available for both repositories
and locally measured line proportions otherwise. Projects with no observed
features are omitted from clustering. The dependency panel distinguishes
manifest URLs, shared packages, matching import names, and curated domains.

## Import measured benchmarks

After running a benchmark on a local machine, create a JSON object or array of
objects in `data/benchmarks/`. Keep the measurements and provenance together.
Use the [JSON schema](benchmark.schema.json) to validate the format.

The required fields are `project`, `benchmark`, `suite`, `mode`, `metric`,
`hardware`, `operating_system`, `version`, `commit`, `compiler`, `flags`,
`problem_size`, `runtime`, `throughput` (nullable), `repetitions`, `date`, and
`label`. Add `workers` for scaling figures and `memory` for peak memory results.
Each measurement has `value` and `unit` plus an optional `stddev` in the same
units. Record the test protocol and inputs under `problem_size`.

Use `comparison` for side-by-side CPU/GPU, throughput, runtime, or memory
measurements. Mixed configurations are labeled on the figure, with full
provenance beneath it. Use `speedup` or `strong-scaling` for fixed-workload
speedup, `weak-scaling` for runtime at a fixed `problem_size.per_worker`, and
`historical` for dates and revisions under the same hardware, workload, and
build conditions. Keep scheduler allocations and units consistent within a
suite. The lowest worker count is the reference for relative speedup. Speedup
uncertainty uses first-order propagation for independent measurements.

Run `make preview` and inspect the plotted controls, units, and run details
before committing the JSON. The README skips this section until measurements
are present. Keep unpublished or lab-restricted data out of this repository.
