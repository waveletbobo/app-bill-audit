import json, subprocess, sys
from decimal import Decimal

def run(*a):
    return subprocess.run([sys.executable, "bill_leak_audit.py", *a], capture_output=True, text=True)

HDR = ("app,monthly_price_now,free_up_to_10,monthly_price_at_target,actual_users,"
       "last_used_days_ago,billing,framework,spending_cap,payment_model\n")

def probe(name, csv_text, *args):
    path, jpath = f"/tmp/{name}.csv", f"/tmp/{name}.json"
    open(path, "w").write(csv_text)
    r = run(path, *args, "--json", jpath)
    return r, (json.load(open(jpath)) if r.returncode == 0 else None)

A, B, C = (json.load(open(f"examples/out-{x}.json")) for x in "ABC")
# 1-2: independent recalc of the cliff sample
assert Decimal(A["cliff_known_monthly"]) == sum(map(Decimal, "18.67 29.17 45.83 45.83 78.86 125.00".split())) == Decimal("343.36")
assert A["cliff_known_annual"] == "4120.32" and A["cliff_missing"] == ["App-G (made-up)"]
# 3-4: 48-user sample. Annual switch counts only kept Paid-via-Atlassian monthly
# apps (158.33+45.83+29.17=233.33, x2=466.66); vendor App-F (18.67) is excluded.
assert B["current_monthly"] == "501.69" and B["idle_annual"] == "2446.32" and B["annual_switch_saving_annual"] == "466.66"
assert B["annual_switch_excluded_payment_model"] == ["App-F (made-up)"]
assert B["unknown_price"] == ["App-H (made-up)"] and len(B["low_use_apps"]) == 1
# 5: Shopify sample -- only the usage-billed app without a cap is flagged;
# the flat-monthly app with spending_cap=no is not an overage risk.
assert C["idle_annual"] == "1188.00" and C["no_spending_cap"] == ["App-B (made-up)"]
# 6: benchmark must NOT stretch to a non-50 target
r = run("examples/sample-A-cliff-9to50.csv", "--users-now", "9", "--users-target", "30")
assert r.returncode == 0 and "no estimate shown" in r.stdout and "benchmark estimate ONLY" not in r.stdout
# 7: idle threshold is the user's definition
r = run("examples/sample-B-bill-48users.csv", "--users-now", "48", "--idle-days", "100")
assert "$125.00/mo, last used 120d" in r.stdout and "Total idle: $125.00" in r.stdout
# 8: bad input fails loudly
open("/tmp/bad.csv", "w").write("x,y\n1,2\n"); assert run("/tmp/bad.csv", "--users-now", "5").returncode != 0
open("/tmp/bad2.csv", "w").write("app,monthly_price_now\nA,abc\n"); assert run("/tmp/bad2.csv", "--users-now", "5").returncode != 0

# 9: regression -- a flat monthly app is never called usage-billed/overage,
# and a usage app with an unknown cap is not counted either way.
r, j = probe("probe-shopify", HDR +
             "FlatMonthly,50.00,,,,1,monthly,,no,\n"
             "UsageNoCap,30.00,,,,1,usage,,no,\n"
             "UsageCapped,10.00,,,,1,usage,,yes,\n"
             "UsageCapBlank,5.00,,,,1,usage,,,\n",
             "--mode", "shopify", "--users-now", "1")
assert r.returncode == 0 and j["no_spending_cap"] == ["UsageNoCap"]
assert j["usage_cap_unknown"] == ["UsageCapBlank"] and "FlatMonthly" not in r.stdout

# 10: regression -- a blank current price is unknown, never 0 and never
# folded into a known total; "before user 11" only when still at <=10 users;
# a target at/below the current size is rejected.
r, j = probe("probe-unknown", HDR + "UnknownNow,,yes,50.00,,1,monthly,,,\n",
             "--users-now", "20", "--users-target", "50")
assert r.returncode == 0 and j["cliff_apps"] == [] and j["cliff_known_monthly"] == "0"
assert j["cliff_unknown_current_price"] == ["UnknownNow"] and j["unknown_price"] == ["UnknownNow"]
assert "$0 now" not in r.stdout and "Known new bill" not in r.stdout
assert "Before user 11" not in r.stdout and "currently-free" not in r.stdout
r, j = probe("probe-zero20", HDR + "ZeroNow,0,yes,40.00,,1,monthly,,,atlassian\n",
             "--users-now", "20", "--users-target", "50")
assert j["cliff_known_monthly"] == "40.00" and "Before user 11" not in r.stdout
assert run("/tmp/probe-zero20.csv", "--users-now", "50", "--users-target", "50").returncode != 0

