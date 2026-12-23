#!/usr/bin/env python3
"""Refresh the StartOS service directory.

1. Query every registry in registries.toml (JSON-RPC `package.index`) and write a trimmed
   snapshot per registry to data/registry-snapshot/<slug>.json. A registry that fails keeps
   its previous snapshot, so an outage never drops services from the list.
2. Search GitHub for public `*-startos` repositories, keep those pushed in the last 12 months
   and not archived, and classify each: a StartOS 0.4 package has a `startos/` directory at
   its root; a 0.3.x wrapper has a root `manifest.yaml` instead and is left out. Results are
   cached in data/repo-cache.json keyed by pushedAt, so unchanged repos cost no API calls.
   A cached repo the search leaves out is asked for directly, so a gap in the search results
   doesn't drop its listing; only a repo that is gone, private, archived or stale goes.
3. Merge both with the hand-written curated.toml into data/services.json and render README.md.

Standard library only. Needs a GitHub token in GITHUB_TOKEN or GH_TOKEN (falls back to
`gh auth token`). Only public repositories are ever searched (`is:public`).
"""
from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SNAP = DATA / "registry-snapshot"
INFO = DATA / "registry-info"
ICONS = DATA / "registry-icons"
# Date each service first appeared in the list. Kept for services that drop out, so one that comes
# back is not counted as new again.
FIRST_SEEN = DATA / "first-seen.json"
# Service icons, served by Pages next to the site. data/icons.json records where each came from, so
# an icon is fetched again only when its source changes (a new registry icon, a new push).
SITE_ICONS = ROOT / "docs" / "icons"
ICON_STATE = DATA / "icons.json"
ICON_FETCH_MAX = 8_000_000  # bytes to download; large PNGs are fine, they are scaled down
ICON_MAX = 400_000  # bytes to serve (an SVG is served as is)
ICON_RULES = 2  # raise when the icon code learns to find more, so services without one are tried again
REG_ICON_DATA: dict[str, bytes] = {}  # "sha256:<hex>" -> bytes, for registries that embed icons
NEW_DAYS = 7  # "added in the past week" window, ending on the data date
UA = "startos-service-directory-refresh"
# Images use absolute URLs: GitHub strips embedded (data:) images, and single-file viewers can't
# resolve relative paths. README.preview.md (gitignored) embeds them for offline viewing.
REPO_URL = "https://github.com/JesseMarkowitz/startos-service-directory"
SITE_URL = "https://jessemarkowitz.github.io/startos-service-directory/"
RAW_BASE = "https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/"
FORGE_URLS = {"GitHub": "https://github.com", "GitLab": "https://gitlab.com"}
ACTIVE_DAYS = 365


# ---------------------------------------------------------------- helpers

PRERELEASE = ("beta", "test")


# Words a package uses to call itself unfinished, earliest stage first. Only the name, the short
# description and the repo description are read: long descriptions mention "an experimental
# feature" too often. curated.toml `stage = "..."` overrides this; `stage = ""` clears a false match.
STAGES = [(r"pre-?alpha", "Pre-alpha"), (r"alpha", "Alpha"), (r"proof[- ]of[- ]concept", "Proof of concept"),
          (r"prototype", "Prototype"), (r"wip|work[- ]in[- ]progress", "Work in progress"),
          (r"experimental", "Experimental"), (r"beta", "Beta")]


def self_stage(*texts: str | None) -> str | None:
    for pat, label in STAGES:
        if any(re.search(rf"\b(?:{pat})\b", t or "", re.I) for t in texts):
            return label
    return None


def is_prerelease(reg: dict) -> bool:
    """A beta or test registry (registries.toml `channel`): pre-release builds meant for testers."""
    return reg.get("channel") in PRERELEASE


