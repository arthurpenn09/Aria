"""One web search: a short query rewrite, then one DuckDuckGo results page."""
import os
from urllib.parse import urlencode, urlparse

from llm import complete_json

SEARCH_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {"query": {"type": "string"}},
    "required": ["query"],
}

MAX_RESULTS = 5

EXTRACT_JS = """() => {
  const rows = [...document.querySelectorAll('.result, .web-result, article')];
  const out = [];
  for (const row of rows) {
    const link = row.querySelector('a.result__a, h2 a, a[href]');
    if (!link) continue;
    const title = (link.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 180);
    let url = link.href || '';
    try {
      const uddg = new URL(link.href, location.href).searchParams.get('uddg');
      if (uddg) url = uddg;
    } catch (e) {}
    if (title && url) out.push({title, url});
    if (out.length >= 8) break;
  }
  return out;
}"""


def missing_key_message() -> str:
    return "XAI_API_KEY fehlt. Trag den Schlüssel in der .env ein."


async def plan_search_query(text: str) -> str:
    """One JSON call that rewrites the request into a search query."""
    if not os.environ.get("XAI_API_KEY", "").strip():
        raise RuntimeError(
            "XAI_API_KEY is not set. Copy .env.example to .env and add a key from https://console.x.ai."
        )
    cleaned = " ".join((text or "").split())[:300]
    if not cleaned:
        raise ValueError("Bitte eine Suchanfrage eingeben.")
    data = await complete_json(
        "Rewrite this as one short web-search query. Keep the user's language and meaning. "
        "Do not add a site name.\nUser: " + cleaned,
        SEARCH_SCHEMA,
    )
    query = " ".join((data.get("query") or "").split())[:180]
    return query or cleaned


def search_page_url(query: str) -> str:
    return "https://html.duckduckgo.com/html/?" + urlencode({"q": query})


def normalize_results(items) -> list:
    found, seen = [], set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        title = " ".join(str(item.get("title") or "").split())[:180]
        url = str(item.get("url") or "").strip()
        if not title or not url.startswith("http") or url in seen:
            continue
        host = (urlparse(url).hostname or "").removeprefix("www.")
        if not host or host.endswith("duckduckgo.com"):
            continue
        seen.add(url)
        found.append({"title": title, "url": url, "source": host})
        if len(found) == MAX_RESULTS:
            break
    return found


async def open_search_page(url: str) -> list:
    """Open one results page and return the links Playwright can see."""
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"]
        )
        try:
            page = await browser.new_page()
            response = await page.goto(url, wait_until="domcontentloaded", timeout=20000)
            if response and response.status >= 400:
                raise RuntimeError(f"Die Suche antwortet mit HTTP {response.status}.")
            raw = await page.evaluate(EXTRACT_JS)
        finally:
            await browser.close()
    return normalize_results(raw)


async def run_web_search(text: str) -> dict:
    query = await plan_search_query(text)
    url = search_page_url(query)
    results = await open_search_page(url)
    return {"query": query, "url": url, "results": results}
