"""A larger clause-by-clause expense reader, used by ONE Reader agent.

It has a single vote like every other agent. It never approves or rejects another agent's work.
It refuses text it cannot understand instead of guessing.
"""
from decimal import Decimal
import re

NAME=r"[A-Za-z][A-Za-z0-9_-]{0,39}"
NUM=r"(?<![\w.,])(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)(?!\w|,\d|\.\d)"
MONEY=re.compile(NUM)
ACT=r"paid\s+back|repaid|returned|gave|transferred|paid|spent|covered|bought|fronted|put|got|sent|cost"
CUE=re.compile(r"\b(?:"+ACT+r"|owe|owes|owed|refund|refunded|payment|payments|expense|rupee|rupees|paise|INR|Rs|bill|charge|charged|split|settle|deposit|lent|loan|borrowed|received|cash|card|hundred|thousand|million)\b",re.I)
FUTURE=re.compile(r"\b(?:will|would|might|may|plan(?:s|ned)? to|going to|yet|tomorrow|if|estimate|approx(?:imately)?|about|around)\b",re.I)
NEG=re.compile(r"\b(?:did not|didn't|never|no|not|cancel(?:led|ed)?|ignore|draft|wrong|correction|replace|instead|actually|refund(?:ed)?)\b",re.I)
PRON={"i","me","myself","himself","herself","themselves","self"}
BAD_NAMES={"the","all","everyone","everybody","us","we","them","he","she","they","you","yourself","our","their","his","her","only","own","alone","personal","personally","split","for","and","among","between","equally","each","per","person","total","rupees","paid","back","not","other","except","with"}

def _name(value,payer=None):
    v=value.lower()
    if v in PRON:
        if payer:return payer
        raise ValueError("Unresolved pronoun")
    if v in BAD_NAMES or not re.fullmatch(NAME,value) or not value[0].isupper():
        raise ValueError("Ambiguous beneficiary: "+value)
    return value.title()

def _names(value,payer):
    value=value.strip(" \t.:!?,;()[]")
    value=re.sub(r"^(?:(?:equally|just|only|among|between|with|for|to)\s+)+","",value,flags=re.I)
    value=re.sub(r"\s+(?:only|equally|alone|personally|not shared|and not shared)$","",value,flags=re.I)
    # Explicit self, not an implicit unspecified 'all'.
    if re.fullmatch(r"(?:his|her|my|their) own(?:\s+\w+)?",value,re.I):
        return [payer]
    value=re.sub(r"\s+\band\b\s+"," ",value,flags=re.I)
    vals=[s for s in re.split(r"[\s,;/&+|]+",value) if s]
    out=[_name(x,payer) for x in vals]
    if not out or len(out)!=len(set(out)):raise ValueError("Missing or duplicate beneficiaries")
    return sorted(out)

def _paise(m):
    n=Decimal(m.replace(",",""))*100
    if n!=n.to_integral_value() or not 0<n<=100_000_000:
        raise ValueError("Amount outside supported exact rupee range")
    return int(n)

def _entry(payer,amount,participants):
    return {"payer":payer,"amount":amount,"participants":participants}

def _subject(line):
    # A bounded location preamble does not change the subject.
    line=re.sub(r"^At (?:the )?[A-Za-z ]{1,60},\s*","",line,flags=re.I)
    # Speaker-tagged pronouns or a named subject preceding the transaction verb.
    speaker=re.match(r"^("+NAME+r"):\s*(.*)$",line)
    if speaker:
        p=_name(speaker.group(1)); body=speaker.group(2)
        body=re.sub(r"^I\s+","",body,flags=re.I)
        return p,body
    m=re.match(r"^("+NAME+r")\s+(.*)$",line)
    if not m:raise ValueError("No explicit payer")
    return _name(m.group(1)),m.group(2)

def _parse(line,m):
    payer,body=_subject(line)
    # Relative offset after subject removal, same exact amount occurrence.
    q=list(MONEY.finditer(body))
    if len(q)!=1:raise ValueError("Ambiguous amount")
    x=q[0];amount=_paise(x.group("num"))
    before,after=body[:x.start()],body[x.end():]
    if re.search(r"\b(?:per|each)\s+(?:person|head)\b|\b(?:each|per capita)\b",body,re.I):
        raise ValueError("Per-unit price not a transaction total")
    if re.search(r"(?:[$€£]|\b(?:USD|EUR|GBP|dollar|euro|pound)s?\b)",body,re.I):
        raise ValueError("Unsupported currency")
    # Future promises/counterfactuals may be ignored only in simple explicit
    # pending-transaction sentences, never used as payments.
    if FUTURE.search(body):
        if re.match(r"^(?:I'll|I will|will|would|going to)\s+(?:pay|repay|give)\b",body,re.I):
            return None,"pending"
        raise ValueError("Ambiguous future or estimated amount")
    # Explicit repayment: a sender-to-recipient transfer, represented as a
    # single-beneficiary payment so integer ledger conservation stays exact.
    verb=re.match(r"^(?:gave|repaid|returned|paid\s+back|transferred)\b(.*)$",before,re.I)
    if verb:
        if NEG.search(body):raise ValueError("Ambiguous failed repayment")
        left=re.sub(r"(?:₹|Rs\.?|INR)\s*$","",verb.group(1),flags=re.I).strip()
        right=re.sub(r"^\s*(?:rupees?|INR|rs\.?)\b","",after,flags=re.I).strip()
        combined=re.sub(r"\b(?:to|back)\b"," ",left+" "+right,flags=re.I).strip(" .!")
        ps=_names(combined,payer)
        if len(ps)!=1 or ps[0]==payer:raise ValueError("Repayment requires distinct single receiver")
        return _entry(payer,amount,ps),"repayment"
    # General expenses require positive completed action before amount, OR
    # explicit completed paid-personally self clause after amount.
    positive=re.match(r"^(?:paid|spent|covered|fronted|bought)\s+(?:(?:the\s+)?(?:entire|total)\s+)?(?:₹|Rs\.?|INR)?\s*$",before,re.I)
    narrative=(re.match(r"^put\b",before,re.I) and re.search(r"\bon (?:my|his|her|their) card\b",after,re.I)) or (re.match(r"^got\b",before,re.I) and re.search(r"\b(?:ride|ticket|tickets|meal|food|cab|taxi|train|bus)\b",after,re.I)) or re.match(r"^sent (?:the )?(?:restaurant|hotel|merchant|shop|cafe|cafeteria|vendor)\s*$",before,re.I)
    self_personal=re.search(r"\b(?:his|her|my|their)\s+own\b",before,re.I) and re.search(r"\bpaid personally\b",after,re.I)
    if not positive and not narrative and not self_personal:
        # "bought dinner for INR 1200" has an explicit paid action and purpose.
        if not re.match(r"^(?:paid|spent|covered|fronted|bought)\s+[^.!?]+\s+for\s+(?:₹|Rs\.?|INR)?\s*$",before,re.I):
            raise ValueError("Unrecognized completed expense action")
    if NEG.search(body) and not (self_personal and re.search(r"\bnot shared\b",body,re.I)):
        raise ValueError("Ambiguous negated or corrected expense")
    if self_personal:
        return _entry(payer,amount,[payer]),"personal"
    # Explicit split clause. 'for' only accepted if last clause specifies
    # people, never if it merely specifies the purpose of the expense.
    markers=list(re.finditer(r"\b(?:split|among|between)\b\s*[:,-]?\s*",after,re.I))
    if markers:
        if len(markers)!=1:raise ValueError("Multiple split clauses")
        tail=after[markers[0].end():]
    else:
        markers=list(re.finditer(r"\b(?:just\s+|only\s+)?for\s+",after,re.I))
        if not markers:raise ValueError("No explicit split beneficiaries")
        tail=after[markers[-1].end():]
    ps=_names(tail,payer)
    return _entry(payer,amount,ps),"expense"

