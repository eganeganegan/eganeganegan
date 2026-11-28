import logging
import urllib.parse
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone

from .cache import Unavailable
from .models import Repository
from .source import scan_revision

API = "https://api.github.com"
LOG = logging.getLogger(__name__)


def endpoint(path, **params):
    return f"{API}{path}" + ("?" + urllib.parse.urlencode(params) if params else "")


def paginate(http, path, **params):
    for page in range(1, 101):
        items = http.json(endpoint(path, per_page=100, page=page, **params))
        if not isinstance(items, list):
            raise Unavailable(f"Expected a list from {path}")
        yield from items
        if len(items) < 100:
            return
    raise Unavailable(f"Pagination exceeded 100 pages for {path}")


def optional(label, call, *, absent=()):
    try:
        return call()
    except Unavailable as exc:
        if exc.status not in absent:
            LOG.warning("%s unavailable (%s)", label, exc)
        return None


def issue_counts(http, route, has_issues):
    if has_issues:
        records = optional(
            f"{route} issues and pull requests",
            lambda: list(paginate(http, route + "/issues", state="open")),
        )
        if records is not None:
            pulls = sum("pull_request" in record for record in records)
            return len(records) - pulls, pulls
    records = optional(
        f"{route} pull requests",
        lambda: list(paginate(http, route + "/pulls", state="open")),
    )
    return None, len(records) if records is not None else None


def collect_repository(http, login, item, today, max_mb, ci_workflow=None):
    name = item["name"]
    route = f"/repos/{login}/{name}"
    branch = item["default_branch"]
    license_data = item.get("license") or {}
    repo = Repository(
        name=name,
        url=f"https://github.com/{login}/{name}",
        description=item.get("description") or "",
        language=item.get("language"),
        stars=item.get("stargazers_count"),
        archived=item.get("archived"),
        topics=item.get("topics") or [],
        updated=item.get("updated_at"),
        license=license_data.get("spdx_id"),
    )
    if repo.license == "NOASSERTION":
        repo.license = license_data.get("name")
    repo.language_bytes = optional(name, lambda: http.json(endpoint(route + "/languages")))
    since = (today - timedelta(days=29)).isoformat() + "T00:00:00Z"
    until = today.isoformat() + "T23:59:59Z"

    def head_commit():
        return http.json(endpoint(route + "/commits", sha=branch, per_page=1))

    try:
        head = head_commit()
    except Unavailable as exc:
        head = [] if exc.status == 409 else None
        if head is None:
            LOG.warning("%s HEAD unavailable (%s)", name, exc)
    if head:
        commit = head[0]
        repo.revision = commit["sha"]
        repo.commit_date = commit["commit"]["committer"]["date"]
        history = optional(
            f"{name} commits",
            lambda: list(
                paginate(http, route + "/commits", sha=repo.revision, since=since, until=until)
            ),
        )
        if history is not None:
            repo.commits = [record["commit"]["committer"]["date"][:10] for record in history]
        try:
            scan = scan_revision(http, login, name, repo.revision, max_mb)
            for key, value in scan.items():
                setattr(repo, key, value)
        except (Unavailable, ValueError, zipfile.BadZipFile, OSError, RuntimeError) as exc:
            LOG.warning("Source scan unavailable for %s (%s)", name, exc)
    elif head == []:
        repo.commits = []
    release = optional(
        f"{name} release", lambda: http.json(endpoint(route + "/releases/latest")), absent=(404,)
    )
    if release:
        repo.release, repo.release_url = release["tag_name"], release["html_url"]
    repo.issues, repo.pulls = issue_counts(http, route, item.get("has_issues"))
    runs_path = "/actions/runs"
    if ci_workflow:
        runs_path = "/actions/workflows/" + urllib.parse.quote(ci_workflow, safe="") + "/runs"
    runs = optional(
        f"{name} Actions",
        lambda: http.json(endpoint(route + runs_path, branch=branch, per_page=1)),
    )
    if runs and runs.get("workflow_runs"):
        run = runs["workflow_runs"][0]
        repo.ci = (run.get("conclusion") or run["status"]).replace("_", " ")
        repo.ci_url = run["html_url"]
    return repo


def repositories(http, login, today, max_mb, ci_workflows=None):
    records = paginate(http, f"/users/{login}/repos", type="owner", sort="full_name")
    public = [
        item
        for item in records
        if not item.get("private", True)
        and item.get("visibility", "public") == "public"
        and item["owner"]["login"].casefold() == login.casefold()
        and item["name"].casefold() != login.casefold()
        and not item.get("fork")
    ]

    def collect(item):
        args = (http, login, item, today, max_mb)
        workflow = (ci_workflows or {}).get(item["name"].casefold())
        return (
            collect_repository(*args, ci_workflow=workflow)
            if workflow
            else collect_repository(*args)
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(collect, public))


CONTRIBUTIONS_QUERY = """
query Calendar($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""


def contributions(http, login, today, days):
    start = today - timedelta(days=days - 1)
    finish = datetime.combine(today, time.max, tzinfo=timezone.utc).replace(microsecond=0)
    periods = [(start, today)] if days < 366 else [(start, start), (start + timedelta(1), today)]
    combined = {}
    for first, last in periods:
        result = http.json(
            endpoint("/graphql"),
            ttl=3600,
            payload={
                "query": CONTRIBUTIONS_QUERY,
                "variables": {
                    "login": login,
                    "from": first.isoformat() + "T00:00:00Z",
                    "to": last.isoformat() + finish.strftime("T%H:%M:%SZ"),
                },
            },
        )
        if result.get("errors") or not (result.get("data") or {}).get("user"):
            raise Unavailable("GitHub GraphQL contribution calendar is inaccessible")
        calendar = result["data"]["user"]["contributionsCollection"]["contributionCalendar"]
        for week in calendar["weeks"]:
            for day in week["contributionDays"]:
                if first <= date.fromisoformat(day["date"]) <= last:
                    combined[day["date"]] = day["contributionCount"]
    if len(combined) != days:
        raise Unavailable("GitHub returned an incomplete contribution calendar")
    return dict(sorted(combined.items()))
