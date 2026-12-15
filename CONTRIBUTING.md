# Contributing

`README.md` is generated, so don't edit it. Change the source files
below and say what you changed in the pull request. A maintainer reruns `scripts/refresh.py`
before merging.

## Add a registry

Add a block to [`registries.toml`](registries.toml):

```toml
[[registry]]
slug = "my-registry"              # short, lowercase, unique
name = "My Registry"              # what StartOS shows
url = "https://registry.example.com/"
operator = "3rdParty"             # "Start9" or "3rdParty"
note = "Bitcoin tools I maintain" # optional, one line
channel = "beta"                  # only for a pre-release registry: "beta" or "test"
```

Requirements:

- The URL answers the StartOS registry API (`<url>/rpc/v0`, method `package.index`) over HTTPS.
- It's a public registry anyone can add, not a private or personal registry.
- You run it, or you link where its operator announced it.

Listing a registry is not an endorsement. Registries that stop answering for a long time, or that
are reported as serving malicious packages, are removed.

## Add or correct a service

- **"Open-source alternative to", notes, or a missing upstream link:** edit
  [`curated.toml`](curated.toml): `replaces = "..."`, `note = "..."`, `upstream = "https://..."`.
- **Not showing up:** services come from the registries and from public GitHub repositories
  named `*-startos` that target StartOS 0.4 and were pushed to in the last 12 months. Fix the
  package's manifest, or open an issue.
- **Labelled "No published build":** the package is on no registry and none of its repo's releases
  has a `.s9pk` file attached. Attach the built `.s9pk` to a GitHub or GitLab release (naming the
  file in the release notes is not enough); the label goes at the next daily refresh.
- **Labelled "Alpha", "Experimental" or similar:** the label repeats a word from the package's own
  name, short description or repo description. Change the description and it goes at the next
  refresh. If the match is wrong, add `stage = ""` to the service in `curated.toml` (or
  `stage = "Alpha"` to set one by hand).
- **Packages that share an ID:** each package repository is its own listing. When several use the
  same package ID, the first keeps it and the others get `<id>~<owner>` (for example
  `bitcoind~paulscode`); that is also their key in `curated.toml`. Without their own entry they borrow
  the plain ID's `replaces`, `note` and `upstream`. Ids are recorded in `data/listing-ids.json` and never
  move, with two exceptions, both so that links keep working: when a repository that had a listing
  of its own is forked and the fork goes onto a registry, the registry listing takes over its ID; and
  when the repository holding the plain ID is gone (moved to a new owner, or deleted), the first
  other listing of that package takes the plain ID over, and its own ID becomes an alias. When two
  repositories hold the same package (a fork kept in step with the original, an author's
  own copy), list the other repository under `same_package` in the entry of the listing that keeps the
  ID; they become one listing, and the old listing's link opens it.
- **Categories:** a service takes its categories from the registries that list it. When registries
  name the same kind of service differently, or misspell one, map the name in
  [`categories.toml`](categories.toml) (`""` drops a name that isn't a kind of service).
- **Removal:** if you maintain a package or registry and want it off the list, open an issue.
