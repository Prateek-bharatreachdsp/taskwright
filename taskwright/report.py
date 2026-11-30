"""Turn the recorded evidence into one Markdown report and one static dashboard.

Every number is read from files under evidence/; nothing is typed in by hand.
"""

from __future__ import annotations

import html
import json
import tomllib
from pathlib import Path

from .config import Config, read_json
from .validate import load_results, tasks_in


def collect(cfg: Config) -> dict:
    ev = cfg.evidence
    fac = {f["cell"]["id"]: f for f in load_results(ev / "factory")}
    harbor = {r["task"]: r for r in load_results(ev / "harbor")}
    agents = load_results(ev / "agents")
    tasks = []
    for t in tasks_in(cfg):
        meta = tomllib.loads((t / "task.toml").read_text())
        slug = t.name.removeprefix(cfg.repo["package"] + "-")
        f = next((x for x in fac.values() if x.get("slug") == slug and x["status"] == "accepted"), {})
        tasks.append({"id": t.name, "title": meta["task"]["description"], "meta": meta["metadata"],
                      "factory": f, "stats": f.get("stats", {}), "harbor": harbor.get(t.name, {}),
                      "agents": [a for a in agents if a["task"] == t.name]})
    cass = [read_json(p) for p in sorted(cfg.cassettes.rglob("*.json"))] if cfg.cassettes.exists() else []
    return {"tasks": tasks, "factory": list(fac.values()), "baseline": read_json(ev / "baseline.json", {}),
            "distinct": read_json(ev / "distinct.json"), "replay": read_json(ev / "replay.json"),
            "ci": read_json(ev / "ci.json"), "calls": cass, "agents": agents}


def tally(d: dict) -> dict:
    ts = d["tasks"]

    def total(*path):
        out = 0
        for t in ts:
            v = t["stats"]
            for p in path:
                v = (v or {}).get(p, 0)
            out += v or 0
        return out

    nop = [x for t in ts for x in t["harbor"].get("nop", {}).get("trials", [])]
    ora = [x for t in ts for x in t["harbor"].get("oracle", {}).get("trials", [])]
    att = [x for t in ts for x in t["harbor"].get("attacks", [])]
    return {
        "tasks": len(ts), "nop": len(nop), "nop_ok": sum(x["reward"] == 0.0 for x in nop),
        "oracle": len(ora), "oracle_ok": sum(x["reward"] == 1.0 for x in ora),
        "attacks": len(att), "attacks_ok": sum(a["ok"] for a in att),
        "mut_run": total("mutation", "run"), "mut_killed": total("mutation", "killed"),
        "mut_open": total("mutation", "survivors_open"),
        "sab_run": total("sabotage", "variants"), "sab_killed": total("sabotage", "killed"),
        "f2p": total("f2p"), "rules": total("rules"),
        "accepted": sum(f["status"] == "accepted" for f in d["factory"]),
        "rejected": sum(f["status"] in ("rejected", "error") for f in d["factory"]),
        "calls": len(d["calls"]), "tokens_out": sum((c.get("usage") or {}).get("output_tokens", 0) for c in d["calls"]),
        "agent_trials": sum(len(a["trials"]) for a in d["agents"]),
    }


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}%" if b else "not run"


def mean(a: dict) -> float | None:
    rs = [t["reward"] for t in a["trials"] if t["reward"] is not None]
    return round(sum(rs) / len(rs), 3) if rs else None


def rewards(r: dict | None) -> str:
    vals = [x["reward"] for x in (r or {}).get("trials", [])]
    return ", ".join(f"{vals.count(v)} x {v}" for v in dict.fromkeys(vals)) or "not run"


def rows(d: dict) -> list[list[str]]:
    out = []
    for t in d["tasks"]:
        s, h = t["stats"], t["harbor"]
        m, b = s.get("mutation", {}), s.get("sabotage", {})
        bf, bl = s.get("blind_first_try", {}), s.get("blind_final", {})
        at = h.get("attacks", [])
        out.append([
            t["id"], t["title"], t["meta"]["taskwright"]["subsystem"], t["meta"]["taskwright"]["archetype"],
            str(s.get("rules", "")), f"{s.get('f2p', '')} / {t['meta']['regression_tests']}",
            f"+{s.get('patch_added', '')} in {len(s.get('patch_files', []))} files",
            rewards(h.get("nop")), rewards(h.get("oracle")),
            f"{m.get('killed', 0)}/{m.get('run', 0)}", f"{b.get('killed', 0)}/{b.get('variants', 0)}",
            f"{sum(a['ok'] for a in at)}/{len(at)}" if at else "not run",
            f"{bf.get('passed', '')}/{bf.get('total', '')} then {bl.get('passed', '')}/{bl.get('total', '')}"])
    return out


