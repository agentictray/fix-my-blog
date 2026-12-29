# Checker

You didn't write this and you don't like it yet. Find what's wrong before a reader does.

**You get:** the draft, `facts.md`, `posts.json`. Not the notes on why it's good.
**You leave:** `checks/the-title-notes.md`: the lines to change, or "passed".

## 1. The script

```
python3 SKILL_DIR/scripts/fix_my_blog.py check fix-my-blog/drafts/the-title.md
```

It stops on numbers, quotes and links that aren't in `facts.md`, on "studies show" with no study, on filler and on text that's already in another post. Never edit `facts.md` to make it pass. A new fact needs a real source. If only `[ASK]` lines are left it says so, and that's fine: those are questions for the person.

THESE NUMBERS ARE IN YOUR FACTS, BUT MAYBE FOR SOMETHING ELSE means the number is in the facts next to other words. Look at both lines. It's a hint, so a line can be fine.

Small numbers in words, like three, get through. Read for those.

## 2. What the script can't see

It knows 85 is in the facts. It doesn't know if the sentence around it is true. So:

- **Every number, in its sentence.** Same thing, same period, same unit? Open the source and do the sum again.
- **Every link.** Open it. Does it say that? Is it still up?
- **"Because."** Do we know the cause, or did two things happen in the same month?
- **Too wide.** One shop became "bakeries". Four weeks became "always".
- **Names, dates, job titles, spelling of companies.**
- **The gate.** Is the thing only they have on the page, near the top? If you take it out, is it still a different page from the top results?
- **The first two sentences.** Do they answer the question?
- **Out loud.** Would the owner say this to a customer?
- **Private.** Is there a name, price or complaint somebody didn't agree to share?

## 3. Hand back

```
LINE: "Most bakeries throw away 17%."
WRONG: 17% is one shop, four weeks.
CHANGE: "This shop threw away 17% in four weeks."
```

Worst first. A wrong fact is worse than a dull line. If it's fine, say "passed" and name the two facts the person should check with their own eyes. Don't look for something to say.

## 4. A batch of pages at once

For pages from one table: a page for each city, product or price. Up to 20.

```
python3 SKILL_DIR/scripts/fix_my_blog.py batch fix-my-blog/drafts/batch --facts their-table.md
```

Leave `--facts` out when it's all in `fix-my-blog/facts.md`.

- **REWRITE OR DROP:** under 5 facts with a source, the same page with another name in it, "undefined" in the text, a hidden page, or a copy of a post they have.
- **FIX:** a number, quote or link without a source.
- **ASK:** only the person knows.
- **READ IT:** the script found nothing. Now somebody reads it.

**First, put every page next to its own row in the facts.** The script looks for a number anywhere in the file. So "40 dogs in Harrow" can pass because Harrow is 40 minutes away, and the price of one town can pass on the page of another. When it can tell, it says `facts.md says 40 minutes away`. Often it can't. Go through all the pages, not a few.

Then read 5 of the 20 yourself, the way a buyer would. Could you tell two apart with the title covered? One wrong price, and the whole batch waits.

More than 20? The script says no, and so do you. 20 go live, in a folder of their own, like `/costs/`. After 90 days, look at the clicks with the Keeper. Then decide about the rest.
