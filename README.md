# QMS Parallax

**Is my QMS node behind, or did the public RPC miss a check?**

[Open the dashboard](https://qms-parallax.nodeinfra.workers.dev/) · [Watch the 60-second demo](docs/QMS-Parallax-Demo.mp4) · [Verification](docs/verification.md) · [Roadmap](ROADMAP.md) · [QMS setup guide](https://docs.qms.finance/for-developers/run-a-node/)

QMS Parallax is an independent monitoring and diagnostic tool for QMS Testnet 2 (chain ID 19480). It compares local Reth and Casimir observations with a public RPC, records incidents and helps operators decide what to check next. A support report preserves the evidence. Optional Telegram alerts run on the node machine.

## Try it in a minute

1. Open **Network**. Compare the latest and finalized heights. Parallax checks the public RPC's finalized hash against [QMS Scan](https://testnet.qmsscan.io/) at the same height.
2. Select **View Demo → During timeout**. On 26 December 2026, the public head request timed out while Reth responded and Casimir was in sync. The gap was unknown. A failed endpoint alone cannot establish a network outage.
3. Choose **After recovery**. Both heads reached 224,002 and the finalized hashes matched at 224,000. The original incident remains in the history.
4. Select **Copy Diagnostic Report**. The report separates the diagnosis at the sample from recent incidents, including start, status, observed duration and recovery time in UTC. If clipboard access fails, the page displays selectable text. Review reports before sharing because timestamps and heights can identify events.

Network and the historical demo require no agent, registration or wallet. Demo reports are explicitly marked. The demo covers 104 sampled minutes of a rolling day. Six public checks failed across five incidents. Local RPC and Casimir passed all 104 checks each.

## Verified on a real node

On 27 December 2026 the project operator paired a QMS node, ran diagnostics and copied a report from My Node. At 14:20:17 UTC, both heads were **233,305**, the gap was **zero** and the finalized hashes matched at **233,303**. The copied report included eight recovered public RPC incidents. The operator also received a separate Telegram test message.

[See the evidence and limits](docs/verification.md). These are observations from the project's own node. Independent testing is the next milestone.

## Monitor an existing node

Use Linux with systemd, Python 3.10+, curl and sha256sum. The node must already be running. Do not expose local RPC ports.

1. Select **Monitor My Node** in your own browser. Check the site address and review the linked agent source. Copy the command and keep it private.
2. Run it on the machine that runs the node. Use a root terminal for the system installation if you plan to use the local collector and Telegram together. A persistent systemd user session also supports a standalone web agent.
3. Wait for the first reading and choose **Run Diagnostics**. The browser checks the latest sample. It cannot run commands on the node. After a reload, **Get a new code** invalidates a lost pending code immediately. Codes expire in five minutes and work once.
4. If needed, use **Custom ports** to set both loopback ports. Defaults are Reth 8545 and Casimir 5052. Existing local Parallax settings are used when present. The agent checks only the configured endpoints.

**Existing web installations** can still report the original metrics. To enable the incident list and public finalized height, expand **Update web agent** under **Incident History**. Run the verified command as the original installer. It keeps the pairing. Allow two collection cycles. A shared system installation needs a running, matching local 0.4.1 collector with the same ports.

## How to read the result

| Label | Meaning |
| --- | --- |
| Confirmed observation | A direct measurement, such as a wrong chain ID or unequal hashes at a common finalized height. |
| Likely issue | A pattern warrants investigation. Check the recommendation before intervening. |
| Insufficient data | A source, comparison or recent reading is missing. |
| Stale | More than 150 seconds since a reading, or freshness cannot be verified. |
| Offline | No initial sample or over ten minutes since the last sample. This describes telemetry. The host may still be running. |

The head gap is public height minus local height. A positive gap means the local reading trails the reference. Finality lag is head minus finalized height. More than five blocks prompts investigation. A five-minute stall requires consecutive observations. A failed check is different from a confirmed stall. Short differences can reflect request timing. Missing measurements provide no evidence of recovery.

## Local collection and incident history

The standalone agent uses the Parallax collector and SQLite incident tracker once per minute. A system installation with the pinned local release and matching ports uses a systemd post-collection step to project the latest reading and incident summaries into a private file. The web service receives it via LoadCredential. It never needs the Telegram credentials or a copy of the database. The local alert sender consumes the collector's existing local alert summary. A stale shared sample cannot be refreshed by simply resending it.

A user service cannot read the private system collector. It maintains its own journal, as does a web installation targeting different ports. Use one system installation with matching ports to avoid parallel polling. When switching sources, the site shows the selected journal. Separate local databases are preserved.

The browser receives at most eight incidents started within the last seven days. Only category, start and observed recovery times are included. Open incidents have no recovery time. Elapsed time spans observations, so gaps can hide earlier recovery. The journal and the main diagnosis can use different thresholds. For example, a single public timeout can be recorded before Telegram escalation.

## Telegram Alerts

After connecting, expand **Telegram Alerts**. Create a dedicated bot with [BotFather](https://t.me/BotFather) using /newbot. Run the separate setup command on the node machine as the original installer. It uses the local Parallax module and may require sudo. Enter the token only at the hidden terminal prompt. Start the bot in a private chat, send the pairing challenge, then follow the terminal prompt and confirm the six digits received in Telegram. The module discovers the chat ID locally. Confirm that alerts are enabled. Run the same setup command again for a delivery test.

Run these commands as root, or prefix each with sudo.

| Command | Purpose |
| --- | --- |
| qms-parallax telegram-status | Check pairing and timer state. |
| qms-parallax telegram-enable | Enable an already paired bot. |
| qms-parallax telegram-off | Stop alerts and remove local pairing. |

To rotate the token, turn alerts off, revoke the old token in BotFather and repeat setup with the new token. The local sender delivers incidents and recoveries directly to Telegram. Reference timeouts are filtered by the existing local policy. A machine that is completely offline cannot send its own outage alert.

## Data, access and removal

The agent sends numerical heights, sample time, slot distance, Reth and Casimir states, finalized hash comparison and limited incident summaries over HTTPS. The site receives no node keys, passwords, raw logs, bot tokens or chat IDs. The hosting provider sees the connection IP. Telegram sees its own bot traffic.

A secure, HTTP-only, same-site browser cookie grants read access. The sender credential can upload and revoke its own link. D1 stores digests of the pairing code, browser credential and sender credential. The application stores the latest sample, its incident summaries and height change times. A new accepted reading replaces the previous payload. Incident entries age out of the view at seven days. Access expires after 24 hours without a fresh reading. An hourly job removes expired rows, with additional cleanup during traffic.

Use **Disconnect** before clearing browser cookies. This deletes the live web row, including its summaries, and revokes the sender. To remove the agent and its timer, use **Node settings → Uninstall web agent** or **Help**. Preview the changes first and use the original installer account. Web removal preserves the node, local databases and Telegram. If revocation cannot reach the site, disconnect in the linked browser.

## Repository and local verification

| Path | Contents |
| --- | --- |
| [source/agent.py](source/agent.py) | Downloadable Linux web agent, local checks and journal integration |
| [source/alerts.py](source/alerts.py) and [the pinned collector](source/qms_parallax_v041.py) | Optional Telegram setup and local delivery |
| [source/](source/) | Worker routes, network checks, pairing and browser interface |
| [scripts/](scripts/) | Assembly, artifact validation, tests and local test server |
| [drizzle/](drizzle/) | D1 pairing schema and indexes |
| [wrangler.example.jsonc](wrangler.example.jsonc) | Cloudflare Workers configuration template |

Use Node.js 24, npm and Python 3.10+ on Linux. Run from the repository root.

```sh
npm ci
npm test
```

Tests use synthetic RPC responses, temporary databases and simulated Telegram delivery. They require no bot, operator account or running node. The build verifies the pinned collector and assembles the downloadable scripts. Do not edit the generated Worker directly.

For a local build and preview, copy the example to a new, ignored configuration file. Preserve any existing local configuration.

```sh
cp -n wrangler.example.jsonc wrangler.jsonc
npm run check
npx wrangler d1 migrations apply DB --local
npm run dev
```

The example contains a placeholder database ID. For deployment, use browser authentication with `npx wrangler login`, confirm the account with `npx wrangler whoami` and configure your own D1 ID in the ignored file. For a fork, set the intended HTTPS origin in `source/agent.py` before building. Keep the DB binding, hourly expiration job and `fetch_redirect_error` flag. Check existing migration status before applying pending migrations. Never reinitialize a live database. The local preview is for inspection. Its installer still points to the configured HTTPS origin.

## Roadmap

The [90-day plan](ROADMAP.md) covers independent testing, more accurate diagnoses, lower agent overhead and stability across configurations. **PoUW miner monitoring is the key next direction.** Integration starts as soon as community mining opens and QMS publishes official tools and specifications. Mining Dashboard, Mining Economics and Mining Alerts are planned. No release date is assumed.

## License

[MIT](LICENSE). QMS Parallax is an independent community project.