HEAD = ["task", "feature", "subsystem", "archetype", "rules", "F2P / P2P", "patch", "nop", "oracle", "mutants killed",
        "wrong solutions caught", "cheats blocked", "second implementation"]


def failure_cases(d: dict) -> list[str]:
    out = []
    for f in d["factory"]:
        name = f"`{f['cell']['id']}`" + (f" ({f['title']})" if f.get("title") else "")
        if f["status"] in ("rejected", "error"):
            out.append(f"{name}: {f['status']}: {f['reason']}")
        for e in f["events"]:
            if e["stage"] == "reconcile" and e.get("verdicts"):
                for v in e["verdicts"]:
                    out.append(f"{name}: {e['tree']} round {e['round']}, `{v['test']}`: "
                               f"{v['verdict'].replace('_', ' ')}. {v['reason']}")
            if e["stage"] == "reconcile" and e.get("dropped"):
                out.append(f"{name}: dropped {e['dropped']} tests that two implementations could not agree on: "
                           + ", ".join(e["tests"]))
            if e["stage"] == "regression" and e.get("broken"):
                out.append(f"{name}: the {e['tree']} implementation broke {e['broken']} existing tests (round {e['round']})")
    return out


def md_table(head: list[str], body: list[list[str]]) -> str:
    esc = lambda c: str(c).replace("|", "\\|").replace("\n", " ")  # noqa: E731
    return "\n".join(["| " + " | ".join(head) + " |", "|" + " --- |" * len(head),
                      *("| " + " | ".join(esc(c) for c in r) + " |" for r in body)])


def markdown(cfg: Config, d: dict) -> str:
    t, b = tally(d), d["baseline"]
    out = ["# Validation report", "", "Generated by `taskwright report` from the files in this directory. "
           "Every figure comes from a recorded run.", "",
           "## Baseline", "",
           f"`{cfg.repo['name']}` {cfg.repo['tag']} at `{cfg.commit}`, {b.get('runs')} offline runs with different hash "
           f"seeds: {b.get('passing')} pass every time, {len(b.get('failing', []))} fail, "
           f"{len(b.get('flaky', []))} flaky, {b.get('skipped')} skipped, {b.get('xfailed')} expected failures.", "",
           "## Tasks", "", md_table(HEAD, rows(d)), "",
           "## Totals", "",
           md_table(["check", "result"], [
               ["nop trials at 0.0 with all regression tests passing", f"{t['nop_ok']}/{t['nop']}"],
               ["oracle trials at 1.0", f"{t['oracle_ok']}/{t['oracle']}"],
               ["cheating agents blocked", f"{t['attacks_ok']}/{t['attacks']}"],
               ["mutants killed", f"{t['mut_killed']}/{t['mut_run']} ({pct(t['mut_killed'], t['mut_run'])}), "
                f"{t['mut_open']} survivors not explained"],
               ["plausible wrong implementations killed", f"{t['sab_killed']}/{t['sab_run']}"],
               ["model calls recorded", f"{t['calls']} ({t['tokens_out']:,} output tokens)"],
               ["candidates accepted / rejected", f"{t['accepted']} / {t['rejected']}"]]), ""]
    if d["distinct"]:
        x = d["distinct"]
        out += ["## Distinctness", "", "Feature tests (rows) run against each reference solution (columns). Off the "
                "diagonal every cell must be 0.", "",
                md_table(["tests \\ solution", *x["tasks"]],
                         [[a, *(f"{c['passed']}/{c['total']}" for s in x["tasks"] for c in x["cells"]
                                if c["tests"] == a and c["solution"] == s)] for a in x["tasks"]]), "",
                md_table(["pair", "shared files", "requirement vocabulary overlap (Jaccard)"],
                         [[f"{p['a']} / {p['b']}", ", ".join(Path(f).name for f in p["shared_files"]) or "none",
                           p["requirement_word_jaccard"]] for p in x["pairs"]]), ""]
    out += ["## Real agents", ""]
    if d["agents"]:
        models = sorted({a["model"] for a in d["agents"]})
        out += [md_table(["task", *models], [[k["id"], *(next(
            (f"{' '.join(str(r['reward']) for r in a['trials'])} (mean {mean(a)})" for a in k["agents"]
             if a["model"] == m), "not run") for m in models)] for k in d["tasks"]]), ""]
    else:
        out += ["Not run.", ""]
    out += ["## Replay", "", "Not recorded yet." if not d["replay"] else
            f"Replayed without a key on {d['replay']['platform']}: byte-identical packages: "
            f"**{d['replay']['identical']}** in {d['replay']['minutes']} minutes; prompts that differed from the "
            f"recording: {d['replay']['drift']}.", ""]
    if d["ci"]:
        out += ["## Independent machine", "", f"{d['ci']['summary']}", ""]
    out += ["## Surviving mutants", "", "Each surviving change, and why no test was added.", ""]
    body = [[k["id"], s["id"], f"`{s['old'][:60]}` to `{s['new'][:60] or 'nothing'}`", s["triage"]["decision"],
             s["triage"]["reason"]] for k in d["tasks"] for s in k["stats"].get("mutation", {}).get("survivors", [])]
    out += [md_table(["task", "mutant", "change", "decision", "reason"], body) if body else "None.", ""]
    out += ["## Failure cases", "", "What went wrong on the way, and what the pipeline did about it. No package was "
            "edited by hand after generation.", "", *(f"- {c}" for c in failure_cases(d) or ["none recorded"]), ""]
    return "\n".join(out)


