# QMS Parallax roadmap

The first 90 days focus on operating QMS nodes reliably. The periods start at the beginning of the program. These are planned milestones. The mining work has its own release conditions.

## Days 1–30 · Independent testing and onboarding

Invite independent Testnet 2 operators to try the demo and connect a node. Ask where they hesitate, which instructions they need and whether the diagnosis matches their own checks. Test default and custom ports, reconnecting after a lost command, interrupted uploads and clean removal. Fix reliability issues and simplify the steps that cause failed connections.

**Deliverable** — A pilot summary and revised setup guide. Report the number of consenting trials, completion rate, median time to the first reading and common failure points. The target is a first reading within two minutes. No result is assumed.

## Days 31–60 · Diagnosis and agent efficiency

Compare operator feedback with redacted incident timelines and controlled fault replays. Review false alarms from transient RPC timeouts, missing samples and finality delays. Improve how reports distinguish direct observations from likely causes. Profile CPU, peak memory, request count and payload size before and after each change.

**Deliverable** — A reproducible set of cases, sample support reports and a comparison of alert accuracy and agent cost. Keep unresolved cases separate from confirmed false alarms.

## Days 61–90 · Stability, scale and configuration coverage

Run sustained and concurrent tests in an isolated environment. Check freshness, browser isolation, expiry and recovery under load. Test supported Linux and systemd setups with standard and custom loopback ports, standalone installations and the shared collector. Document the first limiting resource and the configurations that pass.

**Deliverable** — A stability report, configuration matrix and release checklist with measured capacity limits and known issues.

## PoUW Mining · Key next direction

Start integration **as soon as QMS opens mining to the community and publishes official tools and specifications**. This trigger is independent of the 90-day schedule. No mining launch date is assumed.

| Planned component | Operator question | Evidence required |
| --- | --- | --- |
| Mining Dashboard | Is the miner working, waiting for a job or affected by node sync? | Official worker and job states alongside Reth and Casimir checks. |
| Mining Economics | What work and rewards can I verify, and what did it cost? | Documented work and reward records. Keep operator cost assumptions separate from measured results. |
| Mining Alerts | Did the miner stop making progress, and when did it recover? | Official failure and recovery signals. Reuse local Telegram delivery and distinguish miner issues from reference failures. |

The current MVP monitors nodes. It does not run miners, estimate earnings or change node settings.
