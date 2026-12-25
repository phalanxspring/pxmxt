# L.581–820 · QQQ event research

## Operating boundaries

Start from 36dc38d. Only existing single-worker paper hosting is supported. Live execution stays locked. The low-maintenance policy, modeled probabilities, price freshness, trade eligibility, account authorization and signed option flow requirements are unchanged. No paid subscription or auto-upgrade. Historical Replay is owner-only and shows aggregate metrics.

## Private setup

Use a free Basic Alpaca paper account. Generate the API key ID and secret privately in the paper dashboard. Keep them out of chat, screenshots, Git and shell arguments. As nodeadmin in an interactive NASDAQ terminal run

    python3 ~/trading-platform/deploy/configure-alpaca-data.py

The helper stores the pair in ~/.config/pxmxt-paper/alpaca-data.json with mode 0600 and refuses to replace an existing file. The importer will detect it automatically. Data requests use only HTTPS GET to data.alpaca.markets for QQQ stock trades and quotes, no redirects or environment proxies. Use a paper key because the provider credential may convey additional permissions. No Alpaca account, order or live brokerage endpoint is called.

See [Alpaca paper setup](https://docs.alpaca.markets/us/docs/paper-trading), [historical access](https://docs.alpaca.markets/us/docs/market-data-faq), [trades](https://docs.alpaca.markets/us/reference/stocktradesingle-1) and [quotes](https://docs.alpaca.markets/us/reference/stockquotesingle-1).

## Coverage matrix

| Range | Implementation and limits |
|---|---|
| 581–595 | Installed Schwab client supports NASDAQ_BOOK, OPTIONS_BOOK and LEVELONE_FUTURES. Subscription acknowledgement and actual samples are distinct. Verify live entitlement during regular trading. |
| 596–610 | Research enabled plus flow-enabled in the QQQ research directory gates regular-session streaming. One socket shares existing foreground option access. Reconnect after 60 seconds. Record 30-second summaries under the existing disk reserve. |
| 611–625 | First six distinct standard-format QQQ option names from the scheduled scan expire after six minutes. Foreground contracts excluded from research unless independently selected. |
| 626–640 | /NQ and /ES complete quote updates cross-checked against fresh existing active-contract context. Unsigned volume differences omitted on missing or decreasing observations. No complete futures time-and-sales feed verified. |
| 641–670 | After hours, rolling nine months of QQQ equity SIP. Five minutes immediately preceding 10:30, noon, 14:00 and 15:00 Eastern when before close. Inclusive API end filtered out. Up to 60 pages of 10,000 per type. Pages are consumed incrementally with compact nanosecond and price arrays. Legacy invalid or incomplete windows receive one new retry budget. Three failed attempts per window except auth and throttle backoff. Incomplete windows excluded. Raw events processed in memory. |
| 671–685 | Strictly preceding bid/ask up to one second old. At-touch side estimate only for regular, odd lot and intermarket sweep codes or absent flags. Unknown volume retained. Best-level price-aware OFI and displayed depth imbalance. |
| 686–700 | Same-price positive size additions and net size withdrawal are proxies. Absorption flag needs absolute estimated pressure above 30% and absolute print return below 0.05%. Trade count acceleration compares window halves. |
| 701–715 | Fixed exponential Hawkes kernels with one-second decay, branching ratios 0.2 and 0.5, first-half Poisson baseline. Second-half log gain per print needs 30 prints per half. No fitted or signed excitation claim. |
| 716–730 | Mean absolute estimated imbalance on completed 10,000 classified-share buckets, minimum five buckets and 60% classified volume. This is a VPIN proxy. |
| 731–745 | Sampled futures price and unsigned volume context supplements existing futures lead/lag and relative momentum analysis. No cash index basis or verified exchange aggression. |
| 746–760 | Five-level sweep against displayed option sizes for a five-contract round trip. $100 multiplier per price point. Shallow books omitted. No fees, queue guarantees or actual fills. |
| 761–775 | Bounded Qwen 14B historical concern classification retries offline windows independently of collection. Live contexts expire in 15 seconds. Historical equity estimates never qualify as signed option tape. |
| 776–790 | Compare strong inferred equity pressure with next five-minute QQQ move. Separate paired first eligible credit spread per day, close verified, all desk gates required. Simulate skipping adverse pressure above 25%. Charge at least $1.30 total commissions and $2 slippage, stress another $2. |
| 791–805 | Discovery shows sampled depth and futures. Historical Replay shows stream checks, import errors, coverage, classification, clustering and paired outcomes. |
| 806–820 | Promotion disabled. Require independent forward sessions, paired improvement after doubled slippage, adequate coverage and separate human review before any live ranking change. |

SIP data is delayed and reconstructed after hours. Signals are research comparisons and could not have been used live from this source at the original timestamps. No free historical full-depth options or CME order tape is assumed. Local qqq-flow-v1.sqlite stores aggregate results only. Repeated snapshot observations are not individual fills. Do not equate subscription status with market data availability.

## Extended market sampling

The approved extended-hours marker in the research directory enables five-minute read-only Schwab quote collection when the research worker is enabled. No login to the dashboard or Qwen process is needed. The 160-symbol basket uses two 80-symbol quote batches. Premarket starts at 04:00 Eastern, regular hours use the NYSE calendar, and after-hours ends at 20:00. The preceding 20:00–04:00 interval belongs to the upcoming NYSE session. This is a polling window. Eligibility, entitlement and liquidity vary by symbol. Existing fresh, stale and missing counts apply.

The index worker independently uses the installed CME_Equity calendar, including scheduled closures, session breaks and early closes. Each scheduled five-minute slot is claimed once in private futures-coverage-v1.sqlite. One request checks /NQ and /ES with the existing active-contract lookup. The separate futures archive retains its existing rolling retention and contract, real-time and timestamp validation. Historical Replay shows scheduled coverage across the last two futures trade dates. Period names are Eastern clock labels and the date is the CME session date. Existing requested Discovery samples remain separate. No new options subscriptions, order submission, P/L assumption or automatic ranking change. The market-hours depth stream retains its narrower schedule.
