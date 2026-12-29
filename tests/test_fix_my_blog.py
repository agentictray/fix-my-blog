import contextlib
import csv
import functools
import http.server
import io
import os
import shutil
import sys
import tempfile
import threading
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "fix-my-blog", "scripts"))
import fix_my_blog as ac  # noqa: E402

NOW, LONG = (os.path.join(HERE, "demo-exports", n) for n in ("3-months.zip", "16-months.zip"))


class Case(unittest.TestCase):
    def setUp(self):
        self.old, self.dir = os.getcwd(), tempfile.mkdtemp()
        os.chdir(self.dir)

    def tearDown(self):
        os.chdir(self.old)
        shutil.rmtree(self.dir)

    def run_it(self, *args):
        out, code = io.StringIO(), 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                ac.main(list(args))
            except SystemExit as e:
                code = e.code
                if isinstance(code, str):
                    out.write(code)
        return code, out.getvalue()

    def put(self, name, text):
        os.makedirs(os.path.dirname(name) or ".", exist_ok=True)
        with open(name, "w", encoding="utf-8") as f:
            f.write(text)
        return name

    def labels(self, *exports):
        self.run_it("read", os.path.join(HERE, "demo-blog"))
        code, out = self.run_it("sort", *exports, "--today", "2026-12-28")
        self.assertEqual(code, 0, out)
        with open("fix-my-blog/sorted.csv", encoding="utf-8") as f:
            return {r["page"].rsplit("/")[-1]: r for r in csv.DictReader(f)}, out


class Sort(Case):
    def test_labels(self):
        rows, _ = self.labels(NOW, LONG)
        want = {"bakery-inventory-template": "KEEP", "croissant-cost": "FIX", "flour-order-calculator": "FIX", "bakery-waste": "MERGE",
                "hot-cross-bun-preorders": "LOOK", "bakery-trends-2024": "RETIRE", "oven-loading-order": "NEW", "pricing": "NOT A POST"}
        self.assertEqual({k: rows[k]["label"] for k in want}, want)
        self.assertEqual(rows["bakery-waste"]["into"], "/blog/reduce-bakery-waste")

    def test_what_a_reader_decided_wins(self):
        self.put("fix-my-blog/labels.csv", "page,label,why\n/blog/bakery-trends-2024,KEEP,We send it to every new customer\n")
        rows, _ = self.labels(NOW, LONG)
        self.assertEqual((rows["bakery-trends-2024"]["label"], rows["bakery-trends-2024"]["why"]), ("KEEP", "We send it to every new customer"))

    def test_never_retires_without_16_months(self):
        rows, out = self.labels(NOW)
        self.assertNotIn("RETIRE", {r["label"] for r in rows.values()})
        self.assertIn("16-month", out)

    def test_never_retires_when_the_export_is_cut(self):
        big = self.put("big.csv", "Top pages,Clicks,Impressions,CTR,Position\n" + "".join(
            f"https://crumbline.example/blog/{'croissant-cost' if i == 0 else i},5,50,10%,3\n" for i in range(1000)))
        rows, _ = self.labels(NOW, big)
        self.assertNotIn("RETIRE", {r["label"] for r in rows.values()})

    def test_never_retires_a_post_without_a_date(self):
        self.put("blog/blog/a.md", "# A post with no date\n\nSome words that are here to be read by nobody at all.")
        self.put("blog/blog/croissant-cost.md", "# Croissants\n\nOther words that are here and are about something else.")
        self.run_it("read", "blog")
        _, out = self.run_it("sort", NOW, LONG)
        self.assertNotIn("RETIRE  ", out)

    def test_wrong_folder_says_what_to_do(self):
        self.put("posts/hello.md", "# Hello\n\nThis post lives somewhere else on the site, not here.")
        self.run_it("read", "posts")
        code, out = self.run_it("sort", NOW)
        self.assertIn("--base", out)
        self.assertNotEqual(code, 0)

    def test_italian_export(self):
        f = self.put("it.csv", "Pagine principali;Clic;Impressioni;CTR;Posizione\nhttps://x.it/blog/uno;1.204;30.100;4%;5,4\n")
        self.assertEqual(ac.read_export(f)["pages"]["/blog/uno"], {"clicks": 1204, "views": 30100, "place": 5.4})

    def test_same_page_twice_is_added_up(self):
        f = self.put("x.csv", "Top pages,Clicks,Impressions,CTR,Position\nhttps://x.com/a,1,10,10%,2\nhttps://www.x.com/a/,3,30,10%,6\n")
        self.assertEqual(ac.read_export(f)["pages"]["/a"], {"clicks": 4, "views": 40, "place": 5.0})

    def test_compared_periods_are_refused(self):
        f = self.put("c.csv", "Top pages,a,b,c,d,e,f,g,h\nhttps://x.com/a,1,2,3,4,5,6,7,8\n")
        self.assertIn("one period", self.run_it("ideas", f)[1])

    def test_ideas(self):
        _, out = self.run_it("ideas", NOW)
        self.assertIn("croissant cost per piece", out)
        self.assertNotIn("bakery inventory template", out)   # place 2: already wins
        self.assertNotIn("bakery software", out)             # place 44: nobody saw it


