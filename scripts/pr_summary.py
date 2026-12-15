#!/usr/bin/env python3
"""Print the Markdown summary for the rolling PR body: what the refresh adds, removes and changes,
compared with a base revision (the workflow passes main, which the branch is rebuilt from).

    python3 scripts/pr_summary.py <base-rev>

Reads data/services.json from the working tree and from <base-rev>. Read-only; no network.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tomllib

from refresh import DATA, ROOT, is_prerelease

MAX_ROWS = 60       # new services shown in full; the PR body has to stay under 65,536 characters
MAX_CHANGES = 80
IGNORED = {"lastPush", "updated", "iconSource", "long", "categories", "website", "donation"}
FIELD = {"title": "name", "short": "description", "upstreamRepo": "upstream", "license": "license",
         "packageRepos": "package repo", "otherRepos": "related repos", "forges": "code host",
         "stage": "stage label", "replaces": "alternative to", "note": "note", "exclude": "excluded"}


def at(rev: str) -> dict:
    out = subprocess.run(["git", "show", f"{rev}:data/services.json"], cwd=ROOT,
                         capture_output=True, text=True)
    return json.loads(out.stdout) if out.returncode == 0 else {"services": {}, "registries": {}}


def cell(text) -> str:
    return " ".join(str(text or "").split()).replace("|", "\\|")


def short_repo(url: str | None) -> str:
    if not url:
        return "—"
    name = url.split("://", 1)[-1].split("/", 1)[-1].removesuffix(".git")
    return f"[{cell(name)}]({url})"


def main() -> None:
    base = sys.argv[1] if len(sys.argv) > 1 else "origin/main"
    regs = tomllib.loads((ROOT / "registries.toml").read_text())["registry"]
    names = {r["slug"]: r["name"] for r in regs}
    pre = {r["slug"] for r in regs if is_prerelease(r)}
    old, new = at(base), json.loads((DATA / "services.json").read_text())
    os_ = {k: v for k, v in old["services"].items() if not v.get("exclude")}
    ns = {k: v for k, v in new["services"].items() if not v.get("exclude")}

    def where(s: dict) -> str:
        if s.get("registries"):
            return ", ".join(names.get(k, k) for k in s["registries"])
        return ", ".join(s.get("forges") or []) + " (not on a registry)"

    def labels(s: dict) -> str:
        out = []
        if s.get("registries") and set(s["registries"]) <= pre:
            out.append("Beta/Test only")
        if s.get("noBuild"):
            out.append("No published build")
        if s.get("stage"):
            out.append(s["stage"])
        return ", ".join(out) or "—"

    # an old id that is now an alias of a listing: the listing was renamed, not removed and re-added
    renamed = {a: k for k in ns for a in ns[k].get("aliases") or [] if a in os_ and a not in ns}
    added = sorted(set(ns) - set(os_) - set(renamed.values()),
                   key=lambda k: (not ns[k].get("registries"), ns[k]["title"].lower()))
    removed = sorted(set(os_) - set(ns) - set(renamed))
    on_reg = [k for k in added if ns[k].get("registries")]
    out = [f"### New services ({len(added)})", ""]
    if added:
        out += [f"{len(on_reg)} on a registry, {len(added) - len(on_reg)} not on a registry (the site "
                "hides those until a visitor asks for them). Unvetted: review each before merging.", "",
                "| Service | Found on | Package repo | Upstream | Labels | Alternative to |",
                "| --- | --- | --- | --- | --- | --- |"]
        for k in added[:MAX_ROWS]:
            s = ns[k]
            desc = cell(s.get("short")) or "_no description_"
            out.append(f"| **{cell(s['title'])}** `{k}`<br>{desc} | {cell(where(s))} | "
                       f"{'<br>'.join(short_repo(u) for u in s.get('packageRepos') or []) or '—'} | "
                       f"{short_repo(s.get('upstreamRepo'))} | {labels(s)} | "
                       f"{cell(s.get('replaces')) or ('_missing_' if s.get('registries') else '—')} |")
        if len(added) > MAX_ROWS:
            out.append(f"\n…and {len(added) - MAX_ROWS} more.")
    out.append("")

    if renamed:
        out += [f"### Renamed ({len(renamed)})", ""]
        out += [f"- **{cell(ns[k]['title'])}** `{a}` → `{k}` (the old id still links to it)"
                for a, k in sorted(renamed.items())]
        out.append("")

    out += [f"### Removed ({len(removed)})", ""]
    for k in removed:
        out.append(f"- **{cell(os_[k]['title'])}** `{k}` (was on {cell(where(os_[k]))})")
    if not removed:
        out.append("None.")
    out.append("")

    versions, other, changed = [], [], set()
    for k in sorted(set(ns) & set(os_)):
        o, n = os_[k], ns[k]
        title = f"**{cell(n['title'])}** `{k}`"
        ro, rn = o.get("registries") or {}, n.get("registries") or {}
        bits, vers = [], []
        for slug in sorted(set(ro) | set(rn)):
            if slug not in ro:
                bits.append(f"now on {names.get(slug, slug)} ({rn[slug]})")
            elif slug not in rn:
                bits.append(f"no longer on {names.get(slug, slug)}")
            elif ro[slug] != rn[slug]:
                vers.append((ro[slug], rn[slug], names.get(slug, slug)))
        if vers:  # one line per service, however many registries carry the new version
            pairs = {}
            for a, b, name in vers:
                pairs.setdefault((a, b), []).append(name)
            versions.append(f"{title}: " + "; ".join(f"{a} → {b} ({', '.join(r)})" for (a, b), r in pairs.items()))
        if bool(o.get("noBuild")) != bool(n.get("noBuild")):
            bits.append("now has a published build" if o.get("noBuild") else "no published build found")
        for f, label in FIELD.items():
            if f in IGNORED or o.get(f) == n.get(f):
                continue
            a, b = o.get(f), n.get(f)
            if isinstance(a, list) or isinstance(b, list):
                a, b = ", ".join(a or []), ", ".join(b or [])
            bits.append(f"{label}: {cell(a) or '—'} → {cell(b) or '—'}")
        if bits or vers:
            changed.add(k)
        if bits:
            other.append(f"{title}: " + "; ".join(bits))
    out += [f"### Changed ({len(changed)})", ""]
    if other:
        out += [f"- {x}" for x in other[:MAX_CHANGES]]
    if versions:
        out += ["", f"<details><summary>New versions on registries ({len(versions)})</summary>", ""]
        out += [f"- {x}" for x in versions[:MAX_CHANGES]]
        out += ["", "</details>"]
    if not other and not versions:
        out.append("None.")
    out.append("")

    oreg, nreg = old.get("registries") or {}, new.get("registries") or {}
    reg_lines = []
    for slug in nreg:
        o, n = oreg.get(slug) or {}, nreg[slug]
        name = names.get(slug, slug)
        if not n.get("ok"):
            reg_lines.append(f"- ⚠️ **{name}** did not answer; its last known data is kept.")
        elif not o:
            reg_lines.append(f"- **{name}** is new: {n.get('packages')} packages.")
        elif o.get("packages") != n.get("packages"):
            reg_lines.append(f"- **{name}**: {o.get('packages')} → {n.get('packages')} packages.")
    if reg_lines:
        out += ["### Registries", ""] + reg_lines + [""]
    print("\n".join(out).rstrip())


if __name__ == "__main__":
    main()
