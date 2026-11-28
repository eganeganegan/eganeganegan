import io
import json
import shutil
import zipfile
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

import numpy as np
import pytest
from PIL import Image

from workstation import github, pdb, pipeline
from workstation.cache import Http, Unavailable
from workstation.config import load
from workstation.models import Repository, Snapshot
from workstation.renderers import activity, ascii_protein, benchmarks, dependencies, repository_tree
from workstation.renderers.molecule import orientation, project
from workstation.source import archive_scan, count_lines
from workstation.themes import THEMES

ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 11, 28)


@pytest.fixture
def settings():
    return load(ROOT / "config.toml")


@pytest.fixture
def crambin():
    return pdb.parse(ROOT / "data" / "snapshots" / "1CRN.cif", "1CRN")


def test_real_structure_metadata_and_projection(crambin):
    assert (crambin.chains, crambin.residues, crambin.atoms) == (1, 46, 327)
    assert crambin.resolution == "1.5"
    coords, depth = project(crambin.coordinates, [-25, 20, 9], 10, 20, 200, 100)
    assert np.all(coords.min(axis=0) >= [9.99, 19.99])
    assert np.all(coords.max(axis=0) <= [210.01, 120.01])
    assert (depth.min(), depth.max()) == pytest.approx((0, 1))
    rotation = orientation([90, 15, 30])
    assert rotation @ rotation.T == pytest.approx(np.eye(3))
    sampled = pdb.parse(crambin.raw_path, "1CRN", "atoms", 30)
    assert len(sampled.coordinates) == 30 and sampled.atoms == 327


def test_standalone_and_native_ascii(settings, crambin):
    options = settings["ascii"]
    camera = settings["molecule"]["camera"]
    frame, label = ascii_protein.standalone(crambin, options, camera)
    assert label.startswith("Independent")
    assert len(frame) == options["height"]
    assert max(map(len, frame)) <= options["width"]
    assert len(set("".join(frame)) - {" "}) > 1
    options["chains"] = ["unknown"]
    assert ascii_protein.standalone(crambin, options, camera)[0] == []
    executable = shutil.which("ascii-protein")
    if executable is None:
        pytest.skip("Optional native executable unavailable")
    lines, backend = ascii_protein.protein_tty(crambin, options, camera, executable)
    assert backend.startswith("ProteinTTY")
    assert all(line.isascii() and len(line) == options["width"] for line in lines)


def test_source_archive_excludes_non_source_and_preserves_dependency_evidence():
    files = {
        "repo-v1/src/main.py": '# standalone\nx = "# string"  # trailing\n\nimport example\n',
        "repo-v1/vendor/copied.py": "print('vendored')\n",
        "repo-v1/src/file.generated.ts": "let generated = 1;",
        "repo-v1/model.pdb": "ATOM",
        "repo-v1/package-lock.json": "{}",
        "repo-v1/README.md": "Molecular engine",
        "repo-v1/pyproject.toml": """[project]
name = "a"
dependencies = ["Example>=1", "sample @ git+https://github.com/owner/sample.git"]
[project.urls]
Homepage = "https://github.com/owner/marketing"
""",
    }
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    result = archive_scan(stream.getvalue())
    assert result["source"] == {"Python": {"comment": 1, "blank": 1, "code": 2, "files": 1}}
    assert result["dependencies"] == ["example", "sample"]
    assert result["repository_dependencies"] == ["owner/sample"]
    assert result["imports"] == ["example"]
    assert result["structure"] == ["src/"]
    assert count_lines("x.cpp", "/* comment\n * continues */\n#include <array>\n") == {
        "comment": 2,
        "code": 1,
    }


def test_dendrogram_uses_repository_features(settings):
    repos = [
        Repository("A", "", readme="ribosome geometry coordinates", language_bytes={"Julia": 80}),
        Repository("B", "", readme="ribosome geometry simulation", language_bytes={"Julia": 60}),
        Repository("C", "", readme="tracking sales accounting", language_bytes={"Go": 100}),
    ]
    matrix = repository_tree.distance_matrix(repos, settings["similarity"])
    assert np.all(np.diag(matrix) == 0)
    assert np.allclose(matrix, matrix.T)
    assert matrix[0, 1] < matrix[0, 2]
    for style in ("radial", "rectangular"):
        document = repository_tree.render(THEMES["light"], repos, settings, style)
        assert document == repository_tree.render(THEMES["light"], repos, settings, style)
        ElementTree.fromstring(document)