class DoubledPath(Case):
    def test_base_used_twice(self):
        self.put("site/blog/one.md", "# One\n\n" + "Words about bread and butter for the shop. " * 10)
        self.run_it("read", "site", "--base", "/blog")
        self.put("now.csv", "Top pages,Clicks,Impressions,CTR,Position\nhttps://x.example/blog/one,5,100,5%,3\n")
        code, out = self.run_it("sort", "now.csv")
        self.assertIn("Run read again with --base /.", out)

    def test_words_after_and_belong_to_something_else(self):
        self.assertEqual(ac.next_words("1402 and threw away 90 loaves", 4), [])


class Check(Case):
    def check(self, draft, facts):
        self.put("fix-my-blog/facts.md", facts)
        return self.run_it("check", self.put("d.md", "# T\n\n" + draft))

    def test_backed_draft_passes(self):
        code, out = self.check("We paid $1,240 for 12 tools. It took 5-10 minutes.",
                               "- $1,240 for 12 tools (source: invoices.csv)\n- 5 to 10 minutes (source: Ana, 3 Dec)")
        self.assertEqual(code, 0, out)

    def test_units_are_not_mixed_up(self):
        facts = "- Started on 20 December with 35 shops (source: Ana, 3 Dec)"
        self.assertEqual(self.check("Waste is down 20%.", facts)[0], 1)
        self.assertEqual(self.check("It costs $35.", facts)[0], 1)
        self.assertEqual(self.check("It began on December 20 in 35 shops.", facts)[0], 0)
        self.assertEqual(self.check("We have 20 people.", facts)[0], 1)

    def test_second_half_of_a_range(self):
        self.assertIn("NUMBER: 10", self.check("It takes 5-10 minutes.", "- 5 minutes (source: a.csv)")[1])

    def test_same_number_written_another_way(self):
        self.assertEqual(self.check("22 million, 17 percent, 3K.", "- 22M, 17%, 3,000 (source: a.csv)")[0], 0)

    def test_fact_without_a_source_does_not_count(self):
        for s in ("", " (source: ?)", " (source: ChatGPT)"):
            self.assertEqual(self.check("We have 812 users.", "- 812 users" + s)[0], 1)

    def test_quotes_links_asks(self):
        facts = '- "I was baking for the shop I want" Lena (source: call)\n- docs (source: https://a.com/b)'
        self.assertEqual(self.check('“I was baking for the shop I want,” she says. See [this](https://a.com/b).', facts)[0], 0)
        out = self.check('"I was baking for a different shop," she says. See https://c.com. [ASK: who?]', facts)[1]
        for w in ("QUOTE", "LINK: https://c.com", "ASK"):
            self.assertIn(w, out)

    def test_description_is_checked_too(self):
        self.put("fix-my-blog/facts.md", "- one (source: a)")
        self.put("d.md", '---\ntitle: "A"\ndescription: "Save 40% today"\n---\nHello there.')
        self.assertIn("40%", self.run_it("check", "d.md")[1])

    def test_lists_and_headings_are_not_claims(self):
        self.assertEqual(self.check("3 mistakes we made:\n\n1. Too much\n2. Too early\n3. Too cold", "- x (source: a)")[0], 0)

    def test_copy_of_an_old_post(self):
        text = "Take the loaves you bake in a week and multiply by the flour in one loaf then add a day and a half"
        self.put("blog/old.md", "# Old\n\n" + text)
        self.run_it("read", "blog")
        self.assertIn("COPY: 94%", self.check(text, "- x (source: a)")[1])


    def test_words_that_look_like_months(self):
        facts = "- 61 croissants, started 3 May (source: a.csv)"
        self.assertEqual(self.check("61 may still be too few. 61 marched on.", facts)[0], 0)
        self.assertEqual(self.check("It began on May 3.", facts)[0], 0)
        self.assertEqual(self.check("It began on May 4.", facts)[0], 1)

    def test_numbers_in_words(self):
        facts = "- 90 thrown away, a third of all (source: a.csv)"
        self.assertEqual(self.check("Ninety thrown away. That is a third of it.", facts)[0], 0)
        for s in ("Eighty thrown away.", "Half of bakers quit.", "Sales doubled.", "Hundreds of bakers do it."):
            self.assertEqual(self.check(s, facts)[0], 1, s)

    def test_only_questions_left_is_its_own_answer(self):
        code, out = self.check("It costs [ASK: price].", "- x (source: a)")
        self.assertEqual(code, 2)
        self.assertIn("ONLY THE OWNER", out)

    def test_voice_notes_above_the_title(self):
        self.put("fix-my-blog/facts.md", "- x (source: a)")
        self.put("d.md", '<!-- voice: short -->\n---\ntitle: "A"\ndescription: "Save 40%"\n---\nHello.')
        out = self.run_it("check", "d.md")[1]
        self.assertIn("NOT READY: A", out)
        self.assertIn("40%", out)

    def test_versions_of_two_posts_do_not_overwrite_each_other(self):
        self.put("fix-my-blog/facts.md", "- x (source: a)")
        for n in ("one", "two"):
            self.run_it("check", self.put(f"fix-my-blog/ready/{n}/email.md", "Hello."))
        self.assertEqual(sorted(os.listdir("fix-my-blog/checks")), ["one-email.json", "two-email.json"])


