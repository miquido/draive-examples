import re
from collections.abc import Mapping
from ipaddress import ip_address
from typing import Final
from urllib.parse import SplitResult, urlsplit

from bs4 import BeautifulSoup, Tag
from draive import HTTPClient, HTTPClientError, HTTPResponse, asynchronous

from integrations.tavily import TavilyError, TavilySearch

__all__ = (
    "PageUnavailable",
    "page_text",
)


class PageUnavailable(Exception):
    """Raised when there is no text of a page to use."""


async def page_text(url: str) -> str:
    """Readable text of an article, read from its page or by Tavily when the page gives none."""
    if not _is_public(url):
        raise PageUnavailable("Only public http(s) urls are allowed")

    try:
        response: HTTPResponse = await HTTPClient.get(
            url=url,
            headers=_BROWSER_HEADERS,
            timeout=_REQUEST_TIMEOUT,
            follow_redirects=True,
        )
        if response.status_code >= _HTTP_ERROR_STATUS:
            raise PageUnavailable(f"Page access failed with status {response.status_code}")

        # text of anything but html is not recognized, it is left to Tavily
        if "html" in response.headers.get("content-type", "html").lower():
            if text := await _html_text(await response.body()):
                return text

    except HTTPClientError:
        pass  # Tavily may still have it

    try:
        return _trimmed(await TavilySearch.extract(url=url))

    except TavilyError as exc:
        raise PageUnavailable(f"Page has no readable text: {exc}") from exc


def _is_public(url: str) -> bool:
    # the urls come from a model, which must not reach into the network this runs in. Names are
    # not resolved here - the chat example checks also where they lead, as servers should
    try:
        parts: SplitResult = urlsplit(url)

    except ValueError:
        return False

    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False

    host: str = parts.hostname.rstrip(".")
    if host == "localhost" or host.endswith((".local", ".internal")):
        return False

    try:
        address = ip_address(host)
        return address.is_global and not address.is_multicast

    except ValueError:
        return True  # a name, not an address


@asynchronous  # parsing takes long enough to hold everything else running
def _html_text(body: bytes) -> str | None:
    if _BLOCK_PAGE_PATTERN.search(body[:50_000].decode(errors="ignore")):
        return None  # asks to prove being human instead of showing the article

    soup: BeautifulSoup = BeautifulSoup(body, "html.parser")
    for tag in (*soup.select(_BLOCKED_SELECTOR), *soup.find_all(_is_noise)):
        tag.decompose()

    text: str = _article_text(soup)
    if len(text) < _MIN_TEXT_LENGTH:
        text = _trimmed(_tag_text(soup.body or soup))

    return text or None


_HTTP_ERROR_STATUS: Final[int] = 400
_REQUEST_TIMEOUT: Final[float] = 20.0
_MIN_TEXT_LENGTH: Final[int] = 200
_BLOCKED_SELECTOR: Final[str] = ",".join(
    (
        "script",
        "style",
        "noscript",
        "template",
        "svg",
        "canvas",
        "iframe",
        "form",
        "nav",
        "footer",
        "aside",
        "header",
        "dialog",
        "[role='navigation']",
        "[role='complementary']",
        "[aria-modal='true']",
    )
)
_NOISE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(cookie|consent|subscribe|newsletter|related|recommend|share|social|"
    r"advert|(?<![a-z])ads?(?![a-z])|promo|banner|breadcrumb|comment|outbrain|taboola|popup|modal|"
    r"sidebar|widget|top-news|filed-under|disclosure|author-box|social-share)",
    re.IGNORECASE,
)
_ARTICLE_SELECTOR: Final[str] = ",".join(
    (
        "article",
        "main",
        "[role='main']",
        ".article",
        ".article-body",
        ".article-content",
        ".article__content",
        ".article-body-content",
        ".story-body",
        ".story-content",
        ".entry-content",
        ".post-content",
        ".post-body",
        ".main-content",
        ".ArticleBody",
        "[itemprop='articleBody']",
        "[data-testid='article-body']",
        "[data-component='text-block']",
    )
)
_POST_ARTICLE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\n(?:watch this video on youtube|browse through more resources|"
    r"filed under|disclosure:|primary sidebar|top news|guides|apple news|"
    r"android news|technology news)\b.*",
    re.IGNORECASE | re.DOTALL,
)
_BLOCK_PAGE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(access denied|forbidden|enable javascript|verify you are human|captcha|"
    r"attention required|request blocked|security check|cf-browser-verification|"
    r"please turn javascript on|bot detection)",
    re.IGNORECASE,
)
# many publishers refuse anything which does not look like a browser
_BROWSER_HEADERS: Final[Mapping[str, str]] = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/135.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,image/apng,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
    "Upgrade-Insecure-Requests": "1",
}


def _is_noise(tag: Tag) -> bool:
    described: str = " ".join(
        value if isinstance(value, str) else " ".join(value)
        for value in (tag.get("class"), tag.get("id"), tag.get("role"), tag.get("aria-label"))
        if value
    )
    return _NOISE_PATTERN.search(described) is not None


def _article_text(soup: BeautifulSoup) -> str:
    article: Tag | None = max(soup.select(_ARTICLE_SELECTOR), key=_article_score, default=None)
    if article is None or _article_score(article) <= 0:
        return ""

    return _trimmed(_tag_text(article))


def _article_score(tag: Tag) -> float:
    """How much a tag looks like an article - text in paragraphs, not links, headings or lists."""
    text: str = tag.get_text(separator=" ", strip=True)
    if len(text) < _MIN_TEXT_LENGTH:
        return 0

    links_length: int = sum(
        len(link.get_text(separator=" ", strip=True)) for link in tag.find_all("a")
    )
    paragraphs: int = len(tag.find_all("p"))
    return (
        len(text)
        + paragraphs * 120
        + len(re.findall(r"[.!?]", text)) * 20
        - links_length / len(text) * 1200
        - len(tag.find_all(re.compile(r"^h[1-6]$"))) * 120
        - len(tag.find_all("li")) * 18
        - max(len(tag.find_all("div")) - paragraphs * 2, 0) * 4
    )


def _tag_text(tag: Tag) -> str:
    return tag.get_text(separator="\n", strip=True)


def _trimmed(text: str) -> str:
    collapsed: str = re.sub(r"\n{3,}", "\n\n", re.sub(r"[^\S\n]+", " ", text))
    return _POST_ARTICLE_PATTERN.sub("", collapsed).strip()
