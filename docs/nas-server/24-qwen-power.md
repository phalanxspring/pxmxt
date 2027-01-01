# Local Qwen power controls

The Qwen computer is also a personal PC. It must veto NAS power requests locally. Start in Monitor only, leave automation off during installation and stay present for sleep and hibernate testing. The previously observed wake followed a full shutdown according to the operator. It does not prove S3 or S4 recovery.

## Components

- The user service qwen-power.service uses a separate pinned runtime under ~/.local/share/qwen-power/runtime and a private 32-byte pairing key stored as hex outside Git. It binds 192.168.0.5 TCP 9123. Only 192.168.0.167 is accepted. Existing IP reservations, LAN broadcast and synchronized clocks are required. Do not expose this listener through the public tunnel.
- The Windows agent polls outbound every ten seconds. Its installer is available without a secret from that address to the reserved client only. Verify the download against the separately delivered release SHA256 before execution. Pair through a private terminal, never through chat. The protocol signs both directions with HMAC-SHA256, a fresh nonce and a 30-second request timestamp tolerance. Guard labels and action names are visible on the LAN. No key is sent. The agent accepts only sleep, hibernate, shutdown or no action.
- The installer creates a SYSTEM startup task and restricts the program and key folder to Administrators and SYSTEM. It leaves Windows sign-in, firewall, firmware, execution policy settings and model startup unchanged. No forced application exit. Run the installed script with -Check from an elevated shell to inspect the current guard without polling.
- System health uses paired owner authentication, same-origin POSTs, an explicit action allowlist and confirmation for Auto and power-down. A request is not proof of a completed transition. The controller stores only the latest request. Monitor only permits manual requests. Keep awake prevents NAS power-down and requests wake if unreachable. It cannot override Windows local sleep policy.
- Auto uses the existing NYSE calendar from 75 minutes before open to 45 minutes after close, including short days. Interactive high-priority demand or at least ten queued backfill and order-flow jobs combined also request wake. Automatic wake requires both an unreachable model and an absent agent. Retry spacing is at least ten minutes. A request arriving while the PC boots may require a retry. The model listing alone does not verify inference.
- Only hibernation is automatic. Power-down including manual controls requires valid workload telemetry, an idle scheduler, zero runnable tracked jobs, the exact model listed, 30 idle minutes outside protected hours, and a ready Windows agent. A command expires instead of waiting indefinitely for eligibility. Windows also requires five minutes of stable eligible session checks and a final recheck. Use Keep awake before long jobs. An administrator can create an empty keep-awake file inside the agent directory for a persistent local veto. Disable and stop the scheduled task to disconnect the agent.
- No automatic account login, broker permissions, order paths or changes to price collection. The dashboard heartbeat reports aggregate queue counts only. The listener has no need for access to broker credentials.

## Acceptance checks

Verify the unlocked guard first. Lock the console and verify that recent activity, a second user session, a local override or GPU load inhibits power-down. With work saved and the PC idle, test Sleep and Hibernate individually from a second device. For each test, verify that the PC went to the requested state, use Wake PC, confirm network and model recovery and run a short inference. Confirm wake source locally with powercfg /lastwake when available. Do not assume recovery from a failed transition. Enable Auto only after verification. The Windows task must be tested on the physical PC.

To disable the NAS controller run systemctl --user disable --now qwen-power.service. Use Monitor only first to clear automatic mode. The dashboard and paper data are independent.

## Windows session safeguards · December 28 update

A locked console requires 30 minutes since input. One disconnected session may qualify after 30 minutes since the later of disconnect and last input with a verified vacant console. Active RDP, unlocked desktops, additional users, transitions and uncertain session states block power-down. Windows checks the session and local keep-awake override again immediately before acting.

Ready indicates session eligibility. A requested shutdown can interrupt downloads or other background work even when Windows reports power requests or high CPU or GPU use. NAS workload checks still apply. Sleep and hibernation require five minutes of quiet workload checks and a final workload check. A retained session vetoes sleep. Sent indicates dispatch only. Install the verified script with -Update in an elevated Windows PowerShell process to preserve pairing. Use -Check in a fresh process to inspect both guards.

## Bounded wake recovery · 2026-12-26

The NAS utility ~/.local/bin/qwen-wake defaults to a dry run. With --send it runs the same worker as the dashboard Wake action. A shared nonblocking local lock allows only one sequence. Controller polling continues during wake attempts. The worker checks for a fresh Windows agent response, Qwen endpoint or ping before sending. The first evidence of reachability permanently stops packet retries in that run. The service remains in Monitor only unless the owner changes modes.

