#!/usr/bin/env python3
"""Fetch, preview, and save PIB National (English) press releases as Markdown."""

import argparse
import datetime as dt
import html as htmllib
from html.parser import HTMLParser
import http.cookiejar
import json
import os
import re
import sys
import urllib.parse
import urllib.request

BASE_URL = "https://www.pib.gov.in"
ALL_REL_URL = f"{BASE_URL}/allRel.aspx?reg=48&lang=1"
DEFAULT_OUT_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "Current_Affairs", "PIB")
)
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
)


def clean_text(text: str) -> str:
    text = htmllib.unescape(text or "")
    text = text.replace("\xa0", " ").replace("\u200b", "")
    text = re.sub(r"[ \t\r\n]+", " ", text)
    return text.strip()


def slugify(text: str, max_len: int = 70) -> str:
    text = clean_text(text).lower()
    text = re.sub(r"[^a-z0-9]+\Z", "", re.sub(r"[^a-z0-9]+", "-", text)).strip("-")
    if len(text) > max_len:
        text = text[:max_len].rstrip("-")
    return text or "pib-release"


def make_opener() -> urllib.request.OpenerDirector:
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    opener.addheaders = [
        ("User-Agent", USER_AGENT),
        ("Accept-Language", "en-IN,en;q=0.9"),
    ]
    return opener


def fetch_url(opener: urllib.request.OpenerDirector, url: str, data: bytes | None = None) -> str:
    req = urllib.request.Request(url, data=data)
    with opener.open(req, timeout=25) as resp:
        return resp.read().decode("utf-8", errors="replace")