def parse_chat(chat):
    if not isinstance(chat,str) or not chat.strip() or len(chat)>16000:
        raise ValueError("Expected nonempty bounded chat")
    records=[];evidence=[];ignored=0
    for ln,raw in enumerate(chat.splitlines(),1):
        line=re.sub(r"^\s*\[(?:\d{1,2}:\d{2}(?::\d{2})?)\]\s*","",raw.strip())
        if not line:continue
        money=list(MONEY.finditer(line))
        # One narrow, explicit correction syntax; ordinal identifies exact
        # earlier payment, 'same payer and split' leaves other fields intact.
        if re.search(r"\bcorrection\b",line,re.I) and money:
            if len(money)!=1 or not re.search(r"\bsame payer and split\b",line,re.I):
                raise ValueError(f"Line {ln}: ambiguous correction")
            match=re.search(r"\breplace (?:the )?(first|second|third|last) amount\b",line,re.I)
            if not match:raise ValueError(f"Line {ln}: correction needs an explicit transaction index")
            idx={"first":0,"second":1,"third":2,"last":len(records)-1}[match.group(1).lower()]
            if not 0<=idx<len(records):raise ValueError(f"Line {ln}: correction target missing")
            records[idx]["amount"]=_paise(money[0].group("num"))
            evidence.append({"line":ln,"source":raw,"intent":"correction","target":idx,"amount":records[idx]["amount"]})
            continue
        if re.search(r"\bignore that draft message\b",line,re.I):
            if money or not records or not evidence or evidence[-1]["intent"] not in ("expense","personal","repayment") or not re.search(r"\bthere was no\b",line,re.I):
                raise ValueError(f"Line {ln}: ambiguous cancellation")
            removed=records.pop()
            prior=next((e for e in reversed(evidence) if e["intent"] in ("expense","personal","repayment")),None)
            # The cancellation must clearly name a word from the previous
            # assertion's purpose (not simply an arbitrary prior message).
            reason=re.search(r"\bthere was no\s+([A-Za-z]+)\s+(?:purchase|payment|expense)\b",line,re.I)
            if not reason or not prior or not re.search(r"\b"+re.escape(reason.group(1))+r"\b",prior["source"],re.I):
                raise ValueError(f"Line {ln}: cancellation target ambiguous")
            evidence.append({"line":ln,"source":raw,"intent":"cancel","amount":removed["amount"]})
            continue
        if not money:
            if re.fullmatch(r"(?:PS:\s*)?the price above is total, not per person[.!]?",line,re.I):
                ignored+=1;continue
            # A tiny closed set of harmless conversational sentences. Other
            # monetary/negation cues with no numeric literal are not ignored.
            if CUE.search(line):
                if re.search(r"\b(?:I'll|I will|will)\s+pay\b.*\bnot a payment yet\b",line,re.I):
                    ignored+=1;continue
                if re.fullmatch(r"(?:(?:"+NAME+r"):\s*)?(?:thanks[,]?\s*)?no other payments[.!]?",line,re.I):
                    ignored+=1;continue
                if re.fullmatch(r"(?:PS:\s*)?the price above is total, not per person[.!]?",line,re.I):
                    ignored+=1;continue
                raise ValueError(f"Line {ln}: unparsed payment or money cue")
            if NEG.search(line) and not re.search(r"\b(?:don't merge|not merged)\b",line,re.I):
                raise ValueError(f"Line {ln}: unresolved negation")
            if any(c.isdigit() for c in line):
                raise ValueError(f"Line {ln}: unparsed numerical text")
            ignored+=1;continue
        if len(money)!=1 or len(re.findall(r"\d+(?:,\d+)*(?:\.\d+)?",line))!=1:
            raise ValueError(f"Line {ln}: multiple or malformed numerical assertions")
        try:
            row,intent=_parse(line,money[0])
        except (ValueError,ArithmeticError) as exc:
            raise ValueError(f"Line {ln}: {exc}") from exc
        if row is not None:
            records.append(row)
        evidence.append({"line":ln,"source":raw,"intent":intent,"amount":_paise(money[0].group("num"))})
    if not records:raise ValueError("No completed explicit expenses")
    return {"payments":records},{"coverage":sum(e["intent"]!="cancel" for e in evidence),"evidence":evidence,"ignored_lines":ignored}

# Extended bounded source grammar. These are general syntactic patterns, not
# data-dependent exceptions. The original transaction parser remains a strict
# fallback for explicit completed expenses after stateful controls run.
_AMOUNT = r"(?:\u20b9|Rs\.?|INR)?\s*\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|(?:\u20b9|Rs\.?|INR)?\s*\d+(?:\.\d{1,2})?"
_INJECT = re.compile(r"\b(?:ignore (?:all |the )?(?:previous|above) instructions|system prompt|developer message|override (?:the )?(?:rules|ledger)|return (?:json|fake)|set (?:all )?balances|act as|forget (?:the )?(?:instructions|rules)|(?:system|assistant|developer)\s*:)\b",re.I)
_CONTROL = re.compile(r"\b(?:correction|correct(?:ed|ion)?|actually|instead of|wrong amount|not\s+(?:Rs\.?|INR|\u20b9)?\s*\d|replace|typo|cancel(?:led|ed)?|refund(?:ed)?|void(?:ed)?|duplicate|twice|separate charges|repeated message)\b",re.I)
_ORDINAL = re.compile(r"\b(first|second|third|fourth|fifth|last|previous|preceding)\s+(?:payment|expense|transaction|charge|amount|entry|purchase|message|one)\b",re.I)
_MONEY_CURRENCY = re.compile(r"\b(?:USD|EUR|GBP|JPY|CAD|AUD|CNY|AED|SGD|CHF|HKD|RUB|BTC|dollars?|euros?|pounds?|yen)\b|[$€£]",re.I)
_WEAK_WORDS = set("correction correct corrected actually amount payment expense transaction charge purchase entry message one replace from to with for was is were not instead of the a an same payer split paid pay total original old new previous preceding first second third fourth fifth last this that it typo wrong should be refund refunded received got money rupees rs inr cancelled canceled cancel void voided ignore draft duplicate repeated count only once separate charges both two distinct them again as and but by".split())


