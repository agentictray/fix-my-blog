#!/usr/bin/env python3
"""fix-my-blog: the parts of a content team that code does better than an AI.

  python3 fix_my_blog.py read  ./blog              read your posts: a folder of files, or a site like mysite.com/blog
  python3 fix_my_blog.py sort  3months.zip 16months.zip
                                                       KEEP, FIX, MERGE, LOOK or RETIRE for every post
  python3 fix_my_blog.py ideas 3months.zip         searches where people see you and don't click
  python3 fix_my_blog.py check draft.md            every number, quote and link in a draft against facts.md
  python3 fix_my_blog.py batch drafts/             up to 20 drafts at once, and which ones are the same page twice
  python3 fix_my_blog.py stale changes.csv mysite.com
                                                       sentences on your site that this week's changes made false
  python3 fix_my_blog.py guard before mysite.com   run it before an AI edits your site, then again with "after":
  python3 fix_my_blog.py guard after  mysite.com   pages it hid from Google, broke, emptied or copied
  python3 fix_my_blog.py score before.zip after.zip --changed changed.csv
                                                       what your edits did, next to the pages you left alone
  python3 fix_my_blog.py report                    one page with all of it

The zip files are what Search Console gives you when you press Export.
Standard library only. Reads public pages with a pause between them. It never
logs in, publishes, edits or deletes a post, and sends no telemetry.
Everything it writes goes in fix-my-blog/.
"""
import argparse
import collections
import concurrent.futures
import csv
import datetime
import html
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from html.parser import HTMLParser

VERSION = "1.0.1"
UA = f"Mozilla/5.0 (compatible; fix-my-blog/{VERSION})"
OUT = "fix-my-blog"
NEW_DAYS = 90        # younger than this: too early to judge
SEEN = 200           # views in 3 months that make a page worth fixing
LOW_CTR = 0.02
SLIP = 0.5           # clicks a month now, against the 16-month pace
TWIN = 0.45          # how alike two posts are before we call them twins
DROP = 0.10          # an edited page this far behind the untouched ones goes back
MIN_CLICKS = 20      # fewer clicks than this before the edit: too small to tell
BATCH = 20           # drafts in one go
FACTS = 5            # numbers and quotes with a source that each page in a batch needs
SAME = 0.6           # how alike two drafts are once names and numbers are taken out
EXPORT_LIMIT = 1000  # Search Console exports stop at this many rows
LABELS = ("KEEP", "FIX", "MERGE", "LOOK", "RETIRE", "NEW", "NOT A POST")

NOT_POST = re.compile(r"^/?$|/(?:pricing|prices|plans|terms|privacy|legal|cookies?|contact|about|login|signin|sign-?up|"
                      r"demo|faqs?|questions|cart|checkout|products?|shop|features?|careers|jobs|security|status|imprint|refunds?|"
                      r"tags?|categor(?:y|ies)|authors?|page|search)(?:/|\.html?$|$)", re.I)
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
STOP = set("a an and are as at be but by can do for from get has have how if in into is it its more not of on or our so "
           "that the their them then there these they this to up us was we what when where which who why will with you your".split())
FILLER = ("in today's fast-paced", "in today's digital", "in the ever-evolving", "ever-changing landscape", "it's important to note",
          "it is important to note", "it's worth noting", "it is worth noting", "game-changer", "game changer", "unlock the power",
          "unlock the potential", "take it to the next level", "to the next level", "look no further", "delve into", "dive into", "let's dive",
          "seamless", "cutting-edge", "state-of-the-art", "world-class", "revolutionize", "supercharge", "in conclusion",
          "whether you're a", "a testament to", "elevate your", "navigate the complexities", "rich tapestry", "best-in-class")
VAGUE = re.compile(r"\b(?:studies (?:show|suggest|have shown)|research (?:shows|suggests|has shown)|experts (?:say|agree|recommend)|"
                   r"it is (?:well )?known|statistics show|surveys show|scientifically proven|most (?:people|companies|businesses|teams|users|customers|experts)|"
                   r"(?:nine|eight|seven|six|four|three|two|one) (?:out of|in) (?:ten|five|four|three)|everyone knows)\b", re.I)
MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|"
         r"JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)")   # capital first, or "61 may be too few" is a date
DATE = re.compile(rf"\b(?:(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({MONTH})|({MONTH}) (\d{{1,2}})(?:st|nd|rd|th)?)\b(?!%)")
NUMBER = re.compile(r"(?<![\w.,/])(?<![A-Za-z]-)(?:\d{1,2}:\d\d\b|(?:[$€£¥]\s?)?\d[\d,]*(?:\.\d+)?(?:\s?(?:%|percent\b|per cent\b)|\s?[€£]|(?:[KkMB]|bn)\b|\s(?:thousand|million|billion)\b|x\b)?)")
COUNTED = re.compile(r"^\s*(?:\w+\s){0,2}(?:things|steps|ways|mistakes|questions|reasons|rules|tips|examples|parts|signs|lessons)\b", re.I)
QUOTE = re.compile(r"[\"“]([^\"“”\n]{12,}?)[\"”]")
LINK = re.compile(r"https?://[^\s)>\]\"'”]+")


# ---------- reading posts ----------

