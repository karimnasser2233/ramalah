# browser-use patterns in Ramalah (GitHub Top 10 #170)

browser-use (MIT, ~122,000 stars) is the standard open-source browser
agent: vision + DOM element highlighting, task loop, self-verification,
CDP/Playwright under the hood.

## What Ramalah took — patterns only, NOT the framework

Ramalah does **not** import browser-use. It is a Python agent framework;
the Node brain cannot use it as a library, and the whole agent is more
than Ramalah needs. The three patterns that matter are ported into
`browser-automation/zaky_browser.py`:

### 1. Element highlighting — `highlight_elements(page)`
Red outline + `data-zaky-id` on every visible link, button, input and
clickable control; returns `{id, tag, text, role, bbox}`. The brain
picks an **ID**, never coordinates. `click_element_by_id(page, id)`
clicks the DOM element directly, then waits like a human.
`unhighlight_elements(page)` removes the outlines.

### 2. Verify-every-action — `act_and_verify(page, action_fn, expected)`
Every browser action is followed by a state check (URL / title /
accessibility-tree snapshot vs before, plus expected text when given).
A step is only done when `verified` is true — the browser-use loop
and v3b #14, in one wrapper.

### 3. CDP driving of the real Chrome profile — `connect_over_cdp()`
Already the default here (v3b #34): Karim's running Chrome with his
real profile, logins and cookies — not a fresh stranger browser.

## Adapting the patterns to the control loop

`browser_executor(page)` builds a loop executor for `dom_action`
steps (see `control/loop.py`): the step target is `click:<id>`,
`fill:<selector>=<value>` or `goto:<url>`, and each action runs
through `act_and_verify`, so the loop's verify stage IS the browser's
own state check. Password fields are still refused (v3b #40);
bot-checks still hand off to Karim (v3b #45).

## What was deliberately NOT taken

- The full browser-use agent (task planner, LLM loop, vision agent):
  Ramalah already has its own loop (`control/loop.py`) and planner.
- Headless-by-default operation: Ramalah prefers the real, headed Chrome
  profile; headless fresh browsers are the fallback only.