class Batch(Case):
    FACTS = "- Austin 18 jobs, $310, 4 days, 2 crews, 91% (source: jobs.csv)\n- Dallas 25 jobs, $280, 3 days, 6 crews, 88% (source: jobs.csv)"

    def draft(self, name, text, front=""):
        self.put(f"d/{name}.md", f"---\ntitle: \"{name}\"\n{front}---\n{text}\n")

    def go(self):
        self.put("fix-my-blog/facts.md", self.FACTS)
        code, out = self.run_it("batch", "d")
        rows = {r["draft"][:-3]: r for r in ac.load_csv("batch.csv")}
        return code, out, rows

    def test_same_page_with_another_city(self):
        text = "Gutter repair in {0} takes {1} days with our {2} crews and costs {3} on average, from {4} jobs we did this year, {5} of them dry a month later. We bring the ladder, take the old gutter away and clean the drive before we leave."
        self.draft("Gutter repair in Austin", text.format("Austin", 4, 2, "$310", 18, "91%"))
        self.draft("Gutter repair in Dallas", text.format("Dallas", 3, 6, "$280", 25, "88%"))
        self.draft("Why Austin gutters rust first", "Limestone dust sits in the corner and holds water. In 18 Austin jobs, 91% had rust at the outlet and nowhere else. It took 2 crews 4 days and $310 to swap those corners for plastic ones.")
        code, _, rows = self.go()
        self.assertEqual(code, 1)
        self.assertIn("the same page as", rows["Gutter repair in Dallas"]["why"])
        self.assertIn("the same page as", rows["Gutter repair in Austin"]["why"])
        self.assertEqual(rows["Why Austin gutters rust first"]["verdict"], "READ IT")

    def test_broken_and_hidden_pages(self):
        good = "It took 18 jobs, $310, 4 days, 2 crews and 91% went fine. "
        self.draft("a", good + "Price in undefined.")
        self.draft("b", good + "Nothing wrong with the words here at all.", "noindex: true\n")
        self.draft("c", good + "Something else about roofs entirely, with slate.", "canonical: https://x.com/costs\n")
        self.draft("e", "Ladders are long and rain is wet, says everybody who has one.")
        _, _, rows = self.go()
        for name, word in (("a", "undefined"), ("b", "stay away"), ("c", "real page is"), ("e", "it needs 5")):
            self.assertIn(word, rows[name]["why"])

    def test_right_number_about_the_wrong_thing(self):
        self.draft("h", "We washed 40 dogs in Harrow. The van costs $20, comes on Tuesdays and Fridays and needs 7 minutes to park.")
        self.put("fix-my-blog/facts.md", "- Harrow: 4 dogs, $20, Tuesdays and Fridays, 40 minutes away, 7 minutes to park (source: log)")
        self.run_it("batch", "d")
        row = ac.load_csv("batch.csv")[0]
        self.assertEqual(row["verdict"], "FIX")
        self.assertIn("40 dogs harrow: facts.md says 40 minutes away", row["why"])

    def test_refuses_a_page_factory(self):
        for i in range(21):
            self.draft(f"p{i}", "x")
        self.put("fix-my-blog/facts.md", self.FACTS)
        code, out = self.run_it("batch", "d")
        self.assertIn("20 at a time", out)
        self.assertNotEqual(code, 0)