def extract_hidden_fields(page_html: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for name in (
        "__VIEWSTATE",
        "__VIEWSTATEGENERATOR",
        "__VIEWSTATEENCRYPTED",
        "__EVENTVALIDATION",
        "ctl00$ContentPlaceHolder1$hydregionid",
        "ctl00$ContentPlaceHolder1$hydLangid",
    ):
        m = re.search(rf'name="{re.escape(name)}"[^>]*value="([^"]*)"', page_html)
        if not m:
            m = re.search(rf"name='{re.escape(name)}'[^>]*value='([^']*)'", page_html)
        fields[name] = htmllib.unescape(m.group(1)) if m else ""
    return fields


def extract_selected_date(page_html: str) -> tuple[str, str, str]:
    def sel(select_id: str) -> str:
        m = re.search(rf'id="{select_id}"[^>]*>(.*?)</select>', page_html, re.S)
        if not m:
            return ""
        opt = re.search(r'<option[^>]*selected="selected"[^>]*value="([^"]*)"', m.group(1))
        return opt.group(1) if opt else ""

    return (
        sel("ContentPlaceHolder1_ddlday"),
        sel("ContentPlaceHolder1_ddlMonth"),
        sel("ContentPlaceHolder1_ddlYear"),
    )


def parse_all_releases(page_html: str) -> list[dict]:
    m_area = re.search(
        r'<div class="content-area">(.*?)</div>\s*</div>\s*</div>\s*</div>\s*</section>',
        page_html,
        re.S,
    )
    if not m_area:
        m_area = re.search(r'<div class="content-area">(.*)', page_html, re.S)
    area_html = m_area.group(1) if m_area else page_html

    releases: list[dict] = []
    block_re = re.compile(
        r"<h3[^>]*class=['\"]font104['\"][^>]*>(.*?)</h3>\s*<ul[^>]*class=['\"]num['\"][^>]*>(.*?)</ul>",
        re.S | re.I,
    )
    link_re = re.compile(
        r"<a[^>]*href=['\"]([^'\"]*PRID=(\d+)[^'\"]*)['\"][^>]*>(.*?)</a>",
        re.S | re.I,
    )

    idx = 1
    for block in block_re.finditer(area_html):
        ministry = clean_text(re.sub(r"<[^>]+>", " ", block.group(1)))
        ul_html = block.group(2)
        for link in link_re.finditer(ul_html):
            href = htmllib.unescape(link.group(1))
            prid = link.group(2)
            title = clean_text(re.sub(r"<[^>]+>", " ", link.group(3)))
            if not href.startswith("http"):
                href = urllib.parse.urljoin(BASE_URL + "/", href)
            releases.append(
                {
                    "index": idx,
                    "prid": prid,
                    "ministry": ministry,
                    "title": title,
                    "detail_url": href,
                    "page_url": f"{BASE_URL}/PressReleasePage.aspx?PRID={prid}",
                }
            )
            idx += 1

    return releases


def fetch_releases_for_date(
    opener: urllib.request.OpenerDirector,
    initial_html: str,
    day: int,
    month: int,
    year: int,
    ministry_id: str = "0",
) -> tuple[str, list[dict]]:
    fields = extract_hidden_fields(initial_html)
    payload = {
        "__EVENTTARGET": "ctl00$ContentPlaceHolder1$ddlday",
        "__EVENTARGUMENT": "",
        "__LASTFOCUS": "",
        "__VIEWSTATE": fields.get("__VIEWSTATE", ""),
        "__VIEWSTATEGENERATOR": fields.get("__VIEWSTATEGENERATOR", ""),
        "__VIEWSTATEENCRYPTED": fields.get("__VIEWSTATEENCRYPTED", ""),
        "__EVENTVALIDATION": fields.get("__EVENTVALIDATION", ""),
        "ctl00$Bar1$ddlregion": "48",
        "ctl00$Bar1$ddlLang": "1",
        "ctl00$ContentPlaceHolder1$ddlMinistry": ministry_id,
        "ctl00$ContentPlaceHolder1$ddlday": str(day),
        "ctl00$ContentPlaceHolder1$ddlMonth": str(month),
        "ctl00$ContentPlaceHolder1$ddlYear": str(year),
        "ctl00$ContentPlaceHolder1$hydregionid": fields.get("ctl00$ContentPlaceHolder1$hydregionid") or "48",
        "ctl00$ContentPlaceHolder1$hydLangid": fields.get("ctl00$ContentPlaceHolder1$hydLangid") or "1",
    }
    encoded = urllib.parse.urlencode(payload).encode("utf-8")
    resp_html = fetch_url(opener, ALL_REL_URL, data=encoded)
    return resp_html, parse_all_releases(resp_html)


class HTMLToMarkdown(HTMLParser):
    """Lightweight stdlib HTML -> Markdown converter tailored for PIB releases."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.list_stack: list[tuple[str, int]] = []
        self.in_table = False
        self.table_rows: list[list[str]] = []
        self.current_row: list[str] | None = None
        self.cell_buf: list[str] | None = None
        self.link_href: str | None = None
        self.link_buf: list[str] | None = None
        self.skip_depth = 0
        self.bold_depth = 0
        self.italic_depth = 0

    def _emit(self, s: str) -> None:
        if self.skip_depth > 0:
            return
        if self.link_buf is not None:
            self.link_buf.append(s)
        elif self.cell_buf is not None:
            self.cell_buf.append(s)
        else:
            self.out.append(s)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr_map = dict(attrs)
        if tag in ("script", "style", "svg", "noscript"):
            self.skip_depth += 1
            return
        if self.skip_depth > 0:
            return

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            level = min(6, max(2, int(tag[1])))
            self._emit(f"\n\n{'#' * level} ")
        elif tag == "p":
            if self.cell_buf is None:
                self._emit("\n\n")
        elif tag == "br":
            if self.cell_buf is not None:
                self._emit(" ")
            else:
                self._emit("\n")
        elif tag == "hr":
            self._emit("\n\n---\n\n")
        elif tag == "ul":
            self.list_stack.append(("ul", 0))
            self._emit("\n")
        elif tag == "ol":
            self.list_stack.append(("ol", 0))
            self._emit("\n")
        elif tag == "li":
            indent = "  " * max(0, len(self.list_stack) - 1)
            if self.list_stack:
                kind, count = self.list_stack[-1]
                count += 1
                self.list_stack[-1] = (kind, count)
                bullet = f"{count}. " if kind == "ol" else "- "
            else:
                bullet = "- "
            self._emit(f"\n{indent}{bullet}")
        elif tag in ("strong", "b"):
            if self.bold_depth == 0:
                self._emit("**")
            self.bold_depth += 1
        elif tag in ("em", "i"):
            if self.italic_depth == 0:
                self._emit("*")
            self.italic_depth += 1
        elif tag == "a":
            href = (attr_map.get("href") or "").strip()
            if href and not href.lower().startswith("javascript:"):
                self.link_href = href
                self.link_buf = []
        elif tag == "table":
            self.in_table = True
            self.table_rows = []
        elif tag == "tr" and self.in_table:
            self.current_row = []
        elif tag in ("td", "th") and self.in_table and self.current_row is not None:
            self.cell_buf = []
        elif tag == "img":
            src = (attr_map.get("src") or "").strip()
            alt = clean_text(attr_map.get("alt") or "Image")
            if src and not src.startswith("data:"):
                if not src.startswith("http"):
                    src = urllib.parse.urljoin(BASE_URL + "/", src)
                self._emit(f"\n\n![{alt}]({src})\n\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ("script", "style", "svg", "noscript"):
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth > 0:
            return

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p"):
            if self.cell_buf is None:
                self._emit("\n\n")
        elif tag in ("ul", "ol"):
            if self.list_stack:
                self.list_stack.pop()
            self._emit("\n\n")
        elif tag in ("strong", "b"):
            if self.bold_depth > 0:
                self.bold_depth -= 1
                if self.bold_depth == 0:
                    self._emit("**")
        elif tag in ("em", "i"):
            if self.italic_depth > 0:
                self.italic_depth -= 1
                if self.italic_depth == 0:
                    self._emit("*")
        elif tag == "a":
            if self.link_buf is not None:
                label = clean_text("".join(self.link_buf))
                href = self.link_href or ""
                self.link_buf = None
                self.link_href = None
                if label and href:
                    self._emit(f"[{label}]({href})")
                elif label:
                    self._emit(label)
        elif tag in ("td", "th") and self.in_table and self.current_row is not None:
            cell_text = clean_text("".join(self.cell_buf or []))
            cell_text = cell_text.replace("|", "\\|")
            self.cell_buf = None
            self.current_row.append(cell_text)
        elif tag == "tr" and self.in_table and self.current_row is not None:
            if any(c for c in self.current_row):
                self.table_rows.append(self.current_row)
            self.current_row = None
        elif tag == "table" and self.in_table:
            self.in_table = False
            if self.table_rows:
                cols = max(len(r) for r in self.table_rows)
                norm = [r + [""] * (cols - len(r)) for r in self.table_rows]
                lines = [
                    "| " + " | ".join(norm[0]) + " |",
                    "| " + " | ".join(["---"] * cols) + " |",
                ]
                for row in norm[1:]:
                    lines.append("| " + " | ".join(row) + " |")
                self._emit("\n\n" + "\n".join(lines) + "\n\n")
            self.table_rows = []

    def handle_data(self, data: str) -> None:
        if self.skip_depth > 0:
            return
        text = data.replace("\xa0", " ")
        text = re.sub(r"[ \t\r\n]+", " ", text)
        if text == " " and (not self.out or self.out[-1].endswith(("\n", " "))):
            return
        self._emit(text)

    def get_markdown(self) -> str:
        raw = "".join(self.out)
        lines = [line.rstrip() for line in raw.splitlines()]
        cleaned: list[str] = []
        blank_run = 0
        for line in lines:
            line = re.sub(r"\*\*\s*\*\*", "", line)
            if line.strip() in ("*", "***", "---"):
                continue
            if not line.strip():
                blank_run += 1
                if blank_run <= 1:
                    cleaned.append("")
            else:
                blank_run = 0
                cleaned.append(line.lstrip() if not line.startswith(("  -", "  1.", "    ")) else line)
        text = "\n".join(cleaned).strip()
        text = re.sub(r"\n+\*{1,3}\s*$", "", text).strip()
        return text


def html_to_markdown(fragment: str) -> str:
    parser = HTMLToMarkdown()
    parser.feed(fragment)
    parser.close()
    return parser.get_markdown()


def infer_upsc_links(article: dict) -> tuple[list[str], list[tuple[str, str]]]:
    """Map ministry/keywords to UPSC GS syllabus wikilinks and tags."""
    ministry = (article.get("ministry") or "").lower()
    text = f"{ministry} {article.get('title', '')} {' '.join(article.get('subtitles', []))}".lower()

    gs_hits: list[str] = []

    def add_gs(code: str) -> None:
        if code not in gs_hits:
            gs_hits.append(code)

    gs1_keys = ("culture", "heritage", "tourism", "tribal", "women", "archaeolog", "iffi", "cinema", "geography", "earth sciences", "sangamam")
    gs2_keys = (
        "external affairs", "law and justice", "parliament", "election", "panchayati",
        "health", "education", "social justice", "women and child", "minority",
        "personnel", "grievances", "human rights", "lokpal", "nhrc", "governance",
        "cabinet", "president", "vice president", "prime minister", "welfare", "ayush",
    )
    gs3_keys = (
        "finance", "commerce", "railways", "road transport", "shipping", "ports",
        "civil aviation", "power", "coal", "renewable", "petroleum", "agriculture",
        "food processing", "consumer affairs", "environment", "forest", "climate",
        "science", "space", "atomic", "electronics", "defence", "home affairs",
        "msme", "micro,small", "labour", "textiles", "steel", "mines", "niti aayog",
        "economy", "infrastructure", "tunnel", "fta", "export", "nfra", "corporate affairs",
        "skill development", "rural development", "jal shakti", "housing", "telecom", "communications",
    )
    gs4_keys = ("ethics", "integrity", "probity", "vigilance", "corporate governance", "lokpal")

    if any(k in text for k in gs1_keys):
        add_gs("GS1")
    if any(k in text for k in gs2_keys):
        add_gs("GS2")
    if any(k in text for k in gs3_keys):
        add_gs("GS3")
    if any(k in text for k in gs4_keys):
        add_gs("GS4")

    if not gs_hits:
        add_gs("GS2")
        add_gs("GS3")

    syllabus_map = {
        "GS1": ("mains/GS_1/syllabus", "Mains GS-1 Syllabus (Culture, History, Society, Geography)"),
        "GS2": ("mains/GS_2/syllabus", "Mains GS-2 Syllabus (Polity, Governance, Social Justice, IR)"),
        "GS3": ("mains/GS_3/syllabus", "Mains GS-3 Syllabus (Economy, Infra, S&T, Environment, Security)"),
        "GS4": ("mains/GS_4/syllabus", "Mains GS-4 Syllabus (Ethics, Integrity, Aptitude)"),
    }

    links: list[tuple[str, str]] = [
        ("prelims/GS/syllabus", "Prelims GS Syllabus"),
    ]
    for code in gs_hits:
        links.append(syllabus_map[code])

    tags = ["PIB", "CurrentAffairs", "Prelims"] + gs_hits
    ministry_clean = re.sub(r"[^A-Za-z0-9]+", "", article.get("ministry") or "")
    if ministry_clean:
        tags.append(ministry_clean[:32])

    return tags, links


def parse_article(opener: urllib.request.OpenerDirector, prid: str) -> dict:
    page_url = f"{BASE_URL}/PressReleasePage.aspx?PRID={prid}"
    detail_url = f"{BASE_URL}/PressReleaseDetail.aspx?PRID={prid}"
    raw_html = fetch_url(opener, page_url)

    def extract_by_id(elem_id: str, tag_pattern: str = r"(?:div|h1|h2|h3|span)") -> str:
        m = re.search(
            rf'id="{elem_id}"[^>]*>(.*?)</{tag_pattern}>',
            raw_html,
            re.S | re.I,
        )
        return m.group(1) if m else ""

    ministry = clean_text(re.sub(r"<[^>]+>", " ", extract_by_id("MinistryName", "div")))
    title = clean_text(re.sub(r"<[^>]+>", " ", extract_by_id("Titleh2", "h1")))

    sub_raw = extract_by_id("ltrSubtitle", "span")
    subtitles: list[str] = []
    if sub_raw:
        parts = re.split(r"<br\s*/?>", sub_raw, flags=re.I)
        for p in parts:
            t = clean_text(re.sub(r"<[^>]+>", " ", p))
            if t:
                subtitles.append(t)

    posted_raw = clean_text(re.sub(r"<[^>]+>", " ", extract_by_id("PrDateTime", "div")))
    posted_clean = re.sub(r"^Posted On:\s*", "", posted_raw, flags=re.I).strip()

    iso_date = dt.date.today().isoformat()
    m_date = re.search(r"(\d{1,2})\s+([A-Za-z]{3,})\s+(\d{4})", posted_clean)
    if m_date:
        day_s, mon_s, yr_s = m_date.groups()
        for fmt in ("%d %b %Y", "%d %B %Y"):
            try:
                iso_date = dt.datetime.strptime(f"{day_s} {mon_s} {yr_s}", fmt).date().isoformat()
                break
            except ValueError:
                pass

    body_html = ""
    m_body = re.search(
        r'<div\s+id="pibReleaseBody"[^>]*>(.*?)</div>\s*<div\s+id="reel_pic"',
        raw_html,
        re.S | re.I,
    )
    if not m_body:
        m_body = re.search(
            r'<div\s+id="pibReleaseBody"[^>]*>(.*?)<span\s+id="ReleaseId"',
            raw_html,
            re.S | re.I,
        )
    if m_body:
        body_html = m_body.group(1)

    body_md = html_to_markdown(body_html)

    return {
        "prid": prid,
        "ministry": ministry,
        "title": title,
        "subtitles": subtitles,
        "posted_on": posted_clean,
        "iso_date": iso_date,
        "detail_url": detail_url,
        "page_url": page_url,
        "body_md": body_md,
    }


def format_article_markdown(article: dict) -> str:
    tags, upsc_links = infer_upsc_links(article)
    lines: list[str] = [
        "---",
        f"date: {article['iso_date']}",
        f"prid: {article['prid']}",
        f"tags: [{', '.join(tags)}]",
        "---",
        "",
        f"# {article['title']}",
        "",
        f"- **Ministry / Department:** {article['ministry'] or 'N/A'}",
        f"- **Posted On:** {article['posted_on'] or article['iso_date']}",
        f"- **PRID:** {article['prid']}",
        f"- **Source:** {article['detail_url']}",
        "",
        "## Related UPSC Syllabus",
        "",
    ]
    for target, label in upsc_links:
        lines.append(f"- [[{target}|{label}]]")
    lines.append("")

    if article["subtitles"]:
        lines.append("## Key Highlights")
        lines.append("")
        for sub in article["subtitles"]:
            lines.append(f"- {sub}")
        lines.append("")

    lines.append("## Full Release")
    lines.append("")
    lines.append(article["body_md"])
    lines.append("")
    return "\n".join(lines)


def cmd_list(args: argparse.Namespace) -> int:
    opener = make_opener()
    initial_html = fetch_url(opener, ALL_REL_URL)
    sel_d, sel_m, sel_y = extract_selected_date(initial_html)

    fallback_used = False
    date_label = ""
    releases: list[dict] = []

    if args.date:
        if args.date.lower() == "all":
            d = 0
            m = int(sel_m or dt.date.today().month)
            y = int(sel_y or dt.date.today().year)
            _, releases = fetch_releases_for_date(opener, initial_html, d, m, y)
            date_label = f"All days ({m:02d}-{y})"
        else:
            parsed = dt.datetime.strptime(args.date, "%d-%m-%Y").date()
            _, releases = fetch_releases_for_date(
                opener, initial_html, parsed.day, parsed.month, parsed.year
            )
            date_label = parsed.strftime("%d %b %Y (%d-%m-%Y)")
    else:
        releases = parse_all_releases(initial_html)
        if sel_d and sel_m and sel_y and sel_d != "0":
            base_date = dt.date(int(sel_y), int(sel_m), int(sel_d))
        else:
            base_date = dt.date.today()
        date_label = base_date.strftime("%d %b %Y (%d-%m-%Y)")

        if not releases and args.days_back > 0:
            for offset in range(1, args.days_back + 1):
                check_date = base_date - dt.timedelta(days=offset)
                _, cand = fetch_releases_for_date(
                    opener, initial_html, check_date.day, check_date.month, check_date.year
                )
                if cand:
                    releases = cand
                    fallback_used = True
                    date_label = check_date.strftime("%d %b %Y (%d-%m-%Y)")
                    break

    if args.ministry:
        needle = args.ministry.lower()
        releases = [r for r in releases if needle in r["ministry"].lower()]
        for i, r in enumerate(releases, 1):
            r["index"] = i

    if args.json:
        print(
            json.dumps(
                {
                    "source_url": ALL_REL_URL,
                    "date": date_label,
                    "fallback_to_latest": fallback_used,
                    "count": len(releases),
                    "releases": releases,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    note = " *(latest available date; today had 0 releases)*" if fallback_used else ""
    print(f"### PIB National Releases — {date_label}{note}")
    print(f"Total releases: {len(releases)}\n")
    current_ministry = None
    for r in releases:
        if r["ministry"] != current_ministry:
            current_ministry = r["ministry"]
            print(f"#### {current_ministry}")
        print(f"- **[{r['index']}]** {r['title']} (`PRID: {r['prid']}`)")
    return 0


def cmd_preview(args: argparse.Namespace) -> int:
    opener = make_opener()
    results = []
    for prid in args.prids:
        art = parse_article(opener, prid)
        paras = [p.strip() for p in art["body_md"].split("\n\n") if p.strip()]
        snippet = "\n\n".join(paras[:2])
        art["snippet"] = snippet
        results.append(art)

    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return 0

    for art in results:
        print(f"### [{art['prid']}] {art['title']}")
        print(f"**Side Heading (Ministry):** {art['ministry']} | **Posted On:** {art['posted_on']}")
        if art["subtitles"]:
            print("**Subheadings:**")
            for s in art["subtitles"]:
                print(f"- {s}")
        print(f"\n{art['snippet']}\n")
        print("---\n")
    return 0


def cmd_save(args: argparse.Namespace) -> int:
    opener = make_opener()
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)
    saved: list[dict] = []

    for prid in args.prids:
        art = parse_article(opener, prid)
        slug = slugify(art["title"])
        filename = f"{art['iso_date']}_{slug}_{art['prid']}.md"
        filepath = os.path.join(out_dir, filename)
        md_content = format_article_markdown(art)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(md_content)
        saved.append(
            {
                "prid": art["prid"],
                "ministry": art["ministry"],
                "title": art["title"],
                "iso_date": art["iso_date"],
                "path": filepath,
            }
        )

    if args.json:
        print(json.dumps({"saved": saved}, indent=2, ensure_ascii=False))
    else:
        for item in saved:
            print(f"Saved: {item['path']} ({item['ministry']} — {item['title']})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch and save PIB National press releases.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="List releases from PIB National page")
    p_list.add_argument("--date", help="Date in DD-MM-YYYY format, or 'all' for full month")
    p_list.add_argument("--days-back", type=int, default=7, help="Fallback days if today has 0 releases")
    p_list.add_argument("--ministry", help="Filter by ministry/department substring")
    p_list.add_argument("--json", action="store_true", help="Output JSON")
    p_list.set_defaults(func=cmd_list)

    p_prev = sub.add_parser("preview", help="Preview selected PRIDs before saving")
    p_prev.add_argument("prids", nargs="+", help="One or more PIB PRIDs")
    p_prev.add_argument("--json", action="store_true", help="Output JSON")
    p_prev.set_defaults(func=cmd_preview)

    p_save = sub.add_parser("save", help="Save selected PRIDs as Markdown files")
    p_save.add_argument("prids", nargs="+", help="One or more PIB PRIDs")
    p_save.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="Output directory")
    p_save.add_argument("--json", action="store_true", help="Output JSON")
    p_save.set_defaults(func=cmd_save)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
