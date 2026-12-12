import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime
import email.utils
from typing import List, Optional

from ddgs import DDGS
from headline_analyst.data import Article

BREAKING_QUERY_BY_LANG = {
    "it": "ultime notizie oggi",
    "en": "breaking news top stories today",
    "fr": "actualités dernières nouvelles",
    "de": "aktuelle nachrichten schlagzeilen",
    "es": "últimas noticias hoy",
}


def _parse_google_news_rss(
    url: str,
    query_origin: str,
    max_results: Optional[int] = None,
) -> List[Article]:
    """Downloads and parses a Google News RSS feed into a list of Article objects."""
    articles: List[Article] = []

    try:
        # Fetch XML payload from Google News RSS endpoint
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        )

        with urllib.request.urlopen(req, timeout=20) as response:
            xml_data = response.read()

        # Parse XML items and apply result limit
        root = ET.fromstring(xml_data)
        items = root.findall(".//item")
        if max_results is not None:
            items = items[:max_results]

        for item in items:
            title_raw = item.find("title").text if item.find("title") is not None else ""
            url_link = item.find("link").text if item.find("link") is not None else ""
            pub_date_raw = item.find("pubDate").text if item.find("pubDate") is not None else None
            description = item.find("description").text if item.find("description") is not None else ""

            source_tag = item.find("source")
            source_name = source_tag.text if source_tag is not None else "Google News"

            # Strip trailing source suffix from the headline
            title = title_raw
            if f" - {source_name}" in title_raw:
                title = title_raw.rsplit(f" - {source_name}", 1)[0].strip()

            published_at = None
            if pub_date_raw:
                try:
                    tuple_date = email.utils.parsedate_tz(pub_date_raw)
                    if tuple_date:
                        timestamp = email.utils.mktime_tz(tuple_date)
                        published_at = datetime.fromtimestamp(timestamp)
                except Exception:
                    published_at = datetime.utcnow()

            article = Article(
                title=title,
                source=source_name,
                query_origin=query_origin,
                published_at=published_at,
                url=url_link,
                description=description,
                content=None,
            )
            articles.append(article)

    except Exception as e:
        print(f"Error during fetch from Google News RSS: {e}")

    return articles


def fetch_from_google_news(query: str, lang: str = "it", country: str = "IT") -> List[Article]:
    """Queries Google News RSS for a specific search term."""
    encoded_query = urllib.parse.quote(query)
    url = f"https://news.google.com/rss/search?q={encoded_query}&hl={lang}-{country}&gl={country}&ceid={country}:{lang}"
    return _parse_google_news_rss(url=url, query_origin=query)


def fetch_breaking_google_news(
    lang: str = "it",
    country: str = "IT",
    max_results: int = 25,
) -> List[Article]:
    """Fetches current top stories and breaking news from Google News RSS."""
    url = f"https://news.google.com/rss?hl={lang}-{country}&gl={country}&ceid={country}:{lang}"
    return _parse_google_news_rss(
        url=url,
        query_origin=f"breaking:{country}:{lang}",
        max_results=max_results,
    )


def fetch_from_duckduckgo(
    query: str,
    lang: str = "wt",
    country: str = "WT",
    max_results: int = 40,
) -> List[Article]:
    """Queries DuckDuckGo News Search, falling back to Google News on failure."""
    region = f"{lang.lower()}-{country.lower()}" if country and lang else "wt-wt"
    articles: List[Article] = []

    try:
        # Execute DuckDuckGo news query and map results to Article objects
        with DDGS(timeout=40) as ddgs:
            results = ddgs.news(query, region=region, max_results=max_results)

            for item in results:
                published_at = None
                if item.get("date"):
                    try:
                        published_at = datetime.fromisoformat(item["date"].replace("Z", "+00:00"))
                    except ValueError:
                        published_at = datetime.utcnow()

                article = Article(
                    title=item.get("title", ""),
                    source=item.get("source", "DuckDuckGo"),
                    query_origin=query,
                    published_at=published_at,
                    url=item.get("url", ""),
                    description=item.get("body", ""),
                    content=None,
                )
                articles.append(article)

    except Exception as e:
        print(f"DuckDuckGo error ({e}). Falling back to Google News...")
        return fetch_from_google_news(query=query, lang=lang, country=country)

    return articles


def fetch_breaking_duckduckgo(
    lang: str = "en",
    country: str = "US",
    max_results: int = 25,
) -> List[Article]:
    """Fetches breaking news via localized DuckDuckGo search, falling back to Google News."""
    localized_query = BREAKING_QUERY_BY_LANG.get(lang.lower(), "breaking news today")
    region = f"{lang.lower()}-{country.lower()}" if country and lang else "wt-wt"
    articles: List[Article] = []

    try:
        # Query DuckDuckGo using localized breaking news terms
        with DDGS(timeout=40) as ddgs:
            results = ddgs.news(localized_query, region=region, max_results=max_results)

            for item in results:
                published_at = None
                if item.get("date"):
                    try:
                        published_at = datetime.fromisoformat(item["date"].replace("Z", "+00:00"))
                    except ValueError:
                        published_at = datetime.utcnow()

                article = Article(
                    title=item.get("title", ""),
                    source=item.get("source", "DuckDuckGo"),
                    query_origin=f"breaking:{country}:{lang}",
                    published_at=published_at,
                    url=item.get("url", ""),
                    description=item.get("body", ""),
                    content=None,
                )
                articles.append(article)

    except Exception as e:
        print(f"DuckDuckGo breaking news error ({e}). Falling back to Google News Top Stories...")
        return fetch_breaking_google_news(lang=lang, country=country, max_results=max_results)

    # Fallback if DuckDuckGo returns no articles
    if not articles:
        return fetch_breaking_google_news(lang=lang, country=country, max_results=max_results)

    return articles
