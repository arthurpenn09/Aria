# Aria browser reasoning

Chat, planning, and result selection all go through the xAI API
(`https://api.x.ai/v1`) using the OpenAI Python client. The flagship model id
is `grok-4.7`.

- Chat uses `ARIA_MODEL` (default `grok-4.7`).
- Browser planning uses `ARIA_PLANNER_MODEL` (default `grok-4.7`).
- Result selection uses `ARIA_RESULT_MODEL` (default `grok-4.7`) for fast
  classification of larger result lists.

`XAI_API_KEY` is required for any live call. These calls return locally
validated structured output. Optional `ARIA_REASONING_EFFORT` (`low`, `medium`,
`high`, or `xhigh`) is forwarded when set. `XAI_TIMEOUT_SECONDS` defaults to 90.

`browser_planner.py` resolves requests against conversation history and the
latest browser receipts. Stop/navigation and explicit site opens remain instant.
Search plans persist as `handoff_sessions.command_data`; `init_db()` adds this
column to existing databases without replacing conversations.

The browser executes the resolved query, checks actual result relevance, and
compares observed prices within each currency. Amazon price searches request its
ascending-price sort. Claims are limited to the results inspected; shipping and
total cost are not verified. Model failures, no matching results, or missing
comparable prices do not produce a successful comparison.

Run offline API and intent checks from the project directory (the browser
execution tests need Playwright's Chromium as well):

    python -m unittest discover -s tests -v

The optional live-provider smoke script from the earlier local checkout is not
part of this repository. A fresh database also inserts clearly labeled example
rows (a briefing card, sample memories, and a fake completed browser session).
Those rows are fixtures, not observed results.

There is no checked-in systemd unit. If you run Aria as a user service, restart
that unit yourself after changing Python files.