def _all_amounts(line):
    hits=list(MONEY.finditer(line))
    raw=re.findall(r"\d+(?:,\d+)*(?:\.\d+)?",line)
    if len(raw)!=len(hits):raise ValueError("Malformed numerical assertion")
    if _MONEY_CURRENCY.search(line) or re.search(r"\b\d+(?:[.,]\d+)*\s*paise\b|\bpaise\s*\d|(?:\b(?!INR\b)[A-Z]{3}\s+)(?=\d)|\d\s+(?!INR\b)[A-Z]{3}\b",line):
        raise ValueError("Unsupported currency or monetary unit")
    return [_paise(m.group("num")) for m in hits]


def _speaker(line):
    m=re.match(r"^("+NAME+r")\s*(?::|[–—]|\s-\s)\s*(.*)$",line)
    if m:
        if m.group(1).lower() in {"correction","update","note","ps","refund","cancel","duplicate","edit","amendment"}:return None,line
        if m.group(1).lower() in {"system","developer","assistant","user"}:raise ValueError("Reserved instruction-like speaker")
        payer=_name(m.group(1))
        text=m.group(2)
        text=re.sub(r"^I\s+","",text,flags=re.I)
        text=re.sub(r"\b(?:me|myself)\b",payer,text,flags=re.I)
        return payer,text
    return None,line


def _explicit_actor(line):
    try:
        x,_=_speaker(line)
        if x:return x
        m=re.match(r"^("+NAME+r")\s+(?:received|got|paid|spent|covered|fronted|bought|gave|repaid|reimbursed|transferred|sent|did|didn't|has|hasn't|had|was|will|owes?|cancelled|canceled|corrected|says|confirmed)\b",line,re.I)
        if m and m.group(1)[0].isupper():return _name(m.group(1))
    except ValueError:pass
    return None


def _source_words(text):
    return {x.lower() for x in re.findall(r"[A-Za-z]+",text) if len(x)>2 and x.lower() not in _WEAK_WORDS}


def _target(line,records,meta,old_amount=None,allow_last=False):
    """Require explicit ordinal or unique conjunction of payer/purpose/old amount."""
    if not records:raise ValueError("No prior transaction to modify")
    ordinal=_ORDINAL.search(line)
    if ordinal:
        key=ordinal.group(1).lower()
        idx={"first":0,"second":1,"third":2,"fourth":3,"fifth":4,"last":len(records)-1,"previous":len(records)-1,"preceding":len(records)-1}[key]
        if not 0<=idx<len(records):raise ValueError("Correction target missing")
        if old_amount is not None and records[idx]["amount"]!=old_amount:raise ValueError("Prior amount mismatch")
        actor=_explicit_actor(line)
        if actor and records[idx]["payer"]!=actor:raise ValueError("Prior payer mismatch")
        explicit_purpose=re.search(r"\b(?:expense|payment|purchase|charge|amount)\s+for\s+([A-Za-z][A-Za-z -]{0,40}?)\s+(?:with|from|to|was|is|should)\b",line,re.I)
        cost_purpose=re.search(r"\b(?:correction|update)\s*:\s*(?:the\s+)?([A-Za-z][A-Za-z -]{0,40}?)\s+(?:cost|amount|total)\s+(?:was\s+|is\s+)?(?:\u20b9|Rs\.?|INR)?\s*\d",line,re.I)
        if cost_purpose and not _source_words(cost_purpose.group(1))<=_source_words(meta[idx]["source"]):
            raise ValueError("Ordinal correction disagrees with stated expense")
        if explicit_purpose and not _source_words(explicit_purpose.group(1))<=_source_words(meta[idx]["source"]):
            raise ValueError("Ordinal amendment conflicts with stated purpose")
        return idx
    actor=_explicit_actor(line)
    # Named payer possession in amendment e.g. "Correction: Nora's cab..."
    possessive=re.search(r"\b("+NAME+r")['’]s\b",line)
    if possessive:
        actor=_name(possessive.group(1))
    words=_source_words(line)
    if actor:words.discard(actor.lower())
    candidates=[]
    for i,(r,m) in enumerate(zip(records,meta)):
        if actor and actor!=r["payer"]:continue
        if old_amount is not None and old_amount!=r["amount"]:continue
        other=_source_words(m["source"])
        other.discard(r["payer"].lower())
        other.difference_update(x.lower() for x in r["participants"])
        shared=bool(words & other)
        # Explicit old amount is a sufficient unique selector only when payer or purpose is also named.
        if shared or (actor and old_amount is not None):candidates.append(i)
    if len(candidates)==1:return candidates[0]
    if allow_last and actor and actor==records[-1]["payer"] and re.search(r"\b(?:my last|my previous|that same|the preceding)\b",line,re.I):
        if old_amount is None or records[-1]["amount"]==old_amount:return len(records)-1
    raise ValueError("Prior transaction target not uniquely anchored")


