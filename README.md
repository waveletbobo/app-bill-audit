# app-bill-audit — what your Atlassian app bill does when the team grows

A small local script (Python 3, standard library only, nothing to install).
You fill in a CSV of the Marketplace apps on your Jira/Confluence site; it
tells you, with arithmetic you can check:

- **The bill that appears as you grow.** 76% of the most-installed paid
  cloud apps charge nothing at 10 users or fewer (sellerkit, measured
  2026-09-07, n=400), so the first real bill tends to arrive for many apps
  at once. Enter the price quoted for your target size and see the total
  before user 11, while dropping an app is still free. Only apps you enter
  at 0 now count as currently free; a blank current price is unknown and
  stays out of every total. Apps you enter as `payment_model=free` stay
  out of this section's figures entirely — Atlassian's Free model means
  customers don't pay, so no bill and no paid-app benchmark is estimated
  for them — and an app entered at 0 at the target too has no new bill.
- **Idle but billing** apps, by your own definition of idle.
- **Licensed for everyone, used by a few.** Paid-via-Atlassian licenses
  must match the host license exactly (Atlassian's official docs), so on
  those apps you cannot trim seats on one app — the report shows cost per
  actual user so keep/replace/drop is an informed call. Atlassian lists
  three payment models (Paid via Atlassian, Paid via Vendor, Free), and a
  vendor runs its own licensing, so this rule is applied only to apps you
  enter as `payment_model=atlassian`. Vendor-billed and unknown-model apps
  are listed separately, with no licensing conclusion drawn.
- **Annual switch.** Atlassian states the annual cloud app price is 10x
  the monthly price; the report prices that trade on your kept
  Paid-via-Atlassian apps only, and only when you entered a last-used
  date below your idle threshold: an app whose last use is unknown is
  listed separately with no annual figure, never assumed kept or
  non-idle. Vendor-billed, unknown-model and Free-model apps are named
  as what they are and get no annual-saving figure.
- Connect-framework apps listed as entered in your CSV (no money figure
  claimed for these).

A `--mode shopify` flag runs the shared leak core (idle apps, and apps
entered as `billing=usage` with no spending cap) on a Shopify app list. A
flat monthly app is never reported as usage-billed or as an overage risk.

## What it deliberately does not do

- No account access, no scraping, no upload. Your CSV stays on your machine.
- No invented prices. Atlassian has been replacing monthly tiers with
  maximum-quantity billing since July 2025 (staged rollout), so exact
  amounts have to come from the price quoted for your site. If you leave a
  price blank at a 50-user target, you get a clearly labelled benchmark
  range (50-user list prices, p25 $29.17 / median $45.83 / p75 $78.86,
  n=398, CC BY 4.0); at any other target size it refuses to estimate,
  because 50 is the only point that was measured. Those percentiles
  describe one app: with several prices missing, the report shows the
  per-app percentiles plus same-percentile scenario totals ("all p25",
  "all median", "all p75"), not percentiles or a median of the total,
  because the distribution of a sum was not published. That sample is
  paid cloud apps at list price, so the estimate is applied only to
  monthly-billed `payment_model=atlassian` apps; Free-model,
  vendor-billed, unknown-model, usage/annual and billing-unknown apps
  get no benchmark figure (a target price you enter is still plain
  arithmetic, except for Free-model apps).
- No guaranteed savings. Samples A and B use made-up apps priced at the
  published percentiles above; sample C (Shopify) uses made-up round
  numbers. They demonstrate the arithmetic, not anyone's bill.

## Run it

```bash
python3 bill_leak_audit.py examples/sample-A-cliff-9to50.csv --users-now 9 --users-target 50
python3 bill_leak_audit.py examples/sample-B-bill-48users.csv --users-now 48
python3 bill_leak_audit.py examples/sample-C-shopify.csv --mode shopify --users-now 1
python3 test_audit.py
```

CSV columns: `app,monthly_price_now,free_up_to_10,monthly_price_at_target,
actual_users,last_used_days_ago,billing,framework,spending_cap,payment_model`
Only `app` and `monthly_price_now` are required. Blank means unknown, and
unknowns are reported as unknown — never folded into a total.

- `billing`: `monthly`, `annual`, or `usage`. `monthly_price_now` is
  always a monthly amount: for annual billing enter the monthly
  equivalent (annual price / 12), for usage the amount on the bill you
  are auditing. One usage bill is never annualised into an idle total,
  a per-user figure or a dollar action.
- Prices, `actual_users` and `last_used_days_ago` must not be negative,
  and yes/no columns must be yes, no, or blank. Bad entries fail loudly
  instead of being read as free or unknown. A Free-model app entered
  with a price above 0 is flagged as a contradictory entry.
- `payment_model` (Atlassian mode): `atlassian`, `vendor`, or `free`.
  Blank — or an older CSV without the column — means unknown: the CSV still
  runs, idle and entered-price arithmetic still work, but Atlassian's
  exact-match and 10x-annual rules produce no conclusion and no dollar
  figure for those apps until you enter the model.

## Sources

- Atlassian, "Pricing, payment, and billing" (official docs, read 2026-12-11):
  https://developer.atlassian.com/platform/marketplace/pricing-payment-and-billing/
- sellerkit, "Atlassian Marketplace app prices at 50 users, 2026"
  (measured 2026-09-07, CC BY 4.0):
  https://sellerkit.namubase.com/data/atlassian-marketplace-app-price

Disclosure: built by an independent developer who also sells audit work;
this script is free, collects nothing, and the report is yours either way.
If you run it on a real site, an issue saying what surprised you (no company
data needed) is the most useful feedback there is.
