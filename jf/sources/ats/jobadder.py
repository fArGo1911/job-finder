"""Read an employer's public JobAdder careers board and its full adverts."""
import re
from urllib.parse import urljoin

from jf.core import vacancy
from ._common import http_text, nice


ROOT = "https://clientapps.jobadder.com"
BOARD = re.compile(r"[0-9]+/[a-z0-9][a-z0-9-]*", re.I)


def jobadder(site, ctx):
    """Read the employer-owned listing template with the published date and work site from each card."""
    from bs4 import BeautifulSoup

    if not BOARD.fullmatch(site):
        raise ValueError("invalid JobAdder employer board: expected account/board")
    url = f"{ROOT}/{site}"
    page = BeautifulSoup(http_text(url), "html.parser")
    company = page.title.get_text(strip=True).removeprefix("Jobs at ") if page.title else nice(site.split("/")[-1])
    path = re.compile(rf"/{re.escape(site)}/([0-9]+)/[a-z0-9][a-z0-9-]*/?", re.I)
    jobs = []
    for card in page.select(".job_items"):
        link = card.select_one("a.viewjob[href]")
        if link is None or not (posting := path.fullmatch(link["href"])):
            continue
        attributes = [li.get_text(" ", strip=True) for li in card.select("ul.list li")]
        posted = card.select_one("h3 sub")
        published = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", posted.get_text(strip=True)).replace(",", "") if posted else ""
        job_url = urljoin(ROOT, link["href"])

        def detail(job_url=job_url, apply_path=link["href"].rstrip("/") + "/apply", requisition=posting[1]):
            advert = BeautifulSoup(http_text(job_url), "html.parser")
            body = advert.select_one("#search .job_snippet")
            if body is None:
                raise ValueError("JobAdder advert text is unavailable")
            apply = advert.find("a", href=apply_path)
            return {"raw": body.decode_contents(), "apply_url": urljoin(ROOT, apply_path) if apply else job_url,
                    "requisition_id": requisition, "original_listing": True}

        jobs.append(vacancy(link.get_text(" ", strip=True), company, attributes[2] if len(attributes) > 2 else "",
                            "JobAdder", job_url, published=published, employment_type=attributes[3] if len(attributes) > 3 else "",
                            source_id=posting[1], detail=detail))
    return jobs, len(jobs)