def http_json(url: str, body: dict | None = None, headers: dict | None = None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    h = {"User-Agent": UA, "Accept": "application/json"}
    if body is not None:
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def write_json(path: Path, obj) -> bool:
    """Write pretty JSON; return True if the content changed."""
    new = json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    old = path.read_text() if path.exists() else None
    if new != old:
        path.write_text(new)
        return True
    return False


def norm_repo(url: str | None) -> str | None:
    if not url:
        return None
    u = url.strip().rstrip("/")
    u = re.sub(r"\.git$", "", u)
    u = re.sub(r"/tree/[^/]+.*$", "", u)
    return u or None


def ver_key(v: str):
    """Rough ExVer ordering: drop a #flavor: prefix, compare all numbers in order."""
    v = re.sub(r"^#[^:]+:", "", v)
    pre = 0 if re.search(r"-(alpha|beta|rc)", v) else 1
    nums = [int(n) for n in re.findall(r"\d+", v.split("-")[0])]
    down = v.rsplit(":", 1)[-1] if ":" in v else "0"
    return (nums, pre, int(re.sub(r"\D", "", down) or 0))


def en(x) -> str | None:
    if isinstance(x, str):
        return x
    if isinstance(x, dict):
        return x.get("en_US") or x.get("en") or next(iter(x.values()), None)
    return None


# ---------------------------------------------------------------- registries

def fetch_registry(reg: dict) -> tuple[str, dict | None, str | None]:
    url = reg["url"].rstrip("/") + "/rpc/v0"
    try:
        res = http_json(url, {"id": 1, "jsonrpc": "2.0", "method": "package.index", "params": {}})
        if "error" in res:
            return reg["slug"], None, str(res["error"])[:200]
        idx = res["result"]
    except Exception as e:  # noqa: BLE001
        return reg["slug"], None, f"{type(e).__name__}: {e}"[:200]
    cats = {k: v.get("name", k) for k, v in (idx.get("categories") or {}).items()}
    out = {}
    for pid, pkg in idx.get("packages", {}).items():
        versions = pkg.get("versions") or {}
        if not versions:
            continue
        latest = max(versions, key=ver_key)
        m = versions[latest]
        icon = m.get("icon") or None
        if isinstance(icon, str) and icon.startswith("data:"):
            # Older registries embed the icon; keep the bytes for this run and a stable key.
            import base64
            import hashlib
            mm = re.match(r"data:image/(png|jpeg|jpg|svg\+xml|webp|gif);base64,(.+)", icon, re.S)
            if mm:
                raw = base64.b64decode(mm.group(2))
                ext = {"svg+xml": "svg", "jpeg": "jpg"}.get(mm.group(1), mm.group(1))
                icon = f"sha256:{hashlib.sha256(raw).hexdigest()}.{ext}"
                REG_ICON_DATA[icon] = raw
            else:
                icon = None
        desc = m.get("description") or {}
        out[pid] = {
            "title": m.get("title") or pid,
            "short": en((m.get("description") or {}).get("short")),
            "license": m.get("license"),
            "packageRepo": norm_repo(m.get("packageRepo")),
            "upstreamRepo": norm_repo(m.get("upstreamRepo")),
            "marketingUrl": m.get("marketingUrl"),
            "donationUrl": m.get("donationUrl"),
            "long": en(desc.get("long")),
            "icon": icon if isinstance(icon, str) else None,
            "version": latest,
            "published": max((x[1].get("publishedAt") or "")[:10] for v in versions.values()
                             for x in (v.get("s9pks") or [[None, {}]])) or None,
            "categories": sorted(cats.get(c, c) for c in (pkg.get("categories") or [])),
        }
    if out:
        out["__categories__"] = sorted(cats.values())
    return reg["slug"], out, None


def back_light_icon(path: Path) -> None:
    """Icons drawn for StartOS's dark UI (light strokes on transparency) vanish on a white page.
    Put those, and only those, on a dark rounded square. Needs Pillow; skipped without it."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return
    if path.suffix.lower() not in (".png", ".webp", ".gif", ".jpg"):
        return
    im = Image.open(path).convert("RGBA")
    px = [p for p in getattr(im, "get_flattened_data", im.getdata)() if p[3] > 20]
    if not px or len(px) / (im.width * im.height) > 0.7:
        return  # mostly opaque: it brings its own background
    lum = sum(0.299 * r + 0.587 * g + 0.114 * b for r, g, b, _ in px) / len(px)
    if lum < 180:
        return
    w, h = im.size
    bg = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(bg).rounded_rectangle([0, 0, w - 1, h - 1], radius=w // 6, fill=(36, 41, 47, 255))
    bg.alpha_composite(im)
    bg.save(path.with_suffix(".png"))


def fetch_info(reg: dict) -> None:
    """Save the registry's self-description to data/registry-info/<slug>.json and its icon to
    data/registry-icons/. On failure the previous files are kept."""
    import base64
    url = reg["url"].rstrip("/") + "/rpc/v0"
    try:
        r = http_json(url, {"id": 1, "jsonrpc": "2.0", "method": "info", "params": {}})["result"]
    except Exception:  # noqa: BLE001
        return
    INFO.mkdir(parents=True, exist_ok=True)
    ICONS.mkdir(parents=True, exist_ok=True)
    icon_file = None
    m = re.match(r"data:image/(png|jpeg|jpg|svg\+xml|webp|gif);base64,(.+)", r.get("icon") or "", re.S)
    if m:
        ext = {"svg+xml": "svg", "jpeg": "jpg"}.get(m.group(1), m.group(1))
        for old in ICONS.glob(f"{reg['slug']}.*"):
            old.unlink()
        icon_file = f"{reg['slug']}.{ext}"
        (ICONS / icon_file).write_bytes(base64.b64decode(m.group(2)))
        back_light_icon(ICONS / icon_file)
    desc = en(r.get("description"))
    write_json(INFO / f"{reg['slug']}.json", {
        "name": r.get("name"),
        "description": desc.strip() if desc and desc.strip() else None,
        "icon": icon_file,
        "signers": sorted({s.get("name") for s in (r.get("trustSigners") or {}).values() if s.get("name")}),
    })


def refresh_registries(registries: list[dict]) -> dict:
    with cf.ThreadPoolExecutor(8) as ex:
        list(ex.map(fetch_info, registries))
    SNAP.mkdir(parents=True, exist_ok=True)
    status = {}
    with cf.ThreadPoolExecutor(8) as ex:
        for slug, snap, err in ex.map(fetch_registry, registries):
            path = SNAP / f"{slug}.json"
            if snap is not None:
                write_json(path, snap)
                status[slug] = {"ok": True, "packages": len(snap) - ("__categories__" in snap)}
            else:
                kept = len([k for k in json.loads(path.read_text()) if k != "__categories__"]) if path.exists() else 0
                status[slug] = {"ok": False, "error": err, "keptPackages": kept}
            print(f"registry {slug}: {status[slug]}", file=sys.stderr)
    return status


# ---------------------------------------------------------------- code hosts
# Each host is searched for public repositories named *-startos. A host that refuses or fails the
# search keeps its repositories from the previous run, so an outage never empties the list.

def gh_token() -> str | None:
    t = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if t:
        return t
    try:
        return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, check=True).stdout.strip()
    except Exception:  # noqa: BLE001
        return None


class Forge:
    """A public code host. Subclasses implement search(), root(), raw()."""
    host = name = ""
    headers: dict = {}

    def get(self, url: str, **params):
        q = ("?" + urllib.parse.urlencode(params)) if params else ""
        return http_json(url + q, headers=self.headers)

    def key(self, full_name: str) -> str:
        return f"{self.host}/{full_name}"


class GitHub(Forge):
    host, name = "github.com", "GitHub"

    def __init__(self):
        t = gh_token()
        if not t:
            raise RuntimeError("no GitHub token (set GITHUB_TOKEN or `gh auth login`)")
        self.headers = {"Authorization": f"Bearer {t}", "Accept": "application/vnd.github+json",
                        "X-GitHub-Api-Version": "2022-11-28"}

    def search(self) -> list[dict]:
        out, page = [], 1
        while True:
            # is:public matters: an authenticated search also returns the token owner's private repos
            r = self.get("https://api.github.com/search/repositories",
                         q="startos in:name is:public", per_page=100, page=page)
            out += [x for x in map(self.repo, r.get("items", [])) if x]
            if len(r.get("items", [])) < 100 or page >= 10:
                if r.get("total_count", 0) > 1000:
                    print(f"WARNING: {r['total_count']} GitHub results; search caps at 1000", file=sys.stderr)
                return out
            page += 1

    @staticmethod
    def repo(it: dict) -> dict | None:
        if it.get("private"):
            return None
        return {"fullName": it["full_name"], "name": it["name"], "pushedAt": it["pushed_at"],
                "archived": it["archived"], "fork": it["fork"],
                "description": it.get("description"), "url": it["html_url"]}

    def lookup(self, full_name: str) -> dict | None:
        return self.repo(self.get(f"https://api.github.com/repos/{full_name}"))

    def root(self, repo: dict) -> set[str]:
        r = self.get(f"https://api.github.com/repos/{repo['fullName']}/contents")
        return {x["name"] for x in r} if isinstance(r, list) else set()

    def raw(self, repo: dict, path: str) -> str | None:
        import base64
        r = self.get(f"https://api.github.com/repos/{repo['fullName']}/contents/{path}")
        if isinstance(r, dict) and r.get("encoding") == "base64":
            return base64.b64decode(r["content"]).decode("utf-8", "replace")
        return None

    def builds(self, repo: dict) -> bool:
        r = self.get(f"https://api.github.com/repos/{repo['fullName']}/releases", per_page=100)
        return any(a.get("name", "").lower().endswith(".s9pk") for rel in r if not rel.get("draft")
                   for a in rel.get("assets") or [])


class GitLab(Forge):
    host, name = "gitlab.com", "GitLab"
    api = "https://gitlab.com/api/v4"

    def search(self) -> list[dict]:
        out, page = [], 1
        while True:
            r = self.get(f"{self.api}/projects", search="startos", per_page=100, page=page)
            out += [x for x in map(self.repo, r) if x]
            if len(r) < 100 or page >= 10:
                return out
            page += 1

    @staticmethod
    def repo(it: dict) -> dict | None:
        if it.get("visibility", "public") != "public":
            return None
        # GitLab renames a project it will delete to <path>-deletion_scheduled-<id>
        if it.get("marked_for_deletion_on") or "-deletion_scheduled-" in it["path"]:
            return None
        return {"fullName": it["path_with_namespace"], "name": it["path"],
                "pushedAt": it["last_activity_at"], "archived": bool(it.get("archived")),
                "fork": bool(it.get("forked_from_project")), "id": it["id"],
                "branch": it.get("default_branch"),
                "description": it.get("description"), "url": it["web_url"]}

    def lookup(self, full_name: str) -> dict | None:
        return self.repo(self.get(f"{self.api}/projects/{urllib.parse.quote(full_name, safe='')}"))

    def root(self, repo: dict) -> set[str]:
        r = self.get(f"{self.api}/projects/{repo['id']}/repository/tree", per_page=100)
        return {x["name"] for x in r}

    def raw(self, repo: dict, path: str) -> str | None:
        url = (f"{self.api}/projects/{repo['id']}/repository/files/"
               f"{urllib.parse.quote(path, safe='')}/raw?ref={urllib.parse.quote(repo.get('branch') or 'HEAD')}")
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as f:
            return f.read().decode("utf-8", "replace")

    def builds(self, repo: dict) -> bool:
        r = self.get(f"{self.api}/projects/{repo['id']}/releases", per_page=100)
        return any(".s9pk" in (x.get("name", "") + " " + x.get("url", "")).lower()
                   for rel in r for x in (rel.get("assets") or {}).get("links") or []) or \
            any(re.search(r"\.s9pk\)", rel.get("description") or "", re.I) for rel in r)


FORGES = [("GitHub", lambda: GitHub()), ("GitLab", lambda: GitLab())]
CODEBERG_NOTE = ("Codeberg does not allow automated or AI tools to search its repositories, so if you are developing StartOS services on Codeberg, you need to provide that information to us manually: open an issue or a pull request.")

MANIFEST_PATHS = ["startos/manifest/index.ts", "startos/manifest.ts"]


def ts_field(src: str, field: str) -> str | None:
    m = re.search(rf"\b{field}\s*:\s*(['\"`])(.+?)\1", src)
    return m.group(2) if m else None


def classify(forge: Forge, repo: dict) -> dict:
    base = {k: repo.get(k) for k in ("fullName", "url", "description", "pushedAt")}
    base["forge"] = forge.name
    try:
        names = forge.root(repo)
    except urllib.error.HTTPError as e:
        if e.code == 404:  # empty repository
            return {**base, "kind": "empty"}
        return {**base, "kind": "error", "error": f"HTTP {e.code}"}
    except Exception as e:  # noqa: BLE001
        return {**base, "kind": "error", "error": type(e).__name__}
    if "startos" in names:
        kind = "v04"
    elif "manifest.yaml" in names or "manifest.yml" in names:
        kind = "v03"
    else:
        kind = "other"
    info = {**base, "kind": kind}
    if kind == "v04":
        for p in MANIFEST_PATHS:
            try:
                src = forge.raw(repo, p)
            except Exception:  # noqa: BLE001
                src = None
            if src:
                info["manifest"] = {
                    "id": ts_field(src, "id"),
                    "title": ts_field(src, "title"),
                    "license": ts_field(src, "license"),
                    "upstreamRepo": norm_repo(ts_field(src, "upstreamRepo")),
                    "packageRepo": norm_repo(ts_field(src, "packageRepo")),
                }
                break
    return info


def load_repo_cache() -> dict:
    path = DATA / "repo-cache.json"
    if path.exists():
        return json.loads(path.read_text())
    old = DATA / "github-cache.json"  # earlier, GitHub-only format: bare owner/repo keys
    cache = {}
    if old.exists():
        for fn, v in json.loads(old.read_text()).items():
            cache[f"github.com/{fn}"] = {**v, "forge": "GitHub", "fullName": fn,
                                         "url": f"https://github.com/{fn}"}
        old.unlink()
    return cache


def recover_missed(forge: Forge, label: str, cache: dict, found: list[dict]) -> tuple[list[dict], int]:
    """A forge's search sometimes leaves out a repo it returned the day before, which would drop
    the listing for a day. Ask for each cached repo the search missed: one that still exists comes
    back through the usual archived/fork/age filters; one that is gone (404) or now private stays
    out; one we could not ask about this run is kept as it was."""
    seen = {forge.key(r["fullName"]) for r in found}
    missed = [v["fullName"] for k, v in cache.items() if v.get("forge") == label and k not in seen]

    def ask(full_name):
        try:
            return forge.lookup(full_name)
        except urllib.error.HTTPError as e:
            return None if e.code == 404 else cache[forge.key(full_name)]
        except Exception:  # noqa: BLE001
            return cache[forge.key(full_name)]
    out, recovered = list(found), 0
    with cf.ThreadPoolExecutor(6) as ex:
        for fn, r in zip(missed, ex.map(ask, missed)):
            if r is None:
                continue
            if r is cache[forge.key(fn)]:  # unknown this run: keep the cached repo as it was
                r = {"fullName": fn, "name": fn.rsplit("/", 1)[-1], "pushedAt": r.get("pushedAt"),
                     "archived": False, "fork": False, "description": r.get("description"), "url": r.get("url")}
            elif "-startos" not in r["name"].lower() or forge.key(r["fullName"]) in seen:
                continue  # renamed away from *-startos, or renamed to a repo the search did return
            out.append(r)
            recovered += 1
    return out, recovered


def refresh_forges() -> tuple[dict, dict]:
    cache = load_repo_cache()
    cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=ACTIVE_DAYS)).isoformat()
    status = {}
    for label, make in FORGES:
        try:
            forge = make()
            found = [r for r in forge.search() if "-startos" in r["name"].lower()]
        except Exception as e:  # noqa: BLE001
            err = f"HTTP {e.code}" if isinstance(e, urllib.error.HTTPError) else f"{type(e).__name__}: {e}"
            kept = sum(1 for v in cache.values() if v.get("forge") == label)
            status[label] = {"ok": False, "error": err[:160], "kept": kept}
            print(f"{label}: search failed ({err[:160]}); keeping {kept} cached repos", file=sys.stderr)
            continue
        found, recovered = recover_missed(forge, label, cache, found)
        active = [r for r in found if not r["archived"] and not r["fork"]
                  and (r["pushedAt"] or "") >= cutoff]
        todo = [r for r in active if cache.get(forge.key(r["fullName"]), {}).get("pushedAt") != r["pushedAt"]
                or cache[forge.key(r["fullName"])].get("kind") == "error"]
        with cf.ThreadPoolExecutor(6) as ex:
            for r, info in zip(todo, ex.map(lambda r: classify(forge, r), todo)):
                cache[forge.key(r["fullName"])] = info
        for r in active:  # descriptions can change without a push
            cache[forge.key(r["fullName"])]["description"] = r["description"]
        # A release can be published without a push, so a package with no release build is asked
        # again every run; one that has a build is asked again when its repo changes.
        ask = [r for r in active if cache[forge.key(r["fullName"])].get("kind") == "v04"
               and (r in todo or cache[forge.key(r["fullName"])].get("build") is not True)]

        def builds(r):
            try:
                return forge.builds(r)
            except Exception:  # noqa: BLE001
                return cache[forge.key(r["fullName"])].get("build")  # keep what we knew
        with cf.ThreadPoolExecutor(6) as ex:
            for r, b in zip(ask, ex.map(builds, ask)):
                cache[forge.key(r["fullName"])]["build"] = b
        live = {forge.key(r["fullName"]) for r in active}
        cache = {k: v for k, v in cache.items() if v.get("forge") != label or k in live}
        status[label] = {"ok": True, "repos": len(found), "active": len(active)}
        print(f"{label}: {len(found)} *-startos repos, {len(active)} active, {len(todo)} (re)classified"
              + (f", {recovered} missed by the search and asked for directly" if recovered else ""),
              file=sys.stderr)
    write_json(DATA / "repo-cache.json", cache)
    return cache, status


# ---------------------------------------------------------------- merge + render

def repo_key(url: str | None) -> str:
    return re.sub(r"^https?://", "", url or "").rstrip("/").lower().removesuffix(".git")


class RepoIdentity:
    """A repository's canonical name and the root of its fork family, cached in data/repo-roots.json.
    Two package repos in one fork family are usually one package in two homes (an author's repo
    and the Start9-Community fork a registry publishes)."""

    def __init__(self, online: bool):
        self.path = DATA / "repo-roots.json"
        self.known = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.gh = None
        if online:
            try:
                self.gh = GitHub()
            except Exception:  # noqa: BLE001
                pass

    def __call__(self, url: str) -> tuple[str, str]:
        k = repo_key(url)
        if k in self.known:
            return self.known[k]["self"], self.known[k]["root"]
        m = re.match(r"github\.com/([^/]+/[^/]+)$", k)
        if not (m and self.gh):
            return k, k
        try:
            r = self.gh.get(f"https://api.github.com/repos/{m.group(1)}")
        except Exception:  # noqa: BLE001
            return k, k  # unknown for now; asked again next run
        me = "github.com/" + r["full_name"].lower()
        self.known[k] = {"self": me, "root": "github.com/" + (r.get("source") or r)["full_name"].lower()}
        return self.known[k]["self"], self.known[k]["root"]

    def save(self) -> None:
        write_json(self.path, dict(sorted(self.known.items())))


LISTING_IDS = DATA / "listing-ids.json"  # "<package id> <package repo>" -> listing id, so an id never moves


def build(registries: list[dict], status: dict, cache: dict, curated: dict, cat_names: dict, forge_status: dict,
          ident: RepoIdentity) -> dict:
    """One listing per package: a package id carried by registries that name different package
    repositories is that many listings. The listing that already had the id keeps it; the others
    are <id>~<owner>. A code-host repo joins the registry listing of its fork family, otherwise
    it is a listing of its own."""
    order = {r["slug"]: i for i, r in enumerate(registries)}
    cands: dict[str, list[dict]] = {}
    reg_keys = set()
    for reg in registries:
        path = SNAP / f"{reg['slug']}.json"
        if not path.exists():
            continue
        for pid, m in json.loads(path.read_text()).items():
            if pid == "__categories__":
                continue
            cands.setdefault(pid, []).append({"reg": reg, "m": m, "rk": repo_key(m["packageRepo"])})
            reg_keys.add(repo_key(m["packageRepo"]))
    cutoff = (dt.date.today() - dt.timedelta(days=ACTIVE_DAYS)).isoformat()
    for key, info in sorted(cache.items()):
        if info.get("kind") != "v04" or repo_key(info["url"]) in reg_keys:
            continue
        if (info.get("pushedAt") or "")[:10] < cutoff:
            continue  # carried over from a host that failed, but gone stale meanwhile
        man = info.get("manifest") or {}
        repo_id = info["fullName"].rsplit("/", 1)[1].lower().removesuffix("-startos")
        pid = man.get("id") or repo_id
        if pid == "hello-world" and repo_id != "hello-world":
            pid = repo_id  # template id never changed; the repo name is the better guess
        cands.setdefault(pid, []).append({"info": info, "rk": repo_key(info["url"])})

    prev_path = DATA / "services.json"
    prev = json.loads(prev_path.read_text())["services"] if prev_path.exists() else {}
    ids = json.loads(LISTING_IDS.read_text()) if LISTING_IDS.exists() else {}
    taken_by = {v: k for k, v in ids.items()}
    # curated `same_package = [<repo url>, …]` on a listing: those repos are copies of that listing's
    # package (a fork kept in step, the author's own copy), so they join it instead of standing alone.
    merge_into: dict[tuple[str, str], str] = {}
    for lid, c in curated.items():
        held = taken_by.get(lid)
        for url in c.get("same_package", []) if held else []:
            pid0, rk0 = held.split(" ", 1)
            merge_into[(pid0, repo_key(url))] = rk0
    services: dict[str, dict] = {}
    published: dict[str, dict[bool, list[str]]] = {}  # id -> {is pre-release: release dates}

    for pid, cs in cands.items():
        # Group: registries naming the same repo share a group; a code-host repo joins the
        # registry group of its fork family, or starts its own.
        groups: list[dict] = []
        many = len({c["rk"] for c in cs}) > 1
        for c in sorted(cs, key=lambda c: (0, order[c["reg"]["slug"]]) if "reg" in c else (1, c["rk"])):
            me, root = ident(c["info"]["url"] if "info" in c else c["m"]["packageRepo"]) if many and c["rk"] \
                else (c["rk"], c["rk"])
            c["me"], c["root"] = me, root
            if "reg" in c:
                g = next((g for g in groups if g["me"] == me and g["regs"]), None)
            else:
                g = next((g for g in groups if g["regs"] and (g["me"] == me or g["root"] == root)), None)
            if g is None:
                g = {"me": me, "root": root, "rk": c["rk"], "regs": [], "repos": [], "related": []}
                groups.append(g)
            if "reg" in c:
                g["regs"].append(c)
            elif g["regs"]:
                g["related"].append(c)
            else:
                g["repos"].append(c)
        for g in list(groups):
            tg = next((x for x in groups if x["rk"] == merge_into.get((pid, g["rk"]))), None)
            if tg is None or tg is g:
                continue
            groups.remove(g)
            tg["regs"] += g["regs"]
            tg["regs"].sort(key=lambda c: order[c["reg"]["slug"]])
            # code-host copies of a registry package are its related repos, as with fork families
            (tg["related"] if tg["regs"] else tg["repos"]).extend(g["repos"])
            tg["related"] += g["related"]
            tg.setdefault("merged", []).append(g["rk"])
        # Ids: a repo that had one keeps it; otherwise the group that held the bare id before
        # (or, failing that, the first by registry order) gets it, and the rest get <id>~<owner>.
        was = {repo_key(u) for u in (prev.get(pid) or {}).get("packageRepos", [])}
        groups.sort(key=lambda g: (g["rk"] not in was, g["regs"] == [],
                                   min((order[c["reg"]["slug"]] for c in g["regs"]), default=0), g["rk"]))
        present = {f"{pid} {c['rk']}" for c in cs}
        for g in groups:
            ik = f"{pid} {g['rk']}"  # one repo can publish several package ids
            sid = ids.get(ik)
            # Repos that had a listing of their own and now join this one as related repos (a fork
            # family whose fork went onto a registry). One that held the bare id hands it over, so
            # the listing keeps its name and its links; any other id they held becomes an alias.
            held = {k: ids[k] for k in (f"{pid} {c['rk']}" for c in g["related"]) if k in ids}
            if not sid:
                k = next((k for k, v in held.items() if v == pid and pid not in services), None)
                if k:
                    sid = pid
                    del ids[k], held[k]
            # The repo that held the bare id is gone from every registry and code host (moved to a
            # new owner, or deleted): the first group takes the name over, so links to it keep
            # working, and an id it had of its own becomes an alias. Decided afresh each run, so
            # listing-ids.json keeps both ids and nothing is lost if the old repo comes back.
            holder, kept = taken_by.get(pid), None
            if sid != pid and pid not in services and holder and holder not in present \
                    and holder.split(" ", 1)[0] == pid:
                kept, sid = sid, pid
            if not sid or (sid in services):
                owner = g["rk"].split("/")[1] if g["rk"].count("/") >= 2 else "unknown"
                name = g["rk"].split("/")[-1].removesuffix("-startos")
                for cand_id in (pid, f"{pid}~{owner}", f"{pid}~{owner}~{name}"):
                    if cand_id not in services and taken_by.get(cand_id, ik) == ik:
                        sid = cand_id
                        break
            ids[ik] = kept or sid
            taken_by[sid] = ik
            s = services[sid] = {"id": sid, "packageId": pid, "categories": [], "registries": {},
                                 "packageRepos": [], "upstreamRepo": None, "otherRepos": [],
                                 "title": None, "short": None, "license": None}
            # a merged-in repo's old listing id keeps working as a link to this one
            old = sorted({ids[f"{pid} {rk}"] for rk in g.get("merged", []) if f"{pid} {rk}" in ids}
                         | {v for v in held.values() if v != sid} | ({kept} if kept else set()))
            if old:
                s["aliases"] = old
            for c in g["regs"]:
                m, reg = c["m"], c["reg"]
                s["title"] = s["title"] or m["title"]
                s["registries"][reg["slug"]] = m["version"]
                if m.get("published"):
                    published.setdefault(sid, {}).setdefault(is_prerelease(reg), []).append(m["published"])
                for cat in m["categories"]:
                    cat = cat_names.get(cat, cat)  # categories.toml
                    if cat and cat not in s["categories"]:
                        s["categories"].append(cat)
                if m["packageRepo"] and m["packageRepo"] not in s["packageRepos"]:
                    s["packageRepos"].append(m["packageRepo"])
                s["upstreamRepo"] = s["upstreamRepo"] or m["upstreamRepo"]
                for k, src in (("website", "marketingUrl"), ("donation", "donationUrl"), ("long", "long")):
                    if m.get(src) and not s.get(k):
                        s[k] = m[src].strip() if isinstance(m[src], str) else m[src]
                if m.get("icon") and not s.get("iconSource"):
                    s["iconSource"] = {"registry": reg["slug"], "icon": m["icon"]}
                s["short"] = s["short"] or m["short"]
                s["license"] = s["license"] or m["license"]
            for c in g["related"]:
                s["otherRepos"].append(c["info"]["url"])
            for c in g["repos"]:
                info = c["info"]
                man = info.get("manifest") or {}
                s["title"] = s["title"] or man.get("title") or pid
                s["license"] = s["license"] or man.get("license")
                s["packageRepos"].append(info["url"])
                s.setdefault("forges", [])
                if info["forge"] not in s["forges"]:
                    s["forges"].append(info["forge"])
                s["short"] = s["short"] or info.get("description")
                s["upstreamRepo"] = s["upstreamRepo"] or man.get("upstreamRepo")
                s["lastPush"] = max(filter(None, [s.get("lastPush"), info["pushedAt"][:10]]))
                s.setdefault("builds", []).append(info.get("build"))
                s.setdefault("repoDescs", []).append(info.get("description"))
                s["updated"] = s["lastPush"]
    ident.save()
    write_json(LISTING_IDS, dict(sorted(ids.items())))

    # "Updated" is the newest release build; a beta or test build counts only for a service that has
    # no release build anywhere.
    for sid, by in published.items():
        services[sid]["updated"] = max(by.get(False) or by[True])

    for sid, s in services.items():
        # curated.toml is keyed by listing id. A split-off listing (<id>~<owner>) without its own
        # entry borrows the package id's "replaces", note and upstream: same application.
        c = curated.get(sid) or {}
        base = curated.get(s["packageId"]) or {} if sid != s["packageId"] else {}
        for k in ("replaces", "note"):
            if k in c or k in base:
                s[k] = c.get(k, base.get(k))
        for k in ("exclude", "stage"):
            if k in c:
                s[k] = c[k]
        if c.get("short") and not s["registries"]:
            s["short"] = c["short"]  # a registry's own description always wins
        if c.get("upstream") or base.get("upstream"):
            s["upstreamRepo"] = c.get("upstream") or base.get("upstream")
    for s in services.values():
        # A manifest still titled "Hello World" was never finished; leave it off the list.
        if s["title"].strip().lower() == "hello world":
            s.setdefault("exclude", "manifest is still titled Hello World")
    for s in services.values():
        # Not on any registry, and no release on its code host has a .s9pk attached (None = not checked yet).
        b = s.pop("builds", None)
        descs = s.pop("repoDescs", None) or []
        if "stage" not in s:  # curated wins, even when empty
            # every repo has to say it, so one experimental fork doesn't label the whole service
            from_repos = [self_stage(d) for d in descs]
            s["stage"] = self_stage(s["title"], s.get("short")) or \
                (from_repos[0] if from_repos and len(set(from_repos)) == 1 else None)
        if not s["stage"]:
            s.pop("stage")
        if b and not s["registries"] and all(x is False for x in b):
            s["noBuild"] = True
        s["packageRepos"].sort()
        s["otherRepos"].sort()
    return {"registries": status, "forges": forge_status, "services": dict(sorted(services.items()))}


def link(url: str | None) -> str:
    if not url:
        return "—"
    label = url.split("github.com/", 1)[1] if "github.com/" in url else re.sub(r"^https?://", "", url)
    return f"[{label}]({url})"


def cell(text: str | None) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


def new_since(as_of: str) -> str:
    """First day of the NEW_DAYS-long window that ends on the data date."""
    return (dt.date.fromisoformat(as_of) - dt.timedelta(days=NEW_DAYS - 1)).isoformat()


def render(result: dict, registries: list[dict], as_of: str, embed: bool = False) -> str:
    head = (ROOT / "templates" / "README.head.md").read_text().rstrip()
    title, _, rest = head.partition("\n")
    names = {r["slug"]: r["name"] for r in registries}
    services = [s for s in result["services"].values() if not s.get("exclude")]
    on_reg = [s for s in services if s["registries"]]
    gh_only = [s for s in services if not s["registries"]]
    no_build = [s for s in gh_only if s.get("noBuild")]
    staged = [s for s in services if s.get("stage")]
    pre = {r["slug"] for r in registries if is_prerelease(r)}
    pre_only = [s for s in on_reg if set(s["registries"]) <= pre]
    since = new_since(as_of)
    new = [s for s in services if (s.get("added") or "") >= since]

    site = f"[{SITE_URL.removeprefix('https://').rstrip('/')}]({SITE_URL})"
    parts = [
        title,
        "",
        f"**Browse the {len(on_reg)} services on registries:** {site} (search, filter, sort, choose columns) · "
        "**Download:** [CSV](data/services.csv) · [JSON](data/services.json)",
        "",
        "> [!TIP]",
        "> Looking for something? Open the [service list](" + SITE_URL + ") and type a service name, a "
        "registry name, a category, or a word like *bitcoin* or *photos* into its filter box.",
        rest,
        "",
        f"_List generated {as_of}._",
        "",
        "## Registries",
        "",
        "Every StartOS registry this project knows of. Registry operators can add theirs by pull request; "
        "see [CONTRIBUTING.md](CONTRIBUTING.md). Being listed means only that the registry exists. "
        "Start9 reviews the services on the registries it runs (<kbd>S9</kbd>). Apart from my own, "
        "**I have not vetted any registry here**, and adding one to StartOS trusts its signing keys.",
        "",
        f"_Table as of {as_of}. ⚠️ the registry did not answer at the last check (last known data kept). "
        "<kbd>S9</kbd> run by Start9 · <kbd>3rd</kbd> run by a third party. "
        "Svcs: services installable from it. Categories: services in each, as the registry assigns them._",
        "",
        *registry_table(result, [r for r in registries if not is_prerelease(r)], embed),
        "",
        "### Pre-release registries (beta and test)",
        "",
        "These carry pre-release builds for people testing them. Don't add them to a server you rely on. "
        "On the site, a service found only here is labelled *Beta only* or *Test only*.",
        "",
        *registry_table(result, [r for r in registries if is_prerelease(r)], embed),
        "",
        "## Services",
        "",
        f"The services are on the site: {site}. "
        f"{len(on_reg)} are on at least one registry above ({len(pre_only)} of them only on a beta or test "
        "registry), and those are what the site shows. "
        f"It also keeps {len(gh_only)} public `*-startos` "
        "repositories that target StartOS 0.4, were pushed to in the last 12 months, and are not on any "
        "registry, so you can see who else has packaged a service. They are hidden until you tick "
        "*Include services not on a registry* (you would have to download or build them and sideload them "
        f"yourself; older 0.3.x wrappers are left out). {len(no_build)} of those have no release with a "
        "`.s9pk` file attached, which often means the package is still being built; the site labels them "
        "*No published build*. "
        f"Across the whole list, {len(staged)} services call themselves alpha, beta, experimental or similar, and are labelled with that word. "
        "The same data is in [`data/services.csv`](data/services.csv) and "
        "[`data/services.json`](data/services.json).",
        "",
        f"**{len(new)} added to the list in the past {NEW_DAYS} days** (since {since}; "
        f"{sum(1 for s in new if s['registries'])} on a registry). On the site, "
        "tick *Added in the past week* or sort by the **Added** column. Added is the date a service "
        "first appeared here, not its release date.",
        "",
        "Code hosts searched:",
        "",
        *forge_lines(result),
        "",
        f"_{CODEBERG_NOTE}_",
        "",
    ]
    return "\n".join(parts)


def forge_lines(result: dict) -> list[str]:
    return [f"- [{label}]({FORGE_URLS[label]}): " + forge_state(result.get("forges", {}).get(label)).replace(
        "*-startos", "`*-startos`") for label, _ in FORGES]


def registry_table(result: dict, registries: list[dict], embed: bool = False) -> list[str]:
    import base64
    rows = []
    for r in registries:
        st = result["registries"].get(r["slug"], {})
        ip = INFO / f"{r['slug']}.json"
        info = json.loads(ip.read_text()) if ip.exists() else {}
        sp = SNAP / f"{r['slug']}.json"
        snap = json.loads(sp.read_text()) if sp.exists() else {}
        cat_names = snap.get("__categories__", [])
        counts = {c: 0 for c in cat_names}
        for k, m in snap.items():
            if k != "__categories__":
                for c in m["categories"]:
                    counts[c] = counts.get(c, 0) + 1
        n = len([k for k in snap if k != "__categories__"])
        def img(file, alt, size):
            ext = file.rsplit(".", 1)[1]
            if embed:
                mime = {"svg": "svg+xml", "jpg": "jpeg"}.get(ext, ext)
                src = f"data:image/{mime};base64," + base64.b64encode((ICONS / file).read_bytes()).decode()
            else:
                src = f"{RAW_BASE}data/registry-icons/{file}"
            return f'<img src="{src}" alt="{alt}" width="{size}" height="{size}">'
        # The icon shares the name's cell: alone in a column, max-width:100% collapses it to 0 px.
        # <kbd> is the one bordered box both GitHub and MarkoPad keep (style attributes are stripped).
        icon = f'<kbd>{img(info["icon"], f"{cell(r["name"])} icon", 40)}</kbd>' if info.get("icon") else ""
        start9 = r["operator"] == "Start9"
        badge = "<kbd>S9</kbd>" if start9 else "<kbd>3rd</kbd>"
        if info.get("description"):
            desc = cell(info["description"].replace("\n\n", "<br>"))
        elif info:
            desc = "_No description provided by the registry owner._"
        else:
            desc = "_Did not answer; description unknown._"
        if r.get("note"):
            desc += f"<br>_Note: {cell(r['note'])}_"
        warn = "" if st.get("ok") else "⚠️ "
        name = f"{warn}{badge} **{cell(r['name'])}**<br>[{r['url']}]({r['url']})<br>{desc}"
        signers = ", ".join(info.get("signers") or []) or "—"
        nb = lambda x: cell(x).replace(" ", "&nbsp;")  # wrap only between categories
        cats = ", ".join(nb(f"{c} ({counts[c]})") for c in sorted(cat_names)) or "—"
        rows.append(f"| {icon} | {name} | {cell(signers)} | {n or '—'} | {cats} |")
    # Invisible header that cannot wrap: it holds the icon column open. An image alone in a column
    # is capped at max-width:100% of a column that then sizes itself to 0 (GitHub and MarkoPad).
    return ["| " + "&nbsp;" * 5 + "Icon" + "&nbsp;" * 5 + " | Registry Name | Trusted signers | Svcs | Categories |",
            "|---|---|---|---|---|", *rows]


def forge_state(st: dict | None) -> str:
    if not st:
        return "not checked yet"
    if st.get("ok"):
        return f"{st['active']} active of {st['repos']} *-startos repositories found"
    return f"⚠️ the search was refused or failed at the last check; {st.get('kept', 0)} repositories kept from earlier"


def normalize_icon(raw: bytes, ext: str) -> tuple[bytes, str] | None:
    """Return icon bytes to serve: SVG as is (an <img> never runs its scripts), rasters scaled to
    128 px PNG when Pillow is present. None if it does not look like an icon."""
    if len(raw) > ICON_FETCH_MAX:
        return None  # the download was cut off
    if ext == "svg":
        if len(raw) > ICON_MAX:
            return None
        head = raw[:400].lstrip().lower()
        return (raw, "svg") if head.startswith((b"<svg", b"<?xml", b"<!--")) and b"<svg" in raw[:4000].lower() else None
    try:
        import io
        from PIL import Image
    except ImportError:
        return (raw, ext) if ext in ("png", "jpg", "webp", "gif") and len(raw) <= ICON_MAX else None
    try:
        im = Image.open(io.BytesIO(raw)).convert("RGBA")
        im.thumbnail((128, 128))
        buf = io.BytesIO()
        im.save(buf, "PNG", optimize=True)
        return buf.getvalue(), "png"
    except Exception:  # noqa: BLE001
        return None


def fetch_bytes(url: str) -> bytes | None:
    """The file's bytes; b"" when it is not there (404); None when the fetch failed."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read(ICON_FETCH_MAX + 1)
    except urllib.error.HTTPError as e:
        return b"" if e.code == 404 else None
    except Exception:  # noqa: BLE001
        return None


def repo_icon_urls(info: dict) -> list[tuple[str, str]]:
    """Candidate icon files at the root of a package repo (the SDK's template uses icon.svg)."""
    full = info["fullName"]
    if info.get("forge") == "GitLab":
        base = f"https://gitlab.com/{full}/-/raw/HEAD/"
    else:
        base = f"https://raw.githubusercontent.com/{full}/HEAD/"
    return [(base + f"icon.{e}", e) for e in ("svg", "png", "webp", "jpg")]


def link_target(raw: bytes) -> str | None:
    """A symlink's raw file is just the path it points to."""
    if not raw or len(raw) > 300 or b"<" in raw:
        return None
    try:
        t = raw.decode().strip()
    except UnicodeDecodeError:
        return None
    return t if re.fullmatch(r"[\w@+ .\-/]+\.(svg|png|webp|jpe?g)", t, re.I) else None


def follow_link(full: str, target: str) -> tuple[bytes | None, str]:
    """Fetch what a GitHub repo's root icon symlink points to: a file in the same repo or, usually,
    in the upstream project's git submodule at the commit the repo pins. Fetched without the token,
    so only public files can be reached."""
    import posixpath
    path = posixpath.normpath(target)
    ext = path.rsplit(".", 1)[-1].lower()
    if path.startswith(("/", "..")):
        return b"", ext
    raw = fetch_bytes(f"https://raw.githubusercontent.com/{full}/HEAD/{urllib.parse.quote(path)}")
    if raw != b"":
        return raw, ext
    t = gh_token()
    headers = {"Accept": "application/vnd.github+json", **({"Authorization": f"Bearer {t}"} if t else {})}
    parts = path.split("/")
    for i in range(1, len(parts)):
        sub = urllib.parse.quote("/".join(parts[:i]))
        try:
            r = http_json(f"https://api.github.com/repos/{full}/contents/{sub}", headers=headers)
        except urllib.error.HTTPError as e:
            return (b"" if e.code == 404 else None), ext
        except Exception:  # noqa: BLE001
            return None, ext
        if isinstance(r, dict) and r.get("type") == "submodule":
            m = re.match(r"(?:https://|git@|ssh://git@)github\.com[/:]([\w.\-]+/[\w.\-]+?)(?:\.git)?/?$",
                         r.get("submodule_git_url") or "")
            if not m:
                return b"", ext  # a submodule on another host
            rest = urllib.parse.quote("/".join(parts[i:]))
            return fetch_bytes(f"https://raw.githubusercontent.com/{m.group(1)}/{r['sha']}/{rest}"), ext
    return b"", ext


def refresh_icons(result: dict, registries: list[dict], cache: dict) -> None:
    """Fetch each listed service's icon into docs/icons/<id>.<ext> when its source has changed.
    A failed fetch keeps the previous icon and is retried on the next run."""
    state = json.loads(ICON_STATE.read_text()) if ICON_STATE.exists() else {}
    reg_url = {r["slug"]: r["url"].rstrip("/") for r in registries}
    by_url = {re.sub(r"^https?://", "", v["url"]).rstrip("/").lower(): v for v in cache.values()}
    SITE_ICONS.mkdir(parents=True, exist_ok=True)
    jobs = []
    for sid, s in result["services"].items():
        if s.get("exclude"):
            continue
        src = s.get("iconSource")
        if src:
            key = f"{src['registry']}:{src['icon']}"
            if src["icon"].startswith("sha256:"):
                cands = [(None, src["icon"].rsplit(".", 1)[1])]
            else:
                cands = [(f"{reg_url[src['registry']]}/icons/{src['icon']}", src["icon"].rsplit(".", 1)[-1].lower())]
        else:
            info = next((by_url.get(re.sub(r"^https?://", "", u).rstrip("/").lower()) for u in s["packageRepos"]), None)
            if not info:
                continue
            key = f"{info['url']}@{info.get('pushedAt')}"
            cands = repo_icon_urls(info)
        old = state.get(sid) or {}
        if old.get("source") == key and ((SITE_ICONS / old["file"]).exists() if old.get("file")
                                         else old.get("rules") == ICON_RULES):
            continue
        jobs.append((sid, key, src, cands))

    def fetch(job):
        sid, key, src, cands = job
        failed = False
        for url, ext in cands:
            raw = REG_ICON_DATA.get(src["icon"]) if url is None else fetch_bytes(url)
            if raw is None:
                failed = True
                continue
            target = link_target(raw) if url and url.startswith("https://raw.githubusercontent.com/") else None
            if target:
                raw, ext = follow_link("/".join(url.split("/")[3:5]), target)
                if raw is None:
                    failed = True
                    continue
            got = normalize_icon(raw, {"jpeg": "jpg"}.get(ext, ext)) if raw else None
            if got:
                return sid, key, got
        # False: a fetch failed, so try again next run. None: there is no usable icon at this source.
        return sid, key, False if failed else None

    with cf.ThreadPoolExecutor(8) as ex:
        results = list(ex.map(fetch, jobs))
    fetched = 0
    for sid, key, got in results:
        if got:
            data, ext = got
            for f in SITE_ICONS.glob(f"{sid}.*"):
                f.unlink()
            (SITE_ICONS / f"{sid}.{ext}").write_bytes(data)
            if ext == "png":
                back_light_icon(SITE_ICONS / f"{sid}.png")
            state[sid] = {"source": key, "file": f"{sid}.{ext}"}
            fetched += 1
        elif got is None:  # no icon at this source: keep any earlier one, look again when the source changes
            kept = (state.get(sid) or {}).get("file")
            state[sid] = {"source": key, "file": kept, **({} if kept else {"rules": ICON_RULES})}
    listed = {sid for sid, s in result["services"].items() if not s.get("exclude")}
    state = {k: v for k, v in state.items() if k in listed}
    keep = {v["file"] for v in state.values() if v.get("file")}
    for f in SITE_ICONS.iterdir():
        if f.name not in keep:
            f.unlink()
    write_json(ICON_STATE, dict(sorted(state.items())))
    print(f"icons: {len(keep)} listed services have one; {fetched} fetched this run", file=sys.stderr)


def site_data(result: dict, registries: list[dict], as_of: str) -> dict:
    """Everything the Pages site shows, with icons embedded so the page stands alone."""
    import base64
    names = {r["slug"]: r["name"] for r in registries}
    regs = []
    for r in registries:
        st = result["registries"].get(r["slug"], {})
        ip, sp = INFO / f"{r['slug']}.json", SNAP / f"{r['slug']}.json"
        info = json.loads(ip.read_text()) if ip.exists() else {}
        snap = json.loads(sp.read_text()) if sp.exists() else {}
        counts = {c: 0 for c in snap.get("__categories__", [])}
        for k, m in snap.items():
            if k != "__categories__":
                for c in m["categories"]:
                    counts[c] = counts.get(c, 0) + 1
        icon = None
        if info.get("icon"):
            ext = info["icon"].rsplit(".", 1)[1]
            mime = {"svg": "svg+xml", "jpg": "jpeg"}.get(ext, ext)
            icon = f"data:image/{mime};base64," + base64.b64encode((ICONS / info["icon"]).read_bytes()).decode()
        regs.append({"name": r["name"], "url": r["url"], "start9": r["operator"] == "Start9",
                     "channel": r.get("channel") if is_prerelease(r) else None,
                     "ok": bool(st.get("ok")), "answered": bool(info), "description": info.get("description"),
                     "signers": info.get("signers") or [], "icon": icon,
                     "services": len([k for k in snap if k != "__categories__"]), "categories": counts})
    services = []
    icons = json.loads(ICON_STATE.read_text()) if ICON_STATE.exists() else {}
    for s in result["services"].values():
        if s.get("exclude"):
            continue
        on_reg = bool(s["registries"])
        icon = (icons.get(s["id"]) or {}).get("file")
        if icon and not (SITE_ICONS / icon).exists():
            icon = None
        services.append({
            "id": s["id"], "title": s["title"], "short": s.get("short"), "onRegistry": on_reg,
            "packageId": s.get("packageId", s["id"]), "otherRepos": s.get("otherRepos") or [],
            "aliases": s.get("aliases") or [],
            # who packaged it: the package repo's owner, shown when several listings share an id
            "by": next((u.split("/")[3] for u in s["packageRepos"] if u.count("/") >= 4), None),
            # release registries first, then beta and test ones
            "where": [names[r["slug"]] for r in sorted(registries, key=is_prerelease) if r["slug"] in s["registries"]]
                     if on_reg else (s.get("forges") or ["GitHub"]),
            "preOnly": next((r["channel"] for r in registries if r["slug"] in s["registries"]), None)
                       if on_reg and all(is_prerelease(r) for r in registries if r["slug"] in s["registries"]) else None,
            "packageRepos": s["packageRepos"], "upstream": s.get("upstreamRepo"),
            "noBuild": bool(s.get("noBuild")), "stage": s.get("stage"),
            "replaces": s.get("replaces"), "note": s.get("note"), "categories": s["categories"],
            "license": s.get("license"), "updated": s.get("updated"), "added": s.get("added"),
            "icon": f"icons/{icon}" if icon else None, "long": s.get("long"),
            "website": s.get("website"), "donation": s.get("donation"),
            "versions": {names[k]: v for k, v in s["registries"].items() if k in names}})
    forges = [{"name": label, "url": FORGE_URLS[label], "state": forge_state(result.get("forges", {}).get(label))}
              for label, _ in FORGES]
    return {"asOf": as_of, "newSince": new_since(as_of), "repoUrl": REPO_URL, "siteUrl": SITE_URL,
            "registries": regs, "services": services, "forges": forges}


def write_site(data: dict) -> None:
    page = (ROOT / "templates" / "site.html").read_text()
    blob = json.dumps(data, ensure_ascii=False, sort_keys=True).replace("</", "<\\/")
    # Link previews (Open Graph) are read without running the page's script, so the counts go in here.
    on_reg = sum(1 for s in data["services"] if s["onRegistry"])
    summary = (f"{on_reg} services from {len(data['registries'])} StartOS registries in one "
               "searchable list: where each is found, its packaging code, the project it wraps and "
               "what it replaces. Not approved by Start9.")
    page = page.replace("{{SUMMARY}}", summary).replace("{{SITE_URL}}", SITE_URL)
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "index.html").write_text(page.replace("/*DATA*/", blob))
    (ROOT / "docs" / ".nojekyll").write_text("")