def test_dependency_classification(settings):
    repos = [
        Repository(
            "ProteinTTY",
            "",
            repository_dependencies=["eganeganegan/jlmol.jl"],
            dependencies=["a", "b"],
        ),
        Repository("JlMol.jl", "", dependencies=["a", "b"]),
        Repository("Research", "", imports=["jlmol"]),
    ]
    graph = dependencies.relationships(repos, settings)
    assert set(graph["ProteinTTY"]["JlMol.jl"]["evidence"]) == {"declared", "shared", "domain"}
    assert graph["Research"]["JlMol.jl"]["evidence"] == {"import": "Research → JlMol.jl"}
    assert b"Declared repo URL" in dependencies.render(
        THEMES["dark"], graph, settings["dependencies"]
    )


def test_graphql_uses_actual_dates_and_refuses_incomplete_data():
    class FakeCalendar:
        def json(self, url, **kwargs):
            assert url.endswith("/graphql")
            variables = kwargs["payload"]["variables"]
            first = date.fromisoformat(variables["from"][:10])
            last = date.fromisoformat(variables["to"][:10])
            days = [
                {"date": (first + timedelta(i)).isoformat(), "contributionCount": i % 7}
                for i in range((last - first).days + 1)
            ]
            return {
                "data": {
                    "user": {
                        "contributionsCollection": {
                            "contributionCalendar": {"weeks": [{"contributionDays": days}]},
                        }
                    }
                }
            }

    calendar = github.contributions(FakeCalendar(), "public-example", TODAY, 366)
    assert len(calendar) == 366 and max(calendar) == TODAY.isoformat()
    assert sum(activity.monthly(calendar).values()) == sum(calendar.values())
    assert b"CONTRIBUTIONS" in activity.render(THEMES["dark"], calendar, ["active_days"])
    with pytest.raises(Unavailable):
        github.contributions(
            Http(ROOT / "data" / "cache", offline=True), "public-example", TODAY, 5
        )


def test_rest_discovery_filters_private_and_paginates(monkeypatch):
    calls = []

    def item(name, **extra):
        return {"name": name, "owner": {"login": "account"}, "private": False, **extra}

    class FakeRest:
        def json(self, url):
            page = parse_qs(urlsplit(url).query)["page"][0]
            calls.append(page)
            if page == "1":
                return [item("account"), item("fork", fork=True)] + [
                    {"name": f"hidden-{i}", "private": True} for i in range(98)
                ]
            return [item("project"), item("internal", visibility="internal")]

    monkeypatch.setattr(
        github, "collect_repository", lambda http, login, item, day, max_mb: item["name"]
    )
    assert github.repositories(FakeRest(), "account", TODAY, 10) == ["project"]
    assert calls == ["1", "2"]


def test_benchmark_schema_and_compatibility(tmp_path):
    base = {
        "project": "test-only",
        "benchmark": "kernel",
        "suite": "same-hardware",
        "mode": "strong-scaling",
        "metric": "runtime",
        "hardware": "test machine",
        "operating_system": "test OS",
        "version": "1.0",
        "commit": "abcdef123",
        "compiler": "test compiler",
        "flags": ["-O2"],
        "problem_size": {"items": 10},
        "repetitions": 5,
        "date": "2026-11-20",
        "label": "CPU",
        "throughput": None,
        "runtime": {"value": 2.6, "unit": "s", "stddev": 0.1},
    }
    other = dict(base, workers=4, runtime={"value": 0.9, "unit": "s", "stddev": 0.08})
    (tmp_path / "test.json").write_text(json.dumps([base, other]))
    ((key, rows),) = benchmarks.load(tmp_path).items()
    svg = benchmarks.render(THEMES["dark"], key, rows)
    assert b"propagated SD" in svg
    rows[1].hardware = "different"
    with pytest.raises(ValueError, match="incompatible"):
        benchmarks.render(THEMES["dark"], key, rows)
    with pytest.raises(ValueError, match="positive finite"):
        benchmarks.Benchmark.parse(dict(base, runtime={"value": -1, "unit": "s"}))


def test_snapshot_preview_is_deterministic_and_accessible(tmp_path, settings, crambin):
    snapshot = Snapshot.from_dict(json.loads((ROOT / "data/snapshots/bootstrap.json").read_text()))
    settings["ascii"]["backend"] = "standalone"
    assets = pipeline.render(ROOT, tmp_path, settings, snapshot, crambin)
    assert assets == pipeline.render(ROOT, tmp_path, settings, snapshot, crambin)
    readme = (tmp_path / "README.md").read_text()
    assert "Anthony Egan" in readme and "[1CRN]" in readme
    assert "Independent coordinate renderer" in readme
    assert "## Selected benchmarks" not in readme
    assert "The contribution calendar is unavailable" in readme
    for name, data in assets.items():
        if name.suffix == ".svg":
            node = ElementTree.fromstring(data)
            assert node.attrib["aria-label"]
        if name.suffix == ".png":
            assert Image.open(io.BytesIO(data)).size == (760, 360)
    snapshot.repositories.clear()
    pipeline.render(ROOT, tmp_path, settings, snapshot, None)
    assert not (tmp_path / "assets/dark/source.svg").exists()
    assert not (tmp_path / "assets/dark/molecule.png").exists()


