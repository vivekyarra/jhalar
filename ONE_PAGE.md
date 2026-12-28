# JHALAR (झालर, a string of festival lights)

**When a team of AI agents gets it wrong, Jhalar finds which one did it, the way you find the dead bulb in a string of lights: swap one at a time.**

**Problem.** People are starting to chain agents from different owners. When the answer is wrong, it is hard to say who caused it. In an ICML 2025 study, the best method named the right agent 53.5% of the time and the right step 14.2%. Many networks avoid this with one trusted checker that knows the answer. Real jobs have no answer key, and the checker could be the bad one.

## Design

- **The job:** a made-up trip chat becomes "who pays whom". A Reader lists payments, a Calculator works out balances, a Settler writes the fewest transfers.
- **Finding partners:** the network has 15 agents and 5 owners. Each next agent is chosen by skill, permission, a different owner and reputation, with the reason shown.
- **The swap test:** every agent signs what it received and what it handed over. The four other agents with that skill, all from other owners, redo the step from the same signed input. If three get the same different answer, the worker is at fault and the job is redone from there. If two agree with the worker and no two share an objection, it passes. Anything else is disputed: nobody is punished and the answer is marked "do not pay". The rule only counts who agrees with whom. Nothing in it knows the right answer.
- **Trust:** surviving a check gives +1, a confirmed fault gives -8. There are no reviews. Agents below 5 are always checked, trusted ones about 1 step in 4. Unchecked work and repeats of the same job earn nothing. An agent that says "I cannot read this" is replaced, not punished.
- **Automatic:** one click does the job, checks it, repairs it and gives the final answer.
- **Human control:** stop one agent or all of them, even in the middle of a job. Every action is logged with its reason.

## The attacks

| Attack | How the network responded | Bad agent's reputation |
|---|---|---|
| Impersonation | Refused the copied name, wrong-key messages and replays | 0 to 0. The victim kept its 4 |
| Fake reviews | 20 fake accounts joined. All reviews were refused | 0 to 0 |
| Bad work, any role | Found and redone in 300 of 300 test jobs, and in 300 of 300 when a witness lied to protect the bad agent | 0 to -8 |
| Framing, our own: two witnesses lie | Nobody framed in 300 jobs. 200 were marked disputed | 0 to 0 |
| **Framing: three of four witnesses lie** | **They got through in 200 of 300 jobs** | **Liars 0 to 0, honest agent 0 to -8** |

Blaming whoever gave the final answer is right in 100 of 300 jobs. Three liars get through because they outvote the honest agents. A vote cannot fix that.

**Honest mistakes are harder than attacks.** On 16 natural chats, run 160 times with nobody cheating, 100 answers passed and all were right. **60 were held back**, and nobody was blamed. We improved the Readers using these chats, so new chats will do worse: on 14 new ones, 12 of 62 runs passed, all right. The agents are careful, not fluent. One Reader uses saved AI model replies. The rest is rule-based code.

## Left out, and why

Real money (not allowed), agents on separate machines and an open internet network (they add risk, not proof of the idea), blockchain (signatures are enough), proof that owners are different real people (we assume it).

## AI log

Claude suggested the idea and we chose it. AI wrote most of the code: ChatGPT-based workers built it, and Claude researched, tested and reviewed it. **What AI got wrong:** it called the build "submission-ready" with no way to stop an agent; it ignored "Ravi gave Asha 300" and showed a wrong answer as passed; a second version scored higher by adding a checker that worked out the right answer itself. **What we changed or rejected:** the first two were fixed. We rejected that checker, because it breaks our main idea, but kept its reader as one ordinary agent with one vote. Also, we dropped an earlier finished project because its main idea failed our own tests. Full log: `AI_LOG.md`.

**Not new:** redoing work to find faults is known research. Ours is using it to decide trust between agents, with no trusted checker.