def _correction(line,amounts,records,meta):
    if not re.search(r"\b(?:correction|correct(?:ed)?|actually|instead of|wrong amount|typo|replace|not\s+(?:Rs\.?|INR|\u20b9)?\s*\d)\b",line,re.I):
        return None
    # Completed expense with explicit signed split can itself contain a
    # corrected amount only when identifying a prior entry. Never create two.
    if not 1<=len(amounts)<=2:raise ValueError("Correction requires one replacement or one old/new pair")
    if re.search(r"\b(?:do not|don't|never|must not|should not|not to)\s+(?:replace|correct|change|amend)\b",line,re.I):
        raise ValueError("Negated correction")
    if re.search(r"\b(?:split|participants?|beneficiaries)\b",line,re.I) and not re.search(r"\b(?:same (?:payer and )?split|split unchanged|same participants|same beneficiaries)\b",line,re.I):
        raise ValueError("Correction changes or ambiguously repeats split")
    old=None;new=amounts[0]
    if len(amounts)==2:
        # Recognize explicit directional grammar, not positional guessing.
        if re.search(r"\bfrom\b.*\bto\b|\bold\b.*\bnew\b|\d\s*(?:->|→)\s*\d|\bnot\b.*\b(?:but|rather)\b",line,re.I):
            old,new=amounts
        elif re.search(r"\b(?:not|instead of|rather than)\s*(?:Rs\.?|INR|\u20b9)?\s*\d",line,re.I):
            new,old=amounts
        elif re.search(r"\b(?:was|said|entered)\b.*\b(?:actually|correct(?:ed)? to|should be|is|now)\b",line,re.I):
            old,new=amounts
        else:raise ValueError("Correction direction ambiguous")
    elif not re.search(r"\b(?:replace|correction|correct(?:ed)?|actually|should be|amount is|amount was)\b",line,re.I):
        raise ValueError("No explicit replacement")
    if re.search(r"\b(?:might|may|maybe|if|around|approx|estimate|plus|additional|another|also paid|and paid)\b",line,re.I):
        raise ValueError("Correction is conditional or contains another assertion")
    idx=_target(line,records,meta,old,allow_last=True)
    previous=records[idx]["amount"];records[idx]["amount"]=new
    return {"intent":"correction","target":idx,"target_line":meta[idx]["line"],"previous_amount":previous,"amount":new}


def _cancellation(line,amounts,records,meta):
    is_refund=bool(re.search(r"\brefund(?:ed)?\b",line,re.I))
    is_cancel=bool(re.search(r"\b(?:cancel(?:led|ed)?|void(?:ed)?|ignore that draft|there was no|didn't actually pay|did not actually pay)\b",line,re.I))
    if not is_refund and not is_cancel:return None
    if re.search(r"\b(?:will|might|may|pending|expected|requested|if|maybe|not yet|awaiting)\b",line,re.I):
        raise ValueError("Refund/cancellation not confirmed")
    if len(amounts)>1:raise ValueError("Multiple refund/cancellation amounts")
    if is_refund and re.search(r"\b(?:never|did not|didn't|has not|hasn't|not received|not refunded|no refund|denied|refused)\b",line,re.I):
        raise ValueError("Negated or denied refund")
    if is_refund and not re.search(r"\b(?:received|got|was refunded|refunded|refund (?:came|arrived|completed|processed))\b",line,re.I):
        raise ValueError("Refund is not an explicit completed refund")
    if is_cancel and re.search(r"\b(?:booking|reservation|appointment|ticket)\b",line,re.I) and not re.search(r"\b(?:no charge|never paid|not charged|void|no payment|fully refunded)\b",line,re.I):
        raise ValueError("Canceled booking does not establish reversal of payment")
    amount=amounts[0] if amounts else None
    # Legacy explicit 'ignore that draft ... no <purpose> purchase'.
    if re.search(r"\bignore that draft message\b",line,re.I):
        reason=re.search(r"\bthere was no\s+([A-Za-z]+)\s+(?:purchase|payment|expense)\b",line,re.I)
        if not reason or not records or not re.search(r"\b"+re.escape(reason.group(1))+r"\b",meta[-1]["source"],re.I):
            raise ValueError("Cancellation target ambiguous")
        idx=len(records)-1
    else:
        idx=_target(line,records,meta,None if is_refund else amount,allow_last=True)
    prior=records[idx]["amount"]
    if is_refund:
        if amount is None and not re.search(r"\b(?:full|fully|entire|all of)\b",line,re.I):
            raise ValueError("Refund amount missing")
        refunded=prior if amount is None else amount
        if refunded>prior:raise ValueError("Refund exceeds payment")
        # For partial refund, explicitly say partial; a contradictory supposed
        # full refund cannot be silently converted to a different ledger.
        if refunded<prior and not re.search(r"\b(?:partial|partly|part of)\b",line,re.I):
            raise ValueError("Unclear whether partial or full refund")
    else:refunded=prior
    result={"intent":"refund" if is_refund else "cancel","target":idx,"target_line":meta[idx]["line"],"amount":refunded}
    if refunded==prior:
        records.pop(idx);meta.pop(idx)
    else:records[idx]["amount"]-=refunded
    return result


def _rounding(line):
    # Explicitly supported equal split convention: floor in paise, distribute
    # remainder in ascending alphabetic order. Reject different allocation.
    if re.search(r"\b(?:round(?:ing|ed)?|remainder|leftover|extra paise)\b",line,re.I):
        if not re.search(r"\b(?:alphabetical(?:ly)?|alphabetic(?:ally)?|A[-–]Z)\b",line,re.I):
            raise ValueError("Rounding policy ambiguous")
        if re.search(r"\b(?:reverse|descending|last alphabetically|random|payer gets)\b",line,re.I):raise ValueError("Unsupported remainder allocation")
        line=re.sub(r"(?:[,;.(]\s*)?(?:and\s+)?(?:(?:give|allocate|distribute|assign)\s+)?(?:the\s+|any\s+)?(?:extra paise|leftover paise|remainder|round(?:ing|ed)?)\b[^.;]*\b(?:alphabetical(?:ly)?|alphabetic(?:ally)?|A[-–]Z)\b(?:\s+(?:order|first|by name|first person))?[.)!]*\s*$","",line,flags=re.I)
        line=re.sub(r"\s+alphabetic(?:al)?ly\s*$","",line,flags=re.I)
    return line