Target offsets in seconds from start are 0 and 15 for subnet UDP 9, 30 for subnet UDP 7, and 60 for raw Ethernet 0x0842 on vmbr0. Probes can delay dispatch by several seconds. If raw transmission is unavailable, the fourth attempt uses limited broadcast UDP 7. No privilege changes are required or recommended. These are local send results. They cannot confirm receipt at the NIC.

The worker checks the agent at 120 seconds and reports missing inference at 180 seconds. When listed, Qwen gets one short READY inference check. Success requires both responding agent and verified model. At about 240 seconds a failure notice is recorded and shown in System Health for up to an hour unless superseded. Check ~/.local/share/qwen-power/wake-history.jsonl for timestamped attempts. No external notification service is used. A wake request cannot enable Auto or issue power-down commands.

## Shutdown Now · December 28

System health offers a separate, confirmed manual action. Update the controller before installing the new Windows agent. The button stays disabled until a signed poll confirms a locked console alone or a vacant console with exactly one disconnected user. This action skips elapsed idle and quiet periods only. Sleep, hibernation and ordinary shutdown retain their timers. Keep awake, protected market hours, missing model, stale telemetry, pending jobs and NAS-managed inference still block it. After confirmation the controller waits for a new queue sample and a signed eligible poll. Windows rechecks the session immediately before requesting non-forced shutdown. Unrelated inference outside the NAS scheduler and unsaved background work may be interrupted. Sent means dispatched, not verified off.

## Manual and scheduled wake · December 29

System Health → Qwen power management. Manual cancels scheduling. Wake PC requests one bounded check. Auto wake only uses the protected window and demand rules without automatic power-down. Auto wake + sleep requests guarded S3 sleep only with a locked console and the existing Windows workload veto. Auto wake + hibernate preserves the previous Auto mode. Confirm a physical round trip for the chosen state before enabling automatic power-down. A full shutdown test cannot verify sleep or hibernation. A cold boot may still require local sign-in to start inference.

Superseding the earlier retry policy, temporary reachability pauses retries. If reachability disappears during the four-minute check, the remaining attempts resume with minimum spacing of 15, 15 and 30 seconds. An already-online model is distinguished from recovery after a packet. Standby link lights and successful sends do not establish firmware wake support.

## Automatic wake and guarded full shutdown

Select Auto wake + shutdown in System Health. Manual stops scheduling and Keep awake vetoes shutdown. The existing wake triggers apply. Until the updated Windows agent reports a signed v-prefixed guard, this mode is wake-only. The controller never schedules Shutdown Now. The protected market window, pending jobs, recent model demand, missing telemetry or unlisted model block automatic shutdown.

After 30 idle minutes, two strict signed polls must bracket a new queue sample. The controller needs an exclusive inference lock with the applicable quiet period since its last use. Hosted scheduler reservations hold shared locks through completion. During the 20-second handoff new reservations fail temporarily. A Windows workload check includes CPU, GPU, power requests and connections to local port 1234. Five minutes of quiet and the existing locked-console or single disconnected-session rules apply. Windows rechecks locally before non-forced full shutdown. Unknown state vetoes the request. The NAS cannot guarantee detection of other local applications, unsaved work or input after the final check. Use Keep awake or the agent's local keep-awake file during unattended tasks.

Verify the published installer hash independently and run -Update in a fresh elevated Windows PowerShell process. Confirm a signed poll and an active-session veto first. A dispatched request is not proof of power-off.

## Empty sign-in screen after unattended startup

Previously, a vacant console with no other session always resulted in unknown. The agent now checks that case separately. The console must still be connected with the same ID, empty account and domain, no recorded logon and consistent WTS timestamps showing at least 30 minutes without input. GetLastInputInfo from the SYSTEM service would only observe its own session. Missing, negative or future timestamps block shutdown. An explicit zero timestamp requires the independent check below. No active remote sessions are allowed. The existing disconnected-session policy is separate.

Only the guarded automatic action is eligible on that screen, even when the controller shows manual buttons. Windows still requires five continuous quiet minutes, a fresh matching final state and the original power and CPU/GPU checks. A final local TCP check blocks commands during RDP and Qwen connections. NAS inference locking and queue checks are unchanged. A user can select Keep awake before long-running tasks.

When the empty-screen check runs, the Windows agent can save the latest state change and field validity flags to Program Files/NasdaqQwenPower/sign-in-status.txt. No account names or keystrokes are saved. Check the timestamp before interpreting it. Re-test from a full boot without signing in. Do not infer success from a dispatch alone.

### Zero last-input time on an empty console

