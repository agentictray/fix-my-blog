# Before an AI touches the site

An AI can hide a page from Google with one word, and nobody sees it on the screen. So take a picture before, and compare after. The person's own agent, another tool or you: same check.

## 1. Before

```
python3 SKILL_DIR/scripts/fix_my_blog.py guard before mysite.com
```

It opens up to 100 pages: the home page, what it links to, then the sitemap. For each one it saves what Google gets: the answer code, the robots line, the canonical, the title, the description and the text.

It also lists pages that are hidden **today**. Some are meant to be: a login page, a thank you page. If a page that sells is on that list, tell the person first. That may be why nobody finds it.

## 2. Let the AI work

Tell it what to leave alone: robots.txt, noindex, canonicals and addresses, unless that's the job.

## 3. After

Compare before it goes live. A preview address works, and so does the folder with the finished pages:

```
python3 SKILL_DIR/scripts/fix_my_blog.py guard after my-preview.example.com
python3 SKILL_DIR/scripts/fix_my_blog.py guard after ./dist
```

The old site in one folder and the new one in another? `guard before ./old-site`, then `guard after ./new-site`. Don't compare a live site with a folder: the addresses may not match.

Once it's live, run `guard after mysite.com` again. The live site has settings a folder doesn't.

| It says | Means |
|---|---|
| HIDDEN FROM GOOGLE | noindex, or robots.txt keeps Google out |
| POINTS SOMEWHERE ELSE | The page tells Google another page is the real one, so Google can drop it |
| A COPY | More than two sentences are the same as on another page |
| TITLE LOST | It says "Blog" or "Home" or nothing now |
| GONE, BROKEN | It answered before and doesn't now |
| TITLE, DESCRIPTION, TEXT LOST, MOVED, SAME TITLE | Maybe what they asked for. Ask |
| HIDDEN ON THE PREVIEW | Normal on many previews. Check it live |
| COULDN'T READ | The site showed a page for robots. Say "not checked", never "fine" and never "broken" |

## 4. What you do with it

Under **DON'T PUBLISH THIS**: stop. Show the page and the line, and say what it does. Ask before you put it back, because a few of these are on purpose. Then run `after` again.

Every finding needs the page and the exact line you saw. You couldn't open something? Write "not checked".

## What it can't see

- What a script adds after the page opens. It reads what the server sends.
- Whether Google already dropped a page. Search Console says that, under Pages.
- If the new words are true. That's the Checker.
