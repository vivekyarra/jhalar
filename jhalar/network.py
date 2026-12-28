"""Owner-diverse job routing, signed same-input swaps and conservative fault attribution."""
from __future__ import annotations
import copy
import random
import threading
import uuid
from collections import Counter
from .identity import Agent, Registry, digest
from . import domain

ROLES = ("reader", "calculator", "settler")
NAMES = ("Aster", "Banyan", "Cedar", "Dahlia", "Elm")
OWNERS = ("aarav", "isha", "meera", "neel", "tara")
TRUSTED = 5
REWARD = 1
PENALTY = 8


class Stopped(Exception):
    """A person stopped an agent or the whole network."""


class Network:
    """Local in-process network. Registry membership is not executable enrolment."""
    def __init__(self, seed=None):
        self.seed = seed
        self.rng = random.Random(seed)
        self.registry = Registry()
        self.agents, self.variants, self.trust, self.checked = {}, {}, {}, {}
        self.jobs = {}
        self.credited = set()            # the same job never earns the same agent a second reward
        self.lock = threading.RLock()
        # Human control. Deliberately NOT behind self.lock, so a stop works while a job is running.
        self.stop_all = threading.Event()
        self.stopped_agents = set()
        self.stop_log = []
        self.pace_seconds = 0.0          # the demo slows jobs down so a person can stop one midway
        for role in ROLES:
            for i, name in enumerate(NAMES):
                aid = role + "-" + name.lower()
                # Distinct role-local owners, reused across roles, so routing checks matter.
                agent = Agent(aid, OWNERS[i], role)
                self.registry.register(agent)
                # Reader 3 is a different, stronger reader. The other roles reuse three implementations.
                self.agents[aid], self.variants[aid] = agent, (i if role == "reader" and i == 3 else i % 3)
                self.trust[aid], self.checked[aid] = 0, 0

    def stop(self, agent_id=None):
        """Stop one agent, or everything when no agent is named. Takes effect before the next agent acts."""
        if agent_id is None:
            self.stop_all.set()
        elif agent_id in self.agents:
            self.stopped_agents.add(agent_id)
        else:
            raise ValueError("unknown agent")
        self.stop_log.append({"action": "stop", "target": agent_id or "all"})
        return self.control()

    def resume(self, agent_id=None):
        if agent_id is None:
            self.stop_all.clear()
        elif agent_id in self.agents:
            self.stopped_agents.discard(agent_id)
        else:
            raise ValueError("unknown agent")
        self.stop_log.append({"action": "resume", "target": agent_id or "all"})
        return self.control()

    def control(self):
        return {"all_stopped": self.stop_all.is_set(), "stopped_agents": sorted(self.stopped_agents),
                "log": list(self.stop_log)}

    def _guard(self, agent=None):
        """Checked before every agent action."""
        if self.pace_seconds and agent is not None:
            self.stop_all.wait(self.pace_seconds)      # wakes at once if a person presses stop
        if self.stop_all.is_set():
            raise Stopped("A person stopped the whole network")
        if agent is not None and agent.id in self.stopped_agents:
            raise Stopped("A person stopped " + agent.id)

    def _candidates(self, role, permission, exclude_ids=(), exclude_owners=()):
        return [
            a for a in self.agents.values()
            if a.role == role and permission in a.permissions
            and a.id not in exclude_ids and a.owner not in exclude_owners
            and a.id not in self.stopped_agents
        ]

    def _pick(self, role, permission="work", exclude_ids=(), exclude_owners=()):
        choices = self._candidates(role, permission, exclude_ids, exclude_owners)
        if not choices:
            raise ValueError("no eligible role/owner/permission")
        best = max(self.trust[a.id] for a in choices)
        return self.rng.choice([a for a in choices if self.trust[a.id] == best])

    def snapshot(self):
        return [
            {"id": a.id, "owner": a.owner, "role": a.role,
             "score": self.trust[a.id], "checked": self.checked[a.id],
             "permissions": list(a.permissions), "stopped": a.id in self.stopped_agents}
            for a in self.agents.values()
        ]

    def list_agents(self):
        return [dict(row, agent_id=row["id"], name=row["id"].split("-")[-1].title(),
                     trust=row["score"], variant=self.variants[row["id"]],
                     reader_mode=(domain.reader_mode(self.variants[row["id"]]) if row["role"]=="reader" else None))
                for row in self.snapshot()]

    def export(self, job_id):
        with self.lock:
            job = self.jobs[job_id]["job"]
            from .verify import bundle_from_job
            return bundle_from_job(self.registry.cards, job)
    def submit_review(self, *_args, **_kwargs):
        raise ValueError("No review-based trust; only verified independent job swaps")

    @staticmethod
    def _event(job, kind, role, agent, message):
        job["events"].append({"type": kind, "role": role, "agent": agent, "message": message})

    def _signed(self, agent, job_id, role, data, output, kind="work", recipient=""):
        envelope = agent.sign(job_id, role, copy.deepcopy(data), copy.deepcopy(output), kind=kind, recipient=recipient)
        self.registry.verify(envelope, job_id=job_id, step=role, input_data=data,
                             kind=kind, role=role, agent_id=agent.id, recipient=recipient)
        return envelope

    @staticmethod
    def _canonical(role, data, output):
        # Invalid outputs are never equivalent evidence. Validation must not be an answer key.
        try:
            return ("valid", digest(domain.canonical(role, data, output)))
        except (ValueError, TypeError, KeyError, ArithmeticError, AttributeError):
            return ("invalid", digest(output))

    def _execute(self, a, data):
        self._guard(a)
        if isinstance(data,dict) and "error" in data:
            return {"error":"blocked by upstream abstention"}
        try:
            return domain.run_agent(a.role, self.variants[a.id], copy.deepcopy(data))
        except (ValueError, TypeError, KeyError, ArithmeticError, AttributeError, OSError):
            return {"error":"agent abstained on unsupported input or unavailable provider"}

    def _reader_mode(self, agent, data, output):
        if agent.role != "reader": return None
        mode=domain.reader_mode(self.variants[agent.id], data.get("chat"))
        return mode + (" (abstained)" if "error" in output else "")

    def _fault(self, role, kind, data, output):
        if isinstance(output,dict) and "error" in output: return copy.deepcopy(output)
        return domain.sabotage(role, copy.deepcopy(output), kind or "auto")

    def _discovery(self, job, role, previous_owner=None, exclude_ids=()):
        worker = self._pick(role, exclude_ids=exclude_ids,
                            exclude_owners=([previous_owner] if previous_owner else []))
        reason = "Looked for a %s and picked %s: right skill, allowed to work, %sreputation %+d is the best available" % (
            role, worker.id, "a different owner from the last agent, " if previous_owner else "", self.trust[worker.id])
        self._event(job, "discovery", role, worker.id, reason)
        return worker, reason

    @staticmethod
    def _output_status(data, value):
        if not isinstance(data,dict) or not isinstance(value,dict) or "error" in data or "error" in value:
            return "no_settlement"
        return "structurally_valid" if domain.validate_output("settler",data,value) else "structurally_invalid"

    def _transfer(self, value):
        return copy.deepcopy(value.get("transfers", [])) if isinstance(value, dict) else []

    def run(self, chat, sabotage_role=None, sabotage_kind=None, liars=0, force_inspect=True,
            defense=True, complain=False, defer_inspect=False):
        if not isinstance(chat, str) or not chat.strip() or len(chat) > 16000:
            raise ValueError("chat must be nonempty text (maximum 16000 characters)")
        if sabotage_role is not None:
            sabotage_role = sabotage_role.lower()
            if sabotage_role not in ROLES:
                raise ValueError("unknown sabotage role")
        if not isinstance(liars, int) or not 0 <= liars <= 3:
            raise ValueError("liars must be 0, 1, 2, or 3")
        if sabotage_kind == "auto": sabotage_kind = None
        if sabotage_kind not in (None, "skip", "move", "reverse", "frame", "accomplice"):
            raise ValueError("unknown sabotage kind")
        with self.lock:
            job_id = uuid.uuid4().hex
            mode = "none"
            target = sabotage_role
            if sabotage_kind == "accomplice":
                mode, target = "accomplice", target or "calculator"
            elif sabotage_kind == "frame" or liars >= 2 or (liars == 1 and not target):
                mode, target = "frame", target or "calculator"
            elif target:
                mode = "worker"
            job = {"job_id":job_id, "chat":chat, "steps":[], "events":[],
                   "original_transfers":[], "final_transfers":[], "corrected":False,
                   "repair_attempted":False, "original_output_status":"no_settlement", "output_status":"no_settlement",
                   "diagnosis":{"status":"pending", "guilty_role":None, "guilty_agent":None,
                                "guilty_agents":[], "corrected":False, "disputed_roles":[]},
                   "limitations":["Three of four witnesses lying together can still frame an honest worker. With the cheaper two-witness check, two can.",
                                  "Shared parser/model errors may survive; signed output authenticates authorship, not correctness.",
                                  "No ground-truth answer is used by the audit; owner identities are simulated, not proof-of-personhood."],
                   "trust": []}
            private = {"job":job, "mode":mode, "target":target, "kind":sabotage_kind,
                       "liars":max(1,liars) if mode == "frame" else liars,
                       "force":force_inspect, "complain":complain, "defense":defense,
                       "done":False, "envelopes":[]}
            data, previous = {"chat": chat}, None
            route=[]
            try:
                self._guard()
                data = self._work(private, data, previous, route)
            except Stopped as reason:
                return self._halt(private, reason)
            job["original_transfers"] = self._transfer(data)
            job["final_transfers"] = self._transfer(data)
            job["original_output_status"]=self._output_status(job["steps"][-1]["input"],data)
            job["output_status"]=job["original_output_status"]
            job["trust"] = self.snapshot()
            self.jobs[job_id] = private
            if defer_inspect:
                return copy.deepcopy(job)
            return self._inspect(private, defense, complain)

    def _halt(self, private, reason):
        """Keep the signed steps already done, pay nothing, change no trust, and say who stopped it."""
        job = private["job"]
        for role in ROLES[len(job["steps"]):]:
            self._event(job, "not_started", role, None, role.title() + " never started")
        self._event(job, "stopped", None, None, str(reason) + ". No settlement was produced and no trust changed")
        job["diagnosis"]["status"] = "stopped"
        job["original_transfers"], job["final_transfers"] = [], []
        job["trust"] = self.snapshot()
        private["done"] = True
        self.jobs[job["job_id"]] = private
        return copy.deepcopy(job)

    def _work(self, private, data, previous, route):
            job, job_id = private["job"], private["job"]["job_id"]
            mode, target, sabotage_kind = private["mode"], private["target"], private["kind"]
            for role in ROLES:
                worker,reason=self._discovery(job,role,previous)
                route.append((worker,reason)); previous=worker.owner
            for i,role in enumerate(ROLES):
                worker, reason = route[i]
                recipient = route[i+1][0].id if i+1<len(route) else "requester"
                output = self._execute(worker, data)
                if role == target and mode in ("worker","accomplice"):
                    output = self._fault(role, sabotage_kind if sabotage_kind in ("skip","move","reverse") else None, data, output)
                env = self._signed(worker, job_id, role, data, output, recipient=recipient)
                private["envelopes"].append(env)
                job["steps"].append({"role":role, "worker":worker.id, "owner":worker.owner,
                    "trust_before":self.trust[worker.id], "trust_after":self.trust[worker.id],
                    "status":"pending", "witnesses":[], "input":copy.deepcopy(data),
                    "output":copy.deepcopy(output), "envelope":copy.deepcopy(env),
                    "evidence":{"input_digest":env["input_hash"],"signature":env["signature"],"verified":True},
                    "selection_reason":reason,"reader_mode":self._reader_mode(worker,data,output)})
                self._event(job,"work",role,worker.id,worker.id + " did its step and signed what it received and what it handed over")
                data, previous = output, worker.owner
            return data

    def inspect(self, job_id, defense=None, complain=True):
        """Audit original immutable envelopes exactly once; repeated calls return prior result."""
        with self.lock:
            if job_id not in self.jobs:
                raise ValueError("unknown job")
            private = self.jobs[job_id]
            return self._inspect(private, private["defense"] if defense is None else defense, complain)

    def _inspect(self, private, defense, complain):
        if private["done"]:
            return copy.deepcopy(private["job"])
        # Commit a completed audit atomically. Consumed nonces remain consumed;
        # failed-attempt receipts are not published and retry uses fresh nonces.
        snapshot=copy.deepcopy(private["job"])
        trust,checked,rng,credited=dict(self.trust),dict(self.checked),self.rng.getstate(),set(self.credited)
        try:
            return self._inspect_impl(private,defense,complain)
        except BaseException as error:
            private["job"]=snapshot
            private["done"]=False
            self.trust.clear(); self.trust.update(trust)
            self.checked.clear(); self.checked.update(checked)
            self.credited=credited
            self.rng.setstate(rng)
            if isinstance(error,Stopped):
                # Nothing from the unfinished check is kept. It can be run again after resuming.
                raise ValueError(str(error)+". The check was cancelled and no trust changed") from error
            raise

    def _inspect_impl(self, private, defense, complain):
        job, mode, target, kind = private["job"], private["mode"], private["target"], private["kind"]
        # Validate the whole original chain before altering any trust.
        for i, (step, env) in enumerate(zip(job["steps"], private["envelopes"])):
            self.registry.verify(env, job_id=job["job_id"],step=step["role"],kind="work",
                                 role=step["role"],agent_id=step["worker"],consume=False,
                                 recipient=(job["steps"][i+1]["worker"] if i+1<len(job["steps"]) else "requester"),
                                 input_data=({"chat":job["chat"]} if i==0 else private["envelopes"][i-1]["output"]))
        faults, disputed, replaced = [], [], []
        replacements = {}
        for step, env in zip(job["steps"], private["envelopes"]):
            role, worker = step["role"], self.agents[step["worker"]]
            # Original message was consumed at execution. Verify historical provenance before using it.
            self.registry.verify(env,job_id=job["job_id"],step=role,input_data=env["input"],
                                 kind="work",role=role,agent_id=worker.id,consume=False)
            data, actual = copy.deepcopy(env["input"]), copy.deepcopy(env["output"])
            current = self.trust[worker.id]
            step["trust_before"] = current
            step["trust_after"] = current
            if isinstance(data,dict) and "error" in data:
                step["status"]="disputed"
                step["evidence"]["blocked_by_upstream"]=True
                disputed.append(role)
                self._event(job,"blocked",role,worker.id,"No valid upstream output; no trust change")
                continue
            if not (private["force"] or private["complain"] or complain or current < TRUSTED or self.rng.random()<0.25):
                step["status"] = "not_checked"
                self._event(job,"not_checked",role,worker.id,"Trusted worker; random sample did not select this step; no reward")
                continue
            pool = self._candidates(role,"witness",exclude_ids=[worker.id],exclude_owners=[worker.owner])
            # Only one candidate per distinct owner.
            pool = list({a.owner:a for a in pool}.values())
            if len(pool) < (4 if defense else 2):
                step["status"] = "disputed"; disputed.append(role)
                continue
            self.rng.shuffle(pool)
            compromised = set()
            if role == target and mode == "frame":
                compromised = {a.id for a in pool[:private["liars"]]}
            elif role == target and mode == "accomplice":
                compromised = {pool[0].id}
            # In the basic demonstration, the villain explicitly controls first selected witnesses.
            # Defense samples from the fixed compromised pool instead (without knowing who lies).
            if defense:
                self.rng.shuffle(pool)
            # Full check: everyone else in this role. Cheaper check: two witnesses.
            chosen = pool if defense else pool[:2]
            worker_key = self._canonical(role,data,actual)
            samples = []
            def witness(a):
                val = self._execute(a,data)
                if a.id in compromised:
                    val = copy.deepcopy(actual) if mode == "accomplice" else self._fault(role, None, data, actual)
                signed = self._signed(a,job["job_id"],role,data,val,"witness",recipient=worker.id)
                key = self._canonical(role,data,val)
                samples.append((a,val,key))
                step["witnesses"].append({"agent":a.id,"owner":a.owner,"output":val,
                     "verdict":"agrees" if key==worker_key else "disagrees",
                     "input_digest":signed["input_hash"],"signature":signed["signature"],
                     "envelope":signed,"verified":True,"reader_mode":self._reader_mode(a,data,val)})
                self._event(job,"swap",role,a.id,a.id + " redid the same signed input and " + ("agrees" if key==worker_key else "disagrees"))
            for a in chosen:
                witness(a)
            # The whole trust rule. It only counts who agrees with whom. Nothing here knows the right answer.
            agree = sum(k==worker_key for _,_,k in samples) if worker_key[0]=="valid" else 0
            against = Counter(k for _,_,k in samples if k[0]=="valid" and k!=worker_key)
            key, opposed = against.most_common(1)[0] if against else (None, 0)
            to_accuse = 3 if defense else 2
            abstained = isinstance(actual,dict) and "error" in actual
            if agree>=2 and opposed<2:
                step["status"]="cleared"
                if (worker.id,env["input_hash"]) not in self.credited:
                    self.credited.add((worker.id,env["input_hash"]))
                    self.trust[worker.id]=min(100,current+REWARD)
            elif opposed>=to_accuse:
                # An agent that honestly said "I cannot read this" is replaced, not punished.
                step["status"]="replaced" if abstained else "fault"
                (replaced if abstained else faults).append(role)
                if not abstained:
                    self.trust[worker.id]=max(-100,current-PENALTY)
                replacements[role]=[(a,v) for a,v,k in samples if k==key]
            else:
                step["status"]="disputed"
                disputed.append(role)
            self.checked[worker.id]+=1
            step["trust_after"]=self.trust[worker.id]
            step["evidence"]["witness_owner_count"]=len({a.owner for a,_,_ in samples})
            self._event(job,"verdict",role,worker.id,"%s: %s. Reputation %s → %s" % (worker.id, {"cleared":"survived the swap","fault":"accused by its witnesses","disputed":"disputed, nobody punished","replaced":"could not do this step, so it was replaced without punishment"}[step["status"]], current, self.trust[worker.id]))
        redo=sorted(faults+replaced,key=ROLES.index)
        if redo:
            first=redo[0]
            start=ROLES.index(first)
            data = copy.deepcopy(private["envelopes"][start]["input"])
            repair_steps=[]
            previous = job["steps"][start-1]["owner"] if start else None
            route=[]
            for role in ROLES[start:]:
                if role == first:
                    a,initial=next((a,v) for a,v in replacements[role] if a.owner!=previous)
                else:
                    old=next(s for s in job["steps"] if s["role"]==role)
                    a,_=self._discovery(job,role,previous,exclude_ids=[old["worker"]] if role in redo else [])
                    initial=None
                route.append((a,initial)); previous=a.owner
            for i,role in enumerate(ROLES[start:]):
                a,initial=route[i]
                val=copy.deepcopy(initial) if role==first else self._execute(a,data)
                recipient=route[i+1][0].id if i+1<len(route) else "requester"
                signed=self._signed(a,job["job_id"]+"-repair",role,data,val,recipient=recipient)
                repair_steps.append({"role":role,"worker":a.id,"owner":a.owner,"input":data,"output":val,"envelope":signed,"reader_mode":self._reader_mode(a,data,val)})
                self._event(job,"repair",role,a.id,a.id + " redid this step in the repaired job")
                previous,data=a.owner,val
            job["repair_steps"]=repair_steps
            job["repair_attempted"]=True
            job["output_status"]=self._output_status(repair_steps[-1]["input"],data)
            job["corrected"]=job["output_status"]=="structurally_valid"
            job["final_transfers"]=self._transfer(data) if job["corrected"] else []
            if not job["corrected"]:
                self._event(job,"repair_failed",ROLES[-1],repair_steps[-1]["worker"],"Repair reran but yielded no structurally valid settlement")
        guilty_agents=[s["worker"] for s in job["steps"] if s["role"] in faults]
        status="fault" if faults else "replaced" if replaced and job["corrected"] else "disputed" if disputed or replaced else "not_checked" if any(s["status"]=="not_checked" for s in job["steps"]) else "cleared"
        job["diagnosis"]={"status":status,"guilty_role":faults[0] if faults else None,
                          "guilty_agent":guilty_agents[0] if guilty_agents else None,
                          "guilty_agents":guilty_agents,"corrected":job["corrected"],"repair_attempted":job["repair_attempted"],"disputed_roles":disputed}
        job["trust"]=self.snapshot()
        private["done"]=True
        return copy.deepcopy(job)




