#!/usr/bin/env python3
"""App-bill leak audit: Atlassian license-cliff module + shared leak core (Shopify mode).

Runs fully locally on a CSV the owner exports/fills in themselves. No upload,
no account access, no scraping. Every money figure comes from the CSV the
user supplies; the only built-in numbers are published benchmarks, used
solely as a clearly-labelled estimate range when a price is missing.

Mechanisms encoded (with sources, read 2026-12-11):
1. Paid-via-Atlassian app licenses must exactly match the host product
   license, and cloud app tier is upgraded in sync with the host tier.
   -> an app used by 3 people is still licensed for the whole site.
   The same official page lists three payment models (Paid via Atlassian,
   Paid via Vendor, Free), and a vendor supplies its own licensing and
   billing. So this rule -- and rule 2 -- are applied ONLY to apps entered
   as payment_model=atlassian. Vendor-billed apps and apps whose payment
   model is blank/unknown are listed separately, with no licensing
   conclusion and no dollar figure derived from Atlassian's rules.
   Free-model apps ("customers don't pay", same page) never enter the
   growth-bill section, the paid-app benchmark, or any dollar action;
   a Free-model app entered with a price above 0 is flagged as a
   contradictory entry and described as Free, not as vendor/unknown.
   Source (official): https://developer.atlassian.com/platform/marketplace/pricing-payment-and-billing/
2. Atlassian charges 10x the monthly price as the annual price for cloud
   apps (same official page) -> annual switch saves 2 monthly payments,
   if the app is kept and the commitment is acceptable. Verify per app.
   Applied only to payment_model=atlassian apps, as above, and only when
   last_used_days_ago is entered and below your idle threshold: an app
   whose last use is unknown is listed separately with no annual figure,
   never assumed kept or non-idle.
3. July 2025: Atlassian began replacing the tiered structure for monthly
   subscriptions with "maximum quantity billing", rolled out in stages
   (same official page). So this tool does NOT invent tier jumps: it asks
   for the price you actually see now and the price quoted at your target
   size, and only does arithmetic on those.
4. 304/400 (76%) of the most-installed paid cloud apps charge nothing at
   the 10-user tier; 50-user monthly list prices: p25 $29.17, median
   $45.83, p75 $78.86 (n=398, measured 2026-09-07, CC BY 4.0).
   Source: https://sellerkit.namubase.com/data/atlassian-marketplace-app-price
   Benchmark range is only applied when target size is 50, because that is
   the only point that was measured. Those percentiles describe ONE app;
   for several missing prices the report shows per-app percentiles plus
   clearly-labelled same-percentile scenario totals, never percentiles or
   a median of the total (that distribution was not published). The sample
   is paid cloud apps at list price, so the estimate is applied only to
   monthly-billed payment_model=atlassian apps with no target price
   entered: Free-model, vendor-billed, unknown-model, usage/annual and
   billing-unknown apps get no benchmark figure (an entered target price
   is still plain arithmetic, except for Free-model apps).

CSV columns (header required):
  app,monthly_price_now,free_up_to_10,monthly_price_at_target,actual_users,
  last_used_days_ago,billing,framework,spending_cap,payment_model
Only `app` and `monthly_price_now` are required; blank = unknown, and
unknowns are reported as unknown, never guessed into a total (an app counts
as currently free only when monthly_price_now is entered as 0).
  billing: monthly | annual | usage (usage = usage-billed; a flat monthly
    app is never reported as usage-billed or as having overage).
    monthly_price_now is always a monthly amount: for annual billing enter
    the monthly equivalent (annual price / 12), for usage the amount on
    the bill you are auditing. A usage amount is one bill, so it is never
    annualised into an idle total or a dollar action, and the current-bill
    annualisation is labelled as assuming that bill repeats.
  Prices, actual_users and last_used_days_ago must not be negative, and
    yes/no columns must be yes, no, or blank; bad entries fail loudly
    instead of being read as free or unknown.
  payment_model (Atlassian mode): atlassian | vendor | free; blank or a
    missing column = unknown, so older CSVs still run, but Atlassian's
    exact-match and 10x-annual rules produce no conclusion for those apps
    until the model is entered.
"""
import argparse, csv, json, sys
from decimal import Decimal, InvalidOperation

