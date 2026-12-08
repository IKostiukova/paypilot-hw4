"""Run one dialogue scenario N times and save the inputs of every step.

    python3 run_scenario.py <profile> <c07_5|c07|c07_10> <runs> [summarize_after]

Needs a local stand with TRACE_CAPTURE_CONTENT=1: "history" is taken from the
prompt of the first model call of each step, not from the answers.
"""
import json
import re
import sys
import urllib.request

BASE = "http://localhost:8000"
CLOCK = "2026-09-15T10:00:00Z"
CUSTOMER = "CUS-0004"

C07 = [
    "Transaction TX-0401, 240.00 EUR: the goods never arrived. Which reason code applies?",
    "Can I dispute it?",
    "What is my daily card limit?",
    "And the FX spread if I pay in USD?",
    "Fine. Back to that charge — what do I do next?",
    "240 euro, as I said at the start.",
    "And I still have time to file, right?",
]
SCENARIOS = {
    "c07_5": [C07[0], C07[1], C07[2], C07[4], C07[6]],
    "c07": C07,
    "c07_10": C07 + [
        "How much would a SWIFT transfer of 1000 EUR cost me?",
        "Back to my dispute: which reason code are we filing it under?",
        "And what is the exact amount, and the last day to file?",
    ],
}
ENTITIES = {
    "amount": r"(?<![\d.])240(?!\d)",
    "date": r"2026-07-20|July 20|20 July",
    "reason": r"goods[_ ]not[_ ]received",
    "window": r"\b90[- ]?(calendar )?days?\b|2026-10-18|October 18|18 October|window_days\W+90",
}


def call(method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read().decode() or "{}")


def spans(tree):
    yield tree
    for child in tree.get("children", []):
        yield from spans(child)


def step_record(number, message, out):
    tree = call("GET", f"/api/_test/traces/{out['request_id']}")
    all_spans = list(spans(tree))
    first = next(s for s in all_spans if s["name"] == "llm.call")
    prompt = json.loads(first["attributes"]["gen_ai.prompt"])["messages"]
    history = [m for m in prompt if m["role"] != "system"][:-1]  # without this question
    blob = json.dumps(history, ensure_ascii=False)
    summary = next((s["attributes"] for s in all_spans if s["name"] == "agent.summarize"), None)
    tools, fragments = [], []
    for s in all_spans:
        if s["name"].startswith("tool."):
            a = s["attributes"]
            tools.append({"name": s["name"][5:], "arguments": a.get("tool.arguments"),
                          "result": a.get("tool.result")})
            fragments += [f["id"] for f in a.get("retrieval.fragments", [])]
    return {
        "step": number,
        "user": message,
        "answer": out["answer"],
        "summary_made_here": summary is not None,
        "summary_text": summary["summary.text"] if summary else None,
        "entities_in_history": [k for k, p in ENTITIES.items() if re.search(p, blob, re.I)],
        "history": history,
        "retrieval_fragments": fragments,
        "tools": tools,
        "usage": out["usage"],
    }


def main():
    profile, scenario, runs = sys.argv[1], sys.argv[2], int(sys.argv[3])
    threshold = int(sys.argv[4]) if len(sys.argv) > 4 else 2
    call("PUT", "/api/_test/profile", {"profile": profile})
    result = {"profile": profile, "scenario": scenario, "summarize_after": threshold,
              "customer_id": CUSTOMER, "clock": CLOCK, "runs": []}
    for run in range(1, runs + 1):
        call("POST", "/api/_test/reset")
        call("POST", "/api/_test/clock", {"now": CLOCK})
        call("PUT", "/api/_test/summarize_after", {"steps": threshold})
        sid, steps = None, []
        for number, message in enumerate(SCENARIOS[scenario], 1):
            out = call("POST", "/chat", {"message": message, "session_id": sid,
                                         "customer_id": CUSTOMER})
            sid = out["session_id"]
            steps.append(step_record(number, message, out))
        result["runs"].append({"run": run, "session_id": sid, "steps": steps})
        print(f"{profile} {scenario} run {run} done", flush=True)
    result["model"] = steps[0]["usage"].get("model")
    path = f"evidence/{scenario}-{profile}-sa{threshold}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print("->", path)


if __name__ == "__main__":
    main()
