# StartOS Service Directory

**Browse the 348 services on registries:** [jessemarkowitz.github.io/startos-service-directory](https://jessemarkowitz.github.io/startos-service-directory/) (search, filter, sort, choose columns) · **Download:** [CSV](data/services.csv) · [JSON](data/services.json)

> [!TIP]
> Looking for something? Open the [service list](https://jessemarkowitz.github.io/startos-service-directory/) and type a service name, a registry name, a category, or a word like *bitcoin* or *photos* into its filter box.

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

_List generated 2027-01-02._

## Registries

Every StartOS registry this project knows of. Registry operators can add theirs by pull request; see [CONTRIBUTING.md](CONTRIBUTING.md). Being listed means only that the registry exists. Start9 reviews the services on the registries it runs (<kbd>S9</kbd>). Apart from my own, **I have not vetted any registry here**, and adding one to StartOS trusts its signing keys.

_Table as of 2027-01-02. ⚠️ the registry did not answer at the last check (last known data kept). <kbd>S9</kbd> run by Start9 · <kbd>3rd</kbd> run by a third party. Svcs: services installable from it. Categories: services in each, as the registry assigns them._

| &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;Icon&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; | Registry Name | Trusted signers | Svcs | Categories |
|---|---|---|---|---|
| <kbd><img src="https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/data/registry-icons/start9.png" alt="Start9 Registry icon" width="40" height="40"></kbd> | <kbd>S9</kbd> **Start9 Registry**<br>[https://registry.start9.com/](https://registry.start9.com/)<br>The primary registry for StartOS, run by Start9.<br>Every service here is **maintained**, **recommended**, and **supported** by Start9. | Start9, drbonez, matthill | 106 | AI&nbsp;(5), Bitcoin&nbsp;(23), Developer&nbsp;Tools&nbsp;(5), Files&nbsp;and&nbsp;Productivity&nbsp;(43), Finance&nbsp;(4), Media&nbsp;(15), Networking&nbsp;(7), Nostr&nbsp;(3), Social&nbsp;(14) |
| <kbd><img src="https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/data/registry-icons/community.png" alt="Start9 Community Registry icon" width="40" height="40"></kbd> | <kbd>S9</kbd> **Start9 Community Registry**<br>[https://community-registry.start9.com/](https://community-registry.start9.com/)<br>The open registry for StartOS. Each service is maintained by its own developer.<br>To list a service of your own, follow the [packaging guide](https://docs.start9.com/packaging); help is in the [service packaging room](https://matrix.to/#/#dev-service-packaging:matrix.start9labs.com) on Matrix. | Start9, drbonez, matthill | 116 | AI&nbsp;(10), Bitcoin&nbsp;(45), Crypto&nbsp;(13), Files&nbsp;and&nbsp;Productivity&nbsp;(17), Finance&nbsp;(3), Media&nbsp;(12), Networking&nbsp;(8), Nostr&nbsp;(8), Social&nbsp;(7) |
| <kbd><img src="https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/data/registry-icons/paulscode.png" alt="PaulsCode icon" width="40" height="40"></kbd> | <kbd>3rd</kbd> **PaulsCode**<br>[https://start9.paulscode.com/](https://start9.paulscode.com/)<br>_No description provided by the registry owner._ | — | 24 | AI&nbsp;(3), Bitcoin&nbsp;(14), Data&nbsp;(2), Developer&nbsp;Tools&nbsp;(3), Featured&nbsp;(16), Lightning&nbsp;(2) |
| <kbd><img src="https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/data/registry-icons/testnet4.png" alt="registry.testnet4.info icon" width="40" height="40"></kbd> | <kbd>3rd</kbd> **registry.testnet4.info**<br>[https://registry.testnet4.info/](https://registry.testnet4.info/)<br>Maintained by [remcoros](https://github.com/remcoros).<br>Personal StartOS registry with general services and testnet4 packages. Support is best-effort through the issue tracker linked by each package. | github.com/remcoros | 17 | Bitcoin&nbsp;(11), Mining&nbsp;(2), Networking&nbsp;(2), Testnet&nbsp;4&nbsp;(2), Wallets&nbsp;(3) |
| <kbd><img src="https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/data/registry-icons/atoll.png" alt="Atoll Registry icon" width="40" height="40"></kbd> | <kbd>3rd</kbd> **Atoll Registry**<br>[https://start9.bobodread.com/](https://start9.bobodread.com/)<br>_No description provided by the registry owner._ | Dread | 27 | AI&nbsp;(0), Files&nbsp;and&nbsp;Productivity&nbsp;(18), Lighting&nbsp;(1), Media&nbsp;(2), Networking&nbsp;(1) |
| <kbd><img src="https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/data/registry-icons/mempool-guide.jpg" alt="start9.mempool.guide icon" width="40" height="40"></kbd> | <kbd>3rd</kbd> **start9.mempool.guide**<br>[https://start9.mempool.guide/](https://start9.mempool.guide/)<br>Package related to Bitcoin | horizon-new, kilombino, kyle | 17 | lightning&nbsp;(3), on-chain&nbsp;(6) |
| <kbd><img src="https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/data/registry-icons/spacesops.svg" alt="SpacesOps Registry icon" width="40" height="40"></kbd> | <kbd>3rd</kbd> **SpacesOps Registry**<br>[https://registry.spacesops.com/](https://registry.spacesops.com/)<br>_No description provided by the registry owner._ | — | 2 | — |
| <kbd><img src="https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/data/registry-icons/zsapping.png" alt="zsapping.net icon" width="40" height="40"></kbd> | <kbd>3rd</kbd> **zsapping.net**<br>[https://registry.zsapping.net/](https://registry.zsapping.net/)<br>_No description provided by the registry owner._ | zsapping.net registry signing | 2 | — |
| <kbd><img src="https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/data/registry-icons/sdbitcoiners.png" alt="SD Bitcoiners Registry icon" width="40" height="40"></kbd> | <kbd>3rd</kbd> **SD Bitcoiners Registry**<br>[https://registry.sdbitcoiners.com/](https://registry.sdbitcoiners.com/)<br>_No description provided by the registry owner._ | — | 1 | — |
| <kbd><img src="https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/data/registry-icons/spectreworks.png" alt="SPECTRE WORKS XBT Registry icon" width="40" height="40"></kbd> | <kbd>3rd</kbd> **SPECTRE WORKS XBT Registry**<br>[https://startos-registry.spectreworks.io/](https://startos-registry.spectreworks.io/)<br>Curated StartOS packages for the Bitcoin (XBT) network, maintained by SPECTRE WORKS. | — | 5 | Explorers&nbsp;(1), Indexers&nbsp;(1), Mining&nbsp;(1), Wallets&nbsp;(1), XBT&nbsp;Nodes&nbsp;(1) |
| <kbd><img src="https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/data/registry-icons/jessemarkowitz.png" alt="JesseMarkowitz Registry icon" width="40" height="40"></kbd> | <kbd>3rd</kbd> **JesseMarkowitz Registry**<br>[https://registry.markowitz.me/](https://registry.markowitz.me/)<br>Production services in the JesseMarkowitz Registry. Report issues / comments on https://github.com/JesseMarkowitz | Jesse Markowitz (Production Signing) | 1 | — |
| <kbd><img src="https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/data/registry-icons/stupleb.jpg" alt="StuPleb Registry icon" width="40" height="40"></kbd> | <kbd>3rd</kbd> **StuPleb Registry**<br>[https://startos.stupleb.xyz/](https://startos.stupleb.xyz/)<br>StuPleb's StartOS Registry | StuPleb | 27 | — |
| <kbd><img src="https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/data/registry-icons/cryptosquid.jpg" alt="Cryptosquid Registry icon" width="40" height="40"></kbd> | <kbd>3rd</kbd> **Cryptosquid Registry**<br>[https://registry.thecryptosquid.com/](https://registry.thecryptosquid.com/)<br>_No description provided by the registry owner._ | Cryptosquid | 10 | — |

### Pre-release registries (beta and test)

These carry pre-release builds for people testing them. Don't add them to a server you rely on. On the site, a service found only here is labelled *Beta only* or *Test only*.

| &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;Icon&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; | Registry Name | Trusted signers | Svcs | Categories |
|---|---|---|---|---|
| <kbd><img src="https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/data/registry-icons/start9-beta.png" alt="Start9 Beta Registry icon" width="40" height="40"></kbd> | <kbd>S9</kbd> **Start9 Beta Registry**<br>[https://beta-registry.start9.com/](https://beta-registry.start9.com/)<br>Pre-release builds of the services in the Start9 Registry.<br>Report what you find in the [service testing room](https://matrix.to/#/#dev-service-testing:matrix.start9labs.com) on Matrix. | Start9, drbonez, matthill | 109 | — |
|  | <kbd>S9</kbd> **Start9 Community Beta Registry**<br>[https://community-beta-registry.start9.com/](https://community-beta-registry.start9.com/)<br>Pre-release builds of the services in the Community Registry.<br>Report what you find in the [service testing room](https://matrix.to/#/#dev-service-testing:matrix.start9labs.com) on Matrix. | Github Actions, Start9, drbonez, matthill | 128 | — |
| <kbd><img src="https://raw.githubusercontent.com/JesseMarkowitz/startos-service-directory/main/data/registry-icons/jessemarkowitz-test.png" alt="JesseMarkowitz Test Registry icon" width="40" height="40"></kbd> | <kbd>3rd</kbd> **JesseMarkowitz Test Registry**<br>[https://test-registry.markowitz.me/](https://test-registry.markowitz.me/)<br>Test builds of services in the JesseMarkowitz Registry. Report issues / comments on https://github.com/JesseMarkowitz | Jesse Markowitz (Production Signing) | 1 | — |

## Services

The services are on the site: [jessemarkowitz.github.io/startos-service-directory](https://jessemarkowitz.github.io/startos-service-directory/). 348 are on at least one registry above (15 of them only on a beta or test registry), and those are what the site shows. It also keeps 193 public `*-startos` repositories that target StartOS 0.4, were pushed to in the last 12 months, and are not on any registry, so you can see who else has packaged a service. They are hidden until you tick *Include services not on a registry* (you would have to download or build them and sideload them yourself; older 0.3.x wrappers are left out). 90 of those have no release with a `.s9pk` file attached, which often means the package is still being built; the site labels them *No published build*. Across the whole list, 7 services call themselves alpha, beta, experimental or similar, and are labelled with that word. The same data is in [`data/services.csv`](data/services.csv) and [`data/services.json`](data/services.json).

**19 added to the list in the past 7 days** (since 2026-12-27; 7 on a registry). On the site, tick *Added in the past week* or sort by the **Added** column. Added is the date a service first appeared here, not its release date.

Code hosts searched:

- [GitHub](https://github.com): 544 active of 679 `*-startos` repositories found
- [GitLab](https://gitlab.com): 6 active of 6 `*-startos` repositories found

_Codeberg does not allow automated or AI tools to search its repositories, so if you are developing StartOS services on Codeberg, you need to provide that information to us manually: open an issue or a pull request._