BENCH_50 = {"p25": Decimal("29.17"), "median": Decimal("45.83"), "p75": Decimal("78.86")}
BENCH_SRC = "sellerkit 2026-09-07, n=398 paid cloud apps, 50-user list price (CC BY 4.0)"
BILLING = {"monthly": "monthly", "annual": "annual", "usage": "usage",
           "usage-based": "usage", "usage_billed": "usage", "usage-billed": "usage"}
PAYMENT = {"atlassian": "atlassian", "paid-via-atlassian": "atlassian",
           "paid via atlassian": "atlassian", "vendor": "vendor",
           "paid-via-vendor": "vendor", "paid via vendor": "vendor", "free": "free"}

def dec(s, column="price"):
    s = (s or "").strip().replace("$", "").replace(",", "")
    if s == "":
        return None
    try:
        v = Decimal(s)
    except InvalidOperation:
        raise SystemExit(f"bad number in {column}: {s!r}")
    if not v.is_finite():
        raise SystemExit(f"bad number in {column}: {s!r}")
    if v < 0:
        raise SystemExit(f"{column} must not be negative: {s!r} "
                         "(a negative price is not a free app; fix the entry)")
    return v

def num(s, column="count"):
    s = (s or "").strip()
    if s == "":
        return None
    try:
        v = Decimal(s)
    except InvalidOperation:
        raise SystemExit(f"bad number in {column}: {s!r}")
    if not v.is_finite() or v != v.to_integral_value():
        raise SystemExit(f"{column} must be a whole number: {s!r}")
    if v < 0:
        raise SystemExit(f"{column} must not be negative: {s!r}")
    return int(v)

def yes(s, column="yes/no column"):
    s = (s or "").strip().lower()
    if s == "":
        return None
    if s in ("yes", "y", "true", "1"):
        return True
    if s in ("no", "n", "false", "0"):
        return False
    raise SystemExit(f"bad {column} value: {s!r} (expected yes, no, or blank for unknown)")

def choice(s, table, column):
    s = (s or "").strip().lower()
    if s == "":
        return None
    if s not in table:
        raise SystemExit(f"bad {column} value: {s!r} (expected one of: {', '.join(sorted(set(table.values())))}, or blank for unknown)")
    return table[s]