class Stale(Case):
    def test_finds_what_is_no_longer_true(self):
        self.put("site/pricing.md", "# Pricing\n\nOne shop pays $49 a month. Extra seats cost $9.")
        self.put("site/blog/a.md", "# A\n\nA lamp for $49 is a good lamp. You can use the CSV import on every plan. Our price for one shop is now $59 and was $49.")
        self.put("changes.csv", "what,before,now\nPrice for one shop,$49,$59\nCSV import,CSV import,\nTeams,,new\n")
        code, out = self.run_it("stale", "changes.csv", "site")
        self.assertEqual(code, 0, out)
        got = {(r["sentence"], r["sure"]) for r in ac.load_csv("stale.csv")}
        self.assertEqual(got, {("One shop pays $49 a month.", "likely"), ("A lamp for $49 is a good lamp.", "read it"),
                               ("You can use the CSV import on every plan.", "likely")})
        self.assertIn('"Teams" has nothing under before', out)

    def test_prices_in_words_questions_and_dates(self):
        self.put("site/faq.md", "# Questions\n\nHow much is a full groom? Sixty-five dollars, any size.\n\nDo you take cats? Not yet.")
        self.put("c.csv", "what,before,now,from\nFull groom,$65,$78,2099-01-04\nCats,Do you take cats? Not yet,Yes\ncats,not yet,yes\n")
        self.assertEqual(self.run_it("stale", "c.csv", "site")[0], 0)
        got = [(r["what"], r["sentence"], r["from"], r["sure"]) for r in ac.load_csv("stale.csv")]
        self.assertEqual(got, [("Full groom", "How much is a full groom? Sixty-five dollars, any size.", "2099-01-04", "likely"),
                               ("Cats", "Do you take cats? Not yet", "", "likely"), ("cats", "Do you take cats? Not yet.", "", "likely")])

    def test_needs_the_right_first_line(self):
        self.put("site/a.md", "# A\n\nText")
        self.run_it("read", "site")
        self.assertIn("what,before,now", self.run_it("stale", self.put("c.csv", "a,b\n1,2\n"))[1])


