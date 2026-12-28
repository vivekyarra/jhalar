# AI log

## What AI was used for

| Tool | Work |
|---|---|
| Claude | Read the brief, scanned other entries, suggested ideas, built the first prototype, reviewed and fixed the final build |
| ChatGPT-based coding workers | Built the network, agents, signatures, screen, tests and measurements |
| ChatGPT model | Read 16 made-up chats. Its real replies are saved in `data/recorded_replies.json` and used without an internet connection |

Claude suggested the idea. The project owner chose it, and chose to drop the earlier project.

## What AI got wrong

1. **It said "submission-ready" when required parts were missing.** A review against the brief found no way to stop an agent. The only "stop" button skipped an animation. The attack reports did not say what happened to the attacker's reputation.
2. **It passed a wrong answer.** All three rule-based Readers ignored "Ravi gave Asha 300", so they agreed with each other and the wrong total got a green light.
3. **Its first natural-language test crashed** on 6 of 48 runs. Agents now say "I cannot read this" and the job is marked disputed.
4. **Its red-team pass found its own bugs:** trust could be added twice if a check was interrupted, and a failed repair could be reported as corrected.
5. **The first prototype looked perfect:** 3,000 of 3,000 faults found. It had not tried liars framing an honest agent. When we tried, two liars succeeded every time.

6. **A second version quietly added a trusted checker.** It scored 160 of 160 on known chats because its checker worked out the right answer and approved every result. That broke our main idea.
7. **Our merged version first blamed correct Readers in 6 of 160 runs.** Three simple Readers all ignored "actually, ignore that payment" and outvoted the one that understood.

## What we changed

- Stop and resume for one agent or all, even in the middle of a job. Every attack reports the bad agent's reputation before and after.
- Four witnesses instead of two, and three must agree to accuse. Two liars can no longer frame anyone. A bad agent with an accomplice is now caught.
- Kept the second version's reader as one ordinary agent with one vote. Removed its checker.
- Simple Readers now refuse a chat where someone changes an earlier payment, or a money line they cannot understand.
- Repeating the same job earns nothing. An honest "I cannot read this" is replaced, not punished.
- One-click automatic mode, and "do not pay" on every unconfirmed answer.

| 16 natural chats, 160 runs, nobody cheating | First version | Now |
|---|---:|---:|
| Passed and right | 100 | 100 |
| Wrong but passed | 10 | 0 |
| Correct Readers blamed | 2 | 0 |
| Held back | 48 | 60 |

We used these chats to improve the Readers, so the new numbers are not a fair test of unseen chats.

## What we rejected

- **The checker that knows the answer.** If it is always right, the agents are not needed.
- **An earlier project.** We built and tested a trading system first. Its main idea failed two tests on data it had never seen, so we stopped.
- **Guarantors, stakes and planted checks.** Other entries already do these well.
- **Hiding the framing attack.** It has its own button, and the page says when the network was fooled.

## Sources

Zhang et al., "Which Agent Causes Task Failures and When?", ICML 2025: https://proceedings.mlr.press/v267/zhang25cq.html
