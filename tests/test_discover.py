from __future__ import annotations

from tf import discover as d

TRENDING = """
<article class="Box-row">
  <h2 class="h3 lh-condensed">
    <a data-view-component="true" class="Link" href="/owner/repo">owner / repo</a>
  </h2>
</article>
<article class="Box-row">
  <h2 class="h3 lh-condensed">
    <a href="/Other-Org/my.repo_2">x</a>
  </h2>
</article>
<article class="Box-row">
  <h2 class="h3 lh-condensed">
    <a href="/owner/repo">dup</a>
  </h2>
</article>
<a href="/owner/not-a-heading">ignored</a>
"""

DEVS = """
<article>
  <div class="f6">Popular repo</div>
  <h1 class="h4 lh-condensed"><a class="css-truncate" href="/dev1/tool">tool</a></h1>
</article>
<article>
  <div class="f6">Popular repo</div>
  <h1 class="h4 lh-condensed"><a href="/dev2/other">other</a></h1>
</article>
<article>
  <div class="f6">Popular repo</div>
  <h1 class="h4 lh-condensed"><a href="/dev1/tool">dup</a></h1>
</article>
<h1 class="h4 lh-condensed"><a href="/nobody/skipped">no label</a></h1>
"""


def test_parse_trending_dedupes_in_order():
    assert d.parse_trending(TRENDING) == ["owner/repo", "Other-Org/my.repo_2"]


def test_parse_trending_devs_dedupes_in_order():
    assert d.parse_trending_devs(DEVS) == ["dev1/tool", "dev2/other"]


def test_parsers_return_empty_on_changed_markup():
    assert d.parse_trending("<div>new markup</div>") == []
    assert d.parse_trending_devs("<div>new markup</div>") == []


def test_record_gh_trending_is_idempotent(tmp_path):
    path = tmp_path / "gh-trending.json"
    d.record_gh_trending(["R_a", "R_b"], "2026-11-21", path)
    d.record_gh_trending(["R_a"], "2026-11-22", path)
    log = d.record_gh_trending(["R_a"], "2026-11-22", path)
    assert log["repos"] == {"R_a": ["2026-11-21", "2026-11-22"], "R_b": ["2026-11-21"]}


class FakeSearch:
    """GraphQL search stub: `stars` per repo; honours `stars:>=N` / `stars:A..B` and the 1,000 cap."""

    def __init__(self, stars: dict[str, int]):
        self.stars = stars
        self.queries: list[str] = []

    def graphql(self, query, variables):
        q = variables["q"]
        self.queries.append(q)
        rng = q.split("stars:")[1].split()[0]
        lo, hi = (int(rng[2:]), None) if rng.startswith(">=") else map(int, rng.split(".."))
        hits = sorted(r for r, s in self.stars.items() if s >= lo and (hi is None or s <= hi))
        start = int(variables["after"] or 0)
        reachable = hits[:d.SEARCH_CAP]
        page = reachable[start : start + 100]
        more = start + 100 < len(reachable)
        return {"data": {"search": {"repositoryCount": len(hits), "nodes": [{"id": r} for r in page],
                                    "pageInfo": {"hasNextPage": more, "endCursor": str(start + 100)}}}}


def test_search_topic_splits_past_the_cap():
    stars = {f"R_{i:05}": 1000 + i * 3 for i in range(2500)}
    gh = FakeSearch(stars)
    got = d.search_topic(gh, "ai-agents", 1000)
    assert sorted(n["id"] for n in got) == sorted(stars)
    assert all("topic:ai-agents" in q for q in gh.queries)


def test_search_topic_single_query_under_the_cap():
    gh = FakeSearch({f"R_{i}": 2000 for i in range(150)})
    assert len(d.search_topic(gh, "t", 1000)) == 150
    assert len(gh.queries) == 2  # two pages, no split
