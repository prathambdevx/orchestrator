# Shopify Theme Test

Updated 1/1/2027, 6:45 PM IST, from the session's own reports today. Questions: see `state.md` by number.

- **Current work:** #883 (Shopify API version, refusals start 16 April 2027): its check job ended 6:39 PM, typecheck and scan pass, small corrections go back to the builder, then one more run. The reply rules test runs one talk at a time. Also the three small text fixes for the Shopify token rule (for Base).
- **Found today:** Shopify closed the old way to connect a store (since 1 Jan 2026 no new custom app in the admin); our plugin can read only a lasting `shpat_` token, so a new client with only a Dev Dashboard app cannot connect. The real fix waits for Pratham's question 425.
- **Rules:** only Pratham's test store; never publish or go live.
- **Report:** `~/Desktop/Repos/shopify-theme-test/REPORT.md`