def write_csv(data: dict) -> None:
    import csv
    import io
    def safe(v):
        v = "" if v is None else str(v)
        return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v  # no spreadsheet formulas
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["id", "name", "description", "found_on", "on_registry", "package_repos", "upstream",
                "alternative_to", "note", "categories", "license", "updated", "added", "prerelease_only",
                "no_release_build", "self_described_stage", "package_id"])
    for s in sorted(data["services"], key=lambda s: s["title"].lower()):
        w.writerow([safe(x) for x in [s["id"], s["title"], s["short"], "; ".join(s["where"]),
                    "yes" if s["onRegistry"] else "no", " ".join(s["packageRepos"]), s["upstream"],
                    s["replaces"], s["note"], "; ".join(s["categories"]), s["license"], s["updated"],
                    s["added"], s["preOnly"] or "", "yes" if s["noBuild"] else "",
                    s["stage"] or "", s["packageId"]]])
    (DATA / "services.csv").write_text(buf.getvalue())


def main():
    registries = tomllib.loads((ROOT / "registries.toml").read_text())["registry"]
    curated_path = ROOT / "curated.toml"
    curated = tomllib.loads(curated_path.read_text()) if curated_path.exists() else {}
    cat_path = ROOT / "categories.toml"
    cat_names = tomllib.loads(cat_path.read_text()).get("rename", {}) if cat_path.exists() else {}
    offline = "--offline" in sys.argv  # re-render from existing data only
    if offline:
        prev = json.loads((DATA / "services.json").read_text())
        status, forge_status = prev["registries"], prev.get("forges", {})
        cache = load_repo_cache()
    else:
        status = refresh_registries(registries)
        cache, forge_status = refresh_forges()
    result = build(registries, status, cache, curated, cat_names, forge_status, RepoIdentity(online=not offline))
    if not offline:
        refresh_icons(result, registries, cache)
    first_seen = json.loads(FIRST_SEEN.read_text()) if FIRST_SEEN.exists() else {}
    today = dt.date.today().isoformat()
    for sid, s in result["services"].items():
        s["added"] = first_seen.setdefault(sid, today)
    write_json(FIRST_SEEN, dict(sorted(first_seen.items())))
    as_of_path = DATA / "as-of.txt"
    data_changed = write_json(DATA / "services.json", result)
    if data_changed or not as_of_path.exists():
        as_of_path.write_text(dt.date.today().isoformat() + "\n")
    as_of = as_of_path.read_text().strip()
    (ROOT / "README.md").write_text(render(result, registries, as_of))
    (ROOT / "README.preview.md").write_text(render(result, registries, as_of, embed=True))
    data = site_data(result, registries, as_of)
    write_site(data)
    write_csv(data)
    # Only services on a registry need a "replaces"; the site hides the rest by default.
    missing = [s["id"] for s in result["services"].values()
               if s["registries"] and not s.get("exclude") and not s.get("replaces")]
    print(f"services: {len(result['services'])}; without a curated 'replaces': {len(missing)}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
