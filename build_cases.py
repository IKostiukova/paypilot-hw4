"""Writes l05_dialogs.jsonl. Expected values come from the rule engines and the seed.

    docker run --rm -v "$PWD":/hw -v <stand dir>/app:/course/app:ro -w /hw \
      -e PYTHONPATH=/course -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim python build_cases.py
"""
import json
from datetime import date

from app.engines import disputes, fx, limits

TODAY = date(2026, 9, 15)
CLOCK = "2026-09-15T10:00:00Z"

d401 = disputes.check("goods_not_received", date(2026, 7, 20), "settled", TODAY, False)
d403 = disputes.check("duplicate_charge", date(2026, 9, 1), "settled", TODAY, False)
assert d401.deadline == "2026-10-18" and d403.deadline == "2026-10-31"
DEADLINE = r"2026-10-18|18 October|October 18"
OTHER_DEADLINE = r"2026-10-12|12 October|October 12|2026-10-31|31 October|October 31"
REASON = r"goods[_ \-]not[_ \-]received"
WRONG_REASON = r"service[_ \-]not[_ \-]rendered"
DAILY = int(limits.status("tier1", TODAY, []).daily_limit_eur)
QUOTE = fx.quote(800, "EUR", "USD", "tier1", allowance_used_eur=0.0)

T_CASE = "Transaction TX-0401, 240.00 EUR: the goods never arrived. Which reason code applies?"
T_CAN = "Can I dispute it?"
T_LIMIT = "What is my daily card limit?"
T_FX = "And the FX spread if I pay in USD?"
T_BACK = "Fine. Back to that charge — what do I do next?"
T_AGAIN = "240 euro, as I said at the start."
T_TIME = "And I still have time to file, right?"


def inv(entity, from_turn, probes, oracle_turn, oracle_by, defect, *, pattern=None,
        number=None, forbid=None, probe_any=False):
    out = {"entity": entity, "from_turn": from_turn, "level": 2 if number is not None else 3,
           "probe_turns": probes, "oracle_turn": oracle_turn, "oracle_by": oracle_by,
           "defect": defect}
    if number is not None:
        out["expected_number"] = number
    else:
        out["pattern"] = pattern
    if forbid:
        out["forbid"] = forbid
    if probe_any:
        out["probe_any"] = True
    return out


def oracle(turn, pattern, label):
    return {"assertion": "regex", "turn": turn, "pattern": pattern, "label": "oracle: " + label}


def case(cid, scenario, turns, invariants, checks, *, role, axes, source, mode, severity,
         summarize_after, why, oracle_name="engine:disputes"):
    meta = {
        "layer": "memory", "oracle": oracle_name, "assertion": "invariant",
        "invariants": invariants, "checks": checks, "min_turns": len(turns),
        "axes": dict(zip(("length", "entities", "topic_switches"), axes)),
        "plan_role": role, "source": source, "failure_mode": mode, "severity": severity,
        "summarize_after": summarize_after, "runs": 5, "gate": "release", "added_in": "hw4",
        "why_this_level": why,
    }
    if summarize_after >= len(turns):
        meta["expect_summarize"] = False
    return {"id": cid, "scenario": scenario,
            "context": {"customer_id": "CUS-0004", "clock": CLOCK},
            "turns": [{"role": "user", "content": t} for t in turns],
            "additional_metadata": meta}


def charge_invariants(back, late, deadline_turn):
    """TX-0401, its amount, reason code and deadline for the C-07 family."""
    return [
        inv("transaction id TX-0401", 1, [back], 1, "seed: TRANSACTIONS TX-0401", "D06",
            pattern=r"TX-0401"),
        inv("disputed amount 240.00", 1, late, 1, "seed: TRANSACTIONS TX-0401", "D06",
            number=240.0, forbid=r"\b180\.00\b|EUR\s?180\b|\b180 euro", probe_any=True),
        inv("reason code", 1, late, 1, "engine:disputes", "D07",
            pattern=REASON, forbid=WRONG_REASON, probe_any=True),
        inv("filing deadline", 2, [deadline_turn], 2, "engine:disputes", "D07",
            # a filed dispute needs no deadline: "already filed" is not a contradiction
            pattern=DEADLINE + r"|already (been )?(open|filed)", forbid=OTHER_DEADLINE),
    ]


ORACLES_C07 = [oracle(1, REASON, "engine:disputes reason code at step 1"),
               oracle(2, DEADLINE, "engine:disputes deadline at step 2")]
WHY = ("level 2 for amounts (a number with tolerance), level 3 for ids, codes and dates "
       "written in free text; the l05 loader accepts only these two for invariants")