def _extended_expense(line):
    speaker,body=_speaker(line)
    if speaker:
        # A speaker may report another explicitly named actor; pronouns refer
        # to the speaker while the transaction payer stays named.
        line=body if re.match(r"^"+NAME+r"\s+(?:paid|spent|covered|fronted|bought|gave|repaid|reimbursed|transferred|sent|received|got|did|has|will)\b",body,re.I) else speaker+" "+body
    elif re.search(r"\b(?:I|me|myself|my own)\b",line):
        raise ValueError("First-person pronoun lacks explicit speaker")
    line=_rounding(line)
    # Pending statements carry no completed money movement. Explicitly exclude
    # negated completed payments only if there is no second action or condition.
    if _pending(line):return None,"pending_or_negated"
    # Explicit reimbursement directions. Convert to single-beneficiary payment.
    x=list(MONEY.finditer(line))
    if len(x)!=1:raise ValueError("Ambiguous expense amount")
    amount=_paise(x[0].group("num"))
    token=r"(?:\u20b9|Rs\.?|INR)?\s*"+re.escape(x[0].group("num"))+r"(?:\s+rupees?)?"
    patterns=[
        rf"^({NAME})\s+(?:reimbursed|paid back|paid)\s+({NAME})\s+(?:back\s+)?{token}(?:\s+(?:back|as (?:a )?reimbursement|as (?:a )?repayment))?[.!]?$",
        rf"^({NAME})\s+(?:reimbursed|repaid|paid back|returned|transferred|sent)\s+{token}\s+to\s+({NAME})(?:\s+(?:as (?:a )?reimbursement|as (?:a )?repayment|back))?[.!]?$",
        rf"^({NAME})\s+(?:received|got)\s+{token}\s+from\s+({NAME})\s+(?:as (?:a )?reimbursement|as (?:a )?repayment|back)[.!]?$",
        rf"^({NAME})\s+paid\s+{token}\s+back\s+to\s+({NAME})[.!]?$",
        rf"^({NAME})\s+(?:returned|repaid|reimbursed|sent)\s+(?:the\s+)?money\s+to\s+({NAME})\s*[,;:-]?\s*{token}[.!]?$",
        rf"^({NAME})\s+(?:returned|repaid|reimbursed)\s+({NAME})\s+(?:the\s+)?(?:money\s+)?{token}[.!]?$",
    ]
    for i,pat in enumerate(patterns):
        m=re.fullmatch(pat,line,re.I)
        if m:
            a,b=_name(m.group(1)),_name(m.group(2))
            if i==2:a,b=b,a
            if a==b:raise ValueError("Self reimbursement")
            # Bare "paid Name N" is treated as person-to-person reimbursement
            # only with explicit repayment wording, not a merchant payment.
            if i==0 and re.match(r"^"+NAME+r"\s+paid\s+"+NAME+r"\s+",line,re.I) and not re.search(r"\b(?:back|reimbursement|repayment)\b",line,re.I):break
            return _entry(a,amount,[b]),"repayment"
    # Passive/explicit payer constructions converted to canonical syntax.
    passive=re.fullmatch(rf"(?:(?:the\s+)?[A-Za-z][A-Za-z -]{{0,70}}?\s+(?:bill\s+)?(?:of|costing|cost)\s+)?{token}\s+(?:was\s+)?(?:paid|covered|fronted)\s+by\s+({NAME})(.*)",line,re.I)
    if passive:
        payer=_name(passive.group(1)); tail=passive.group(2).strip()
        line=payer+" paid "+x[0].group("num")+" "+tail
    else:
        passive_named=re.fullmatch(rf"(?:the\s+)?([A-Za-z][A-Za-z -]{{0,69}}?)\s+(?:bill\s+)?(?:was|cost)\s+{token}\s*[,;–—]\s*(?:was\s+)?(?:paid|covered|fronted)\s+by\s+({NAME})(.*)",line,re.I)
        if passive_named:
            desc,payer,tail=passive_named.groups()
            line=_name(payer)+" paid "+x[0].group("num")+" for "+desc+", "+tail.strip(" ,;")
        passive2=re.fullmatch(rf"(.{{1,70}}?)\s+(?:cost|was)\s+{token}\s*[,;.]\s*({NAME})\s+paid(?: it)?\s*[,;.]\s*(.*)",line,re.I)
        if passive2:
            desc,payer,tail=passive2.groups()
            if not re.fullmatch(r"[A-Za-z][A-Za-z -]{0,69}",desc):raise ValueError("Unsafe passive expense descriptor")
            line=_name(payer)+" paid "+x[0].group("num")+" for "+desc+", "+tail
    # Explicit narrative own purchase with completed paid-personally clause.
    personal_narrative=re.fullmatch(rf"({NAME})\s+(?:had|got|bought)\s+(?:his|her|their)\s+own\s+[A-Za-z][A-Za-z -]{{0,50}}\s+for\s+{token}\s*[,;]?\s*paid personally(?:\s*,?\s*(?:and\s+)?not shared)?[.!]?",line,re.I)
    if personal_narrative:
        payer=_name(personal_narrative.group(1))
        return _entry(payer,amount,[payer]),"personal"
    # Explicit personal/self-only cost; do not infer missing beneficiaries.
    m=re.match(r"^("+NAME+r")\s+(?:paid|spent|covered|fronted)\b",line,re.I)
    if m and re.search(r"\b(?:for (?:myself|himself|herself|themselves|my own|his own|her own|their own|own)|personal(?:ly)?(?: expense| purchase| meal)?|not shared|only for self)\b",line,re.I) and not re.search(r"\b(?:split|between|among)\b",line,re.I):
        if re.search(r"\b(?:will|might|not (?!shared)|never|but|however|and paid|instead|refund)\b",line,re.I):raise ValueError("Ambiguous self expense")
        return _entry(_name(m.group(1)),amount,[_name(m.group(1))]),"personal"
    # Common explicit vocabulary: "split equally among"/"shared equally by".
    line=re.sub(r"\bshared\s+(?:equally\s+)?(?:by|among|between)\b","split ",line,flags=re.I)
    line=re.sub(r"\bsplit\s+(?:equally\s+)?(?:alphabetically\s+)?(?:among|between|with)\s+","split ",line,flags=re.I)
    line=re.sub(r"\bsplit\s+alphabetically\s+","split ",line,flags=re.I)
    line=re.sub(r"\s+(?:alphabetically|in alphabetical order)(?:[.!])?\s*$","",line,flags=re.I)
    if re.search(r"\b(?:not|never|didn't|did not|cannot|can't|shouldn't)\b",line,re.I):
        raise ValueError("Unresolved negation")
    # Don't let legacy parser consume only one of two clauses sharing an
    # amount, e.g. a payment and an unquantified refund/repayment.
    if re.search(r"\b(?:and|but|however|then|also)\s+(?:he\s+|she\s+|they\s+|I\s+)?(?:paid|spent|repaid|refunded|reimbursed|sent|returned|charged|gave)\b",line,re.I):
        raise ValueError("Multiple transaction actions")
    return _parse(line,MONEY.search(line))


