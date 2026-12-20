# AI usage

## Tools
- Claude:first draft of the app in chat and, separately, a review conversation where I uploaded my code and requirements and asked it to check my work.

## How I used it
- I First draft of backend, frontend, tests and documents then using claude I edited and enhanced the app.
- Review: I used Claude to read my zip and run checks against the data. That found the issues below.

## Where the AI was wrong (and how I found out)
- **A claimed "verified" status that wasn't true.** The AI's summaries said the app was complete and scores verified, but review found: the dashboard source file was empty, stock was read as one row per part (431k units vs 1.03M), old receipts were added on top of stock, and already-built units were ignored. The screen also showed 6.87% (all months) instead of December.
- **Invented explanations.** A draft back-test explained the gap with causes the AI had never checked. I replaced them with figures I traced from the data.


## What I did myself vs AI
- Mine: Initial app drafting as a crude project
- AI: review, checks, extra workaround features