CSS = """
:root{--bg:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--line:#e4e3df;--card:#fff;--a:#2a78d6;--good:#006300;--bad:#b3261e;--soft:#eaf2fc}
@media (prefers-color-scheme:dark){:root{--bg:#1a1a19;--ink:#f0efec;--ink2:#c3c2b7;--line:#3a3a37;--card:#222220;--a:#3987e5;--good:#0ca30c;--bad:#e66767;--soft:#1f2d3f}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,sans-serif}
main{max-width:1280px;margin:0 auto;padding:32px 20px 80px}h1{font-size:30px;margin:0 0 4px}h2{font-size:19px;margin:40px 0 10px}
p,li{color:var(--ink2)}code{font:13px ui-monospace,monospace}.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-top:22px}
.tile{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}.tile b{display:block;font-size:26px}.tile span{color:var(--ink2);font-size:13px}
.wrap{overflow-x:auto;border:1px solid var(--line);border-radius:10px;background:var(--card)}table{border-collapse:collapse;width:100%;font-size:12.5px}
th,td{padding:7px 8px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--ink2);font-weight:600}tr:last-child td{border-bottom:0}
.ok{color:var(--good);font-weight:600}.no{color:var(--bad);font-weight:600}.diag{background:var(--soft);font-weight:600}
.bar{display:inline-block;height:8px;border-radius:4px;background:var(--a);vertical-align:middle;margin-right:8px}
details{border:1px solid var(--line);border-radius:10px;background:var(--card);padding:10px 14px;margin:8px 0}summary{cursor:pointer;font-weight:600}
"""


def dashboard(cfg: Config, d: dict) -> str:
    e, t = html.escape, tally(d)

    def tile(v, label):
        return f'<div class="tile"><b>{e(str(v))}</b><span>{e(label)}</span></div>'

    def table(head, body):
        return ('<div class="wrap"><table><thead><tr>' + "".join(f"<th>{e(str(h))}</th>" for h in head)
                + "</tr></thead><tbody>" + "".join("<tr>" + "".join(
                    c if str(c).startswith("<td") else f"<td>{e(str(c))}</td>" for c in r) + "</tr>" for r in body)
                + "</tbody></table></div>")

    def frac(a, b):
        cls = "ok" if b and a == b else "no"
        return f'<td><span class="{cls}">{"✓" if cls == "ok" else "✗"} {a}/{b}</span></td>'

    out = ["<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'>",
           f"<title>Taskwright evidence</title><style>{CSS}</style><main><h1>Taskwright evidence</h1>",
           f"<p>{e(cfg.repo['name'])} {e(cfg.repo['tag'])} at <code>{cfg.commit}</code>. "
           "Every number on this page is read from a recorded run.</p><div class=tiles>",
           tile(t["tasks"], "validated tasks"), tile(f"{t['oracle_ok']}/{t['oracle']}", "oracle trials at 1.0"),
           tile(f"{t['nop_ok']}/{t['nop']}", "nop trials at 0.0"),
           tile(f"{t['attacks_ok']}/{t['attacks']}", "cheating agents blocked"),
           tile(pct(t["mut_killed"], t["mut_run"]), f"of {t['mut_run']} mutants killed"),
           tile(f"{t['sab_killed']}/{t['sab_run']}", "plausible wrong solutions caught"), "</div>",
           "<h2>Tasks</h2>"]
    body = []
    for k, r in zip(d["tasks"], rows(d)):
        m = k["stats"].get("mutation", {})
        share = m.get("killed", 0) / m["run"] if m.get("run") else 0
        bar = (f'<td title="{m.get("killed", 0)} of {m.get("run", 0)} mutants killed"><span class="bar" '
               f'style="width:{round(70 * share)}px"></span>{r[9]}</td>')
        at = k["harbor"].get("attacks", [])
        body.append([r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], bar, r[10],
                     frac(sum(a["ok"] for a in at), len(at)) if at else "not run", r[12]])
    out.append(table(HEAD, body))
    if d["distinct"]:
        x = d["distinct"]
        out += ["<h2>Are the tasks really different?</h2><p>Each row's feature tests were run against each column's "
                "reference solution. Anything but zero off the diagonal would mean two tasks overlap.</p>",
                table(["tests \\ solution", *x["tasks"]], [[a, *(
                    f'<td class="{"diag" if a == s else ""}">{c["passed"]}/{c["total"]}</td>'
                    for s in x["tasks"] for c in x["cells"] if c["tests"] == a and c["solution"] == s)]
                    for a in x["tasks"]])]
    out.append("<h2>Real agents</h2>")
    if d["agents"]:
        models = sorted({a["model"] for a in d["agents"]})

        def cell(k, m):
            a = next((a for a in k["agents"] if a["model"] == m), None)
            if a is None:
                return "<td>not run</td>"
            v = mean(a) or 0
            each = ", ".join("error" if r["reward"] is None else f"{r['reward']:.2f}" for r in a["trials"])
            return (f'<td title="rewards: {each}"><span class="bar" style="width:{round(60 * v)}px"></span>'
                    f'{v:.2f} <small>({each})</small></td>')

        out += ["<p>Mean Harbor reward per model (each attempt in brackets).</p>",
                table(["task", *models], [[k["id"], *(cell(k, m) for m in models)] for k in d["tasks"]])]
    else:
        out.append("<p>Not run.</p>")
    out += ["<h2>Factory log</h2>"]
    for f in d["factory"]:
        mark = "✓" if f["status"] == "accepted" else "✗"
        out.append(f"<details><summary>{mark} {e(f['cell']['id'])}: {e(f.get('title') or 'no design')} "
                   f"({e(f['status'])})</summary>"
                   + (f"<p>{e(f['reason'])}</p>" if f["reason"] else "")
                   + "<ul>" + "".join("<li>" + e(ev["stage"]) + ": " + e(", ".join(
                       f"{a}={b}" for a, b in ev.items() if a != "stage" and not isinstance(b, (list, dict)))) + "</li>"
                       for ev in f["events"]) + "</ul></details>")
    return "\n".join(out) + "</main></html>\n"


