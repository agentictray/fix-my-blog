# What we know, and how sure we are

Checked on 28 December 2026. Rules change, so date what you repeat, and say the limit together with the number.

## Google's own words
- [Spam policies](https://developers.google.com/search/docs/essentials/spam-policies) (updated 23 November 2026): many pages made to rank and not to help are spam, "no matter how" they were made. AI is allowed. AI pages without anything added are the first example.
- [Using generative AI content](https://developers.google.com/search/docs/fundamentals/using-gen-ai-content) (updated 1 December 2026): "It is critical to manually factcheck and review all AI-generated content" before publishing.
- [Core updates](https://developers.google.com/search/updates/core-updates) (updated 1 December 2026): "Deleting content is a last resort". Effects can take days or several months.
- [Helpful content](https://developers.google.com/search/docs/fundamentals/creating-helpful-content): adding lots of new pages or removing old ones to look fresh doesn't work. Neither does changing the date when the text didn't change.
- [404 pages](https://support.google.com/webmasters/answer/2445990): moved gets a redirect, gone for good gets a 404 or 410, and both of those count the same. Don't redirect to the home page.

## What happened to people who tried
- One small site published about 2,300 AI articles in 16 months, unread. Clicks from Google went from 695 to 69 a month. 147 of the 1,567 pages Google showed got a click. He now reads every post before it goes out. [His own story](https://dev.to/martinschenk/i-auto-published-2300-ai-articles-google-buried-90-of-my-traffic-424o). Limit: one site, and the cause is his reading.
- hoppa updated 59 old pages with Claude Code: 42 got more clicks, 15 lost some, 2 stayed flat, 56 days before against 56 after. [The article](https://searchengineland.com/scale-seo-content-updates-claude-code-483862). Limit: no pages were left alone to compare with. That's why `score` compares with yours.
- ClickUp says it went nine months without a list of the automations it had built, and that it's the one thing it would redo. [Its playbook](https://clickup.com/blog/ai-transformation-playbook-marketing-team/). Limit: it sells the tool. That's where `team.csv` comes from.
- Mastra split one agent with about 400 lines of instructions into small ones, and moved steps out of the AI and into code. [Its post](https://mastra.ai/blog/marketing-agents-we-built-at-mastra). Limit: it sells an agent framework. That's why this skill has five short pages and a script.

- A founder told Claude in writing not to hide pages from Google. It put noindex on every page of the app anyway, and pointed the canonicals at one page three times. [His log](https://searchengineland.com/claude-derail-seo-491298). Limit: one person's log. That's where `guard` comes from.
- A copy of a home page with a new title got 0 views in six months for the search it was made for. [The story](https://searchengineland.com/use-claude-for-seo-dont-let-claude-do-seo-485931). Limit: two pages.
- An agency's tools reported 2,910 pages broken on phones. They had been reading an "access denied" page. [Seer](https://www.seerinteractive.com/insights/technical-seo-mcp). That's why `guard` says COULDN'T READ.
- One founder published 127 AI pages from a template, got no clicks, and deleted 122. [His post](https://dev.to/watsonfoglift/we-shipped-127-programmatic-landing-pages-we-deleted-122-of-them-three-weeks-later-heres-what-i6b). Limit: one site, three weeks.

None of these companies made this skill, uses it or has anything to do with it.

## Our own lines, not Google's
90 days before a post is judged. 200 views before a page is worth fixing. Under 2% clicks. Half the usual pace counts as slipping. 10% behind the untouched pages means put it back. Under 20 clicks is too small to tell. 20 drafts in a batch, 5 facts in each, 90 days before the next batch. More than two shared sentences is a copy. They're sensible places to start, not findings. All are at the top of the script.

## What this can't see
- Search Console exports stop at 1,000 rows and leave out rare searches. The script says LOOK, not RETIRE, when that could matter.
- Visits from email, social, AI assistants and other sites. A post with no Google clicks can still have readers. For AI, look at your server log.
- If a true number sits in a false sentence. A person has to read it.
