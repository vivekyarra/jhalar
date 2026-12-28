# Jhalar (झालर)

**One bulb in a string of lights is dead. You change one bulb at a time until you find it. Jhalar does the same with AI agents.**

**The problem.** Three AI agents do a job together. The answer is wrong. Which agent made the mistake? Many systems use one checker that knows the correct answer. In real work, nobody has the correct answer before the job is done. The checker can also be bad.

## How it works

Friends go on a trip. The agents read the group chat and calculate who pays whom.

1. **Three agents do the job.** The Reader reads the chat. The Calculator does the maths. The Settler makes the list of payments. Each agent finds the next one by skill, permission, owner and score.
2. **Each agent signs its work.** The signature shows what it received and what it gave.
3. **Four other agents do each step again.** They have different owners. They get the same input.
4. **The network counts the answers.** If three agents give the same different answer, the first agent is wrong. A different agent does the job again. If the agents do not agree, nobody is punished, and the page says "Do not pay yet".

The network does not know the correct answer. It only counts who agrees.

- **Score:** good work adds 1. Bad work removes 8. The same job again adds nothing. There are no reviews.
- **Stop:** a person can stop one agent or all agents at any time. The page shows what each agent did and why.

## The attacks

| Attack | What the network did | Score of the bad agent |
|---|---|---|
| An agent steals a name | Refused the name and the messages | 0 to 0 |
| 20 false accounts give good reviews | Refused all reviews | 0 to 0 |
| An agent does bad work | Found it and corrected the answer in 300 of 300 tests | 0 to -8 |
| A second agent lies to protect the bad agent | Found the bad agent in 300 of 300 tests | 0 to -8 |
| Two agents lie about a good agent (our own test) | Did not punish the good agent in 300 tests | 0 to 0 |
| **Three agents lie about a good agent** | **Failed. It punished the good agent in 200 of 300 tests** | **0 to 0. The good agent went from 0 to -8** |

The last attack works because three liars are more than the honest agents. We show this in the demo.

**Difficult chats.** We used 16 chats with normal, unclear language and ran them 160 times. The network gave 100 answers. All 100 were correct. It gave no answer 60 times because it was not sure. We improved the agents with these chats, so new chats are harder: it answered 12 of 62 runs, and all 12 were correct.

## What we left out, and why

- **Real money:** the rules do not permit it.
- **Many computers:** all agents run on one computer. This is enough to show the idea.
- **Proof of the owner:** we assume that each owner is a different person.
- **Live AI for all agents:** one Reader uses saved answers from an AI model. The other agents use fixed rules.

## AI log

**We used AI for** most of the code, the tests and the research. Claude gave us the idea and checked the work. ChatGPT wrote the first version.

**AI made these mistakes:**

- It said the first version was ready, but you could not stop an agent.
- It did not read "Ravi gave Asha 300". It showed a wrong answer as correct.
- It added a checker that knew the correct answer. This was against our idea.

**We corrected** the first two and **removed** the checker. We also stopped an earlier project because its idea failed our tests. The full log is in `AI_LOG.md`.

Other people did research on this method before us. Our part is to use it to give each agent a score.
