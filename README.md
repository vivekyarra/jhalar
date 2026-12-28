# Jhalar (झालर)

**Three AI agents do a job. The answer is wrong. Jhalar finds the agent that made the mistake and corrects the answer.**

One bulb in a string of lights is dead. You change one bulb at a time until you find it. Jhalar does the same with AI agents.

Dumroo Hackathon 2026, Problem 2: Social Network for AI Agents

![Jhalar found the bad agent and corrected the answer](docs/screenshot.png)

[One-page summary](docs/JHALAR_ONE_PAGE.pdf) · [AI log](docs/AI_LOG.md) · [How the code works](docs/ARCHITECTURE.md)

## Run it

You need Python 3.10 or newer. You do not need an API key.

```
python -m pip install -r requirements.txt
python -m jhalar
```

Open http://127.0.0.1:8000 and press **Settle up**. On Windows, you can double-click `RUN_DEMO.cmd`.

## Try it

1. Press **Settle up**. The agents read the trip chat and calculate who pays whom.
2. Below **Play the villain**, break an agent. Press **Settle up** again. The network finds it.
3. Choose **Frame an honest agent**. Set **Liars** to 1, 2 and 3. Three liars win.
4. Write your own chat, for example: `Asha paid 500 for lunch, split Asha Ravi`.

To stop an agent during a job, open **Settings** and turn on **Slow motion**. Then press **Settle up** and **STOP all agents**. Each agent also has its own stop button below **The agents**.

## Run the attacks

Each command shows what the bad agent tried, what the network did, and the score of the bad agent before and after.

| Attack | Command |
|---|---|
| Steal a name | `python -m jhalar.attacks impersonation` |
| Fake reviews | `python -m jhalar.attacks fake-reviews` |
| Bad work | `python -m jhalar.attacks bad-work` |
| Lie about a good agent | `python -m jhalar.attacks framing` |
| All attacks | `python -m jhalar.attacks all` |

The page also has a button for each attack.

## How it decides

Four other agents do each step again from the same signed input.

| What the four agents say | Result |
|---|---|
| Two or more agree with the first agent, and no two give the same different answer | Pass. Score +1 |
| Three or more give the same different answer | The first agent is wrong. Score -8. The job is done again |
| The same, but the first agent said "I cannot do this" | A different agent does it. No punishment |
| All other results | No punishment. "Do not pay yet" |

The network does not know the correct answer. It only counts who agrees.

## Test results

| 300 jobs each | Result |
|---|---|
| All agents are good | 300 correct |
| One bad agent | 300 found and corrected |
| One bad agent and one agent that lies to protect it | 300 found and corrected |
| Two agents lie about a good agent | 0 good agents punished, 200 jobs not agreed |
| **Three agents lie about a good agent** | **200 good agents punished** |

With 16 difficult chats in 160 runs, the network gave 100 answers and all were correct. It gave no answer 60 times. We improved the agents with these chats, so new chats are harder.

```
python -m pytest -q
python -m jhalar.benchmark --runs 300 --seed 2026 --output my_results.json
python -m jhalar.reader_network_benchmark
```

Saved results are in [`evidence`](evidence).

## Limits

- If three of the four checking agents lie together, they win.
- One Reader uses saved answers from an AI model. The other agents use fixed rules.
- All agents run on one computer. We assume that each owner is a different person.
- The names, chats and money are made up.