class Page(HTMLParser):
    """Title, date and readable text of a page. Menus, footers and scripts are left out."""
    SKIP = {"script", "style", "nav", "footer", "header", "aside", "form", "noscript", "svg", "template", "button"}
    BLOCK = {"p", "li", "h1", "h2", "h3", "h4", "br", "tr", "div", "blockquote", "section", "article", "pre", "td"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.h1, self.date, self.text, self.main = "", "", "", [], []
        self.skip, self.where, self.inside, self.stack = 0, "", 0, []
        self.robots, self.canonical, self.about = [], [], ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in self.SKIP and not (tag == "header" and self.inside):
            self.skip += 1
            self.stack.append(tag)
        if tag in ("article", "main"):
            self.inside += 1
        if tag in ("title", "h1"):
            self.where = tag
        if tag in self.BLOCK:
            self.add("\n")
        if tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if key in ("robots", "googlebot"):
                self.robots.append((a.get("content") or "").lower())
            if key == "description":
                self.about = (a.get("content") or "").strip()
            if key in ("article:published_time", "datepublished", "date", "dc.date"):
                self.date = self.date or (a.get("content") or "")[:10]
        if tag == "link" and "canonical" in (a.get("rel") or "").lower().split() and a.get("href"):
            self.canonical.append(a["href"].strip())
        if tag == "time" and a.get("datetime"):
            self.date = self.date or a["datetime"][:10]

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.stack and tag in self.stack:
            while self.stack and self.stack.pop() != tag:
                self.skip -= 1
            self.skip -= 1
        if tag in ("article", "main") and self.inside:
            self.inside -= 1
        if tag == self.where:
            self.where = ""
        if tag in self.BLOCK:
            self.add("\n")

    def add(self, s):
        if not self.skip:
            self.text.append(s)
            if self.inside:
                self.main.append(s)

    def handle_data(self, d):
        if self.where == "title" and not self.skip:
            self.title += d
            return
        if self.where == "h1":
            self.h1 += d
        self.add(d)


def tidy(s):
    return re.sub(r"\s+", " ", s).strip()


def from_html(raw):
    p = Page()
    p.feed(raw)
    main = "".join(p.main)
    text = main if len(main.split()) > 60 else "".join(p.text)
    if not p.date:
        m = re.search(r'"datePublished"\s*:\s*"(\d{4}-\d\d-\d\d)', raw)
        p.date = m[1] if m else ""
    return tidy(p.h1) or tidy(p.title), p.date, text


def from_markdown(raw):
    front = {}
    raw = re.sub(r"\A\ufeff?(?:\s*<!--.*?-->)+\s*", "", raw, flags=re.S)
    m = re.match(r"\ufeff?---\s*\n(.*?)\n---\s*\n", raw, re.S)
    if m:
        raw = raw[m.end():]
        for line in m[1].splitlines():
            k, sep, v = line.partition(":")
            if sep:
                front[k.strip().lower()] = v.strip().strip("\"'")
    h = re.search(r"^#\s+(.+)$", raw, re.M)
    date = next((front[k] for k in ("date", "published", "pubdate", "publishdate", "published_at") if front.get(k)), "")
    text = re.sub(r"^```.*?^```", "\n", raw, flags=re.S | re.M)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^[#>*\-\s]+", "", text, flags=re.M).replace("**", "").replace("`", "")
    return front.get("title") or (h[1].strip() if h else ""), date, text, front.get("slug") or front.get("permalink") or ""


def as_date(s):
    s = str(s or "").strip()
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.match(r"([A-Za-z]{3})[a-z]*\.? (\d{1,2}),? (\d{4})", s)
        if not m or m[1].lower() not in MONTHS:
            return ""
        mo, d, y = MONTHS[m[1].lower()], int(m[2]), int(m[3])
    try:
        return datetime.date(y, mo, d).isoformat()
    except ValueError:
        return ""


def words(s):
    return re.findall(r"[^\W_]+(?:'[^\W_]+)?", s.lower().replace("’", "'"))


def path_of(url):
    """/blog/post, whatever way the address was written."""
    p = urllib.parse.urlsplit(url if re.match(r"https?://", url) else "https://x/" + url.lstrip("/")).path
    p = re.sub(r"(?:/index)?\.(?:html?|mdx?|php)$|/index$", "", urllib.parse.unquote(p))
    return "/" + p.strip("/").lower()


def read_folder(folder, base):
    posts = []
    for root, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith((".", "_")) and d not in ("node_modules", OUT))
        for name in sorted(names):
            if not re.search(r"\.(?:mdx?|html?)$", name, re.I) or name.lower() in ("readme.md", "changelog.md", "license.md"):
                continue
            path = os.path.join(root, name)
            with open(path, encoding="utf-8", errors="replace") as f:
                raw = f.read()
            slug = ""
            if re.search(r"\.html?$", name, re.I):
                title, date, text = from_html(raw)
            else:
                title, date, text, slug = from_markdown(raw)
            rel = os.path.relpath(path, folder).replace(os.sep, "/")
            m = re.match(r"(.*?)(\d{4}-\d\d-\d\d)-(.+)$", rel)      # Jekyll names: 2026-01-31-my-post.md
            if m:
                date, rel = date or m[2], m[1] + m[3]
            where = slug if slug.startswith("/") else base.rstrip("/") + "/" + (os.path.dirname(rel) + "/" + slug if slug else rel).lstrip("/")
            posts.append({"page": path_of(where), "file": path, "title": title or name, "date": as_date(date), "text": text})
    return posts


class SameHost(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = (urllib.parse.urlsplit(u).hostname or "" for u in (req.full_url, newurl))
        if old.removeprefix("www.") != new.removeprefix("www."):
            raise urllib.error.URLError(f"it sends you to another site ({new})")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit=3_000_000):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xml;q=0.9,*/*;q=0.5"})
    with urllib.request.build_opener(SameHost).open(req, timeout=20) as r:
        return r.read(limit).decode(r.headers.get_content_charset() or "utf-8", "replace")


class Robots:
    """robots.txt the way Google reads it: the most exact name wins, then the longest rule. * and $ work."""

    def __init__(self, raw):
        self.groups, names, fresh = {}, [], True
        for line in raw.splitlines():
            key, sep, value = line.split("#")[0].partition(":")
            key, value = key.strip().lower(), value.strip()
            if not sep:
                continue
            if key == "user-agent":
                names = names if not fresh else []
                names.append(value.lower())
                self.groups.setdefault(value.lower(), [])
                fresh = False
            elif key in ("allow", "disallow"):
                fresh = True
                if value:
                    for n in names:
                        self.groups[n].append((key == "allow", value))

    def allows(self, bot, url):
        u = urllib.parse.urlsplit(url)
        path = (u.path or "/") + ("?" + u.query if u.query else "")
        rules = self.groups.get(bot.lower(), self.groups.get("*", []))
        best = max(((len(v), ok) for ok, v in rules
                    if re.match(re.escape(v).replace(r"\*", ".*").replace(r"\$", "$" if v.endswith("$") else r"\$"), path)), default=(0, True))
        return best[1]


def sitemap(url, seen, depth=0):
    if url in seen or depth > 2 or len(seen) > 20:
        return []
    seen.add(url)
    try:
        raw = fetch(url, 10_000_000)
        if "<!DOCTYPE" in raw[:300].upper() and "<HTML" in raw[:2000].upper() or "<!ENTITY" in raw:
            return []
        root = ET.fromstring(raw.encode())
    except (urllib.error.URLError, ET.ParseError, OSError, ValueError):
        return []
    locs = [(e.text or "").strip() for e in root.iter() if e.tag.rsplit("}")[-1] == "loc"]
    if root.tag.endswith("sitemapindex"):
        return [u for loc in locs for u in sitemap(loc, seen, depth + 1)]
    return locs


def web(address):
    local = re.match(r"(?:localhost|127\.0\.0\.1)(?::|/|$)", address)
    return address if re.match(r"https?://", address) else ("http://" if local else "https://") + address


def is_address(s):
    return bool(re.match(r"(?:https?://)?(?:[\w-]+(?:\.[\w-]+)+|localhost)(?::\d+)?(?:/|$)", s))


def site_pages(address):
    """Every page in the sitemap, and the rules of robots.txt."""
    parts = urllib.parse.urlsplit(web(address))
    root, under = f"{parts.scheme}://{parts.netloc}", parts.path.rstrip("/")
    try:
        raw = fetch(root + "/robots.txt")
        raw = "" if "<html" in raw[:2000].lower() else raw
    except (urllib.error.URLError, OSError):
        raw = ""
    robots = Robots(raw)
    seen, found = set(), []
    for s in re.findall(r"(?im)^\s*sitemap:\s*(\S+)", raw) + [root + "/sitemap.xml", root + "/sitemap-index.xml", root + "/sitemap_index.xml"]:
        if not found:
            found = sitemap(urllib.parse.urljoin(root, s), seen)
    host = parts.netloc.removeprefix("www.")
    # A preview lists the live addresses in its sitemap. Read them on the preview.
    local = [u if urllib.parse.urlsplit(u).netloc.removeprefix("www.") == host else root + (urllib.parse.urlsplit(u).path or "/") for u in found]
    return root, under, robots, [u for u in dict.fromkeys(local) if urllib.parse.urlsplit(u).path.startswith(under)]


def read_site(address, limit, everything=False):
    root, under, robots, found = site_pages(address)
    pages = [u for u in found if robots.allows("fix-my-blog", u) and (everything or not NOT_POST.search(urllib.parse.urlsplit(u).path))]
    if not pages:
        sys.exit(f"No posts found in the sitemap of {root}{under}. Give me the folder with the files instead, or a more exact address.")
    posts, failed = [], 0
    for i, u in enumerate(pages[:limit]):
        if i:
            time.sleep(0.3)
        try:
            title, date, text = from_html(fetch(u))
            posts.append({"page": path_of(u), "file": u, "title": title or u, "date": as_date(date), "text": text})
        except (urllib.error.URLError, OSError, ValueError):
            failed += 1
    if len(pages) > limit:
        print(f"note: the site has {len(pages)} pages and I read {limit}. Add --limit {len(pages)} for all of them.", file=sys.stderr)
    if failed:
        print(f"note: {failed} pages did not open. They are left out, not counted as bad.", file=sys.stderr)
    return posts


def twins(posts):
    """Pairs of posts that answer the same thing: TF-IDF on the text, with the title counted five times."""
    bags = [collections.Counter(w for w in words((p["title"] + " ") * 5 + p["text"]) if w not in STOP and len(w) > 2) for p in posts]
    df = collections.Counter(w for b in bags for w in b)
    n, vecs = len(posts), []
    for b in bags:
        v = {w: (1 + (c > 1) * 0.7 * min(c, 20) ** 0.5) * (1 + n / df[w]) ** 0.5 for w, c in b.items() if df[w] < max(3, n * 0.6)}
        size = sum(x * x for x in v.values()) ** 0.5 or 1
        vecs.append({w: x / size for w, x in v.items()})
    index = collections.defaultdict(list)
    for i, v in enumerate(vecs):
        for w, x in v.items():
            index[w].append((i, x))
    score = collections.Counter()
    for hits in index.values():
        if len(hits) <= 200:
            for a in range(len(hits)):
                for b in range(a + 1, len(hits)):
                    score[hits[a][0], hits[b][0]] += hits[a][1] * hits[b][1]
    return sorted(([round(s, 2), posts[a]["page"], posts[b]["page"]] for (a, b), s in score.items() if s >= TWIN), reverse=True)


def sentences(text):
    return [s for s in (tidy(x) for x in re.split(r"(?<=[.!?])\s+|\n+", text)) if len(s.split()) >= 6]


def cmd_read(args):
    if os.path.isdir(args.where):
        posts = read_folder(args.where, args.base)
    elif is_address(args.where):
        posts = read_site(args.where, args.limit)
    else:
        sys.exit(f"I can't find a folder called {args.where}, and it isn't a web address.")
    if not posts:
        sys.exit("No posts in there. I read .md, .mdx and .html files.")
    count = collections.Counter(s.lower() for p in posts for s in set(sentences(p["text"])))
    year = datetime.date.today().year
    for p in posts:
        # A line on a third of the pages is part of the template, not of the post.
        mine = set(s for s in (x.lower() for x in sentences(p["text"])) if count[s] <= max(3, len(posts) * 0.3))
        p["words"] = len(p["text"].split())
        p["own"] = round(100 * sum(count[s] == 1 for s in mine) / len(mine)) if mine else 0
        p["old"] = sorted({s[:160] for s in sentences(p["text"]) if re.search(r"\b(?:as of|updated|prices?|costs?|best [^.]{0,30}(?:of|for|in)|latest|new for|right now|currently|this year)\b[^.]{0,40}\b20\d\d\b", s, re.I)
                           and max(int(y) for y in re.findall(r"\b20\d\d\b", s)) < year})[:4]
    data = {"where": args.where, "date": datetime.date.today().isoformat(), "posts": posts, "twins": twins(posts)}
    save("posts.json", data)
    nodate = sum(not p["date"] for p in posts)
    pages = sum(bool(NOT_POST.search(p["page"])) for p in posts)
    print(f"{plural(len(posts) - pages, 'POST', 'S')} READ" + (f", {plural(pages, 'other page')}" if pages else ""))
    if data["twins"]:
        print("\nTWO POSTS, ONE QUESTION")
        for s, a, b in data["twins"][:10]:
            print(f"  {a}  and  {b}")
    low = [p for p in posts if p["own"] < 40 and len(posts) > 3]
    if low:
        print("\nALSO ON YOUR OTHER PAGES, WORD FOR WORD")
        for p in sorted(low, key=lambda p: p["own"])[:10]:
            print(f"  {100 - p['own']:>3}% of it  {p['page']}")
    old = [(p, s) for p in posts for s in p["old"][:1]]
    if old:
        print("\nOLD FACTS TO CHECK")
        for p, s in old[:10]:
            print(f"  {p['page']}: {s}")
    if nodate:
        print(f"\nnote: no date on {nodate} of them, so I can't tell if those are new.", file=sys.stderr)


# ---------- Search Console ----------

def whole(s):
    return int(re.sub(r"\D", "", str(s)) or 0)


def rows_of(text):
    text = text.lstrip("\ufeff")
    first = text.split("\n", 1)[0]
    return [r for r in csv.reader(io.StringIO(text), delimiter=";" if first.count(";") > first.count(",") else ("\t" if "\t" in first else ",")) if r]


def read_export(path):
    """Pages and searches from a Search Console export. The zip, or one csv from it, in any language."""
    tables = []
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                for info in z.infolist():
                    if info.filename.lower().endswith(".csv") and info.file_size < 50_000_000:
                        tables.append(rows_of(z.read(info).decode("utf-8", "replace")))
        else:
            with open(path, encoding="utf-8", errors="replace") as f:
                tables.append(rows_of(f.read()))
    except OSError as e:
        sys.exit(f"I can't open {path}: {e.strerror}")
    out = {"pages": None, "searches": None}
    for t in tables:
        if len(t) < 2 or len(t[0]) < 4:
            continue
        if len(t[0]) > 5:
            sys.exit(f"{path} compares two periods. Export one period at a time, without Compare.")
        if len(t[0]) < 5:
            continue
        first = t[1][0]
        kind = "pages" if re.match(r"https?://", first) else "searches"
        # The zip also holds dates, countries, devices and search appearance. Searches is the first table without addresses
        # whose rows are not dates; Google always writes it first.
        if out[kind] is not None or re.match(r"\d{4}-\d\d-\d\d$", first):
            continue
        got = {}
        for r in t[1:]:
            if len(r) < 5:
                continue
            clicks, views = whole(r[1]), whole(r[2])
            pos = float(re.sub(r"[^\d.]", "", r[4].replace(",", ".")) or 0)
            key = path_of(r[0]) if kind == "pages" else r[0].strip()
            old = got.get(key)
            if old:                      # http and https, or with and without a slash: same page
                n = old["views"] + views
                pos = (old["place"] * old["views"] + pos * views) / n if n else pos
                clicks, views = clicks + old["clicks"], n
            got[key] = {"clicks": clicks, "views": views, "place": round(pos, 1)}
        out[kind] = got
        out[kind + "_full"] = len(t) - 1 >= EXPORT_LIMIT
    return out


def pages_or_exit(path):
    e = read_export(path)
    if not e["pages"]:
        sys.exit(f"No pages in {path}. In Search Console open Performance, press Export, then CSV, and give me the zip.")
    return e


def plural(n, word="click", s="s"):
    return f"{n:,} {word}{'' if n == 1 else s}"


def cmd_sort(args):
    data = load("posts.json")
    if not data:
        sys.exit("I haven't read your posts yet. Run: fix_my_blog.py read YOUR_BLOG")
    now = pages_or_exit(args.now)
    long = pages_or_exit(args.long) if args.long else None
    today = datetime.date.fromisoformat(args.today) if args.today else datetime.date.today()
    zero = {"clicks": 0, "views": 0, "place": 0}
    posts = {p["page"]: p for p in data["posts"]}
    hit = any(p in now["pages"] or (long and p in long["pages"]) for p in posts)
    if not hit:
        known = set(now["pages"]) | set(long["pages"] if long else [])
        for cut in range(1, 4):         # /blog/blog/my-post is /blog/my-post with --base used twice
            if any("/" + "/".join(p.strip("/").split("/")[cut:]) in known for p in posts if p.count("/") > cut):
                sys.exit(f"Your posts came out as {next(iter(posts))}, but Google knows them without the first part. Your folder already has it. "
                         f"Run read again" + (" with --base /" if cut == 1 else " with a shorter --base") + ".")
        sys.exit(f"None of your {len(posts)} posts is in {args.now}. Your files start with {next(iter(posts))}, the export with "
                 f"{next(iter(now['pages']))}. If your posts live under /blog, run read again with --base /blog.")
    cut = now.get("pages_full") or (long and long.get("pages_full"))
    rows = {}
    for page, p in posts.items():
        n = now["pages"].get(page, zero)
        lg = long["pages"].get(page, zero) if long else None
        age = (today - datetime.date.fromisoformat(p["date"])).days if p["date"] else None
        months = min(16, max(3, (age or 500) / 30.4))
        pace, before = n["clicks"] / 3, max(0, lg["clicks"] - n["clicks"]) / max(1, months - 3) if lg else 0   # the long export includes the last 3 months
        if NOT_POST.search(page):
            label, why = "NOT A POST", "It sells, explains or is there by law. Not judged on clicks"
        elif age is not None and age < NEW_DAYS:
            label, why = "NEW", f"{age} days old. Look again after day {NEW_DAYS}"
        elif lg and n["clicks"] and lg["clicks"] >= 30 and pace < before * SLIP:
            label, why = "FIX", f"{before:.0f} clicks a month before, {pace:.0f} now"
        elif n["views"] >= SEEN and n["clicks"] / n["views"] < LOW_CTR and n["place"] > 20:
            label, why = "FIX", f"Place {n['place']:.0f} on Google, where nobody scrolls. {n['views']:,} views, {plural(n['clicks'])}"
        elif n["views"] >= SEEN and n["clicks"] / n["views"] < LOW_CTR:
            label, why = "FIX", f"Shown {n['views']:,} times on Google, {plural(n['clicks'])}"
        elif n["clicks"]:
            label, why = "KEEP", f"{n['clicks']:,} clicks in 3 months"
        elif not long:
            label, why = "LOOK", "No clicks in 3 months. Export 16 months before you decide"
        elif lg["clicks"]:
            label, why = "LOOK", f"{lg['clicks']} clicks in 16 months, none now. It may be seasonal"
        elif cut:
            label, why = "LOOK", "No clicks in the export, but the export stops at 1,000 pages"
        elif age is None:
            label, why = "LOOK", "No clicks in 16 months, but I can't read its date"
        else:
            label, why = "RETIRE", "Not one click from Google in 16 months"
        rows[page] = {"page": page, "label": label, "why": why, "into": "", "title": p["title"], "clicks": n["clicks"], "views": n["views"],
                      "clicks16": lg["clicks"] if lg else "", "own": p["own"], "file": p["file"]}
    strength = lambda r: (r["clicks"], r["clicks16"] or 0, r["views"])  # noqa: E731
    for s, a, b in data["twins"]:
        ra, rb = rows[a], rows[b]
        if {ra["label"], rb["label"]} & {"NOT A POST", "NEW"}:
            continue
        weak, strong = sorted((ra, rb), key=strength)
        if weak["label"] == "MERGE" or strong["label"] == "MERGE":
            continue
        weak.update(label="MERGE", into=strong["page"], why=f"Same question as {strong['page']}, which does better")
        if strong["label"] in ("RETIRE", "LOOK"):
            strong.update(label="LOOK", why=f"Two posts on one question and neither works. Write one good one from both ({weak['page']})")
    for fix in load_csv("labels.csv"):          # what a reader decided wins over the numbers
        row = rows.get(path_of(fix.get("page", "")))
        if row and fix.get("label", "").upper() in LABELS:
            row.update(label=fix["label"].upper(), why=fix.get("why") or row["why"], into=fix.get("into") or "")
    ordered = sorted(rows.values(), key=lambda r: (LABELS.index(r["label"]), [-x for x in strength(r)]))
    save_csv("sorted.csv", ordered)
    save_csv(os.path.join("snapshots", today.isoformat() + "-pages.csv"),
             [{"page": k, "clicks": v["clicks"], "views": v["views"]} for k, v in now["pages"].items()])
    count = collections.Counter(r["label"] for r in ordered)
    alive = sum(r["clicks"] > 0 for r in ordered if r["label"] != "NOT A POST")
    total = sum(r["label"] != "NOT A POST" for r in ordered)
    print(f"{alive} of your {total} posts got a click from Google in the last 3 months\n")
    for label in LABELS:
        if count[label]:
            print(f"{label}  {count[label]}")
            if label in ("FIX", "MERGE", "LOOK", "RETIRE"):
                for r in [r for r in ordered if r["label"] == label][:8]:
                    print(f"    {r['page']}\n        {r['why']}")
    print(f"\nAll of them: {OUT}/sorted.csv. Nothing on your site was touched.")
    other = [p for p in now["pages"] if p not in posts and not NOT_POST.search(p)]
    if other:
        print(f"note: {len(other)} pages in the export aren't in the posts I read, like {other[0]}.", file=sys.stderr)
    if not long:
        print("note: without the 16-month export I never say RETIRE. A post can sleep for 3 months and sell in June.", file=sys.stderr)


def cmd_ideas(args):
    e = read_export(args.now)
    if not e["searches"]:
        sys.exit(f"No searches in {args.now}. Give me the whole zip that Export makes.")
    rows = [{"search": q, **v} for q, v in e["searches"].items()
            if v["views"] >= args.views and 5 <= v["place"] <= 20 and v["clicks"] / v["views"] < LOW_CTR]
    rows.sort(key=lambda r: -r["views"])
    save_csv("almost.csv", rows, ["search", "clicks", "views", "place"])
    if not rows:
        print(f"No search with {args.views} views, place 5 to 20 and under 2% clicks. Try --views 50.")
        return
    print("THEY SEE YOU AND DON'T CLICK")
    for r in rows[:15]:
        print(f"  {r['views']:>6,} views  {plural(r['clicks']):>10}  place {r['place']:<5} {r['search']}")
    print(f"\nAll of them: {OUT}/almost.csv")


# ---------- checking a draft ----------

DAY = re.compile(r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?\b")
TENS = {w: str(10 * (i + 2)) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
SPELLED = re.compile(r"\b(?:(?:" + "|".join(TENS) + r")(?:-\w+)?|(?:a |one |two |three |four |five |several |many )?(?:hundreds?|thousands?|millions?|billions?)|"
                     r"(?:a |one |two[- ]|three[- ])?(?:third|quarter|half|thirds|quarters)s? of|doubled|tripled|quadrupled|halved|(?:twice|three times|ten times) (?:as|more|the))\b", re.I)


def numbers(text):
    """(as written, unit, value, where it ends). 20%, $20 and 20 December are three different things."""
    out = []
    for m in DATE.finditer(text):
        day, month = (m[1], m[2]) if m[1] else (m[4], m[3])
        out.append((m[0], "date", f"{int(day)} {month[:3].lower()}", m.end()))
    text = DATE.sub(lambda m: " " * len(m[0]), text)
    for m in NUMBER.finditer(text):
        s = m[0].strip().rstrip(",")
        if ":" in s:
            out.append((s, "time", s.zfill(5), m.end()))
            continue
        low = s.lower().replace(",", "")
        money = re.search(r"[$€£¥]", low)
        unit = "%" if re.search(r"%|per ?cent", low) else money[0] if money else ""
        v = float(re.search(r"\d+(?:\.\d+)?", low)[0])
        big = re.search(r"(k|m|bn|b|thousand|million|billion)$", low)
        if big:
            v *= {"k": 1e3, "t": 1e3, "m": 1e6, "b": 1e9}[big[1][0]]
        out.append((s, unit, f"{v:.6g}" if v < 1e6 else f"{v:.0f}", m.end()))
    return out


ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()


def in_words(n):
    """65 is sixty five. Up to 999, which covers most prices."""
    if n < 20:
        return ONES[n]
    if n < 100:
        return {v: k for k, v in TENS.items()}[str(n // 10 * 10)] + (" " + ONES[n % 10] if n % 10 else "")
    return ONES[n // 100] + " hundred" + (" " + in_words(n % 100) if n % 100 else "")


def said_in_words(unit, value, line):
    """Does the line say $65 as "sixty-five dollars"?"""
    if not re.fullmatch(r"\d{1,3}", value):
        return False
    after = {"$": "dollars?|bucks", "€": "euros?", "£": "pounds?|quid", "%": "percent|per cent"}.get(unit)
    return bool(after and re.search(rf"\b{in_words(int(value))} (?:{after})\b", flat(line)))


def next_words(text, end):
    """The three words after a number, up to the next stop: "40 busy dogs in Harrow" gives busy, dogs, harrow."""
    clause = re.split(r"[.,;:!?()\n\d]|\b(?:and|but|or|while|then)\b", text[end:], maxsplit=1)[0]
    return [w for w in re.findall(r"[^\W\d_]{3,}", clause.lower()) if w not in STOP][:3]


def stems(some):
    return {re.sub(r"(?:es|s|e)$", "", w) for w in some}


def read_facts(path):
    """Lines of facts.md that say where they come from. A fact without a source doesn't count."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        sys.exit(f"There is no {path}. A draft can't be checked against nothing: write the facts down first.")
    good, bad = [], []
    for line in lines:
        m = re.match(r"\s*[-*]\s+(.+)", line)
        if not m:
            continue
        s = re.search(r"\(source:\s*([^)]*\S[^)]*(?:\([^)]*\)[^)]*)*)\)\s*$", m[1], re.I)
        if s and s[1].strip().lower() not in ("?", "todo", "ask", "none", "unknown", "ai", "claude", "chatgpt"):
            good.append((m[1][:s.start()].strip(), s[1].strip()))
        else:
            bad.append(m[1])
    return good, bad


def flat(s):
    return " ".join(words(s))


def runs(text, n=8):
    w = words(text)
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def own_host(url, data):
    where = (data or {}).get("where", "")
    host = urllib.parse.urlsplit(where if "://" in where else "https://" + where).netloc.removeprefix("www.")
    return "." in host and urllib.parse.urlsplit(url).netloc.removeprefix("www.") == host


def read_draft(path):
    try:
        with open(path, encoding="utf-8") as f:
            return re.sub(r"\A\ufeff?(?:\s*<!--.*?-->)+\s*", "", f.read(), flags=re.S)
    except OSError as e:
        sys.exit(f"I can't open {path}: {e.strerror}")


def look_at(path, facts, data):
    """Everything code can find wrong with one draft."""
    raw = read_draft(path)
    title, _, _, _ = from_markdown(raw)
    intro = re.search(r"\A\ufeff?---\s*\n.*?^description:\s*(.+?)\s*$.*?\n---", raw, re.S | re.M)
    body = re.sub(r"\A\ufeff?---\s*\n.*?\n---\s*\n", "", raw, flags=re.S)
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    known = {(unit, v) for t, _ in facts for _, unit, v, _ in numbers(t)}
    about = collections.defaultdict(list)         # 40 is followed by "minutes away" in the facts
    for t, _ in facts:
        for _, unit, v, end in numbers(t):
            about[unit, v].append(next_words(t, end))
    days = {w for t in (flat(t) for t, _ in facts) for w in DAY.findall(t)}
    seen, compare = set(), []
    bare = {v for _, v in known}
    said = [flat(t) for t, _ in facts]
    sources = {u.rstrip("/.,") for t, s in facts for u in LINK.findall(t + " " + s)}
    problems = []
    used = 0
    for line in ([title] if title and title not in body else []) + ([intro[1].strip("\"'")] if intro else []) + body.splitlines():
        if re.match(r"\s*(?:```|\|?\s*:?-{3,})", line):
            continue
        plain = re.sub(r"\]\([^)]*\)", "]", LINK.sub(" ", line))
        plain = re.sub(r"^\s*(?:#+\s*)?\d+[.)]\s+", "", plain)
        for s in re.split(r"(?<=[.!?])\s+", plain):
            for shown, unit, v, end in numbers(s):
                if not unit and COUNTED.match(s[end:]):
                    continue
                if (unit, v) in known or (not unit and v in bare):
                    used += 1
                    seen.add(v)
                    here, there = next_words(s, end), about.get((unit, v), [])
                    if not unit and here and there and all(t and not stems(t) & stems(here) for t in there):
                        compare.append(f"{shown} {' '.join(here)}: facts.md says {shown} {' or '.join(dict.fromkeys(' '.join(t) for t in there))}")
                else:
                    problems.append(("NUMBER", shown, tidy(s), "not in facts.md with a source"))
            for m in SPELLED.finditer(NUMBER.sub(lambda m: " " * len(m[0]), s)):
                tens = TENS.get(m[0].lower())
                if (tens and tens in bare) or any(flat(m[0]) in f for f in said):
                    used += 1
                else:
                    problems.append(("NUMBER", m[0], tidy(s), "in words it still needs a source in facts.md"))
            seen |= {d for d in DAY.findall(s.lower()) if d in days}
            for m in QUOTE.finditer(s):
                if len(m[1].split()) >= 4 and not any(flat(m[1]) in f for f in said):
                    problems.append(("QUOTE", m[1].rstrip(" ,"), tidy(s), "nobody said it word for word in facts.md"))
            for m in VAGUE.finditer(s):
                problems.append(("WHO SAYS", m[0], tidy(s), "name the source, or cut it"))
            low = s.lower().replace("’", "'")
            for f in FILLER:
                if f in low:
                    problems.append(("FILLER", f, tidy(s), "say what happened instead"))
        for u in LINK.findall(line):
            if u.rstrip("/.,") not in sources and not (own_host(u, data) and path_of(u) in {p["page"] for p in data["posts"]}):
                problems.append(("LINK", u, tidy(line), "not one of your sources. Open it and add it"))
    asks = re.findall(r"\[ASK[^\]]*\]", body)
    copies = []
    mine = runs(from_markdown(raw)[2])
    if data and mine:
        for p in data["posts"]:
            if os.path.abspath(p["file"]) == os.path.abspath(path):
                continue
            share = len(mine & runs(p["text"])) / len(mine)
            if share >= 0.1:
                copies.append((round(share * 100), p["page"]))
    copies.sort(reverse=True)
    only_asks = bool(asks) and not problems and not copies
    return {"draft": path, "title": title, "date": datetime.datetime.now().isoformat(timespec="seconds"),
            "ready": not problems and not asks and not copies, "only_asks": only_asks, "numbers_backed": used, "facts": len(seen), "asks": asks, "compare": list(dict.fromkeys(compare)),
            "problems": [dict(zip(("kind", "what", "where", "why"), p)) for p in problems], "copies": copies}


def check_name(path):
    """drafts/x.md is x. ready/x/linkedin.md is x-linkedin, or next week's post overwrites it."""
    folder, name = os.path.split(os.path.abspath(path))
    name, folder = re.sub(r"\.\w+$", "", name), os.path.basename(folder)
    if name == "post":      # the finished post is the draft, so it takes its place
        return folder
    return name if folder in ("drafts", os.path.basename(os.getcwd())) else f"{folder}-{name}"


def cmd_check(args):
    facts_path = args.facts or os.path.join(OUT, "facts.md")
    facts, bad = read_facts(facts_path)
    c = look_at(args.draft, facts, load("posts.json"))
    save(os.path.join("checks", check_name(args.draft) + ".json"), c)
    head = "PASSED THE SCRIPT" if c["ready"] else "ONLY THE OWNER'S ANSWERS ARE MISSING" if c["only_asks"] else "NOT READY"
    print(f"{head}: {c['title'] or args.draft}\n")
    print(f"{plural(c['numbers_backed'], 'number')} with a source in {os.path.basename(facts_path)}")
    for p in c["problems"]:
        print(f"\n{p['kind']}: {p['what']}\n    {p['where'][:200]}\n    {p['why']}")
    for a in c["asks"]:
        print(f"\nASK: {a}\n    Only the owner knows this one")
    if c["compare"]:
        print("\nTHESE NUMBERS ARE IN YOUR FACTS, BUT MAYBE FOR SOMETHING ELSE. Read each one next to facts.md")
        for line in c["compare"]:
            print(f"    {line}")
    for share, page in c["copies"]:
        print(f"\nCOPY: {share}% of it is already in {page}\n    Change that page instead of adding another")
    if bad:
        print(f"\nnote: {plural(len(bad), 'line')} in facts.md without a (source: ...), which I don't count, like: {bad[0][:90]}", file=sys.stderr)
    print("\nThis only finds numbers, quotes and links without a source. Small ones in words, like three, get through. So does a true "
          "number in a false sentence. The Checker and then you still read it.")
    sys.exit(0 if c["ready"] else 2 if c["only_asks"] else 1)


def cmd_batch(args):
    names = sorted(n for n in os.listdir(args.folder) if re.search(r"\.mdx?$", n, re.I)) if os.path.isdir(args.folder) else []
    if not names:
        sys.exit(f"No drafts in {args.folder}. I read .md and .mdx files.")
    if len(names) > BATCH:
        sys.exit(f"{len(names)} drafts. I check {BATCH} at a time, because somebody has to read them. Put {BATCH} in a folder, publish those, "
                 "wait 90 days, and see if people click before you make the rest.")
    facts, _ = read_facts(args.facts or os.path.join(OUT, "facts.md"))
    data, rows, bags, titles = load("posts.json"), [], [], collections.Counter()
    for n in names:
        path = os.path.join(args.folder, n)
        c, raw = look_at(path, facts, data), read_draft(path)
        front = re.match(r"---\s*\n(.*?)\n---", raw, re.S)
        front = front[1] if front else ""
        c["name"], c["stop"] = n, []
        broken = re.search(r"\b(?:undefined|null|NaN|lorem ipsum)\b|\bLoading\b|\{\{.*?\}\}|\$\{.*?\}|\[object Object\]", raw)
        if broken:
            c["stop"].append(f"it says \"{broken[0]}\"")
        if re.search(r"^\s*(?:noindex:\s*true|robots:.*noindex)|<meta[^>]+noindex", raw, re.I | re.M):
            c["stop"].append("it tells Google to stay away")
        canon = re.search(r"^\s*canonical\w*:\s*[\"']?(\S+?)[\"']?\s*$", front, re.I | re.M)
        slug = from_markdown(raw)[3] or re.sub(r"\.mdx?$", "", n)
        if canon and path_of(canon[1]).rsplit("/", 1)[-1] != path_of(slug).rsplit("/", 1)[-1]:
            c["stop"].append(f"it says the real page is {canon[1]}")
        text = from_markdown(raw)[2]
        # Take out names and numbers. What's left is what the page says about any city, product or trade.
        own = {w.lower() for w in re.findall(r"[^\W\d_]+", c["title"] + " " + slug.replace("-", " "))}
        first = set(re.findall(r"(?:^|[.!?\n]\s*)([A-Z]\w+)", text))
        kept = [w.lower() for w in re.findall(r"[^\W_]+", text) if not w.isdigit() and w.lower() not in own and not (w[0].isupper() and w not in first)]
        bags.append({tuple(kept[i:i + 3]) for i in range(len(kept) - 2)})
        titles[flat(c["title"])] += 1
        rows.append(c)
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            both = bags[i] | bags[j]
            if both and len(bags[i] & bags[j]) / len(both) >= SAME:
                for a, b in ((i, j), (j, i)):
                    rows[a]["stop"].append(f"the same page as {rows[b]['name']} with other names in it")
    for c in rows:
        if titles[flat(c["title"])] > 1:
            c["stop"].append("another draft has the same title")
        if c["copies"]:
            c["stop"].append(f"{c['copies'][0][0]}% of it is already in {c['copies'][0][1]}")
        if c["facts"] < args.min_facts:
            c["stop"].append(f"{c['facts']} different facts with a source, it needs {args.min_facts}")
        c["verdict"] = "REWRITE OR DROP" if c["stop"] else "FIX" if c["problems"] or c["compare"] else "ASK" if c["asks"] else "READ IT"
        why = c["compare"] + c["stop"] + [f"{p['kind'].lower()} without a source: {p['what']}" if p["kind"] in ("NUMBER", "LINK") else f"{p['kind'].lower()}: {p['what']}" for p in c["problems"]] + c["asks"]
        c["why"] = "; ".join(why[:4]) + (f"; and {len(why) - 4} more" if len(why) > 4 else "")
    save_csv("batch.csv", [{"draft": c["name"], "title": c["title"], "verdict": c["verdict"], "why": c["why"]} for c in rows])
    count = collections.Counter(c["verdict"] for c in rows)
    print(f"{count['READ IT']} of {len(rows)} drafts got past the script\n")
    for v in ("READ IT", "ASK", "FIX", "REWRITE OR DROP"):
        for c in [c for c in rows if c["verdict"] == v]:
            print(f"  {v:<16} {c['name']}" + (f"\n{'':19}{c['why']}" if c["why"] else ""))
    print("\nA number can be in facts.md and still be wrong on this page. Put each page next to its own line in the facts before anything else.")
    good = [c["name"] for c in rows if c["verdict"] == "READ IT"]
    if good:
        pick = list(dict.fromkeys([good[0], good[len(good) // 2], good[-1]]))
        print(f"\nStart by reading {', '.join(pick)} out loud. One wrong price in there, and the whole batch waits.")
    print("Nothing was published. Put new pages in a folder of their own, so you can take that one down if it goes wrong.")
    sys.exit(0 if len(good) == len(rows) else 1)


# ---------- what this week's changes made false ----------

def cmd_stale(args):
    if args.where:
        posts = read_folder(args.where, "/") if os.path.isdir(args.where) else read_site(args.where, args.limit, True) if is_address(args.where) else sys.exit(f"I can't find {args.where}.")
        where = args.where
    else:
        data = load("posts.json")
        if not data:
            sys.exit("Tell me where to look: fix_my_blog.py stale changes.csv mysite.com, or a folder with all your pages.")
        posts, where = data["posts"], data["where"]
    try:
        with open(args.changes, encoding="utf-8") as f:
            table = rows_of(f.read())
    except OSError as e:
        sys.exit(f"I can't open {args.changes}: {e.strerror}")
    head = [h.strip().lower() for h in table[0]] if table else []
    if head[:3] != ["what", "before", "now"]:
        sys.exit("The first line has to be: what,before,now,from\nThen one change on each line, like: Price for one shop,$49,$59,2027-01-04\n\"from\" is the day it starts. Leave it empty if it's already true.")
    out, empty, today = [], [], datetime.date.today().isoformat()
    for row in table[1:]:
        what, before, now, start = [x.strip() for x in (row + [""] * 4)[:4]]
        if not before:
            empty.append(what)
            continue
        old, new = [(u, v) for _, u, v, _ in numbers(before)], [(u, v) for _, u, v, _ in numbers(now)]
        about = {w for w in words(what) if w not in STOP and len(w) > 2}
        plain = not re.sub(r"[\W\d_]", "", NUMBER.sub("", before))         # "$49" or "14", with no words around it
        has = lambda nums, line: bool(nums) and all(n in [(u, v) for _, u, v, _ in numbers(line)] or said_in_words(*n, line) for n in nums)  # noqa: E731
        for p in posts:
            hits, text = [], p["title"] + "\n" + p["text"]
            lines = list(dict.fromkeys(tidy(x) for x in re.split(r"(?<=[.!?])\s+|\n+", text) if x.strip()))
            for i, line in enumerate(lines):
                said = f" {flat(line)} "
                topic = bool(about & set(words(line + " " + (lines[i - 1] if i else ""))))     # "Not yet." belongs to the question before it
                if f" {flat(before)} " in said and not plain:
                    sure = True
                elif has(old, line) and (any(u for u, _ in old) or topic):
                    sure = topic
                else:
                    continue
                if now and (f" {flat(now)} " in said or has(new, line)):
                    continue
                hits.append(((lines[i - 1] + " " if i and len(line.split()) < 5 else "") + line, sure))
            if not hits and not plain and f" {flat(before)} " in f" {flat(text)} ":     # it runs over two sentences
                hits.append((before, True))
            out += [{"page": p["page"], "sentence": line[:300], "what": what, "before": before, "now": now or "gone",
                     "from": start if start > today else "", "sure": "likely" if sure else "read it"} for line, sure in hits]
    save_csv("stale.csv", out, ["page", "sentence", "what", "before", "now", "from", "sure"])
    print(f"Looked in {len(posts)} pages of {where}\n")
    if out:
        print(plural(len(out), "SENTENCE", "S") + " TO READ AGAIN")
        for r in sorted(out, key=lambda r: r["sure"] != "likely")[:20]:
            print(f"\n  {r['page']}   {r['what']}: {r['before']}, then {r['now']}" + (f", but only from {r['from']}" if r["from"] else "")
                  + ("" if r["sure"] == "likely" else "   (same number, maybe about something else)") + f"\n      {r['sentence']}")
        print(f"\nAll of them: {OUT}/stale.csv. Nothing was changed.")
    else:
        print("No page says it the old way, in those words.")
    for w in empty:
        print(f"note: \"{w}\" has nothing under before, so I can't look for it.", file=sys.stderr)
    print("I match words and numbers. A page can say the old thing another way, so the Keeper reads the pages about these topics too.")


# ---------- before and after an AI edits the site ----------

BLOCKED = re.compile(r"verify (?:that )?you are (?:a )?human|access denied|just a moment\.\.\.|attention required|unusual traffic|are you a robot|"
                     r"enable javascript and cookies to continue", re.I)


EMPTY_TITLE = re.compile(r"\s*(?:blog|home|page|post|untitled(?: document)?|document|index|new page|title|my (?:site|app|blog)|(?:vite|react|next)\W*(?:app|js)?.*|create next app|loading\W*)?\s*(?:[|·:\u2013\u2014-].*)?$", re.I)


def look_at_page(url, robots):
    """What Google gets: the answer code, the lines at the top of the page, and the text before any script runs."""
    p = {"url": url, "status": 200, "to": "", "tag": "", "header": "", "blocked": not robots.allows("Googlebot", url),
         "canonical": "", "title": "", "about": "", "words": 0, "unread": "", "lines": []}
    if p["blocked"] or not robots.allows("fix-my-blog", url):
        p["unread"] = "" if p["blocked"] else "robots.txt asks me not to"
        return p
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html"})
    try:
        try:
            r = urllib.request.build_opener(SameHost).open(req, timeout=20)
        except urllib.error.HTTPError as e:
            r = e
        with r:
            raw = r.read(3_000_000).decode(r.headers.get_content_charset() or "utf-8", "replace")
            p["status"], final = r.status, r.geturl()
            p["header"] = " ".join(r.headers.get_all("X-Robots-Tag") or []).lower()
            kind = r.headers.get_content_type()
    except (urllib.error.URLError, OSError, ValueError) as e:
        p["status"], p["unread"] = 0, f"it didn't open ({getattr(e, 'reason', e)})"
        return p
    if path_of(final) != path_of(url):
        p["to"] = path_of(final)
    if kind not in ("text/html", "application/xhtml+xml"):
        p["unread"] = "it isn't a web page"
        return p
    return fill(p, raw)


def fill(p, raw):
    h = Page()
    h.feed(raw)
    text = "".join(h.main) if len("".join(h.main).split()) > 60 else "".join(h.text)
    p.update(tag=" ".join(h.robots), title=tidy(h.title), about=h.about, words=len(text.split()),
             canonical=urllib.parse.urljoin(p["url"], h.canonical[0]) if h.canonical else "", lines=sorted({x.lower() for x in sentences(text)}))
    if p["status"] in (401, 403, 429) or (BLOCKED.search(tidy(h.title) + " " + text[:600]) and p["words"] < 150):
        p["unread"] = f"it answered {p['status']} with a page for robots, not yours"
    return p


def snapshot(where, limit, extra):
    if os.path.isdir(where):
        pages = {}
        for root, dirs, names in os.walk(where):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in ("node_modules", OUT))
            for n in sorted(names):
                if re.search(r"\.html?$", n, re.I):
                    f = os.path.join(root, n)
                    page = path_of("/" + os.path.relpath(f, where).replace(os.sep, "/"))
                    with open(f, encoding="utf-8", errors="replace") as fh:
                        pages[page] = fill({"url": "https://site.example" + page, "status": 200, "to": "", "header": "", "blocked": False, "unread": ""}, fh.read())
        robots = os.path.join(where, "robots.txt")
        if os.path.isfile(robots):
            with open(robots, encoding="utf-8", errors="replace") as fh:
                rules = Robots(fh.read())
            for page, p in pages.items():
                p["blocked"] = not rules.allows("Googlebot", page)
        return {"where": where, "host": "", "pages": pages}
    if not is_address(where):
        sys.exit(f"I can't find a folder called {where}, and it isn't a web address.")
    root, under, robots, urls = site_pages(where)
    home = root + (under or "/")
    try:
        links = re.findall(r"""<a\s[^>]*href=["']([^"'#]+)""", fetch(home), re.I) if robots.allows("fix-my-blog", home) else []
    except (urllib.error.URLError, OSError, ValueError):
        links = []
    near = [urllib.parse.urljoin(home, x) for x in links]
    near = [u.split("?")[0] for u in near if urllib.parse.urlsplit(u).netloc == urllib.parse.urlsplit(root).netloc and not re.search(r"\.(?!html?$)\w{2,5}$", urllib.parse.urlsplit(u).path)]
    todo = {}
    # First what we saw last time, then the home page and what it links to, then the rest of the sitemap.
    for u in [root + p for p in extra] + [home] + near + urls:
        todo.setdefault(path_of(u), u)
    cut = list(todo.items())[:max(limit, len(extra))]
    if len(todo) > len(cut):
        print(f"note: the site has {len(todo)} pages and I read {len(cut)}, the ones your home page links to first. Add --limit {len(todo)} for all.", file=sys.stderr)
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda x: (x[0], look_at_page(x[1], robots)), cut))
    return {"where": where, "host": urllib.parse.urlsplit(root).netloc.removeprefix("www."), "pages": dict(got)}


def hidden(p):
    """Why Google can't show this page, or nothing."""
    if p["blocked"]:
        return "robots.txt keeps Google out"
    for where, text in (("a noindex tag in the page", p["tag"]), ("noindex in the X-Robots-Tag header", p["header"])):
        if re.search(r"\b(?:noindex|none)\b", text):
            return where
    return ""


def elsewhere(page, p):
    """The other page this one points Google to, or nothing."""
    c = path_of(p["canonical"]) if p["canonical"] else page
    return "" if c == page or p["to"] else c


def shared(pages):
    """Pairs of pages with more than two sentences in common. Lines on a third of the pages are the template."""
    use = {k: p["lines"] for k, p in pages.items() if not p["unread"] and p["status"] == 200 and not p["to"] and not elsewhere(k, p)}
    count = collections.Counter(x for lines in use.values() for x in lines)
    own = {k: {x for x in lines if count[x] <= max(3, len(use) * 0.3)} for k, lines in use.items()}
    at = collections.defaultdict(list)
    for k, lines in own.items():
        for x in lines:
            at[x].append(k)
    pairs = collections.Counter((a, b) for ks in at.values() for i, a in enumerate(sorted(ks)) for b in sorted(ks)[i + 1:])
    return {k: n for k, n in pairs.items() if n > 2}


def cmd_guard(args):
    name = os.path.join("guard", args.when + ".json")
    old = load(os.path.join("guard", "before.json"))
    if args.when == "after" and not old:
        sys.exit("There's nothing to compare with. Next time run: fix_my_blog.py guard before mysite.com, and then let the AI work.")
    snap = snapshot(args.where, args.limit, [urllib.parse.urlsplit(p["url"]).path or "/" for p in old["pages"].values()] if args.when == "after" else [])
    snap["date"] = datetime.datetime.now().isoformat(timespec="minutes")
    pages = snap["pages"]
    save(name, snap)
    unread = [(k, p["unread"]) for k, p in pages.items() if p["unread"]]
    read = [k for k, p in pages.items() if not p["unread"]]
    if not read:
        why = f" The first one: {unread[0][1]}." if unread else ""
        sys.exit(f"I couldn't read one page of {args.where}.{why}")
    if args.when == "before":
        print(f"SAVED {len(read)} PAGES, before the change\n")
        bad = [(k, hidden(pages[k])) for k in read if hidden(pages[k])] + [(k, f"tells Google the real page is {elsewhere(k, pages[k])}") for k in read if elsewhere(k, pages[k])]
        if bad:
            print("ALREADY LIKE THIS TODAY. Sometimes on purpose, so check the ones that sell")
            for k, why in bad[:15]:
                print(f"  {k}: {why}")
            print()
        dump_unread(unread)
        print("Now let the AI work. Then run it again with: guard after")
        return
    before = old["pages"]
    preview = bool(old["host"] and snap["host"] and old["host"] != snap["host"])
    stop, look = [], []
    for k in dict.fromkeys(list(before) + list(pages)):
        b, a = before.get(k), pages.get(k)
        if a is None:
            stop.append((k, "GONE", "it was there before and isn't in the folder now"))
            continue
        if a["unread"] or (b and b["unread"]):
            continue
        new = b is None
        was_ok = new or b["status"] == 200
        if a["status"] >= 400:
            if was_ok and not new:
                stop.append((k, "BROKEN" if a["status"] >= 500 else "GONE", f"it answers {a['status']} now"))
            continue
        if a["to"] and (new or not b["to"]):
            look.append((k, "MOVED", f"it sends people to {a['to']} now"))
            continue
        why = hidden(a)
        if why and (new or not hidden(b)):
            if preview and "header" in why:
                look.append((k, "HIDDEN ON THE PREVIEW", "previews often add noindex by themselves. Check the live page after you publish"))
            else:
                stop.append((k, "HIDDEN FROM GOOGLE", why))
        other = elsewhere(k, a)
        if other and (new or elsewhere(k, b) != other):
            stop.append((k, "POINTS SOMEWHERE ELSE", f"it tells Google the real page is {other}"))
        if a["blocked"] or (b and b["blocked"]):        # I don't open a blocked page, so there's no text to compare
            continue
        if new:
            if not a["title"]:
                look.append((k, "NO TITLE", "it's a new page"))
            continue
        if b["title"] != a["title"] and EMPTY_TITLE.match(a["title"]) and not EMPTY_TITLE.match(b["title"]):
            stop.append((k, "TITLE LOST", f"\"{b['title']}\" is now \"{a['title']}\""))
        elif b["title"] != a["title"]:
            look.append((k, "TITLE", f"\"{b['title']}\" is now \"{a['title']}\"" if a["title"] else f"\"{b['title']}\" is gone"))
        if b["about"] and b["about"] != a["about"]:
            look.append((k, "DESCRIPTION", f"now \"{a['about'][:110]}\"" if a["about"] else "it's gone"))
        if b["words"] >= 50 and a["words"] < b["words"] * 0.6:
            look.append((k, "TEXT LOST", f"{b['words']} words before, {a['words']} now, before any script runs"))
        if b["canonical"] and not a["canonical"]:
            look.append((k, "NO CANONICAL", "the line that says this is the real page is gone"))
    had = shared(before)
    for (x, y), n in shared(pages).items():
        if (x, y) not in had:
            new = [k for k in (x, y) if k not in before]
            page, other = (new[0], y if new[0] == x else x) if new else (y, x)
            stop.append((page, "A COPY", f"{n} sentences are the same as on {other}"))
    ends = collections.Counter(p["title"] for k, p in pages.items() if p["title"] and not p["unread"] and p["status"] == 200 and not p["to"])
    for k in read:
        t = pages[k]["title"]
        if ends[t] > 1 and (k not in before or before[k]["title"] != t):
            look.append((k, "SAME TITLE", f"{ends[t]} pages are called \"{t}\""))
    added = [k for k in read if k not in before and pages[k]["status"] == 200]
    save(os.path.join("guard", "result.json"), {"compared": [old["where"], args.where], "date": snap["date"], "pages": len(read), "stop": stop, "look": look, "unread": unread, "new": added})
    print(f"{'STOP' if stop else 'NOTHING HIDDEN, BROKEN OR COPIED'}. {len(read)} pages compared" + (f", {len(added)} new" if added else "") + "\n")
    for title, some in (("DON'T PUBLISH THIS, or put it back", stop), ("LOOK AT THESE, they may be what you asked for", look)):
        if some:
            print(title)
            for k, what, why in some[:25]:
                print(f"  {what}  {k}\n      {why}")
            if len(some) > 25:
                print(f"  And {len(some) - 25} more in {OUT}/guard/result.json")
            print()
    dump_unread(unread)
    print("I read what the server sends, before scripts run. I changed nothing.")
    sys.exit(1 if stop else 0)


def dump_unread(unread):
    if unread:
        print(f"COULDN'T READ {len(unread)}, so I say nothing about them")
        for k, why in unread[:8]:
            print(f"  {k}: {why}")
        print()


# ---------- keeping score ----------

def cmd_score(args):
    before, after = pages_or_exit(args.before)["pages"], pages_or_exit(args.after)["pages"]
    try:
        with open(args.changed, encoding="utf-8") as f:
            changed = {path_of(r[0].strip()) for r in rows_of(f.read()) if re.match(r"https?://|/", r[0].strip())}
    except OSError:
        sys.exit(f"I can't open {args.changed}. One line for each page you changed, the address first.")
    if not changed:
        sys.exit(f"No addresses in {args.changed}. Each line starts with one, like /blog/my-post")
    rest = [p for p in before if p not in changed]
    b0, a0 = sum(before[p]["clicks"] for p in rest), sum(after.get(p, {"clicks": 0})["clicks"] for p in rest)
    trend = a0 / b0 - 1 if b0 >= 100 else None
    rows = []
    for p in sorted(changed):
        b, a = before.get(p, {}).get("clicks", 0), after.get(p, {}).get("clicks", 0)
        move = a / b - 1 if b else None
        against = move - trend if move is not None and trend is not None else move
        if b < MIN_CLICKS:
            verdict = "TOO SMALL TO TELL"
        elif against <= -DROP:
            verdict = "PUT IT BACK"
        elif against >= DROP:
            verdict = "BETTER"
        else:
            verdict = "ABOUT THE SAME"
        rows.append({"page": p, "before": b, "after": a, "change": "" if move is None else f"{move:+.0%}", "verdict": verdict})
    save_csv("score.csv", rows)
    count = collections.Counter(r["verdict"] for r in rows)
    print("  ".join(f"{k} {count[k]}" for k in ("BETTER", "ABOUT THE SAME", "PUT IT BACK", "TOO SMALL TO TELL") if count[k]))
    print(f"\nThe {len(rest)} pages you didn't touch: " + (f"{trend:+.0%} clicks. That's what would have happened anyway, so it's taken off."
          if trend is not None else "too few clicks to compare with, so part of this may be the season."))
    for r in sorted(rows, key=lambda r: ("PUT IT BACK", "BETTER", "ABOUT THE SAME", "TOO SMALL TO TELL").index(r["verdict"])):
        print(f"  {r['verdict']:<18}{r['before']:>6} to {r['after']:<6} {r['change']:>6}  {r['page']}")
    print("\nBoth exports have to cover the same number of days. If Google ran an update in between, wait 28 more days before you put a page back.")


# ---------- files and the report ----------

def save(name, data):
    path = os.path.join(OUT, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)


def load(name, default=None):
    try:
        with open(os.path.join(OUT, name), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except ValueError as e:
        sys.exit(f"{OUT}/{name} is not valid JSON: {e}")


def save_csv(name, rows, fields=None):
    path = os.path.join(OUT, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fields or (list(rows[0]) if rows else ["page"]))
        w.writeheader()
        # A cell that starts with = or @ can run as a formula when the file is opened in a spreadsheet.
        w.writerows({k: "'" + v if isinstance(v, str) and v and v[0] in "=@+-" and not re.match(r"[+-]\d+%$", v) else v for k, v in r.items()} for r in rows)


def load_csv(name):
    try:
        with open(os.path.join(OUT, name), encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))
    except FileNotFoundError:
        return []


CSS = """
:root{--ink:#14161f;--dim:#14161f;--line:#e6e7ea;--bg:#edeef0;--card:#fff;--ok:#0b6b3f;--bad:#c3271b;--grey:#b9bdc4}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:400 16px/1.45 -apple-system,"SF Pro Text",Inter,system-ui,sans-serif}
main{max-width:1120px;margin:0 auto;padding:40px 20px}header{padding:8px 12px 24px}h1{font-size:44px;line-height:1.05;letter-spacing:-.03em;font-weight:600;margin:0 0 8px}
.dim{color:var(--dim)}p{margin:0}.grid{columns:2;column-gap:20px}@media(max-width:800px){.grid{columns:1}h1{font-size:34px}}
section{background:var(--card);padding:26px 28px;margin:0 0 20px;break-inside:avoid}h2{font-size:24px;letter-spacing:-.02em;font-weight:600;margin:0 0 2px}h2+p{color:var(--dim);margin-bottom:14px}
.row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 14px;border-top:1px solid var(--line);padding:11px 0;overflow-wrap:anywhere}.row small{grid-column:1/3;color:var(--dim);font-size:14px}.row b{font-weight:600}
.bar{display:grid;grid-template-columns:90px 1fr 34px;gap:12px;align-items:center;padding:6px 0}.bar i{display:block;height:18px;background:var(--ink);min-width:2px}.bar.g i{background:var(--grey)}.bar.r i{background:var(--bad)}.bar.r{color:var(--bad);font-weight:600}.bar span:last-child{text-align:right}
.ok{color:var(--ok);font-weight:600}.bad{color:var(--bad);font-weight:600}footer{color:var(--dim);font-size:14px;padding:8px 12px}a{color:inherit}
:root{color-scheme:light}body{background:#e6cfba linear-gradient(180deg,#344b9e 150px,#8f94bd 620px,#e6cfba 1100px) no-repeat;color:#14161f;padding:0 16px;font-family:"SF Pro Text",-apple-system,BlinkMacSystemFont,Inter,"Segoe UI",sans-serif;-webkit-font-smoothing:antialiased}
h1,h2,h3{font-family:"SF Pro Display",-apple-system,BlinkMacSystemFont,Inter,"Segoe UI",sans-serif}main{background:#fff;position:relative;max-width:1120px;margin:136px auto 64px;padding:48px 52px}a{color:#2b3ae6}
.bot{position:absolute;left:36px;top:-94px;width:104px;height:104px;transform:rotate(-4deg)}header{padding:0 0 28px}section{padding:26px 0 8px;border-top:1px solid #dfe2ee}.grid{column-gap:52px}.row{border-color:#e9ebf4}.bar i{background:#1fbdb4}.bar.g i{background:#a5dedb}footer{padding:12px 0 0}.row small{font-size:15px}
@media(max-width:600px){body{padding:0 10px}main{margin-top:108px;padding:30px 20px}.bot{left:16px;top:-75px;width:84px;height:84px}}
@media print{body{background:#fff}.bot{display:none}main{margin:0;padding:0}}
"""
BOT = '''<svg class=bot viewBox="0 0 18 18" aria-hidden=true><defs><linearGradient id=g x1=".2" x2=".75" y2="1"><stop stop-color="#7ceadf"/><stop offset=".52" stop-color="#1fbdb4"/><stop offset="1" stop-color="#0b8783"/></linearGradient></defs><g fill="url(#g)"><path d="M5.4 1.1h5.2l4.3 4.3v8.8a2.8 2.8 0 0 1-2.8 2.8H5.4a2.8 2.8 0 0 1-2.8-2.8V3.9a2.8 2.8 0 0 1 2.8-2.8Z"/><path d="M10.6 1.1v2.7c0 .9.7 1.6 1.6 1.6h2.7Z" fill="#075c59" opacity=".5"/><path d="M5.6 13.6h6.2" stroke="#075c59" stroke-width="1.15" stroke-linecap="round" opacity=".5"/></g><g fill="#15131c"><circle cx="6.2" cy="9.6" r="1.29"/><circle cx="11.2" cy="9.6" r="1.29"/></g></svg>'''


def cmd_report(args):
    e = lambda s: html.escape(str(s), quote=True)  # noqa: E731
    posts, rows, ideas, team = load("posts.json", {}), load_csv("sorted.csv"), load("ideas.json", []), load_csv("team.csv")
    almost, score = load_csv("almost.csv"), load_csv("score.csv")
    cards, notes = [], []

    def card(title, sub, body):
        cards.append(f"<section><h2>{e(title)}</h2><p>{e(sub)}</p>{body}</section>")

    def row(left, right="", small="", cls=""):
        return f"<div class=row><b>{e(left)}</b><span class='{cls}'>{e(right)}</span>" + (f"<small>{e(small)}</small>" if small else "") + "</div>"

    judged = [r for r in rows if r["label"] != "NOT A POST"]
    head = f"{sum(int(r['clicks']) > 0 for r in judged)} of {len(judged)} posts got a click" if judged else "Your content team"
    if judged:
        count = collections.Counter(r["label"] for r in judged)
        top = max(count.values())
        card("Your posts, sorted", "Clicks from Google, last 3 months", "".join(
            f"<div class='bar {'r' if k == 'RETIRE' else 'g' if k in ('NEW', 'LOOK') else ''}'><span>{k.capitalize()}</span><i style='width:{100 * count[k] / top:.0f}%'></i><span>{count[k]}</span></div>"
            for k in LABELS if count[k]))
    good = []
    for i in ideas:
        gate = tidy(str(i.get("only_we_have", "")))
        if not gate or not i.get("proof"):
            notes.append(f"idea \"{i.get('title', '?')}\" has no line for what only you have, or no proof of it. Left out.")
        elif not i.get("draft"):
            good.append(i)
    written = [i for i in ideas if i.get("draft") and i.get("only_we_have") and i.get("proof")]
    if written:
        card("Ready for you to read", "Then you press publish", "".join(
            f"<div class=row><b><a href='{e(i['draft'])}'>{e(i['title'])}</a></b><span></span><small>Only you have: {e(i['only_we_have'])}</small></div>" for i in written))
    if good:
        card("Write these next", "Each one has something only you know", "".join(
            row(i["title"], "", f"Only you have: {i['only_we_have']}") for i in good[:6]))
    if almost:
        card("They see you and don't click", "The easiest clicks to win", "".join(
            row(r["search"], f"{int(r['views']):,} views", f"{r['clicks']} click{'' if r['clicks'] == '1' else 's'}, place {r['place']}") for r in almost[:5]))
    checks = []
    cdir = os.path.join(OUT, "checks")
    for name in sorted(n for n in os.listdir(cdir) if n.endswith(".json")) if os.path.isdir(cdir) else []:
        c = load(os.path.join("checks", name))
        if c:
            checks.append(c)
    checks.sort(key=lambda c: c["date"])
    for c in [c for c in checks if not c["ready"]][-3:] + ([c for c in checks if c["ready"]][-1:] if not written else []):
        faults = [row(p["what"][:80], p["kind"].capitalize(), p["where"][:140], "bad") for p in c["problems"][:5]]
        faults += [row(a, "Ask", "Only you know this one", "bad") for a in c["asks"][:4]]
        n = len(c["problems"]) + len(c["asks"]) + len(c["copies"])
        card("Draft: " + (c["title"] or os.path.basename(c["draft"])), f"{'Passed the script' if c['ready'] else 'Waiting for your answer' if c.get('only_asks') else 'Not ready'}. {plural(c['numbers_backed'], 'number')} with a source", "".join(faults) or row("Read it, then press publish", "Your turn", "The script can't tell if a true number sits in a false sentence", "ok"))
        if n > len(faults) and faults:
            cards[-1] = cards[-1].replace("</section>", f"<p class=dim>And {n - len(faults)} more.</p></section>")
    for label, title, sub in (("FIX", "Fix, don't rewrite", "People still find these"), ("MERGE", "Two posts, one question", "Keep the stronger one, send the other to it"),
                              ("LOOK", "Look before you decide", "The numbers alone can't say"), ("RETIRE", "Ready to retire", "Your yes first. Nothing was removed")):
        some = [r for r in rows if r["label"] == label]
        if some:
            card(title, sub, "".join(row(r["page"], "", r["why"]) for r in some[:6]) + (f"<p class=dim>And {len(some) - 6} more in sorted.csv.</p>" if len(some) > 6 else ""))
    guard = load(os.path.join("guard", "result.json"))
    if guard:
        card("Before and after the edit", f"{guard['pages']} pages, {guard['compared'][0]} and {guard['compared'][1]}", "".join(row(k, what.capitalize().replace("google", "Google"), why, "bad") for k, what, why in guard["stop"][:6])
             + "".join(row(k, what.capitalize().replace("google", "Google"), why, "dim") for k, what, why in guard["look"][:4])
             or row("Nothing hidden, broken or copied", "", "", "ok"))
    stale = load_csv("stale.csv")
    if stale:
        card("Still says it the old way", "Change these when the new one starts", "".join(row(r["page"], f"{r['now']}" + (f" from {r['from']}" if r["from"] else ""), r["sentence"][:160], "bad" if r["sure"] == "likely" else "dim") for r in stale[:6]))
    batch = load_csv("batch.csv")
    if batch:
        card("The batch", f"{sum(b['verdict'] == 'READ IT' for b in batch)} of {len(batch)} got past the script", "".join(
            row(b["draft"], b["verdict"].capitalize(), b["why"][:160], "ok" if b["verdict"] == "READ IT" else "bad" if b["verdict"].startswith("REWRITE") else "dim") for b in batch))
    if score:
        card("What your edits did", "Next to the pages you left alone", "".join(
            row(r["page"], r["change"], r["verdict"].capitalize(), "ok" if r["verdict"] == "BETTER" else "bad" if r["verdict"] == "PUT IT BACK" else "dim") for r in score[:8]))
    old = [(p["page"], s) for p in posts.get("posts", []) for s in p.get("old", [])[:1]]
    if old:
        card("Old facts to check", "Still on your site today", "".join(row(p, "", s) for p, s in old[:5]))
    if team:
        today = datetime.date.today()
        body = ""
        for t in team:
            last = as_date(t.get("last_look", ""))
            late = not last or (today - datetime.date.fromisoformat(last)).days > 31
            owner = (t.get("owner") or "").strip()
            flag = "No owner" if not owner else "Nobody looked in a month" if late else owner
            body += row(t.get("agent", "?"), flag, f"{t.get('job', '')}. Runs {t.get('runs', '?')}", "bad" if not owner or late else "dim")
        card("Who looks after each job", "Every job needs a person with a name", body)
    files = [os.path.relpath(os.path.join(root, n), OUT).replace(os.sep, "/") for root, _, names in os.walk(OUT) for n in names
             if n in ("retire.md", "redirects.csv") or (n.endswith(".md") and re.search(r"(?:^|/)(?:fixes|ready)(?:/|$)", os.path.relpath(root, OUT).replace(os.sep, "/"))) or n.endswith("-notes.md")]
    if files:
        card("Open these", "Plans and texts, ready to read", "".join(f"<div class=row><a href='{e(f)}'>{e(f)}</a></div>" for f in sorted(files)))
    if not cards:
        sys.exit("Nothing to show yet. Start with: fix_my_blog.py read YOUR_BLOG")
    page = (f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>{e(head)}</title><style>{CSS}</style>"
            f"<main>{BOT}<header><h1>{e(head)}</h1><p class=dim>{e(posts.get('where', ''))}, {datetime.date.today():%d %B %Y}</p></header><div class=grid>{''.join(cards)}</div>"
            "<footer>Nothing was published, changed or removed. Made with fix-my-blog, free and open source by <a href='https://github.com/agentictray'>Traiano</a>.</footer></main></html>")
    path = os.path.join(OUT, "report.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    for n in notes:
        print("note: " + n, file=sys.stderr)
    print(f"{head}\nReport: {path}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("read")
    p.add_argument("where")
    p.add_argument("--base", default="/", help="where the files live on the site, like /blog")
    p.add_argument("--limit", type=int, default=100, help="most pages to read from a site")
    p = sub.add_parser("sort")
    p.add_argument("now", help="export of the last 3 months")
    p.add_argument("long", nargs="?", help="export of the last 16 months")
    p.add_argument("--today", help=argparse.SUPPRESS)
    p = sub.add_parser("ideas")
    p.add_argument("now")
    p.add_argument("--views", type=int, default=SEEN)
    p = sub.add_parser("check")
    p.add_argument("draft")
    p.add_argument("--facts")
    p = sub.add_parser("batch")
    p.add_argument("folder")
    p.add_argument("--facts")
    p.add_argument("--min-facts", type=int, default=FACTS)
    p = sub.add_parser("stale")
    p.add_argument("changes", help="csv: what,before,now,from")
    p.add_argument("where", nargs="?", help="the site or the folder with every page, pricing too")
    p.add_argument("--limit", type=int, default=100)
    p = sub.add_parser("guard")
    p.add_argument("when", choices=("before", "after"))
    p.add_argument("where", help="the site, a preview address, or the folder with the built pages")
    p.add_argument("--limit", type=int, default=100)
    p = sub.add_parser("score")
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("--changed", required=True)
    sub.add_parser("report")
    args = ap.parse_args(argv)
    globals()["cmd_" + args.cmd](args)


if __name__ == "__main__":
    main()
