# StartOS Service Directory

A list of every StartOS registry and service I could find: which registry each service is on, or
which code host it lives on, where its packaging code is, the upstream project, and the paid
product it's an alternative to. Registries are listed below; services are on the site linked above.

> [!CAUTION]
> **This list is not approved by Start9.** It is my own project, not affiliated with or endorsed
> by Start9 Labs. Start9 reviews the services on its own registries (marked <kbd>S9</kbd>), but it
> has not reviewed this list.
>
> **I built this list by searching registries and code hosts, and I have not vetted what it
> contains.** The only services I have tested and approved are the ones on my own registry. Being
> listed is not a recommendation. A package from a third-party registry or a code repository can
> contain malware or simply be broken, and it runs on your server with whatever access you grant
> it. Read the code, check who signed the package, and decide for yourself before installing
> anything. Read the full [disclaimer](DISCLAIMER.md).
>
> **It mixes finished releases with unfinished work.** The site labels what can be detected:
> *Beta only* / *Test only* (found only on a beta or test registry), *No published build* (source
> code with nothing released), and *Alpha*, *Experimental* and similar (the author says it is
> unfinished). A service with no label has not been vetted either. See
> [How services are listed and labelled](#how-services-are-listed-and-labelled).

"StartOS" is a name used by Start9 Labs; the names of other products appear only to identify them.

## How the list is built

- **Registries.** Each registry in [`registries.toml`](registries.toml) is asked for its package
  index. Name, description, package repo and upstream repo come from what each package declares
  about itself in its manifest. They are not checked against anything else. Categories come from
  the registries too; [`categories.toml`](categories.toml) maps each registry's names onto one set,
  so the same kind of service is filed under one name.
- **Code hosts.** [GitHub](https://github.com) and [GitLab](https://gitlab.com) are searched for public repositories named `*-startos`. That
  adds packages that aren't on any registry, as long as they target StartOS 0.4 and were pushed to
  in the last 12 months. They are kept for reference, to show who else has packaged a service: the
  site hides them until you tick *Include services not on a registry* or choose a code host as the
  source, and then lists them below the registry services. Repos whose manifest is still titled "Hello World" are left
  out as unfinished. A package with no release that has a `.s9pk` file attached is still listed,
  labelled *No published build* on the site. [Codeberg](https://codeberg.org) does not allow automated or AI tools to search its repositories, so if you are developing StartOS services on Codeberg, you need to provide that information to us manually: open an issue or a pull request.
  Know of another public code host worth searching? Open an issue.
- **"Open-source alternative to"** entries are written by hand in [`curated.toml`](curated.toml) and are
  opinion, not a feature-for-feature claim. Every service on a registry gets one; a service found
  only on a code host may have none.
- A scheduled GitHub Action reruns the refresh daily and keeps one pull request open with every change not yet merged.
  Its description summarises the new, removed and changed services. Changes reach the list only after a person
  reviews and merges them.

## How services are listed and labelled

**Listed:** every package on a registry below, plus public GitHub and GitLab repositories named
`*-startos` that target StartOS 0.4 (a `startos/` folder), are not archived or forks, and were
pushed to in the last 12 months. Each package repository is one listing (registries publishing the
same repository share it), so packages that use the same ID but come from different repositories,
such as Bitcoin Core and the Bitcoin Knots packages, are listed separately. Each shows who packaged
it after its name ("Syncthing · paulscode"), and its details list every other package with that ID,
on a registry or not. The package that first held the ID keeps it; the others get `<id>~<owner>`,
which never changes once given (if the first package's repository moves to a new owner or is
deleted, the next one takes the plain ID over, and its old link still opens it). An author's own repository joins the listing of the registry
package that was forked from it, shown as a related repo. Two repositories that hold the same
package, such as a fork kept in step with the original, can be joined into one listing by hand
(`same_package` in `curated.toml`).

**Shown:** the site's counts, newest services and table cover services on a registry. Services that
are not on a registry are hidden until you ask for them (*Include services not on a registry*, or a
code host as the source); a search that matches only hidden ones offers to show them.

**Left out:** StartOS 0.3.x wrappers, archived repositories, forks, repositories idle for 12 months,
manifests still titled "Hello World", and entries removed by hand (templates, test builds, personal
one-offs; each with its reason in [`curated.toml`](curated.toml)).

**Labels on the site:**

| Label | Meaning |
| --- | --- |
| *New* | First appeared in this list in the past 7 days (not the release date). |
| *Beta only* / *Test only* | Found only on a registry marked beta or test: pre-release builds for testers. |
| *No published build* | On no registry, and no release in its repository has a `.s9pk` file attached (naming the file in the release notes doesn't count). Often still being built; you would build it yourself. |
| *Alpha*, *Experimental* … | Its name, short description or repository description calls it pre-alpha, alpha, proof of concept, prototype, work in progress, experimental or beta; the label shows that word. With several repositories, all must say it. Long descriptions are not read. |
| *S9* | On a registry run by Start9, which reviews what it carries. |
| no label | Nothing detectable says it is unfinished. Not a sign of quality: apart from my own registry, nothing here is vetted. |

Labels are worked out at each daily refresh from what registries and repositories say about
themselves. A wrong one can be fixed in `curated.toml` (`stage = ""` clears a stage label).

## Using a registry from this list

In StartOS, open **System → Registries** (or the gear in the registry selector above the
Marketplace search field), click **Add registry**, and enter the address shown below.

**Adding a registry trusts its signing keys.** StartOS adds the keys a new registry offers to
**System → Trusted Keys** as trusted for packages. Only add a registry whose operator you trust,
and review its keys there afterwards. Start9 says the same: it does not vet, endorse or support
services from custom registries.

## Corrections, additions and removals

Open an issue or pull request. Package and registry maintainers who want their entry changed or
removed: open an issue and it will be handled promptly. Don't edit `README.md` directly; it is
generated by `scripts/refresh.py` from `data/` and `curated.toml`.
