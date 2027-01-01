# Closed-session Discovery chart

The default closed-session QQQ view requests local history before the user starts scanning. This is an authenticated, paired-owner GET to the existing Discovery bars route with archive=true. It never invokes a market-data client or starts a scan. The same fallback is available for covered basket symbols when a scan starts.

The last seven days of regular, premarket and after-hours trade samples come from the existing local snapshot ledger. Samples require a real-time flag at capture, positive last price and a trade time no later than receipt. The display uses the original trade time. Samples do not establish an official closing price. The QQQ close comes separately from the most recent completed session in the daily close ledger when present. An archive line is a sequence of sampled observations, not minute candles. A newer completed minute bar takes precedence over the sampled history. Live option pricing, position valuation, ranking and order eligibility never read the archive response.

If the local archive is absent, the closed default view offers Start live for recent bars. No live trading is enabled by this view.
