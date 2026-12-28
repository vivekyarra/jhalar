# 60-second demo

| Show | Say |
|---|---|
| The three bulbs | "Three AI agents from different owners settle a trip. If the answer is wrong, who did it? Think of a dead bulb in a string of lights." |
| Break any agent, press Settle up | "You choose who is bad. The first answer looks normal, but it is wrong." |
| The red bulb | "Four other agents redo each step from the same signed input. Three get the same different answer, so this one is at fault. The job is repaired. No answer key." |
| Two liars, then three | "Two liars cannot frame an honest agent. Three can. That is our limit, and we show it." |
| Slow motion, STOP | "A person can stop everything, even midway." |
| Attack buttons | "Stolen name: refused. Twenty fake accounts: zero reputation. Bad work: down to minus 8." |

## Questions to expect

- **Is there a hidden checker that knows the answer?** No. The rule in `network.py` only counts who agrees with whom.
- **Are these real AI agents?** One Reader uses saved AI model replies. The others are rule-based programs. The network treats them all the same.
- **What if most agents lie?** They win. We show it.
- **Why hold back 60 of 160 answers?** When money is involved, "not sure" is better than wrong.

## Small changes to practise

- Change `PENALTY = 8` to 12 in `jhalar/network.py`.
- Change `to_accuse = 3` to 4, and run the tests to see what breaks.
- Run `python -m jhalar.extension_demo` for a fourth role.
