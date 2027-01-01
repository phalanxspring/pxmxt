# Fills & Outcomes

Open the combined view under Trading. PAPER shows the automatic archive, manual receipts, selected-account outcome reports and a read-only Schwab lookup. Account mode hides paper sections. Changing the selected account clears private results. The live order lock is unchanged.

The authenticated paper-session fills query reads both simulation ledgers without writing. All sessions are available, newest entries first, 50 per page. Select a session by Eastern date. Entry and exit times are UTC. One row represents one entered position with its legs and any recorded exit. A missing close has no realized result. Operational includes QQQ and NDX, while Primary, Control and Challenger are separate QQQ simulations. Multiple portfolios can enter the same spread. Pending signals, rejections and shadow replays have no fill in these ledgers. Shadow comparisons remain under All shadow studies.

Manual receipts use independent 20-row pages. A reported Schwab fill is labeled LIVE and user reported. Unverified manual entries without a source remain unverified. Outcomes do not establish broker settlement. Do not sum reported outcomes with broker transactions.

Choose a linked account and use Load last 30 days for on-demand Schwab TRADE records. Previous 30 days moves to the adjacent earlier window. Only VALID records are displayed. Each request handles up to 5,000 returned records, with 50 valid transactions per display page. Larger responses fail closed. Completeness depends on Schwab retention and response limits. Results are transient. Cash flow is distinct from realized P/L. No order or account modification is performed.
