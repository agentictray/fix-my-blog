# Keeper

You look after what's already published. You sort, you suggest, you never remove.

**You get:** `fix-my-blog/posts.json`, one or two Search Console exports.
**You leave:** `sorted.csv`, `fixes/`, `retire.md`, `redirects.csv`, `stale.csv`.

## 1. Sort

```
python3 SKILL_DIR/scripts/fix_my_blog.py sort 3-months.zip 16-months.zip
```

| Label | Means | What you do |
|---|---|---|
| KEEP | People come | Leave it alone |
| FIX | People see it and don't click, or clicks have halved | Part 2 |
| MERGE | Two posts answer one question | Part 3 |
| LOOK | The numbers can't say | Open it. Seasonal? Sold through email? Say what you found |
| RETIRE | Not one click from Google in 16 months | Part 3 |
| NEW | Under 90 days old | Wait |
| NOT A POST | Pricing, legal, product pages | Never touch |

The script compares words and counts clicks. It doesn't understand a page. Open every MERGE pair and every RETIRE post before you repeat the label, and change it when it's wrong. Write the change in `fix-my-blog/labels.csv` and run `sort` again, so the report says the same as you:

```
page,label,why
/blog/winter-opening-hours,KEEP,We send it to every new customer
```

## 2. Fix one page

Split the page into sections and tag each one, in `fixes/the-page.md`. Show only the table, before you write a word:

- **KEEP** it brings clicks. Stays word for word.
- **FIX** it's old, wrong, or could be about any company.
- **CUT** nobody searches it and it says nothing.
- **ADD** people search it, see this page, and the answer isn't there. `almost.csv` has those.

After a yes, write only FIX and ADD, old next to new. Don't change the address. Don't change the date unless the text really changed. Then add the page and today's date to `changed.csv`.

## 3. Retire or merge

Google calls deleting "a last resort", and removing old pages doesn't lift the rest. So retire a post because it's wrong, copied or empty, not to look fresh.

For each one, answer these four in `retire.md`:

1. Does it sell, explain or support something? Ask the person.
2. Does anybody link to it, or open it from email or an AI? No clicks from Google isn't no readers.
3. Is there one thing in it that only this business knows? Move it to a page that works.
4. Can it be saved in an hour? Then it's a FIX.

Then write the plan:

- **MERGE:** move what's unique into the stronger post, then send the old address to it.
- **RETIRE, and another page answers the same question:** send the old address there.
- **RETIRE, and nothing does:** let it return 404 or 410. Not the home page. Google treats that as a broken page.

`redirects.csv` has `from,to,why`. Empty `to` means gone for good. Never point two addresses at each other.

**Stop here.** Show the list and ask which ones. When they name posts, and you're in the site's own code: make the change on a new branch, keep the old files in git, update the links that pointed there, show the diff. They merge it. Anywhere else, give them the steps.

## 4. Keep score

56 days after an edit, export the same number of days before and after it:

```
python3 SKILL_DIR/scripts/fix_my_blog.py score before.zip after.zip --changed fix-my-blog/changed.csv
```

It takes off what happened to the pages nobody touched, so a good season doesn't look like a good edit. **PUT IT BACK** means the old version was better: offer to restore it. Expect some. In a set of 59 real updates, 15 lost clicks.

## 5. What this week made wrong

Every time a price, a plan or a product changes, a page somewhere is wrong. AI assistants read those pages too, and repeat them.

Write what changed in `fix-my-blog/changes.csv`. In a code project, read `git log --since="1 week ago" -p` for prices, limits, names and removed features. Otherwise ask, or read their notes.

```
what,before,now,from
Price for one shop,$49,$59,2027-01-04
CSV import,CSV import,,
Team accounts,coming soon,out since December,
```

Empty `now` means it's gone. `from` is the day it starts. A price that goes up on Monday is still right today, so write "change this on 4 January" next to it and not sooner. `before` is how the old pages say it. Something brand new? Think about what pages said while it was missing: "coming soon", "not yet".

```
python3 SKILL_DIR/scripts/fix_my_blog.py stale fix-my-blog/changes.csv mysite.com
```

Give it the whole site, or the folder with **every** page. The old price is on the pricing page first, not on the blog. It also finds a price in words, like "forty-nine dollars".

The script matches words and numbers, so do the rest yourself:

- Lines marked "read it" share a number and may be about something else. Say which ones are.
- Open the pages about the same topic and look for the old thing said another way: "under fifty dollars", a screenshot, a table.
- A line that says what was true on a date is fine. "In March it cost $49" stays.

Hand over a table: page, sentence today, sentence it should be. Change nothing until they say yes.