class Guard(Case):
    """A small site on this computer. Each test changes it the way an AI did in real life."""

    def setUp(self):
        super().setUp()
        self.answers, self.heads, self.robots = {}, {}, "User-agent: *\nAllow: /\n"
        for n, about in (("", "home"), ("Pricing", "price"), ("jazz", "music"), ("theater", "stage")):
            self.page(n, about)
        case = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path == "/robots.txt":
                    code, body, kind = 200, case.robots, "text/plain"
                elif self.path == "/sitemap.xml":
                    code, kind = 200, "application/xml"
                    body = "<urlset>" + "".join(f"<url><loc>https://live.example/{n}</loc></url>" for n in case.answers) + "</urlset>"
                else:
                    code, body = case.answers.get(self.path[1:], (404, "<html><title>Not found</title>Nope</html>"))
                    kind = "text/html"
                self.send_response(code)
                self.send_header("Content-Type", kind)
                for k, v in case.heads.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body.encode())
        self.srvs = []
        self.make = lambda: self.srvs.append(http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)) or threading.Thread(target=self.srvs[-1].serve_forever, daemon=True).start()
        self.make()
        self.addCleanup(lambda: [(s.shutdown(), s.server_close()) for s in self.srvs])
        self.assertEqual(self.guard("before")[0], 0)

    def page(self, name, about, head="", canonical=None, text=None, code=200):
        text = text or "".join(f"<p>This {about} line number {w} says something about {about} only.</p>" for w in "one two three four five six seven eight nine ten".split())
        canonical = f"https://live.example/{name}" if canonical is None else canonical
        self.answers[name] = (code, f"<html><head><title>{about} page</title><meta name='description' content='About {about}'><link rel='canonical' href='{canonical}'>{head}</head><body><main><h1>{about}</h1>{text}</main></body></html>")

    def guard(self, when, server=0):
        code, out = self.run_it("guard", when, f"127.0.0.1:{self.srvs[server].server_port}")
        return code, out

    def found(self, server=0):
        code, out = self.guard("after", server)
        r = ac.load("guard/result.json")
        return code, {(k, w) for k, w, _ in r["stop"]}, {(k, w) for k, w, _ in r["look"]}, out

    def test_nothing_changed(self):
        self.assertEqual(self.found()[:3], (0, set(), set()))

    def test_noindex_canonical_and_copy(self):
        self.page("jazz", "music", head="<meta name='robots' content='noindex, follow'>")
        self.page("theater", "stage", canonical="https://live.example/Pricing")
        self.answers["new"] = (200, self.answers["Pricing"][1].replace("/Pricing", "/new"))
        code, stop, look, _ = self.found()
        self.assertEqual(code, 1)
        self.assertEqual(stop, {("/jazz", "HIDDEN FROM GOOGLE"), ("/theater", "POINTS SOMEWHERE ELSE"), ("/new", "A COPY")})
        self.assertIn(("/new", "SAME TITLE"), look)

    def test_robots_txt_and_header(self):
        self.robots = "User-agent: *\nDisallow: /jazz\n"
        self.assertEqual(self.found()[1], {("/jazz", "HIDDEN FROM GOOGLE")})
        self.robots, self.heads = "", {"X-Robots-Tag": "noindex"}
        self.assertEqual(len(self.found()[1]), 4)

    def test_noindex_header_on_a_preview_is_not_an_alarm(self):
        self.make()
        self.heads = {"X-Robots-Tag": "noindex"}
        code, stop, look, out = self.found(server=1)
        self.assertEqual((code, stop), (0, set()), out)
        self.assertIn(("/jazz", "HIDDEN ON THE PREVIEW"), look)

    def test_a_title_that_says_nothing_now(self):
        self.answers["jazz"] = (200, self.answers["jazz"][1].replace("<title>music page", "<title>Blog | Live"))
        self.assertEqual(self.found()[1], {("/jazz", "TITLE LOST")})

    def test_gone_broken_and_emptied(self):
        del self.answers["jazz"]
        self.page("theater", "stage", code=500)
        self.page("Pricing", "price", text="<div id=app></div>")
        _, stop, look, _ = self.found()
        self.assertEqual(stop, {("/jazz", "GONE"), ("/theater", "BROKEN")})
        self.assertIn(("/pricing", "TEXT LOST"), look)

    def test_a_robot_wall_is_not_a_result(self):
        self.answers["jazz"] = (403, "<html><title>Access denied</title></html>")
        self.answers["theater"] = (200, "<html><title>Just a moment...</title>Verify you are human</html>")
        code, stop, look, out = self.found()
        self.assertEqual((code, stop, look), (0, set(), set()))
        self.assertIn("COULDN'T READ 2", out)

    def test_folder_with_built_pages(self):
        self.put("dist/index.html", self.answers[""][1])
        self.put("dist/jazz/index.html", self.answers["jazz"][1])
        self.run_it("guard", "before", "dist")
        self.put("dist/jazz/index.html", self.answers["jazz"][1].replace("<head>", "<head><meta name=googlebot content=noindex>"))
        code, out = self.run_it("guard", "after", "dist")
        self.assertEqual(code, 1)
        self.assertIn("HIDDEN FROM GOOGLE  /jazz", out)

    def test_after_without_before(self):
        shutil.rmtree("fix-my-blog")
        self.assertIn("nothing to compare", self.run_it("guard", "after", "dist")[1])


class RobotsTxt(unittest.TestCase):
    def test_like_google(self):
        r = ac.Robots("User-agent: *\nDisallow: /\n\nUser-agent: Googlebot\nUser-agent: Bingbot\nDisallow: /a\nAllow: /a/b\nDisallow: /*.pdf$\n")
        self.assertFalse(r.allows("other", "https://x.com/z"))
        self.assertTrue(r.allows("Googlebot", "https://x.com/z"))
        self.assertFalse(r.allows("googlebot", "https://x.com/a/c"))
        self.assertTrue(r.allows("Bingbot", "https://x.com/a/b/c"))
        self.assertFalse(r.allows("Googlebot", "https://x.com/f.pdf"))
        self.assertTrue(r.allows("Googlebot", "https://x.com/f.pdf?x=1"))
        self.assertTrue(ac.Robots("").allows("Googlebot", "/"))


