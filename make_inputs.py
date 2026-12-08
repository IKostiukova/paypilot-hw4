"""Extracts the step inputs of the set run (history summary, retrieval, tools) from kit traces.

    python3 make_inputs.py <kit>/reports/traces/<stamp> <profile>
"""
import glob
import json
import os
import sys


def spans(tree):
    yield tree
    for child in tree.get("children", []):
        yield from spans(child)


out = {}
for path in glob.glob(os.path.join(sys.argv[1], "*.json")):
    x = json.load(open(path, encoding="utf-8"))
    all_spans = list(spans(x["trace"]))
    first = next(s for s in all_spans if s["name"] == "llm.call")
    prompt = first["attributes"].get("gen_ai.prompt")
    history = [m for m in json.loads(prompt)["messages"] if m["role"] != "system"][:-1] if prompt else None
    summary = next((s["attributes"]["summary.text"] for s in all_spans
                    if s["name"] == "agent.summarize"), None)
    out.setdefault(x["case"], {}).setdefault(x["run"], {})[x["turn"]] = {
        "user": x["user"], "answer": x["answer"], "summary_made_here": summary,
        "history_len": None if history is None else len(history),
        "history": history,
        "retrieval_fragments": [f["id"] for s in all_spans
                                for f in s.get("attributes", {}).get("retrieval.fragments", [])],
        "tools": [s["name"][5:] for s in all_spans if s["name"].startswith("tool.")],
    }
name = f"evidence/set-inputs-{sys.argv[2]}.json"
with open(name, "w", encoding="utf-8") as f:
    json.dump({c: {r: dict(sorted(t.items())) for r, t in sorted(runs.items())}
               for c, runs in sorted(out.items())}, f, ensure_ascii=False, indent=1)
print(name)
