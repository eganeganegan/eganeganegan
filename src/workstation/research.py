from datetime import timedelta
from urllib.parse import quote, urlencode

from .github import optional


def literature(http, settings, today):
    start = today - timedelta(days=settings["days"] - 1)
    papers = {}
    for query in settings["queries"]:
        params = urlencode(
            {
                "query": f"({query}) AND FIRST_PDATE:[{start} TO {today}]",
                "pageSize": settings["per_query"],
                "format": "json",
                "resultType": "core",
            }
        )
        response = optional(
            "Europe PMC",
            lambda params=params: http.json(
                "https://www.ebi.ac.uk/europepmc/webservices/rest/search?" + params,
                ttl=86400,
            ),
        )
        if response is None:
            continue
        for entry in response.get("resultList", {}).get("result", []):
            title, published = entry.get("title"), entry.get("firstPublicationDate")
            doi = entry.get("doi")
            if not title or not published:
                continue
            source, identifier = entry.get("source"), entry.get("id")
            if not doi and not (source and identifier):
                continue
            url = (
                ("https://doi.org/" + quote(doi, safe="/"))
                if doi
                else (
                    f"https://europepmc.org/article/{quote(source, safe='')}/{quote(identifier, safe='')}"
                )
            )
            key = doi.casefold() if doi else " ".join(title.casefold().split()).strip(".")
            papers[key] = {
                "title": title,
                "date": published,
                "journal": entry.get("journalTitle")
                or (entry.get("journalInfo") or {}).get("journal", {}).get("title")
                or source
                or "Europe PMC",
                "url": url,
            }
    return sorted(papers.values(), key=lambda paper: (paper["date"], paper["title"]), reverse=True)
