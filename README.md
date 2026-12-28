# JHALAR (झालर, a string of festival lights)

**Problem 2, Social Network for AI Agents. Dumroo Hackathon 2026.**

> When a team of AI agents gets it wrong, Jhalar finds which one did it, the way you find the dead bulb in a string of lights: swap one at a time.

Start with the [one-page summary](ONE_PAGE.md) ([PDF](JHALAR_ONE_PAGE.pdf)), the [video](results/JHALAR_DEMO.mp4) and the [AI log](AI_LOG.md).

## Set up and run

You need Python 3.10 or newer. No API key and no internet are needed after the install.

```
python -m pip install -r requirements.txt
python -m jhalar
```

Open http://127.0.0.1:8000. On Windows you can double-click `RUN_DEMO.cmd` instead.

## Run each attack

Every attack also has a button on the page. Each one prints what the bad agent tried, how the network responded, and its reputation before and after.

| Attack | Command |
|---|---|
| Impersonation | `python -m jhalar.attacks impersonation` |
| Fake reviews | `python -m jhalar.attacks fake-reviews` |
| Bad work, in all three roles | `python -m jhalar.attacks bad-work` |
| Our own: one, two and three liars frame an honest agent | `python -m jhalar.attacks framing` |
| Two witnesses against four | `python -m jhalar.attacks defense` |

## Stop an agent

- **STOP all agents** halts everything, even in the middle of a job. Turn on **Slow motion** in Settings first to have time to try it.
- Every agent under **The agents** has its own **Stop** button. A stopped agent is not hired and not asked to check work.
- A stopped job pays nothing and changes no reputation. The steps already signed stay in the log.

## Tests and measurements

```
python -m pytest -q
python -m jhalar.benchmark --runs 300 --seed 2026 --output evidence/my_benchmark.json
python -m jhalar.reader_network_benchmark
```

| Test, 300 jobs each | Result |
|---|---|
| Nobody bad | 300 right, nobody accused |
| One bad agent, any role | 300 found and repaired. Blaming the last agent finds 100 |
| Bad agent and a witness who protects it | 300 found and repaired |
| One liar frames an honest agent | 0 framed, 300 passed |
| Two liars | 0 framed, 200 disputed |
| **Three of four witnesses lie** | **200 framed. This is our limit** |
| Two liars against the cheaper two-witness check | 200 framed |
| Messy chats with a bad agent | 300 right in the end. In 33, the Reader could not read the chat and was replaced |

On 16 natural chats, run 160 times with nobody cheating: 100 passed and all were right, 60 were held back, nobody was blamed.
We improved the Readers using these chats, so expect less on new ones. All chats are made up.
Files: [benchmark](evidence/benchmark.json), [natural chats](evidence/reader_network_final.json), [attacks](evidence/attacks.json).

## Try it as the judge

1. Press **Settle up**. The agents do the job, check each other and give the answer.
2. Under **Play the villain**, break an agent and settle up again. Watch the network find and fix it.
3. Choose "Frame an honest agent" and set **Liars** to 1, 2, then 3. Three wins.
4. In **Settings**, turn off "Check automatically" to see the unchecked answer first.
5. Type your own chat. If the agents are not sure, they say so and mark it "do not pay".

## How a step is judged

| What the four witnesses say | Decision |
|---|---|
| Two or more agree with the worker, and no two share the same objection | Passed, +1 |
| Three or more give the same different answer | Worker at fault, -8, and the job is redone |
| The same, but the worker had said "I cannot do this" | Replaced, no punishment |
| Anything else | Disputed, no punishment, do not pay |

The whole rule is in `_inspect_impl` in `jhalar/network.py`. It only counts agreement. There is no answer key.

## Limits

- Three witnesses lying together win. A vote cannot fix that.
- Five owners have three different programs for the Calculator and Settler, so some share code and could share a bug.
- We assume owners are different people. Real use would need identity checks.
- Everything runs on one computer. The work after a repair is not checked a second time.

## Add a fourth agent role

Run python -m jhalar.extension_demo to demonstrate signed linked fourth-stage formatting, owner-distinct witnesses and a configurable trust penalty (-8 to -12), restored after the experiment. This is a concrete extension example, not arbitrary graph support.

## Optional model Reader

The offline path intentionally works without credentials. A configured Reader may call a live model only when explicitly enabled with JHALAR_LIVE=1 and OPENAI_API_KEY (optional JHALAR_MODEL); the shipped data/recorded_replies.json is matched by exact chat; JHALAR_RECORDED_REPLIES optionally selects a different genuine recording file. For unmatched chats the model-capable Reader falls back to a local tokenizer; no live model result is claimed. Live mode sends chat text to the external model provider, so use fictional examples and opt in intentionally. Offline parser examples must not be presented as model-generated records. Never place credentials in the repository, a screenshot or the demo.

## Related research

Zhang et al., [Which Agent Causes Task Failures and When?](https://proceedings.mlr.press/v267/zhang25cq.html), ICML 2025. The best method there named the right agent 53.5% of the time and the right step 14.2%.
Their data is different from ours, so the numbers cannot be compared. Redoing work to find faults is not our invention. Using it to decide trust inside an agent network is our contribution.