def test_repository_status_keeps_issues_and_pull_requests_separate(monkeypatch):
    monkeypatch.setattr(github, "scan_revision", lambda *args: {"source": {"Python": {"code": 5}}})

    class MetadataAPI:
        def json(self, url, **kwargs):
            path, query = urlsplit(url).path, parse_qs(urlsplit(url).query)
            if path.endswith("/commits") and "since" not in query:
                return [
                    {"sha": "a" * 40, "commit": {"committer": {"date": "2026-11-04T20:01:03Z"}}}
                ]
            if path.endswith("/commits"):
                return [{"commit": {"committer": {"date": "2026-11-04T20:01:03Z"}}}]
            if path.endswith("/issues"):
                return [{"number": 1}, {"number": 2, "pull_request": {}}]
            if path.endswith("/releases/latest"):
                raise Unavailable("HTTP 404", 404)
            if path.endswith("/actions/runs"):
                return {
                    "workflow_runs": [
                        {
                            "html_url": "https://github.com/account/name/actions/runs/1",
                            "conclusion": "timed_out",
                        }
                    ]
                }
            if path.endswith("/languages"):
                return {"Python": 36}
            raise AssertionError(url)

    result = github.collect_repository(
        MetadataAPI(),
        "account",
        {"name": "repo", "default_branch": "main", "has_issues": True},
        TODAY,
        100,
    )
    assert (result.issues, result.pulls, result.release, result.ci) == (1, 1, None, "timed out")
    assert result.commits == ["2026-11-04"]
    assert result.source["Python"]["code"] == 5
    assert result.language_bytes["Python"] == 36


def test_literature_uses_public_dates_and_deduplicates():
    from workstation.research import literature

    class EuropePMC:
        def json(self, url, **kwargs):
            query = parse_qs(urlsplit(url).query)
            assert "FIRST_PDATE:[2026-11-19 TO 2026-11-28]" in query["query"][0]
            return {
                "resultList": {
                    "result": [
                        {
                            "title": "A test publication",
                            "firstPublicationDate": "2026-11-21",
                            "doi": "10.1000/example",
                            "journalInfo": {"journal": {"title": "Test Journal"}},
                        }
                    ]
                }
            }

    papers = literature(EuropePMC(), {"queries": ["a", "b"], "days": 10, "per_query": 2}, TODAY)
    assert papers == [
        {
            "title": "A test publication",
            "date": "2026-11-21",
            "journal": "Test Journal",
            "url": "https://doi.org/10.1000/example",
        }
    ]


def test_readme_optional_panels_render_real_input_shapes(tmp_path, monkeypatch, settings, crambin):
    row = benchmarks.Benchmark(
        project="TEST FIXTURE",
        benchmark="test workload",
        suite="local",
        mode="comparison",
        metric="runtime",
        hardware="test hardware",
        operating_system="test OS",
        version="0",
        commit="deadbeef",
        compiler="test compiler",
        flags=["-O2"],
        problem_size={"points": 1},
        runtime={"value": 1.5, "unit": "s", "stddev": 0.2},
        throughput=None,
        repetitions=2,
        date="2026-11-27",
        label="test run",
    )
    key = (row.project, row.benchmark, row.suite, row.mode, row.metric, "s")
    monkeypatch.setattr(benchmarks, "load", lambda *_: {key: [row]})
    settings["ascii"]["backend"] = "standalone"
    settings["literature"]["enabled"] = True
    settings["dependencies"].update(minimum_edges=1, minimum_shared=1)
    snapshot = Snapshot(
        TODAY.isoformat(),
        [
            Repository("A", "https://github.com/account/A", dependencies=["test-package"]),
            Repository("B", "https://github.com/account/B", dependencies=["test-package"]),
        ],
        {"2026-11-27": 1, "2026-11-28": 5},
        [
            {
                "title": "Test paper",
                "date": "2026-11-28",
                "url": "https://example.org/paper",
                "journal": "Test venue",
            }
        ],
    )
    pipeline.render(ROOT, tmp_path, settings, snapshot, crambin)
    readme = (tmp_path / "README.md").read_text()
    for expected in (
        "assets/dark/contributions.svg",
        "1.5 ± 0.2 s",
        "Shared packages",
        "Automated literature feed",
    ):
        assert expected in readme