class Score(Case):
    def test_takes_off_what_happened_anyway(self):
        head = "Top pages,Clicks,Impressions,CTR,Position\n"
        def table(d):
            return head + "".join(f"https://x.com/{k},{v},1000,1%,5\n" for k, v in d.items())
        b = self.put("b.csv", table({"up": 100, "flat": 100, "down": 100, "tiny": 5, "rest": 1000}))
        a = self.put("a.csv", table({"up": 150, "flat": 120, "down": 105, "tiny": 50, "rest": 1200}))
        c = self.put("c.csv", "page,date\n/up,1\n/flat,1\n/down,1\n/tiny,1\n")
        code, out = self.run_it("score", b, a, "--changed", c)
        self.assertEqual(code, 0, out)
        with open("fix-my-blog/score.csv") as f:
            got = {r["page"]: r["verdict"] for r in csv.DictReader(f)}
        self.assertEqual(got, {"/up": "BETTER", "/flat": "ABOUT THE SAME", "/down": "PUT IT BACK", "/tiny": "TOO SMALL TO TELL"})


class Read(Case):
    def test_site_reads_only_posts_and_obeys_robots(self):
        art = "<html><head><title>x</title></head><body><nav>Menu words</nav><article><h1>{0}</h1><time datetime='2025-01-02'>x</time><p>" + "word {0} text here. " * 40 + "</p></article></body></html>"
        for n in ("one", "two", "secret"):
            self.put(f"s/blog/{n}.html", art.format(n))
        self.put("s/pricing.html", art.format("price"))
        handler = type("H", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(handler, directory="s"))
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        self.put("s/robots.txt", f"User-agent: *\nDisallow: /blog/secret\nSitemap: {base}/sitemap.xml")
        self.put("s/sitemap.xml", "<urlset>" + "".join(f"<url><loc>{base}/{p}</loc></url>" for p in ("blog/one.html", "blog/two.html", "blog/secret.html", "pricing.html", "blog/gone.html")) + "</urlset>")
        code, out = self.run_it("read", base)
        posts = ac.load("posts.json")["posts"]
        self.assertEqual({p["page"] for p in posts}, {"/blog/one", "/blog/two"}, out)
        self.assertEqual(posts[0]["date"], "2025-01-02")
        self.assertNotIn("Menu", posts[0]["text"])
        self.assertIn("1 pages did not open", out)

    def test_jekyll_and_front_matter(self):
        self.put("p/2025-03-04-hello.md", "Some text here")
        self.put("p/b.mdx", "---\ntitle: B\npubDate: Mar 5, 2025\nslug: bee\n---\nText")
        self.run_it("read", "p", "--base", "/blog")
        got = {p["page"]: p["date"] for p in ac.load("posts.json")["posts"]}
        self.assertEqual(got, {"/blog/hello": "2025-03-04", "/blog/bee": "2025-03-05"})


class Report(Case):
    def test_idea_without_a_gate_is_left_out_and_text_is_escaped(self):
        self.put("fix-my-blog/ideas.json", '[{"title":"<script>x</script>","only_we_have":"our log","proof":"a.csv"},{"title":"The ultimate guide","only_we_have":"","proof":""}]')
        self.put("fix-my-blog/team.csv", "agent,job,owner,runs,saves,last_look\nBot,Emails,,weekly,,2020-01-01\n")
        self.put("fix-my-blog/checks/note.md", "not json")
        code, out = self.run_it("report")
        self.assertEqual(code, 0, out)
        with open("fix-my-blog/report.html", encoding="utf-8") as f:
            page = f.read()
        self.assertNotIn("<script>", page)
        self.assertNotIn("ultimate guide", page)
        self.assertIn("No owner", page)

    def test_csv_cells_cannot_run_as_formulas(self):
        ac.save_csv("x.csv", [{"page": "=HYPERLINK(1)", "change": "+50%", "into": ""}])
        with open("fix-my-blog/x.csv") as f:
            self.assertEqual(f.read().splitlines()[1], "'=HYPERLINK(1),+50%,")

    def test_your_posts_are_never_touched(self):
        shutil.copytree(os.path.join(HERE, "demo-blog"), "blog")
        def snap():
            got = {}
            for r, _, ns in os.walk("blog"):
                for n in ns:
                    with open(os.path.join(r, n), "rb") as f:
                        got[os.path.join(r, n)] = f.read()
            return got
        before = snap()
        self.run_it("read", "blog")
        self.run_it("sort", NOW, LONG)
        self.run_it("report")
        self.assertEqual(before, snap())


if __name__ == "__main__":
    unittest.main()
