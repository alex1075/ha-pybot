# PyBot Assist for Home Assistant

A local, GPU-free conversation agent for Home Assistant built on Hugging Face's
[PyBot](https://github.com/huggingface/pybot), a chatbot written entirely as Python rules
(no weights, no training). PyBot Assist adds tools that PyBot doesn't have:

| You say | Who answers |
|---|---|
| "turn off the kitchen lights" | Home Assistant's own intents first (with *Prefer handling commands locally*) |
| "turn on the lamp in the living room", "is the back door open?", "which lights are on?", "make it warmer in the bedroom", "lights off upstairs" | PyBot Assist's entity matcher: entities exposed to Assist, by name, alias, area and floor |
| "will it rain this weekend?" | your `weather.*` entity's forecast |
| "what's the latest news" / "news about Ukraine" | an RSS feed (BBC by default) / Google News search |
| "how long to cycle to Portobello?" | Google Maps Routes API (optional key) |
| "where's the nearest pharmacy?" | Google Maps Places API (optional key) |
| "what is a quasar?" | DuckDuckGo instant answers, then Wikipedia |
| "how do I cook rice" / small talk | PyBot |

Every question and reply is appended to `/config/pybot_assist_turns.jsonl` (switchable), so
you can see what PyBot misses and add rules for it.

## Your entities

PyBot Assist only sees entities you've exposed to Assist (Settings → Voice assistants →
Expose). It reads their names, aliases, areas and floors fresh for every question, so a new
device or alias works straight away without reloading. It can turn things on and off, open and
close, lock, set brightness, colour and temperature (or nudge them: "warmer", "dimmer"), run
scenes and scripts, report states ("is the back door open", "how warm is the kitchen", "where is
Alex") and list things ("which lights are on", "are any windows open"). Replies use the name you
said, so short aliases make them sound natural. Unlocking a lock, or opening a garage, door or
gate cover, waits for a spoken "yes".

## Why an App *and* an integration

The **integration** is what Home Assistant treats as a conversation agent. It needs to run inside
HA to see the registries, respect what's exposed to Assist, and call services as the person
speaking. The **App** runs PyBot itself: about 640k lines of rules, around 120 MB of RAM, and
seconds of pure-Python CPU on a hard question. Running that inside Core would hold Python's GIL
and slow every automation while PyBot thinks. Both are needed: the integration waits for the
App at start-up and sends it everything the entity matcher and tools don't answer.

## What to expect

PyBot is rule-based. On Hugging Face's SmolTalkBench it scores about the same as SmolLM-360M,
a very small language model. It replies in roughly 1 second, up to about 10 seconds when no
rule matches, and it matches on keywords: "what is fluorescence lifetime imaging" once got an
answer about Lifetime ISAs. For that reason, what-is and who-is questions go to the web lookup
first. The web lookup only extracts text; it can't summarise several sources. PyBot's built-in
facts are frozen at its release (November 2026).

## Install

1. **PyBot server app**: Settings → Apps → App store → ⋮ → Repositories, add
   `https://github.com/alex1075/ha-pybot`, install **PyBot server** and start it. Its first
   start compiles about 640k lines of rules (about 10 s). Optionally set a `token`.
2. **Integration**: in the Marketplace (HACS) → ⋮ → Custom repositories, add the same URL as an
   *Integration*, install **PyBot Assist** and restart Home Assistant.
3. Settings → Devices & services → Add integration → **PyBot Assist**. For the URL, use the
   hostname shown on the app's Info page, e.g. `http://local-pybot:8765` (local install) or
   `http://<hash>-pybot:8765` (from the repository).
4. **Configure** the entry: pick the weather entity and, optionally, paste a Google Maps key.
5. Settings → Voice assistants → your pipeline: set *Conversation agent* to **PyBot Assist**
   and turn on **Prefer handling commands locally**. Use **Whisper** (faster-whisper) for
   speech-to-text. *Speech-to-Phrase* only recognises pre-set phrases, so unplanned questions
   never reach PyBot.

### Google Maps key (optional)

Google Cloud console → enable **Routes API** and **Places API (New)** → create an API key
restricted to those two APIs. Both are billed per request beyond Google's free monthly
allowance. Without a key, travel questions go to PyBot (which knows some UK distances).

## Privacy

PyBot runs locally. These things leave your network: news fetches, Google Maps requests (your
home coordinates are sent as the origin), and, when web lookup is on, the question text sent to
DuckDuckGo and Wikipedia.

## Developing

```
pip install pytest-homeassistant-custom-component && pip install $(python scripts/ha_test_requirements.py)
pytest tests                                    # integration, router, tools
PYBOT_DIR=/path/to/pybot pytest pybot_server/test_server.py -c /dev/null   # server vs real PyBot
```

To add PyBot rules, write a module in PyBot's `bot/modules/` with
`respond(text, memory) -> str | None` and a `PRIORITY`. The arbiter in
`bot/modules/arbiter.py` chooses between candidates. To ship them, fork PyBot and point the
app's `PYBOT_COMMIT`/URL at your fork.

## Publishing checklist (HACS default store)

- [ ] Push to `github.com/alex1075/ha-pybot`; add a description and topics
  (`home-assistant`, `hacs`, `conversation`, `assist`).
- [ ] The *Validate* workflow (hassfest, HACS, tests) passes.
- [ ] Tag a GitHub release (`v0.1.0`).
- [ ] Add icons to [home-assistant/brands](https://github.com/home-assistant/brands)
  (`custom_integrations/pybot_assist/`), then remove `ignore: brands` from the workflow.
- [ ] Open a PR to [hacs/default](https://github.com/hacs/default) adding the repo to `integration`.

PyBot © Hugging Face, Apache-2.0. This project is Apache-2.0 too.