def m(d):  # money format
    return f"${d:,.2f}"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--mode", choices=["atlassian", "shopify"], default="atlassian")
    ap.add_argument("--users-now", type=int, required=True)
    ap.add_argument("--users-target", type=int, default=None)
    ap.add_argument("--idle-days", type=int, default=60,
                    help="your own definition of idle (default 60, a working definition, not a benchmark)")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    if a.users_now <= 0:
        raise SystemExit("--users-now must be positive")
    if a.idle_days <= 0:
        raise SystemExit("--idle-days must be positive")
    if a.users_target is not None and a.users_target <= a.users_now:
        raise SystemExit("--users-target must be greater than --users-now; "
                         "a target at or below the current size is not a growth scenario")

    with open(a.csv, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows or "app" not in rows[0]:
        raise SystemExit("CSV needs a header with at least: app,monthly_price_now")
    apps = []
    for r in rows:
        if not (r.get("app") or "").strip():
            continue
        apps.append(dict(
            app=r["app"].strip(), now=dec(r.get("monthly_price_now"), "monthly_price_now"),
            free10=yes(r.get("free_up_to_10"), "free_up_to_10"),
            target=dec(r.get("monthly_price_at_target"), "monthly_price_at_target"),
            actual=num(r.get("actual_users"), "actual_users"),
            idle=num(r.get("last_used_days_ago"), "last_used_days_ago"),
            billing=choice(r.get("billing"), BILLING, "billing"),
            framework=(r.get("framework") or "").strip() or None,
            cap=yes(r.get("spending_cap"), "spending_cap"),
            payment=choice(r.get("payment_model"), PAYMENT, "payment_model")))

    out, R = [], {}
    W = out.append
    paid = [x for x in apps if x["now"] and x["now"] > 0]
    unknown_price = [x["app"] for x in apps if x["now"] is None]
    cur = sum((x["now"] for x in paid), Decimal(0))
    W(f"# App bill audit ({a.mode}) — {len(apps)} apps, {a.users_now} users now"
      + (f", planning for {a.users_target}" if a.users_target else ""))
    W(f"\nCurrent app bill: **{m(cur)}/month = {m(cur*12)}/year** "
      f"({len(paid)} paid, {len(apps)-len(paid)-len(unknown_price)} free"
      + (f", price unknown: {', '.join(unknown_price)} — excluded, not guessed" if unknown_price else "") + ")")
    usage_paid = [x["app"] for x in paid if x["billing"] == "usage"]
    if usage_paid:
        W(f"Usage-billed amounts above ({', '.join(usage_paid)}) are the bill you "
          f"entered; the annualised figure assumes that bill repeats every month.")
    free_but_priced = [x["app"] for x in paid if x["payment"] == "free"] if a.mode == "atlassian" else []
    if free_but_priced:
        W(f"Entered as payment_model=free but with a price above 0 "
          f"({', '.join(free_but_priced)}): Atlassian's Free model means customers "
          f"don't pay, so check the entry. The entered price stays in the plain "
          f"current/idle arithmetic; no Atlassian rule, benchmark or annual "
          f"figure is applied to these apps.")
    R.update(apps=len(apps), current_monthly=str(cur), current_annualised=str(cur*12),
             unknown_price=unknown_price, free_model_but_priced=free_but_priced)

    actions = []  # (annual_usd, text)

    # --- idle leak (shared core) ---
    idle_all = [x for x in paid if x["idle"] is not None and x["idle"] >= a.idle_days]
    # A usage amount is one entered bill, not a recurring monthly price:
    # list it, never annualise it into the idle total or a dollar action.
    idle = [x for x in idle_all if x["billing"] != "usage"]
    idle_usage = [x for x in idle_all if x["billing"] == "usage"]
    idle_m = sum((x["now"] for x in idle), Decimal(0))
    W(f"\n## Idle but billing (no use in >= {a.idle_days} days, your definition)")
    if idle:
        for x in sorted(idle, key=lambda x: -x["now"]):
            W(f"- {x['app']}: {m(x['now'])}/mo, last used {x['idle']}d ago -> {m(x['now']*12)}/yr"
              + (" (annual billing, monthly equivalent entered; the lever is the renewal date)"
                 if x["billing"] == "annual" else ""))
            actions.append((x["now"]*12, f"Cancel or confirm owner: {x['app']} ({m(x['now']*12)}/yr)"))
        W(f"- **Total idle: {m(idle_m)}/mo = {m(idle_m*12)}/yr**")
    elif not idle_usage:
        W("- none in the data supplied")
    for x in idle_usage:
        W(f"- {x['app']}: usage-billed, {m(x['now'])} on the bill entered, last used "
          f"{x['idle']}d ago. One usage bill is not a monthly price, so it is not "
          f"annualised and not in the idle total; confirm the owner and the cap.")
    no_idle_data = [x["app"] for x in paid if x["idle"] is None]
    if no_idle_data:
        W(f"- last-used unknown (not counted either way): {', '.join(no_idle_data)}")
    R.update(idle_monthly=str(idle_m), idle_annual=str(idle_m*12), idle_apps=[x['app'] for x in idle],
             idle_usage_not_annualised=[x['app'] for x in idle_usage],
             idle_unknown=[x['app'] for x in paid if x["idle"] is None])

    # --- licensed for everyone, used by few (Paid via Atlassian only) ---
    if a.mode == "atlassian":
        W("\n## Licensed for the whole site, used by a few")
        W("Paid-via-Atlassian licenses must match the host license exactly "
          "(Atlassian official docs), so for those apps seat-trimming a single app is not an "
          "option; the lever is keep / replace / drop, or move the few users to a cheaper tool. "
          "That rule is applied below only to apps entered as payment_model=atlassian: "
          "vendor-billed apps run on the vendor's own licensing, and a blank payment_model "
          "is unknown, so neither gets a licensing conclusion here.")
        # Licensing does not depend on last use, so a last-used-unknown app
        # can be a review item -- flagged as unknown, never called non-idle,
        # and the only figure is entered price / entered actual users.
        low_all = [x for x in paid if x["actual"] is not None and a.users_now
                   and x["actual"] * 5 <= a.users_now and x not in idle_all]
        # One entered usage bill is not a monthly price, so no per-user
        # monthly figure is derived from it either.
        candidates = [x for x in low_all if x["billing"] != "usage"]
        low_usage = [x for x in low_all if x["billing"] == "usage"]
        low = [x for x in candidates if x["payment"] == "atlassian"]
        low_other = [x for x in candidates if x["payment"] != "atlassian"]
        for x in low:
            per = (x["now"] / x["actual"]).quantize(Decimal("0.01")) if x["actual"] else None
            W(f"- {x['app']}: {m(x['now'])}/mo for {a.users_now} licensed users, "
              f"{x['actual']} actual -> {m(per) if per else 'n/a'} per actual user/mo"
              + ("; last-used unknown, so confirm it is still used at all" if x["idle"] is None else "")
              + ". Review item, not a claimed saving.")
        if not low:
            W("- none flagged among payment_model=atlassian apps "
              "(threshold: actual users <= 20% of licensed)")
        for x in low_other:
            per = (x["now"] / x["actual"]).quantize(Decimal("0.01")) if x["actual"] else None
            if x["payment"] == "free":
                why = ("it is entered as the Free model yet priced above 0, which "
                       "contradicts Atlassian's definition; check the entry first")
            elif x["payment"] == "vendor":
                why = "a vendor runs its own licensing; check the vendor's terms before acting"
            else:
                why = "its payment model is unknown; enter payment_model before acting"
            W(f"- {x['app']} (payment_model={x['payment'] or 'unknown'}): {m(x['now'])}/mo, "
              f"{x['actual']} actual users on a {a.users_now}-user site -> "
              f"{m(per) if per else 'n/a'} per actual user/mo"
              + ("; last-used unknown" if x["idle"] is None else "")
              + f"; no exact-match or seat-trimming conclusion is drawn: {why}.")
        for x in low_usage:
            W(f"- {x['app']}: usage-billed, {x['actual']} actual users; the amount "
              f"entered is one bill, not a monthly price, so no per-user monthly "
              f"figure or licensing conclusion is claimed.")
        R["low_use_apps"] = [x["app"] for x in low]
        R["low_use_usage_no_figure"] = [x["app"] for x in low_usage]
        R["low_use_other_payment_model"] = [x["app"] for x in low_other]

    # --- the cliff: apps entered at 0 now that start billing ---
    if a.mode == "atlassian" and a.users_target and a.users_target > 10:
        W(f"\n## The bill that appears at {a.users_target} users")
        W("76% of the most-installed paid cloud apps are free at 10 users or fewer "
          "(304 of 400, sellerkit 2026-09-07, CC BY 4.0); the first real bill tends to arrive for many apps at once. "
          "Atlassian has been replacing monthly tiers with maximum-quantity billing "
          "since July 2025 (official docs, staged rollout), so exact amounts must come "
          "from the price quoted for your site — enter it in monthly_price_at_target. "
          "Apps entered as payment_model=free are left out of every figure in this section: "
          "Atlassian's Free model means customers don't pay, so no bill and no "
          "paid-app benchmark is estimated for them.")
        # Only an entered 0 is "currently free". A blank current price is
        # unknown: it is listed, never treated as 0 and never totalled.
        # Free-model apps never enter here (customers don't pay), an app
        # entered at 0 at the target too has no new bill, and a blank
        # free_up_to_10 is unknown, not a yes. The paid-app benchmark is
        # applied only to monthly-billed payment_model=atlassian apps:
        # vendor/unknown-model and usage/annual/billing-unknown apps are
        # not assumed to be in that paid list-price sample.
        cliff_free = [x for x in apps if x["free10"] and x["payment"] == "free"
                      and (x["now"] is None or x["now"] == 0)]
        candidates = [x for x in apps if x["free10"] and x["payment"] != "free"
                      and x["now"] is not None and x["now"] == 0]
        target_zero = [x for x in candidates if x["target"] is not None and x["target"] == 0]
        cliff = [x for x in candidates if x not in target_zero]
        cliff_unknown = [x for x in apps if x["free10"] and x["payment"] != "free" and x["now"] is None]
        free10_unknown = [x for x in apps if x["free10"] is None and x["payment"] != "free"
                          and x["now"] is not None and x["now"] == 0]
        known = [x for x in cliff if x["target"] is not None]
        missing = [x for x in cliff if x["target"] is None]
        bench = [x for x in missing if x["payment"] == "atlassian" and x["billing"] == "monthly"]
        no_bench = [x for x in missing if x not in bench]
        km = sum((x["target"] for x in known), Decimal(0))
        for x in sorted(known, key=lambda x: -x["target"]):
            W(f"- {x['app']}: $0 now -> {m(x['target'])}/mo at {a.users_target} users (price you entered)")
        if known:
            W(f"- **Known new bill: {m(km)}/mo = {m(km*12)}/yr from {len(known)} apps**")
        est = None
        if bench and a.users_target == 50:
            n = len(bench)
            est = {"n_missing": n,
                   "per_app_monthly": {k: str(v) for k, v in BENCH_50.items()},
                   "same_percentile_scenario_totals_monthly":
                       {k: str(v * n) for k, v in BENCH_50.items()}}
            names = ', '.join(x['app'] for x in bench)
            if n == 1:
                W(f"- 1 app with no price entered ({names}): "
                  f"benchmark estimate ONLY, {m(BENCH_50['p25'])}–{m(BENCH_50['p75'])}/mo "
                  f"(p25–p75, median {m(BENCH_50['median'])}/mo; {BENCH_SRC}). "
                  f"Not a quote; replace with the real price.")
            else:
                W(f"- {n} apps with no price entered ({names}): benchmark estimate ONLY. "
                  f"Per app at 50 users: p25 {m(BENCH_50['p25'])}, median {m(BENCH_50['median'])}, "
                  f"p75 {m(BENCH_50['p75'])} per month ({BENCH_SRC}). If every missing app sat at "
                  f"the same percentile, the same-percentile scenario totals would be "
                  f"{m(BENCH_50['p25']*n)}/mo (all p25), {m(BENCH_50['median']*n)}/mo (all median), "
                  f"{m(BENCH_50['p75']*n)}/mo (all p75). Those are scenarios, not percentiles or "
                  f"a median of the total — the distribution of a sum was not published. "
                  f"Not a quote; replace with the real prices.")
        elif bench:
            W(f"- {len(bench)} app(s) with no target price entered ({', '.join(x['app'] for x in bench)}): "
              f"no estimate shown — the published benchmark was measured at 50 users only, "
              f"and stretching it to {a.users_target} would be inventing a number.")
        if no_bench:
            W("- No target price entered and no benchmark figure claimed (the benchmark "
              "sample is paid cloud apps at list price, so it is applied only to "
              "monthly-billed payment_model=atlassian apps; enter the quoted target "
              "price for these): "
              + ", ".join(f"{x['app']} (payment_model={x['payment'] or 'unknown'}, "
                          f"billing={x['billing'] or 'unknown'})" for x in no_bench))
        if target_zero:
            W(f"- Entered at 0 at {a.users_target} users too "
              f"({', '.join(x['app'] for x in target_zero)}): no new bill, not counted above.")
        if cliff_free:
            W(f"- Entered as payment_model=free ({', '.join(x['app'] for x in cliff_free)}): "
              f"no bill estimated and no paid-app benchmark applied.")
        if cliff_unknown:
            W(f"- Current price unknown ({', '.join(x['app'] for x in cliff_unknown)}): "
              f"free_up_to_10=yes was entered but monthly_price_now is blank, so these are "
              f"not treated as free now and are not included in any total above. "
              f"Enter the current price (0 if it really is free) to include them.")
        if free10_unknown:
            W(f"- free_up_to_10 blank ({', '.join(x['app'] for x in free10_unknown)}): "
              f"entered at 0 now, but whether they start billing as you grow is "
              f"unknown, so they are not counted either way. Enter yes or no.")
        paid_target = [x for x in paid if x["target"] is not None]
        if paid_target:
            W(f"- Already-paid apps with a target price entered "
              f"({', '.join(x['app'] for x in paid_target)}) are not in the new-bill "
              f"total above, which covers only apps entered at 0 now; their increase "
              f"is a separate number this report does not claim.")
        if not (cliff or cliff_unknown or cliff_free or target_zero or free10_unknown):
            W("- no free-up-to-10 apps in the data supplied")
        R.update(cliff_known_monthly=str(km), cliff_known_annual=str(km*12),
                 cliff_apps=[x['app'] for x in cliff], cliff_missing=[x['app'] for x in missing],
                 cliff_benchmark_apps=[x['app'] for x in bench],
                 cliff_missing_no_benchmark=[x['app'] for x in no_bench],
                 cliff_excluded_free_model=[x['app'] for x in cliff_free],
                 cliff_target_zero=[x['app'] for x in target_zero],
                 cliff_free10_unknown=[x['app'] for x in free10_unknown],
                 cliff_unknown_current_price=[x['app'] for x in cliff_unknown],
                 cliff_benchmark_estimate_monthly=est)
        if cliff and a.users_now <= 10:
            actions.append((Decimal(0), f"Before user 11 (or before {a.users_target}): decide keep/drop "
                                         f"for {len(cliff)} currently-free apps while dropping is still free"))
        elif cliff:
            actions.append((Decimal(0), f"Before growing to {a.users_target} users: decide keep/drop "
                                         f"for {len(cliff)} apps entered at $0 now"))

    # --- annual switch (Atlassian cloud: annual = 10x monthly, official;
    #     Paid via Atlassian only, never vendor/unknown) ---
    if a.mode == "atlassian":
        # Eligible means every condition is entered and met: paid, monthly,
        # payment_model=atlassian, and last use known and below the idle
        # threshold. Last-used-unknown is never assumed kept/non-idle, and
        # vendor / unknown-model / Free-model-priced apps are named as what
        # they are, each with no figure.
        monthly_paid = [x for x in paid if x["billing"] == "monthly"]
        idle_unknown_m = [x for x in monthly_paid if x["idle"] is None]
        non_idle = [x for x in monthly_paid if x["idle"] is not None and x["idle"] < a.idle_days]
        kept_monthly = [x for x in non_idle if x["payment"] == "atlassian"]
        excluded = [x for x in non_idle if x["payment"] != "atlassian"]
        billing_excluded = [x for x in paid if x["payment"] == "atlassian"
                            and x["billing"] in (None, "usage") and x not in idle_all]
        sm = sum((x["now"] for x in kept_monthly), Decimal(0))
        W("\n## Annual-billing switch (kept, non-idle, monthly-billed, Paid-via-Atlassian apps only)")
        if kept_monthly:
            W(f"- Atlassian states annual cloud app price = 10x monthly (official docs). "
              f"On {m(sm)}/mo of kept Paid-via-Atlassian apps that is {m(sm*10)}/yr instead of {m(sm*12)}/yr "
              f"= **{m(sm*2)}/yr less**, in exchange for a 12-month commitment. "
              f"Verify each app's annual price before switching; discounts/tax not included.")
            actions.append((sm*2, f"Switch kept Paid-via-Atlassian monthly apps to annual if commitment is fine ({m(sm*2)}/yr)"))
        else:
            W("- no monthly-billed kept Paid-via-Atlassian apps in the data supplied, "
              "so no annual-switch figure is claimed")
        if idle_unknown_m:
            W("- Not included in any figure above (last-used unknown, so neither kept "
              "nor idle is assumed; no annual figure until you enter "
              "last_used_days_ago — locking a possibly-idle app into 12 months is "
              "the opposite of a saving): "
              + ", ".join(f"{x['app']} (payment_model={x['payment'] or 'unknown'})"
                          for x in idle_unknown_m))
        for model, label in (("vendor", "vendor-billed, on the vendor's own billing"),
                             (None, "payment_model unknown"),
                             ("free", "entered as the Free model yet priced above 0; check the entry")):
            group = [x for x in excluded if x["payment"] == model]
            if group:
                W(f"- Not included in any figure above ({label}; Atlassian's 10x rule "
                  f"is not applied and no annual saving is claimed for them): "
                  + ", ".join(x['app'] for x in group))
        if billing_excluded:
            W("- Not included in any figure above (Paid-via-Atlassian, but billing is "
              "usage or blank, and 10x is a monthly-to-annual rule; no annual "
              "saving is claimed for them): "
              + ", ".join(f"{x['app']} (billing={x['billing'] or 'unknown'})"
                          for x in billing_excluded))
        R["annual_switch_saving_annual"] = str(sm*2)
        R["annual_switch_apps"] = [x["app"] for x in kept_monthly]
        R["annual_switch_excluded_payment_model"] = [x["app"] for x in excluded]
        R["annual_switch_excluded_idle_unknown"] = [x["app"] for x in idle_unknown_m]
        R["annual_switch_excluded_billing"] = [x["app"] for x in billing_excluded]
        connect = [x["app"] for x in apps if (x["framework"] or "").lower() == "connect"]
        if connect:
            W(f"\n## Watch list\n- Still on Connect (listed as entered in your CSV; no money figure claimed): {', '.join(connect)}")
        R["connect_apps"] = connect

    if a.mode == "shopify":
        # Only apps entered as billing=usage can be usage-billed. A flat
        # monthly/annual app with no spending cap is not an overage risk.
        usage = [x for x in apps if x["billing"] == "usage"]
        nocap = [x["app"] for x in usage if x["cap"] is False]
        cap_unknown = [x["app"] for x in usage if x["cap"] is None]
        W("\n## Usage-billed with no spending cap (as entered)")
        W(f"- {', '.join(nocap) if nocap else 'none flagged in the data supplied'}"
          + (" — set a cap or a monthly review; overage amount is not estimated here." if nocap else ""))
        if cap_unknown:
            W(f"- usage-billed, spending cap unknown (not counted either way): {', '.join(cap_unknown)}")
        billing_unknown = [x["app"] for x in apps if x["billing"] is None and x["cap"] is not None]
        if billing_unknown:
            W(f"- billing unknown with a spending_cap entered (not counted as "
              f"usage-billed either way; enter billing): {', '.join(billing_unknown)}")
        R["no_spending_cap"] = nocap
        R["usage_cap_unknown"] = cap_unknown
        R["billing_unknown_with_cap"] = billing_unknown

    W("\n## Actions, biggest first")
    for v, t in sorted(actions, key=lambda z: -z[0]):
        W(f"1. {t}" if v else f"1. {t} (timing action, no saving claimed)")
    if not actions:
        W("- none: nothing in the data supplied supports a dollar or timing action above")
    W("\n---\nArithmetic on prices you entered. Benchmarks are labelled where used and are "
      "list prices, not what anyone actually pays. No savings are guaranteed; "
      "cancelling an app someone quietly depends on costs more than the subscription.")
    print("\n".join(out))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(R, f, indent=2, ensure_ascii=False)
    return 0

if __name__ == "__main__":
    sys.exit(main())
