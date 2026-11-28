from dataclasses import dataclass, field
from typing import Any


@dataclass
class Repository:
    name: str
    url: str
    description: str = ""
    language: str | None = None
    topics: list[str] = field(default_factory=list)
    stars: int | None = None
    archived: bool | None = None
    license: str | None = None
    updated: str | None = None
    commit_date: str | None = None
    revision: str | None = None
    release: str | None = None
    release_url: str | None = None
    issues: int | None = None
    pulls: int | None = None
    ci: str | None = None
    ci_url: str | None = None
    commits: list[str] | None = None
    language_bytes: dict[str, int] | None = None
    readme: str = ""
    structure: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    repository_dependencies: list[str] = field(default_factory=list)
    source: dict[str, dict[str, int]] | None = None


@dataclass
class Snapshot:
    date: str
    repositories: list[Repository]
    contributions: dict[str, int] | None = None
    literature: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data):
        return cls(
            date=data["date"],
            repositories=[Repository(**item) for item in data["repositories"]],
            contributions=data.get("contributions"),
            literature=data.get("literature", []),
        )