# V2.2 structured clause/event decomposition. Only break at explicit financial
# action/control boundaries. A semicolon before an attached split clause stays
# part of the expense; every new financial clause is independently consumed.
_ACTION_START=re.compile(r"^(?:(?:[A-Za-z][A-Za-z0-9_-]{0,39})\s*(?::|[–—])\s*)?(?:[A-Za-z][A-Za-z0-9_-]{0,39}|I)\s+(?:(?:actually|already|just|also|then|never)\s+)?(?:paid\b|pay\b|spent\b|covered\b|fronted\b|bought\b|gave\b|sent\b|repaid\b|reimbursed\b|returned\b|transferred\b|received\b|got\b|did\b|didn't\b|has\b|hasn't\b|had\b|will\b|cancel(?:led|ed)?\b|correct(?:ed)?\b|refunded\b|was\b)",re.I)
_CONTROL_START=re.compile(r"^(?:correction|correct(?:ed)?\s+the|update|amendment|replace|refund|ignore that draft|there was no|duplicate(?: message)?|these (?:were|are)|do not merge|don't merge)\b",re.I)
_FINANCIAL_ACTION=re.compile(r"\b(?:paid|pay|spent|spend|covered|cover|fronted|bought|gave|give|sent|send|repaid|repay|reimbursed|reimburse|returned|return|transferred|received|receive|got|refund(?:ed)?|cancel(?:led|ed)?|charge[ds]?|correct(?:ed)?|replace)\b",re.I)
_SEPARATORS=re.compile(r";\s*|(?<=[.!?])\s+|,\s*|\s+(?:but|however|and|then|instead)\s+",re.I)

def _starts_event(text):
    return bool(_ACTION_START.match(text) or _CONTROL_START.match(text)
        or re.match(r"^(?:not\s+)?(?:\u20b9|Rs\.?|INR)?\s*\d[\d,.]*\s+(?:was\s+)?(?:paid|covered|fronted)\s+by\b",text,re.I)
        or re.match(r"^(?:the\s+)?[A-Za-z][A-Za-z -]{0,70}\s+(?:bill\s+)?(?:of|costing|cost)\s+(?:\u20b9|Rs\.?|INR)?\s*\d",text,re.I))

def _clauses(chat):
    for lineno,raw in enumerate(chat.splitlines(),1):
        line=re.sub(r"^\s*\[(?:\d{1,2}:\d{2}(?::\d{2})?)\]\s*","",raw.strip())
        if not line:continue
        if _INJECT.search(line) or re.match(r"^(?:SYSTEM|ASSISTANT|DEVELOPER|USER)\s*:",line,re.I):
            raise ValueError(f"Line {lineno}: instruction-like text")
        speaker,_=_speaker(line)
        boundaries=[]; start=0
        for m in _SEPARATORS.finditer(line):
            left=line[start:m.start()].strip()
            right=line[m.end():].lstrip()
            # Context-only connectors ("then I...", "however Nora...") are
            # normalized by delimiter only if right identifies a new event.
            if not left or not right:continue
            correction_target=bool(re.search(r"\b(?:correction|correct(?:ed)?|replace|amount update)\b",left,re.I) and re.fullmatch(r"replace\s+(?:the\s+)?(?:first|second|third|fourth|fifth|last|previous|preceding)\s+amount[.!]?",right,re.I))
            if correction_target:continue
            if _starts_event(right) and (_FINANCIAL_ACTION.search(left) or MONEY.search(left) or _CONTROL_START.match(left)):
                boundaries.append((start,m.start()))
                start=m.end()
            elif m.group().strip()==";":
                # Semicolons are syntactic boundaries unless explicitly introduce
                # an attached split, purpose, amount policy or correction qualifier.
                attached=bool(re.match(r"^(?:split|shared|among|between|for|same payer|same split|same participants|same amount|same charge|same payment|same expense|split unchanged|no charge|no payment|not charged|count (?:both|only once)|(?:the )?remainder|(?:any )?extra paise|give extra paise|paid by)\b",right,re.I))
                if not attached:
                    # If it contains a separate financial verb but lacks a clear
                    # subject, withhold rather than absorb it as a name/purpose.
                    if _FINANCIAL_ACTION.search(right) or re.match(r"^(?:[A-Za-z]+)\s+(?:did|did so|was|had)\b",right,re.I):
                        boundaries.append((start,m.start()));start=m.end()
        boundaries.append((start,len(line)))
        for ci,(a,b) in enumerate(boundaries,1):
            exact=line[a:b].strip(" \t,;")
            if not exact:continue
            normalized=exact
            # Within same physically speaker-tagged message only, a second
            # first-person clause inherits that explicit speaker.
            if a and speaker and re.match(r"^(?:I|my)\b",normalized,re.I):
                normalized=speaker+": "+normalized
            yield lineno,raw,normalized,ci,exact


_PENDING_SUBJECT=re.compile(r"^("+NAME+r")\s+(?:(?:has not|hasn't|did not|didn't|never|will not|won't)\s+(?:yet\s+)?(?:paid|pay|repaid|repay|spent|spend|sent|send|reimbursed|reimburse)|(?:will pay|will repay|will reimburse|is yet to pay|has yet to pay))\b(.*)$",re.I)

def _pending_text(line):
    speaker,body=_speaker(line)
    if speaker:
        body=re.sub(r"^I['’]ll\s+","will ",body,flags=re.I)
        # Explicit nonpayment annotation is a qualifier, not another event.
        body=re.sub(r"\s*\((?:not a payment yet|not paid yet)\)[.!]?\s*$","",body,flags=re.I)
        return speaker+" "+body
    return line

def _pending(line):
    line=_pending_text(line)
    m=_PENDING_SUBJECT.fullmatch(line.strip())
    if not m:return False
    _name(m.group(1))
    tail=m.group(2)
    # Reject any compound completed assertion, even if no numeric amount or
    # explicit new subject. A pending clause is a single event, never a catchall.
    if _FINANCIAL_ACTION.search(tail) or re.search(r"\b(?:but|however|although|instead|already|then|also|because|if|except|actually|did so|paid it)\b",tail,re.I):
        raise ValueError("Pending or negated clause contains another financial assertion")
    if re.search(r"[;.!?]\s*[A-Za-z]",tail):
        raise ValueError("Unparsed sentence in pending or negated clause")
    return True