# 11: regression -- Atlassian's exact-match and 10x-annual rules apply only to
# payment_model=atlassian. Vendor/unknown apps get no licensing conclusion and
# no dollar figure from those rules; an old CSV without the column still runs.
r, j = probe("probe-vendor", HDR +
             "VendorApp,100.00,no,,2,1,monthly,,,vendor\n"
             "UnknownModel,80.00,no,,2,1,monthly,,,\n"
             "AtlApp,60.00,no,,40,1,monthly,,,atlassian\n",
             "--users-now", "48")
assert r.returncode == 0 and j["annual_switch_saving_annual"] == "120.00"  # 60.00 x2, AtlApp only
assert j["annual_switch_apps"] == ["AtlApp"]
assert j["annual_switch_excluded_payment_model"] == ["VendorApp", "UnknownModel"]
assert j["low_use_apps"] == [] and j["low_use_other_payment_model"] == ["VendorApp", "UnknownModel"]
assert "no exact-match or seat-trimming conclusion is drawn" in r.stdout
r, j = probe("probe-oldcsv",
             "app,monthly_price_now,actual_users,last_used_days_ago,billing\nOldApp,100.00,2,1,monthly\n",
             "--users-now", "48")
assert r.returncode == 0 and j["annual_switch_saving_annual"] == "0" and j["low_use_apps"] == []
assert j["annual_switch_excluded_payment_model"] == ["OldApp"]
assert "no annual-switch figure is claimed" in r.stdout

# 12: regression -- with >=2 missing prices, per-app percentiles x N are
# labelled same-percentile scenarios, not percentiles/median of the total.
r, j = probe("probe-stats2", HDR +
             "MissOne,0,yes,,5,1,monthly,,,atlassian\n"
             "MissTwo,0,yes,,5,1,monthly,,,atlassian\n",
             "--users-now", "9", "--users-target", "50")
est = j["cliff_benchmark_estimate_monthly"]
assert est["n_missing"] == 2 and est["per_app_monthly"] == {"p25": "29.17", "median": "45.83", "p75": "78.86"}
assert est["same_percentile_scenario_totals_monthly"] == {"p25": "58.34", "median": "91.66", "p75": "157.72"}
assert "same-percentile scenario totals" in r.stdout
assert "not percentiles or a median of the total" in r.stdout
assert "(p25–p75, median" not in r.stdout

# 13: regression -- last-used unknown is never assumed kept/non-idle: no
# annual figure, no dollar action, listed separately. A known non-idle
# app beside it is the only one in the figure.
r, j = probe("probe-idleunknown", HDR +
             "IdleUnknown,100.00,no,,40,,monthly,,,atlassian\n",
             "--users-now", "48")
assert r.returncode == 0 and j["annual_switch_saving_annual"] == "0"
assert j["annual_switch_apps"] == [] and j["annual_switch_excluded_idle_unknown"] == ["IdleUnknown"]
assert j["idle_unknown"] == ["IdleUnknown"] and "Switch kept" not in r.stdout
assert "no annual figure until you enter" in r.stdout
r, j = probe("probe-idlemix", HDR +
             "IdleUnknown,100.00,no,,40,,monthly,,,atlassian\n"
             "KnownKept,60.00,no,,40,1,monthly,,,atlassian\n"
             "VendorUnknownIdle,80.00,no,,40,,monthly,,,vendor\n",
             "--users-now", "48")
assert j["annual_switch_saving_annual"] == "120.00" and j["annual_switch_apps"] == ["KnownKept"]
assert j["annual_switch_excluded_idle_unknown"] == ["IdleUnknown", "VendorUnknownIdle"]

# 14: regression -- Free-model apps get no growth bill, no paid-app
# benchmark and no action, whether the target is blank, entered, or the
# current price is blank.
r, j = probe("probe-free", HDR +
             "FreeForever,0,yes,,5,1,monthly,,,free\n"
             "FreeTarget,0,yes,60.00,5,1,monthly,,,free\n"
             "FreeBlank,,yes,,5,1,monthly,,,free\n",
             "--users-now", "9", "--users-target", "50")
assert r.returncode == 0 and j["cliff_apps"] == [] and j["cliff_known_monthly"] == "0"
assert j["cliff_benchmark_estimate_monthly"] is None and j["cliff_unknown_current_price"] == []
assert j["cliff_excluded_free_model"] == ["FreeForever", "FreeTarget", "FreeBlank"]
assert "benchmark estimate ONLY" not in r.stdout and "Before user 11" not in r.stdout
assert "no bill estimated and no paid-app benchmark applied" in r.stdout