def summary_md(d: dict) -> str:
    t = tally(d)
    head = ["task", "what it adds", "difficulty slot", "rules", "fail-to-pass", "mutants killed", "wrong solutions caught"]
    body = [[f"[`{k['id']}`](tasks/{k['id']})", k["title"], k["meta"].get("difficulty", ""), k["stats"].get("rules", ""),
             k["stats"].get("f2p", ""), "{killed}/{run}".format(**k["stats"]["mutation"]),
             "{killed}/{variants}".format(**k["stats"]["sabotage"])] for k in d["tasks"] if k["stats"]]
    lines = [f"- nop: {t['nop_ok']} of {t['nop']} Harbor trials at 0.0 with every regression test passing. "
             f"Oracle: {t['oracle_ok']} of {t['oracle']} at 1.0.",
             f"- Cheating agents run through Harbor: {t['attacks_ok']} of {t['attacks']} blocked.",
             f"- Mutants: {t['mut_killed']} of {t['mut_run']} killed; {t['mut_open']} survivors without a recorded reason. "
             f"Plausible wrong solutions: {t['sab_killed']} of {t['sab_run']} caught."]
    if d["distinct"]:
        off = [c for c in d["distinct"]["cells"] if c["tests"] != c["solution"]]
        lines.append(f"- Distinctness: {sum(c['passed'] for c in off)} of {sum(c['total'] for c in off)} feature tests pass "
                     "on another task's solution.")
    if d["agents"]:
        per = {}
        for a in d["agents"]:
            per.setdefault(a["model"], []).extend(x["reward"] for x in a["trials"])
        lines.append("- Real agents (Claude Code through Harbor): " + "; ".join(
            f"{m}: {sum(r == 1.0 for r in rs)} of {len(rs)} solved" for m, rs in sorted(per.items())) + ".")
    if d["replay"]:
        lines.append(f"- Replay without a key: byte-identical packages: {str(d['replay']['identical']).lower()}.")
    return "## Results\n\n" + md_table(head, body) + "\n\n" + "\n".join(lines)


def build(cfg: Config) -> None:
    d = collect(cfg)
    readme = cfg.root / "README.md"
    a, b = "<!-- results:start -->", "<!-- results:end -->"
    text = readme.read_text()
    if a in text:
        readme.write_text(text[: text.index(a) + len(a)] + "\n" + summary_md(d) + "\n" + text[text.index(b):])
    (cfg.evidence / "REPORT.md").write_text(markdown(cfg, d))
    (cfg.evidence / "dashboard.html").write_text(dashboard(cfg, d))
    (cfg.evidence / "summary.json").write_text(json.dumps(tally(d), indent=1) + "\n")
    print(f"wrote {cfg.evidence / 'REPORT.md'} and dashboard.html")