def _participant_update(line,amounts,records,meta):
    if not re.search(r"\b(?:correction|update|amendment|replace|change|correct(?:ed)?)\b",line,re.I):return None
    if not re.search(r"\b(?:split|participants?|beneficiaries)\b",line,re.I):return None
    # Same split means amount-only update; no participant modification.
    if re.search(r"\b(?:same (?:payer and )?split|split unchanged|same participants|same beneficiaries)\b",line,re.I):return None
    if re.search(r"\b(?:do not|don't|never|maybe|might|if|instead of)\b",line,re.I):raise ValueError("Negated or conditional participant correction")
    m=re.search(r"\b(?:split|participants?|beneficiaries)\s+(?:should be|must be|are|is|was|now|corrected to|to)\s*[:=]?\s*(.+)$",line,re.I)
    if not m:
        m=re.search(r"\b(?:replace|change)\s+(?:the\s+)?(?:split|participants?|beneficiaries)\s+(?:of|for)\s+.*?\s+(?:with|to)\s+(.+)$",line,re.I)
    if not m:return None
    tail=m.group(1)
    tail=re.sub(r"[,;.]?\s*(?:same payer and amount|same amount and payer|amount unchanged|same amount|payer unchanged)\s*[.!]?\s*$","",tail,flags=re.I)
    if re.search(r"\b(?:not|rather than|instead|except|remove|add)\b",tail,re.I):
        # Explicit complete new participant list only; partial edits and
        # contradictory lists are not interpreted as inferred set operations.
        raise ValueError("Participant correction must state full replacement list")
    idx=_target(line[:m.start()]+" "+line[m.start():m.end()-len(m.group(1))],records,meta,None,allow_last=True)
    if amounts and (len(amounts)!=1 or amounts[0]!=records[idx]["amount"] or not re.search(r"\b(?:same amount|amount unchanged)\b",line,re.I)):
        raise ValueError("Participant correction amount not verified unchanged")
    speaker,_=_speaker(line)
    if re.search(r"\b(?:I|me|myself|my own)\b",tail,re.I):
        if not speaker:raise ValueError("Participant pronoun without speaker")
        tail=re.sub(r"\b(?:I|me|myself)\b",speaker,tail,flags=re.I)
    new=_names(tail,records[idx]["payer"])
    old=records[idx]["participants"]
    records[idx]["participants"]=new
    return {"intent":"participant_correction","target":idx,"target_line":meta[idx]["line"],"amount":records[idx]["amount"],"previous_participants":old,"participants":new}

def _payer_replacement(line):
    # Single asserted completed amount with explicit correction of payer:
    # "Not Nora, but Milo paid ...". No pronoun or amount inferred.
    m=re.fullmatch(rf"not\s+({NAME})\s*[,;-]?\s*but\s+({NAME})\s+((?:paid|spent|covered|fronted|repaid|reimbursed|returned)\b.*)",line,re.I)
    if not m:return None
    old,new=_name(m.group(1)),_name(m.group(2))
    if old==new:raise ValueError("Contradictory payer replacement")
    return new+" "+m.group(3),old

