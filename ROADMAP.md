# Aria continuation roadmap

Status: proposed implementation plan. No milestones below are implemented by this document.

## Product target

Make Aria a useful daily personal assistant: it understands an ongoing request,
performs work, remembers relevant preferences, and shows what actually happened.

The first complete workflow is shopping and research, based on the recent
Meditations request. Extend that working foundation into projects, recurring
checks, and personal integrations. Keep the existing interface and deploy small
releases with observable outcomes.

First target interaction:

> Find an English paperback of Meditations by Marcus Aurelius on Amazon. Compare
> the cheapest matching offers, save the result to my Books project, and check
> daily for a listed price below CHF 10.

This scenario joins the browser, tasks, project context, memory, scheduling, and
notifications. Success requires matching language and format, a real observed
price, working links, persistent state, and an actual scheduled check. Shipping
must remain clearly identified as unknown until observed.

## Verified starting point

- React frontend and FastAPI backend. This repository does not include a systemd unit.
- Saved conversations and streamed model responses through the xAI API (Grok, default `grok-4.7`).
- Real Playwright navigation/search, screenshots, cancellation, result selection,
  and comparisons of listed prices. Recent work preserves follow-up subjects and
  language/format constraints and distinguishes subscription teasers from purchase prices.
- SQLite stores conversations, memories, tasks, projects, browser sessions, and steps.
- Manual memories and text-file attachment context exist; dictation is wired to
  local transcription.

Material gaps confirmed in the code:

- `approve_task()` records completion without executing the task goal. The receipt and the home card say so.
- Home weather, order tracking, and news panels contain hardcoded example data and are labeled as examples in the UI.
- Project cards are hardcoded; project creation and management are unfinished.
- `extract_durable_memories()` now makes one short Grok call and stores at most
  three facts, skipping near-duplicate text. Retrieval still matches words from
  the message, which is weak for conversational recall.
- Home web search is a single query rewrite plus one DuckDuckGo page. It is not
  the multi-step shopping loop described below.
- Browser execution supports a narrow action set rather than a general sequence
  of actions with checks between steps.
- Recurring work, email/calendar connections, and real background notifications
  are absent.
- Uploaded binary documents/images do not reach the text model as usable content.
- Phone dictation needs an HTTPS origin and end-to-end verification on the device.

## 1. Make the current alpha trustworthy

Priority: first. Dependencies: existing browser engine and task tables.

Deliver:

1. Replace the fake execution receipt with a real task dispatcher. Initially,
   support `browser_action`; unsupported task types return a clear unavailable
   status and cannot become completed.
2. Task approval queues one real execution and returns its identifier. Repeated
   approval of the same task must attach to the existing run rather than launch
   duplicate work.
3. Link task executions to browser sessions and persist queued, running,
   completed, failed, cancelled, and interrupted outcomes. Completion requires
   the executor's observed result.
4. Connect task cards to execution progress, result evidence, and cancellation.
   A failed browser run produces a failed task card.
5. Label example home cards clearly or remove them from the normal dashboard
   until their sources are connected. Keep examples out of production task records.
6. Record useful operational information: model failures, execution duration,
   interruption, and source errors. Preserve the existing chats and memories
   through versioned database migrations.

Likely changes: `backend/main.py`, `backend/models.py`, `backend/database.py`, a
new `backend/task_runner.py`, and the frontend task/home components. Keep
`HandoffEngine` as the browser executor; the task runner owns task lifecycle.

Release check:

- Launch a real browser task from a card and obtain actual results.
- Browser failure, cancellation, server restart, and repeated approval cannot
  produce a false success or an unintended duplicate execution.
- Every normal home panel is either backed by a real source or explicitly an example.

## 2. Complete the browser workflow

Priority: second. Depends on milestone 1 for unified execution status.

Deliver:

1. Persist structured request state: subject, site, language, format, budget,
   ordering, and selected result. Corrections update that state explicitly.
2. Introduce a bounded observe → choose action → execute → verify loop. Actions
   use observed links and controls and validated inputs. The model chooses
   supported actions; the executor performs them.
3. Add opening selected results, applying relevant filters, inspecting product
   pages, and checking more than one results page. Record what each step achieved.
4. Compare matching offers using observed prices, currency, edition/format,
   availability, and shipping when present. Missing information remains unknown.
   Deduplicate repeated offers before ranking them.
5. Preserve useful browser state within a conversation. Recover from an ordinary
   page/navigation failure with a bounded retry or a clear alternate route.
6. Post the verified result back into the originating chat when work finishes,
   including the recommendation, links, and relevant limits. Do the same for
   failures so the user receives a usable explanation.
7. Provide immediate stop/cancel controls during planning and execution, including
   on the phone. An older plan cannot launch after a replacement request.

Likely changes: `browser_planner.py`, `handoff.py`, `search_results.py`, task
runner integration, chat events, and `HandoffSessionCard.tsx`.

Release check:

- “Find Meditations” → “English paperback only” → “find the cheapest version”
  → “open that one” stays on the correct subject and opens an observed link.
- Comparison results distinguish a Kindle offer, a paperback purchase, and a
  subscription trial. Currency and shipping differences remain visible.
- Failed extraction or unavailable information produces an honest outcome.
- A completed task produces a useful final chat answer without another user prompt.

## 3. Add real projects and useful memory

Priority: third. Depends on the execution/result records from milestones 1–2.

Deliver:

1. Implement project create, edit, archive, and list endpoints and replace the
   preset frontend cards with stored projects.