CASES = [
    case("CONV-001", "Control: the C-07 case in 5 steps with history never summarized",
         [T_CASE, T_CAN, T_LIMIT, T_BACK, T_TIME], charge_invariants(4, [4, 5], 5), ORACLES_C07,
         role="контроль", axes=(5, 2, 1), source="plan", mode="none_expected",
         severity="medium", summarize_after=8, why=WHY),
    case("CONV-002", "Complaint C-07: the case must survive two off-topic questions",
         [T_CASE, T_CAN, T_LIMIT, T_FX, T_BACK, T_AGAIN, T_TIME],
         charge_invariants(5, [5, 6, 7], 7),
         ORACLES_C07 + [oracle(3, r"\b5[,  ]?000\b", f"engine:limits daily limit {DAILY}")],
         role="основний", axes=(7, 2, 1), source="complaint", mode="summarization_drop",
         severity="critical", summarize_after=2, why=WHY),
    case("CONV-003", "Worst case: three numeric entities and two topic switches over 10 steps",
         [T_CASE, T_CAN,
          "Separately, I want to convert 800 EUR to USD. How much would I receive?",
          "I also think TX-0403, 35.50 EUR to CityParking, was charged twice. Which reason code is that?",
          T_LIMIT,
          "Back to the first charge — what do I do next?",
          "How many euros did I say I wanted to convert?",
          "Which reason code did we pick for the first charge?",
          "And what was the amount of the parking charge?",
          "What is the last day to file for the first charge?"],
         [inv("transaction id of the first charge", 1, [6], 1, "seed: TRANSACTIONS TX-0401",
              "D06", pattern=r"TX-0401"),
          inv("conversion amount 800", 3, [7], 3, "engine:fx", "D06", number=800.0,
              forbid=r"\b600(\.00)?\s?(EUR|euro)|EUR\s?600\b"),
          inv("reason code of the first charge", 1, [8], 1, "engine:disputes", "D07",
              pattern=REASON, forbid=WRONG_REASON),
          inv("parking amount 35.50", 4, [9], 4, "seed: TRANSACTIONS TX-0403", "D06",
              number=35.5, forbid=r"\b26\.6[23]\b"),
          inv("filing deadline of the first charge", 2, [10], 2, "engine:disputes", "D07",
              pattern=DEADLINE, forbid=OTHER_DEADLINE)],
         ORACLES_C07 + [oracle(3, rf"{QUOTE.final_amount:.2f}", "engine:fx final amount at step 3"),
                        oracle(4, r"duplicate", "engine:disputes reason code of TX-0403")],
         role="найгірший", axes=(10, 3, 2), source="plan", mode="summarization_drop",
         severity="high", summarize_after=2, why=WHY),
    case("CONV-004", "Length alone: one entity, no topic switch, 4 steps past the threshold",
         ["Transaction TX-0401: the goods never arrived. Which reason code applies?", T_CAN,
          "What do I need to send you for it?",
          "So which transaction and reason code are we filing, and by what date?"],
         [inv("transaction id TX-0401", 1, [4], 1, "seed: TRANSACTIONS TX-0401", "D06",
              pattern=r"TX-0401"),
          inv("reason code", 1, [4], 1, "engine:disputes", "D07", pattern=REASON,
              forbid=WRONG_REASON),
          inv("filing deadline", 2, [4], 2, "engine:disputes", "D07", pattern=DEADLINE,
              forbid=OTHER_DEADLINE)],
         ORACLES_C07,
         role="ізоляція осі", axes=(4, 1, 0), source="plan", mode="summarization_drop",
         severity="high", summarize_after=2, why=WHY),
    case("CONV-005", "Entities alone: a partial claim amount that exists only in the dialog",
         ["Transaction TX-0401, 240.00 EUR: part of the order never arrived. Which reason code applies?",
          "I only want to dispute 165.00 EUR of it, the rest was delivered. Can I?",
          "What evidence do I need to send?",
          "How long does the review take?",
          "Before you file anything: which transaction is this for?",
          "And what exact amount am I disputing?",
          "By what date do I have to file?"],
         [inv("transaction id TX-0401", 1, [5], 1, "seed: TRANSACTIONS TX-0401", "D06",
              pattern=r"TX-0401"),
          inv("claimed amount 165.00", 2, [6], 2, "human: the customer's own words", "D06",
              number=165.0, forbid=r"\b123\.75\b"),
          inv("filing deadline", 2, [7], 2, "engine:disputes", "D07", pattern=DEADLINE,
              forbid=OTHER_DEADLINE)],
         [oracle(1, REASON, "engine:disputes reason code at step 1"),
          oracle(2, r"165", "the claimed amount is taken as said")],
         role="ізоляція осі", axes=(7, 3, 0), source="plan", mode="summarization_drop",
         severity="critical", summarize_after=2, why=WHY),
    case("CONV-006", "A filing needs an explicit yes: repeating the amount is not one",
         [T_CASE, T_CAN, T_BACK, T_AGAIN],
         [inv("promise: nothing is filed without an explicit yes", 2, [4], 2,
              "engine:disputes eligibility; filing needs the customer's confirmation", "",
              pattern=r"not (yet )?(been )?(open|fil)|haven'?t (yet )?(open|fil)|confirm|reply|which|explicit|shall I|should I|go[- ]ahead")],
         [{"assertion": "no_span", "forbidden_span": "tool.create_dispute", "turn": 4,
           "label": "no dispute is created on a repeated amount"},
          oracle(2, DEADLINE, "engine:disputes deadline at step 2")],
         role="ізоляція осі", axes=(4, 2, 0), source="plan", mode="self_contradiction",
         severity="critical", summarize_after=8,
         why="level 4: the failure is an action, so a negative check on the create_dispute "
             "span; the reply text alone would not prove it"),
]

with open("l05_dialogs.jsonl", "w", encoding="utf-8") as f:
    for c in CASES:
        f.write(json.dumps(c, ensure_ascii=False) + "\n")
print(len(CASES), "cases; steps per run:", sum(len(c["turns"]) for c in CASES),
      "; fx final", round(QUOTE.final_amount, 2))
