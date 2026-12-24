---
name: verified-delivery-workflow
description: Deliver a tool or conversion with evidence instead of claims. Covers verifying user-supplied identifiers against a primary source, running real inputs end to end, independent read-back of outputs, read-only sub-agent review with every finding triaged, and turning a user's objection into a product check. Use for long engineering tasks, overnight or autonomous runs, review triage, or when a user says "check it", "don't assume", or "sanity check".
---

# verified-delivery-workflow

## Context & Purpose

Use on tasks where a wrong answer is expensive and the user may not see intermediate steps: build and run a pipeline, convert real files, review a codebase, or work autonomously. The method turns each claim into something that was observed.

Rules that always apply:
- A user-supplied identifier (ASIN, ISBN, version, URL, path) is a claim until checked at its primary source.
- A completion claim needs output from the operation that produces the requested result.
- If an earlier answer overstated what shipped, say so explicitly in the next report.

## Step-by-Step Workflow

1. Read the code and docs before acting. Read every file the task touches; run `ls` and `wc -l` first.
2. State what is unverified at the start, and the first action you cannot take (no device, blocked site, no credentials) and what that prevents.
3. Ask a direct question only when work is blocked, with your recommendation. Otherwise proceed and record the assumption.
4. Stage the real input where the tool can see it. Do not alter the user's original.
5. Start long commands in the background with output to a log file (`cmd > /tmp/x.log 2>&1`). Keep each command short. Put loops, parsing and multi-step logic in a script under `scratch/`. Change files with edit tools, not shell redirection.
6. Run the real input end to end. Read the tool's own summary, then verify the output with a second, independent reader (a different code path than the one that wrote it).
7. Launch a read-only sub-agent for independent review while long jobs run. Its prompt must require: no edits, every finding with `file:line`, severity and minimal fix, and a first section listing what it could not verify.
8. Triage every finding in the same turn into one outcome: fixed (with the evidence), resolved by evidence, asked (direct question with recommendation), or waits (stated reason). Record all of them in a ledger file (`scratch/OWED.md`) so a context summary cannot drop them. Keep sub-agent findings verbatim in `scratch/` reports.
9. Fix with the smallest change. Rebuild, rerun the real input, re-verify.
10. When the user objects ("this ASIN was wrong"), add the check to the product and to its build-time test, then prove it on the failing case and on a passing case.
11. Report: what changed, evidence for each claim, what remains unverified, open decisions with a recommendation, and every file or side effect you created.

## Decision Points & Branching Logic

- **A claim has a primary source reachable by script:** fetch it (product page, API, registry). Compare several fields, not one. Treat a block, captcha or timeout as unknown, never as a pass.
- **The primary source is unreachable:** say so, give the exact link for a manual check, and do not guess a replacement value.
- **A suggested value is found (e.g. the correct ID):** show it with its source and ask. Do not adopt it silently.
- **A sub-agent reports a gap it could not verify:** treat it as an open problem. Verify it yourself or list it as unverified.
- **A build or test fails:** read the lines above the error, fix the cause, rebuild. Do not weaken the test.
- **A fix needs a product decision** (pinning, defaults, data matching rules): ask with a recommendation.
- **An action is destructive or outside the request** (deleting, copying into user folders): do it only for files you generated, mention it, or ask first.
- **Context is summarized:** keep all sub-agent problems, the ledger, and open questions in the summary.

## Quality Criteria & Completion Checks

- Every claim in the report maps to a command output you saw this session.
- The independent read-back matched the request (identifiers, title, authors, cover/size, type).
- Every sub-agent finding has an outcome and appears in the ledger.
- A negative case was run for each new check (a wrong identifier must fail or warn).
- The build-time test covers the new behavior and does not need the network.
- The report names unverified items, side effects, and open decisions. No closing summary beyond that.