# 15: a Free-model app priced above 0 is described as Free (never vendor or
# unknown); negative prices/counts/days, a non-positive idle threshold and
# a bad yes/no value all fail loudly instead of reading as free/unknown.
r, j = probe("probe-freepriced", HDR + "FreeModelPaid,40.00,no,,2,1,monthly,,,free\n",
             "--users-now", "48")
assert r.returncode == 0 and j["free_model_but_priced"] == ["FreeModelPaid"]
assert j["annual_switch_saving_annual"] == "0"
assert "vendor-billed, or payment_model unknown" not in r.stdout
assert "check the vendor's terms" not in r.stdout and "Free model yet priced above 0" in r.stdout
for name, row, args in (
        ("negprice", "Neg,-50.00,no,,2,1,monthly,,,atlassian\n", ("--users-now", "48")),
        ("negtarget", "NegT,0,yes,-10,5,1,monthly,,,atlassian\n", ("--users-now", "9", "--users-target", "50")),
        ("negactual", "NegA,10.00,no,,-2,1,monthly,,,atlassian\n", ("--users-now", "48")),
        ("negidle", "NegI,10.00,no,,2,-5,monthly,,,atlassian\n", ("--users-now", "48")),
        ("badyn", "Bad,10.00,maybe,,2,1,monthly,,,atlassian\n", ("--users-now", "48")),
        ("badcap", "BadC,10.00,no,,2,1,usage,,perhaps,\n", ("--mode", "shopify", "--users-now", "1"))):
    rr, _ = probe("probe-" + name, HDR + row, *args)
    assert rr.returncode != 0, name
assert run("/tmp/probe-freepriced.csv", "--users-now", "48", "--idle-days", "0").returncode != 0

# 16: matrix -- the paid list-price benchmark is applied only to
# monthly-billed atlassian apps; target entered at 0 is no new bill; blank
# free_up_to_10 is unknown; billing-blank atlassian gets no 10x figure;
# an already-paid target price is not folded into the new-bill total.
r, j = probe("probe-matrix", HDR +
             "UnknownBench,0,yes,,5,1,monthly,,,\n"
             "VendorBench,0,yes,,5,1,monthly,,,vendor\n"
             "UsageBench,0,yes,,5,1,usage,,,atlassian\n"
             "BlankBillingBench,0,yes,,5,1,,,,atlassian\n"
             "TargetZero,0,yes,0,5,1,monthly,,,atlassian\n"
             "BlankFree10,0,,,5,1,monthly,,,atlassian\n"
             "BillingBlankAtl,70.00,no,,8,1,,,,atlassian\n"
             "PaidTarget,100.00,no,200.00,8,1,monthly,,,atlassian\n",
             "--users-now", "9", "--users-target", "50")
assert r.returncode == 0 and j["cliff_benchmark_estimate_monthly"] is None
assert j["cliff_benchmark_apps"] == []
assert j["cliff_missing_no_benchmark"] == ["UnknownBench", "VendorBench", "UsageBench", "BlankBillingBench"]
assert j["cliff_known_monthly"] == "0" and j["cliff_target_zero"] == ["TargetZero"]
assert j["cliff_free10_unknown"] == ["BlankFree10"] and "TargetZero" not in j["cliff_apps"]
assert j["annual_switch_apps"] == ["PaidTarget"] and j["annual_switch_excluded_billing"] == ["BillingBlankAtl"]
assert "not in the new-bill" in r.stdout

# 17: matrix -- one entered usage bill is never annualised (idle total,
# per-user figure, dollar action); billing-unknown with a cap is not
# counted as usage; last-used-unknown low use is flagged, not non-idle.
r, j = probe("probe-shopmatrix", HDR +
             "UsageIdle,30.00,,,,90,usage,,no,\n"
             "BillingUnknownCapNo,20.00,,,,1,,,no,\n",
             "--mode", "shopify", "--users-now", "1")
assert r.returncode == 0 and j["idle_apps"] == [] and j["idle_annual"] == "0"
assert j["idle_usage_not_annualised"] == ["UsageIdle"] and j["no_spending_cap"] == ["UsageIdle"]
assert j["billing_unknown_with_cap"] == ["BillingUnknownCapNo"] and "Cancel or confirm" not in r.stdout
r, j = probe("probe-lowmatrix", HDR +
             "UsageLow,30.00,no,,2,1,usage,,,atlassian\n"
             "LowIdleUnknown,50.00,no,,2,,monthly,,,atlassian\n",
             "--users-now", "48")
assert j["low_use_usage_no_figure"] == ["UsageLow"] and j["low_use_apps"] == ["LowIdleUnknown"]
assert "last-used unknown, so confirm it is still used" in r.stdout
assert j["annual_switch_saving_annual"] == "0"

print("ALL TESTS PASS (17 assertion groups)")