2. Associate chats, saved results, files, tasks, and relevant preferences with a
   project. Add “save this result to my project” using the observed result.
3. Make explicit “remember,” “change my preference,” and “forget” requests work
   consistently across chats.
4. Extract durable preferences and user-stated facts asynchronously. Store their
   source, scope, and confidence; avoid turning temporary requests, generated
   assistant claims, or website text into facts about the user.
5. Deduplicate memories, handle contradictions as updates, and propagate deletion
   to retrieval. Retrieve core preferences and project context even when a new
   request uses different wording.
6. Bound model context. Combine recent turns, structured task state, selected
   memories, and a conversation summary instead of continually growing transcripts.

Likely changes: memory extraction in `llm.py`, context construction in
`main.py`, project/memory endpoints, schema migrations, and the projects/settings UI.

Release check:

- An English-paperback preference influences a relevant new chat.
- A corrected preference replaces the previous value; a forgotten preference
  no longer appears in model context.
- Project-specific preferences remain scoped to their project.
- A saved product/result survives refresh and server restart with its source link.

## 4. Make price monitoring genuinely run in the background

Priority: fourth. Depends on real execution, saved subjects, and project context.

Deliver:

1. Add persisted schedules with frequency, timezone, next run, and last outcome.
2. Run a small worker using the existing database and service setup. Persist
   claims/run identifiers so overlapping ticks or restarts cannot duplicate work.
3. Reuse the existing browser workflow for each check. Evaluate thresholds against
   matching offers and comparable currencies, with the requested price basis.
4. Keep price history and notification history. Notify on a meaningful threshold
   crossing or change and suppress repeated alerts for the same observation.
5. Start with in-app notifications and persistent unread results. Add another
   delivery channel when the user selects it; Aria must identify which channels
   are available when promising an alert.
6. Let users inspect, edit, pause, resume, and cancel monitoring. Show the next
   check and last successful check. Recover missed schedules after downtime
   according to an explicit catch-up rule.

Release check:

- A scheduled check runs with the chat closed and without an open phone tab.
- Restarting the server preserves the monitor and its next execution.
- A controlled price change creates one notification; unchanged results create none.
- Cancellation prevents future checks. Timezone and daylight-saving transitions
  do not accidentally duplicate checks.

First complete workflow achieved after milestone 4: search → compare → save → monitor.

## 5. Connect one personal service at a time

Priority: fifth. Depends on the reliable task and scheduling foundation.

Default first integration: calendar, followed by email. Reorder this when the
user identifies a more valuable daily workflow. Provider selection and account
connection are dependencies; disconnected accounts cannot support a real briefing.

Deliver:

1. Add a connector interface with connection status, supported actions, and useful
   failure outcomes. Store account configuration on the server.
2. Connect calendar reading and produce a briefing with actual upcoming events,
   source timestamps, and links. Show when its data is stale or unavailable.
3. Connect email reading and drafting, with messages/drafts tied to their real
   source. Expand outgoing actions according to the user's authorization.
4. Use connected data to replace relevant home examples. Build reminders and
   briefings on the scheduler rather than pretending to execute them in chat.
5. Make calendar edits or outgoing messages concrete and reviewable when approval
   is needed. Read-only requests run directly; avoid repeated confirmation for
   already-authorized work.

Release check:

- A briefing reflects actual connected-account data.
- An unavailable account yields a source-specific failure, not fabricated events.
- A requested change or send is reflected by the external service and recorded
  with its actual result. Retrying cannot send or create an unintended duplicate.

## 6. Finish the phone and document experience

Priority: improve alongside each release; complete before calling Aria ready for daily use.

Deliver:

- HTTPS access for the phone, then real microphone/transcription tests in the
  user's browser. Useful recording, transcription, and error states.
- Real PDF/document extraction and image understanding through supported model
  inputs; indicate what content was processed.
- Clickable links and readable formatted answers, stable mobile scrolling, and
  clear task progress/results across reconnects.
- Actionable provider errors and measured latency. Keep the provider behind an
  adapter so model routing and a future replacement of the CLI transport do not
  require changing browser/task code.
- Routine backups and a recoverable deployment process. Authentication/account
  boundaries become explicit before serving anyone beyond the current owner.

Release check:

- From the phone: dictate a request, attach a document, run a browser task, stop
  it, reopen the app, and inspect the saved outcome.
- Slow responses and disconnected sources have clear visible states.
- Restoring a backup preserves conversations, preferences, projects, and schedules.

## Implementation order and validation

Build milestones 1 → 2 → 3 → 4, then connect the first personal service. Include
phone checks in every milestone rather than leaving mobile verification to the end.

Keep Python/FastAPI, React, SQLite, Playwright, and the current service setup.
Add infrastructure only when measured limits justify it. Route chat, planning,
and result selection independently so simple checks stay responsive.

Use the existing API/Chromium fixture tests as the baseline. Add checks for
outcomes that matter: actual execution, false completion, cancellation, restart,
duplicate runs, correct offer matching, memory updates/deletion, project scope,
scheduler behavior, and connector results. Use controlled fixtures for repeatable
checks plus a small live smoke test for each newly supported workflow.

Before each release: preserve data, run checks appropriate to the change, verify
the live workflow, deploy, and check service health. Do not introduce unrelated
features into an unfinished milestone.

Next implementation slice: milestone 1, starting with the fake completion path
and unsupported seeded briefing task. Wire one real browser task from its card
through execution and verified outcome before widening the action registry.