The SYSTEM task subscribes to [Windows global presence](https://learn.microsoft.com/en-us/windows/win32/power/power-setting-guids). Only a verified vacant console with a zero last-input timestamp can use this fallback. Require 30 continuous minutes in NotPresent or Inactive across Windows sessions, followed by the existing five quiet minutes. Present or unknown notifications, a change of console, observation gaps over 30 seconds or polling errors reset the timer. Registration failure or no initial notification keeps shutdown blocked.

The diagnostic records zeroInput, subscribed and presence when this path runs. Presence -1 is unknown, 0 is present, 1 is absent and 2 is inactive. The local C# harness exercises callback decoding, timers, session rules and 768 action combinations. Verify notification delivery on Windows after an unattended boot before considering the physical test complete.

### Overnight background cooldown for automatic full shutdown

The news ledger showed completions at 05:51:34, 05:58:22 and 06:26:16 UTC on December 30, 2026. Each restarted the old 30-minute wait. In autodown, news, news_replay, backfill and history_review now require five minutes after completion. The scheduler records every other job as foreground through completion, including unknown labels and failed calls. Foreground work, startup, wake, mode changes and the end of market protection retain a 30-minute interval. Missing foreground telemetry retains the longer cooldown. Ordinary manual requests retain their existing timers.

Active and waiting calls hold shared locks. Automatic shutdown still requires zero runnable tracked queue counts, a fresh second sample between signed strict polls, an exclusive lock and the Windows final safeguards. If background work never leaves five quiet minutes, the PC stays on. Deferred news follows the calendar rule below. Other work follows the demand, ten-job or market wake policy. This does not protect unmanaged local workloads that Windows cannot detect. Use Keep awake while running such tasks.

### Overnight news collection and premarket review

Keep collecting public headlines into the existing news ledger. In scheduled modes, defer review outside the NYSE window from 75 minutes before open through 45 minutes after close, including holidays and early closes. Even a manual wake in a scheduled mode leaves overnight stories queued. Explicit Keep awake and Monitor modes retain normal review behavior.

The visible news count includes deferred stories. News never contributes to the automatic backlog wake threshold. Only a worker explicitly reporting news_deferred outside the window can exclude these stories from the shutdown check. Running or waiting scheduler calls, non-news jobs, Windows vetoes and the exclusive inference lock still apply.

During the window the worker waits for a fresh controller report listing the model, then resumes the normal single-story review loop with priority for fresh news. Historical reviews retain replay labeling. A large backlog may continue past open. No change to data collection, brokerage or execution permissions.

### Workload diagnostics in System Health

The paired agent can append a bounded diagnostic code, CPU and GPU percentages (-1 means not sampled), remaining workload quiet seconds and the temporary NAS source port of a model connection to its authenticated poll. Legacy polls remain supported without detail. The controller verifies the complete signed message before using these fields. It retains only aggregate status and the last reset category, never the source port, Windows process names or raw power requests. Diagnostics expire after 25 seconds without a poll.

The existing 15-second GET /v1/models check now requests connection close and records the temporary socket port in memory. An observed NAS connection to the Windows model port matching that port within 15 seconds counts as a possible probe collision. A match can coincide with another veto. It never overrides the guard. A missed match does not prove no collision. Check the probe count and last reset over at least five continuous minutes without user activity. The counter resets on controller restart. The Windows check stops at the first blocking stage. CPU and GPU are unavailable during earlier vetoes. Unexpected powercfg output continues to block shutdown. Use elevated powercfg.exe /requests locally to identify the requesting application if necessary.

The Windows timer measures the five-minute workload quiet period. NAS timers cover foreground and background grace only. Windows session eligibility, queue and inference locks, demand, protected hours, two signed guard checks and final local checks remain independent. Update agent after controller deployment using the verified installer in a fresh elevated Windows PowerShell 5.1 process.

In guarded full shutdown mode, the controller schedules due model checks one to four seconds after a signed updated-agent poll, during the Windows ten-second pause. Checks can therefore be farther apart than 15 seconds. After 25 seconds without a poll the ordinary probe schedule resumes. The controller skips probes during the exclusive shutdown handoff. No socket is exempt from the Windows veto.

### Guarded full shutdown wake policy · January 2027

In Auto wake + shutdown only, the controller can automatically wake an offline PC during the NYSE protected window, from 75 minutes before open to 45 minutes after close. Outside the window, interactive inference and backlog counts cannot power on the machine. Explicit Wake PC and the independent Remmina wake utility remain available. Other modes retain their existing policies. This does not prevent firmware, peripheral, or external network wakes.

The controller saves the reason for a dispatched wake in the last-action record and prints the category to its user journal. It records no request content. A dispatched wake still requires confirmation. Windows activity, demand, runnable jobs, cooldowns, and the inference lock continue to block shutdown independently.