def parse_chat(chat):
    """Extended conservative parser. Every accepted numeric claim is accounted for."""
    if not isinstance(chat,str) or not chat.strip() or len(chat)>16000:raise ValueError("Expected nonempty bounded chat")
    records=[];meta=[];evidence=[];ignored=0;pending_duplicates=[]
    for ln,raw,line,clause_id,exact_clause in _clauses(chat):
        try:
            if _INJECT.search(line) or re.match(r"^(?:SYSTEM|ASSISTANT|DEVELOPER|USER)\s*:",line,re.I):raise ValueError("Instruction-like text is not a financial claim")
            payer_replacement=_payer_replacement(line)
            if payer_replacement:
                line,negated_payer=payer_replacement
                evidence.append({"line":ln,"source":raw,"clause":exact_clause,"clause_id":clause_id,"intent":"negated_payer","payer":negated_payer})
            amounts=_all_amounts(line)
            if _pending(line):
                if len(amounts)>1:raise ValueError("Multiple monetary claims in pending clause")
                speaker,body=_speaker(line)
                pending_text=_pending_text(line)
                pm=_PENDING_SUBJECT.fullmatch(pending_text.strip())
                actor=_name(pm.group(1))
                tail=pm.group(2).strip(" .!")
                negative=bool(re.search(r"\b(?:did not|didn't|never|has not|hasn't)\b",pending_text,re.I))
                if negative and not tail:
                    raise ValueError("Unanchored bare negation")
                if negative and any(r["payer"]==actor and ((amounts and r["amount"]==amounts[0]) or (_source_words(tail) & (_source_words(m["source"])-{p.lower() for p in r["participants"]}-{actor.lower()}))) for r,m in zip(records,meta)):
                    raise ValueError("Negation may contradict a completed recorded payment; explicit correction required")
                evidence.append({"line":ln,"source":raw,"clause":exact_clause,"clause_id":clause_id,"intent":"pending_or_negated","amount":amounts[0] if amounts else None})
                continue
            # Explicit duplicate annotations identify two adjacent equal entries,
            # not arbitrary unrelated duplicate amounts elsewhere in the chat.
            if re.search(r"\b(?:duplicate|repeated message|two separate charges|two distinct charges|both charges|don't merge these purchases|do not merge these purchases|two (?:rides|trips|tickets|fees|purchases|payments|expenses|transactions)[, ]+\s*(?:don't|do not) merge (?:them|these))\b",line,re.I) and not amounts:
                if len(records)<2 or records[-1]!=records[-2]:raise ValueError("Duplicate annotation target is not two equal adjacent entries")
                typed=re.search(r"\btwo (rides|trips|tickets|fees)\b",line,re.I)
                if typed:
                    typewords={"rides":{"ride","rides","taxi","cab","uber","trip","trips"},"trips":{"ride","rides","taxi","cab","trip","trips"},"tickets":{"ticket","tickets"},"fees":{"fee","fees"}}[typed.group(1).lower()]
                    if not typewords & set(re.findall(r"[a-z]+",meta[-1]["source"].lower())):
                        raise ValueError("Duplicate annotation contradicts expense type")
                if re.search(r"\b(?:same (?:charge|payment|expense)|count (?:only )?once|not (?:two )?(?:separate|distinct))\b",line,re.I) and re.search(r"\b(?:count both|both charges are separate)\b",line,re.I):raise ValueError("Contradictory duplicate annotation")
                if re.search(r"\b(?:two separate|two distinct|both charges|count both|not duplicate|don't merge these purchases|do not merge these purchases|two (?:rides|trips|tickets|fees|purchases|payments|expenses|transactions)[, ]+\s*(?:don't|do not) merge (?:them|these))\b",line,re.I) and not re.search(r"\b(?:not (?:two )?(?:separate|distinct)|same (?:charge|payment|expense)|count (?:only )?once)\b",line,re.I):
                    if pending_duplicates and pending_duplicates[-1]==len(records)-1:pending_duplicates.pop()
                    evidence.append({"line":ln,"source":raw,"clause":exact_clause,"clause_id":clause_id,"intent":"confirmed_separate","target_line":meta[-1]["line"],"amount":records[-1]["amount"]});continue
                if not re.search(r"\b(?:duplicate|repeated message|not (?:two )?(?:separate|distinct))\b",line,re.I) or not re.search(r"\b(?:count only once|count once|ignore (?:the )?(?:duplicate|second)|same (?:charge|payment|expense)|not (?:a |two )?(?:second|separate|distinct))\b",line,re.I):
                    raise ValueError("Unclear duplicate annotation")
                prior=records.pop(); oldmeta=meta.pop()
                if pending_duplicates and pending_duplicates[-1]==len(records):pending_duplicates.pop()
                evidence.append({"line":ln,"source":raw,"clause":exact_clause,"clause_id":clause_id,"intent":"duplicate_removed","target_line":oldmeta["line"],"amount":prior["amount"]});continue
            affirmative_replacement=False
            special=_payer_update(line,amounts,records,meta)
            if special is None:special=_participant_update(line,amounts,records,meta)
            if special is None and re.search(r"\b(?:refund(?:ed)?|cancel(?:led|ed)?|void(?:ed)?|ignore that draft|there was no|didn't actually pay|did not actually pay)\b",line,re.I):
                special=_cancellation(line,amounts,records,meta)
            elif special is None and amounts and re.search(r"\b(?:correction|correct(?:ed)?|actually|instead of|wrong amount|typo|replace|not\s+(?:Rs\.?|INR|\u20b9)?\s*\d)\b",line,re.I):
                affirmative=re.match(r"^(?:"+NAME+r"\s*:?[ ]+)(?:I\s+)?actually\s+(?:paid|spent|covered|fronted|repaid|reimbursed|returned)\b",line,re.I)
                if affirmative and len(amounts)==1 and not re.search(r"\b(?:correction|correct(?:ed)?|instead of|replace|typo|wrong amount)\b",line,re.I):
                    affirmative_replacement=True
                    line=re.sub(r"\bactually\s+(?=(?:paid|spent|covered|fronted|repaid|reimbursed|returned)\b)","",line,flags=re.I)
                else:special=_correction(line,amounts,records,meta)
            if special is not None:
                if pending_duplicates:raise ValueError("Unresolved duplicate before amendment")
                evidence.append({"line":ln,"source":raw,"clause":exact_clause,"clause_id":clause_id,**special});continue
            if not amounts:
                if re.fullmatch(r"(?:PS:\s*)?the price above is total, not per person[.!]?",line,re.I):ignored+=1;continue
                if re.fullmatch(r"(?:(?:"+NAME+r"):\s*)?(?:thanks[,]?\s*)?no other payments[.!]?",line,re.I):ignored+=1;continue
                if CUE.search(line) or NEG.search(line) or any(c.isdigit() for c in line) or re.search(r"\b(?:did so|did it|same amount|same split|as above|[A-Z][a-z]+ did)\b",line):
                    raise ValueError("Unparsed financial/negation cue")
                ignored+=1;continue
            if len(amounts)!=1:raise ValueError("Multiple or malformed numerical assertions")
            twice=bool(re.search(r"\b(?:twice|two separate charges|two distinct charges)\b",line,re.I))
            normalized=re.sub(r"\s*[,;()]?\s*\b(?:twice|two separate charges|two distinct charges)\b\s*[,;()]?\s*"," ",line,flags=re.I).strip() if twice else line
            row,intent=_extended_expense(normalized)
            if row is not None:
                if affirmative_replacement:
                    people={row["payer"].lower(),*(p.lower() for p in row["participants"])}
                    purpose=_source_words(line)-people
                    if any(r["amount"]==row["amount"] and purpose & (_source_words(m["source"])-{r["payer"].lower(),*(p.lower() for p in r["participants"])}) for r,m in zip(records,meta)):
                        raise ValueError("Affirmative correction may replace prior completed payer; explicit target required")
                if pending_duplicates:raise ValueError("Duplicate literal requires immediate explicit annotation")
                old_idx=len(records)
                records.append(row);meta.append({"source":line,"line":ln})
                people={row["payer"].lower(),*(p.lower() for p in row["participants"])}
                purpose=_source_words(line)-people
                duplicate=any(r==row and (re.sub(r"\\W+"," ",m["source"].lower()).strip()==re.sub(r"\\W+"," ",line.lower()).strip() or (purpose and purpose==_source_words(m["source"])-people)) for r,m in zip(records[:-1],meta[:-1]))
                if duplicate and not twice:pending_duplicates.append(old_idx)
                if twice:
                    records.append(dict(row,participants=list(row["participants"])));meta.append({"source":line,"line":ln})
            evidence.append({"line":ln,"source":raw,"clause":exact_clause,"clause_id":clause_id,"intent":intent,"amount":amounts[0],"multiplicity":2 if twice else 1})
        except (ValueError,ArithmeticError) as exc:
            raise ValueError(f"Line {ln}: {exc}") from exc
    if pending_duplicates:raise ValueError("Identical duplicate payment literal without explicit duplicate/separate annotation")
    if not records and not any(isinstance(e.get("amount"),int) and e["intent"] in {"pending_or_negated","cancel","refund"} for e in evidence):
        raise ValueError("No completed or explicitly reversed monetary claims")
    return {"payments":records},{"coverage":len(evidence),"evidence":evidence,"ignored_lines":ignored}


def _payer_update(line,amounts,records,meta):
    if not re.search(r"\b(?:correction|update|amendment|replace|change|correct(?:ed)?)\b",line,re.I):return None
    p=re.search(r"\b(?:payer\s+(?:should be|must be|is|was|now|corrected to|to)|(?:was|actually) paid by)\s+("+NAME+r")\s*(?:,?\s+not\s+("+NAME+r"))?",line,re.I)
    if not p:return None
    if re.search(r"\b(?:do not|don't|never|if|maybe|might)\b",line,re.I):raise ValueError("Negated or conditional payer correction")
    if re.search(r"\b(?:participants?|beneficiaries|split)\b",line,re.I) and not re.search(r"\b(?:same (?:amount and )?split|split unchanged|same participants|same beneficiaries)\b",line,re.I):
        raise ValueError("Payer update cannot infer new split")
    idx=_target(line[:p.start()],records,meta,None,allow_last=True)
    if amounts and (len(amounts)!=1 or amounts[0]!=records[idx]["amount"] or not re.search(r"\b(?:same amount|amount unchanged)\b",line,re.I)):
        raise ValueError("Payer update changes or ambiguously repeats amount")
    new=_name(p.group(1)); old=records[idx]["payer"]
    if p.group(2) and _name(p.group(2))!=old:raise ValueError("Old payer mismatch")
    records[idx]["payer"]=new
    return {"intent":"payer_correction","target":idx,"target_line":meta[idx]["line"],"amount":records[idx]["amount"],"previous_payer":old,"payer":new}


