# Operator verification and release evidence

[Public dashboard](https://qms-parallax.nodeinfra.workers.dev/) · [One-minute walkthrough](QMS-Parallax-Demo.mp4) · [Roadmap](../ROADMAP.md)

**Scope** — QMS Testnet 2, chain ID 19480. All times are UTC. This page summarizes checks on the project's own node, a historical replay and isolated software tests. It contains no installation commands, credentials or private logs.

## Connected node · 27 December 2026

A real operator paired the local agent with My Node, ran diagnostics, reviewed Incident History and copied the diagnostic report. The following values come from the same report. The assessment used an existing reading.

| Observation | Result |
| --- | --- |
| Sample | 14:20:17 UTC |
| Assessment | 14:21:41 UTC |
| Diagnosis | Confirmed observation · Your node is in sync |
| Local and public heads | 233,305 and 233,305 |
| Head gap | 0 blocks |
| Local and public finalized heights | 233,303 and 233,303 |
| Common finalized hash | Matched at block 233,303 |
| Incident History in the copied report | Eight recovered Public RPC incidents, each with a one-minute observed duration |

A separate delivery test reached the operator's private Telegram chat. The local pairing and timer were enabled. No credentials or private chat screenshots are included. A test message confirms delivery at that time. The incident and recovery logic was also exercised with a simulated Telegram endpoint.

## Historical demo · 26 December 2026

Select **View Demo** and compare the two states. Copy the report in each state to see how the diagnosis and the incident list change.

| UTC | Operator evidence | What it means |
| --- | --- | --- |
| 12:27:17 | Reth head 223,983. Casimir passed. The public head request timed out. | The head gap was unknown. The report shows the incident as open at that sample. |
| 12:28:17 | The next successful public check closed the incident. | The observed interval was one minute. Exact downtime between observations is unknown. |
| 12:29:17 | Both heads reached 224,002. Finalized hashes agreed at 224,000. | The recovered event remains in history alongside the in-sync diagnosis. |

The archive covered **104 of 1,440 minutes** in the rolling day. Local RPC and Casimir each passed 104 of 104 checks. Public RPC passed 98 of 104. Six failed checks formed five incidents. Missing minutes do not count as successes or failures. This archive is separate from the later connected-node report.

## Public network · 27 December 2026

At 14:59:14 UTC the public RPC returned head 233,545 and finalized height 233,543. QMS Scan and the public RPC agreed on the finalized hash at 233,543. This is a separate public measurement. My Node compares the local and public RPCs at a common finalized height.

## Reproducible checks

Run `npm ci` and `npm test` from the repository root. The tests use temporary databases and synthetic inputs. They cover normal operation, failed local and public checks, lag, finality stalls, missing and stale readings, recovery, report contents, pairing races, reissue, replay rejection, isolation and deletion. The test suite also checks the agent, removal safeguards and simulated Telegram delivery. These tests do not require a live node.

The release was built from the pinned dependencies and checked against the public HTML, CSS, browser script and both downloadable Python files. All five matched byte for byte. The live node was not interrupted for fault testing.

## Measurement limits

The verified activity belongs to the project operator. The product does not maintain a verified rolling count of distinct people. Node links can expire or be replaced. Samples, demo visits, incidents and Telegram messages do not establish adoption.
