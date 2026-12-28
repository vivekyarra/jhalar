# How JHALAR is built

```
Chat -> Reader -> Calculator -> Settler -> who pays whom
          |            |            |
     4 witnesses   4 witnesses   4 witnesses      (same signed input, other owners)
```

| File | What it does |
|---|---|
| `jhalar/network.py` | Finds partners, runs the job, swap test, trust, repair, stop |
| `jhalar/identity.py` | Agent cards, Ed25519 signatures, one-use messages |
| `jhalar/domain.py` | What each agent does, and when two answers count as the same |
| `jhalar/clause_reader.py` | The larger reader used by one Reader agent |
| `jhalar/attacks.py`, `jhalar/benchmark.py` | Attacks and measurements. Only these know which agent was broken |
| `jhalar/server.py`, `web/` | The page. It shows the engine's real answers |
| `jhalar/verify.py` | Checks an exported job without the server |

- **Finding a partner:** right skill, allowed to work, a different owner from the last agent, then the highest reputation.
- **Signatures:** each message is tied to one job, step, input, output and receiver, and can be used once. They prove who said something, not that it is true.
- **Same input:** witnesses get the exact input the worker signed. An agent that did good work on bad input is not blamed.
- **Money** is counted in whole paise, so there are no rounding errors.
- **Trust** runs from -100 to 100. Below 5, every step is checked. From 5, about one step in four, and always after a complaint.
- **Stop** does not wait for a running job. It is checked before every agent acts.
