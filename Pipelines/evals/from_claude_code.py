"""
Turn saved Claude Code subagent transcripts into the raw files evals.judge reads.

    uv run --group eval python -m evals.from_claude_code --name claude-agents

Reads runs/<name>/agents.csv (question,setup,agent) and runs/<name>/transcripts/agent-<id>.jsonl, the full record as Claude Code wrote it.
Writes runs/<name>/raw/<question>-<setup>-1.json. Transcripts are only read.
"""

import argparse
import csv
import json
from datetime import datetime

from evals.run import HERE


def convert(path, question: str, setup: str) -> dict:
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    calls, results, usage, answer, models, prompt = {}, {}, {}, "", set(), None
    for d in lines:
        if d.get("type") not in ("user", "assistant"):
            continue
        m, at = d["message"], datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00"))
        content = m["content"] if isinstance(m["content"], list) else [{"type": "text", "text": m["content"]}]
        if d["type"] == "user" and prompt is None:
            prompt = content[0].get("text")
        if d["type"] == "assistant":
            models.add(m["model"])
            usage[m["id"]] = m["usage"]   # one message is written as several lines, each with the same usage
        for b in content:
            if b["type"] == "tool_use" and b["name"] == "SubagentHandback":
                answer = b["input"]["message"]
            elif b["type"] == "tool_use":
                calls[b["id"]] = (b["name"].split("__")[-1], b["input"], at)
            elif b["type"] == "tool_result":
                c = b["content"]
                results[b["tool_use_id"]] = (c if isinstance(c, str) else "\n".join(x.get("text", "") for x in c), bool(b.get("is_error")), at)
    times = [datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")) for d in lines if d.get("type") in ("user", "assistant")]
    asked = lambda u: u["input_tokens"] + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
    return {"question_id": question, "setup": setup, "repeat": 1, "model": ", ".join(sorted(models)), "at": min(times).isoformat(),
            "seconds": (max(times) - min(times)).total_seconds(), "prompt_tokens": sum(map(asked, usage.values())),
            "completion_tokens": sum(u["output_tokens"] for u in usage.values()), "cost": None, "prompt": prompt, "transcript": path.name,
            "tool_calls": [{"name": n, "arguments": json.dumps(a, ensure_ascii=False), "result": results.get(i, ("", True, at))[0],
                            "failed": results.get(i, ("", True, at))[1], "seconds": (results.get(i, ("", True, at))[2] - at).total_seconds()}
                           for i, (n, a, at) in calls.items()],
            "answer": answer, "status": "ok" if answer else "no answer"}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--name", required=True)
    folder = HERE / "runs" / p.parse_args().name
    (folder / "raw").mkdir(exist_ok=True)
    for r in csv.DictReader((folder / "agents.csv").open(encoding="utf-8")):
        path = folder / "transcripts" / f"agent-{r['agent']}.jsonl"
        if not path.exists():
            print(r["question"], r["setup"], "no transcript yet")
            continue
        run = convert(path, r["question"], r["setup"])
        (folder / "raw" / f"{r['question']}-{r['setup']}-1.json").write_text(json.dumps(run, ensure_ascii=False, indent=1), encoding="utf-8")
        print(r["question"], r["setup"], run["status"], len(run["tool_calls"]), "calls", f"{run['seconds']:.0f} s",
              f"{run['prompt_tokens'] + run['completion_tokens']:,} tokens")


if __name__ == "__main__":
    main()
