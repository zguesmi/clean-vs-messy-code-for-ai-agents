import random, sys
from datetime import date, timedelta
from decimal import Decimal as D
from invoicing import *  # noqa
rnd = random.Random(7)
TABLE = DEFAULT_TAX_TABLE
out = []
def rec(*a):
    out.append(repr(a))
countries = ["DE", "FR", "AT", "US", "GB", "NL"]
tiers = list(CustomerTier)
cats = list(TaxCategory)
for i in range(1500):
    country = rnd.choice(countries)
    region = "CA" if country == "US" and rnd.random() < 0.5 else ""
    vat = rnd.choice(["", "", "FR123456789", "AT12345", "NL999"]) 
    try:
        c = Customer(f"C{i}", "N", Address(country, region), rnd.choice(tiers), rnd.random() < 0.15, None, vat_id=vat) if True else None
    except Exception as e:
        rec(i, "customer", type(e).__name__); continue
    day = date(2026, 1, 1) + timedelta(days=rnd.randrange(0, 400))
    lines = [LineItem(f"L{k}", D(rnd.randrange(1, 100000)) / 100, rnd.randrange(1, 9), rnd.choice(cats), f"S{k}") for k in range(rnd.randrange(1, 5))]
    coupon = None
    if rnd.random() < 0.5:
        if rnd.random() < 0.5:
            coupon = Coupon("X", percent_off=D(rnd.randrange(1, 60)), minimum_subtotal=D(rnd.randrange(0, 50)))
        else:
            coupon = Coupon("Y", amount_off=D(rnd.randrange(1, 5000)) / 100)
    try:
        inv = Invoice(c if rnd.random() < 0.95 else None, issue_date=day, number=f"I{i}")
        for l in lines: inv.add(l)
        if coupon: inv.apply_coupon(coupon)
        t = inv.totals
        rec(i, "inv", t.subtotal, t.tier_discount, t.coupon_discount, t.tax_lines, inv.total, inv.due_date, inv.payment_terms_days, inv.amount_due_on(day + timedelta(days=rnd.randrange(0, 200))))
        rec(i, "render", render_invoice(inv))
        k = rnd.randrange(0, len(lines) + 1)
        sel = lines[:k] or None
        try:
            n = credit_invoice(inv, sel, issue_date=day)
            rec(i, "credit", n.number, n.totals.subtotal, n.totals.tax_lines, n.total)
        except Exception as e:
            rec(i, "credit-err", type(e).__name__, str(e))
        o = Order(inv.customer or c, order_date=day, number=f"O{i}") if inv.customer else None
        if o:
            for l in lines: o.add(l)
            if coupon: o.apply_coupon(coupon)
            rec(i, "order", o.totals.tax_lines, o.total)
            o.confirm(on=day)
            sku = lines[0].sku
            q = rnd.randrange(1, lines[0].quantity + 1)
            o.ship(sku, q, day)
            rec(i, "ship", o.status, o.backorder, o.invoice_shipped(day).total)
            if rnd.random() < 0.3:
                rec(i, "close", o.close_backorder(), o.status)
    except Exception as e:
        rec(i, "err", type(e).__name__, str(e))
    # subscriptions
    try:
        plan = Plan("P", "Plan", D(rnd.randrange(100, 20000)) / 100, rnd.choice(list(BillingPeriod)))
        plan2 = Plan("Q", "Plan2", D(rnd.randrange(100, 20000)) / 100, plan.period)
        s = Subscription(c, plan, date(2026, 1, 1) + timedelta(days=rnd.randrange(0, 60)))
        on = s.start_date + timedelta(days=rnd.randrange(0, 40))
        rec(i, "prev", s.preview_renewal(on).tax_lines, s.preview_renewal(on).total)
        kind = rnd.choice(["cancel", "pause", "plan", "renew", "resume"])
        rec(i, "defer", deferred_revenue([s], on))
        if kind == "cancel":
            n = s.cancel(on); rec(i, "c", n.totals.subtotal, n.total, s.status)
        elif kind == "pause":
            n = s.pause(on, on + timedelta(days=rnd.randrange(-2, 20)) if rnd.random() < 0.5 else None); rec(i, "p", n.totals.subtotal, n.total, s.status)
        elif kind == "plan":
            p = s.change_plan(plan2, on); rec(i, "pl", p.credit, p.charge, p.net)
        elif kind == "renew":
            inv2 = s.renew(on); rec(i, "r", inv2.number, inv2.total, s.renewal_count)
        else:
            s.resume(on)
    except Exception as e:
        rec(i, "serr", type(e).__name__, str(e))
# ledger
led = Ledger()
invs = []
for i in range(60):
    cu = Customer(f"L{i%7}", "N", Address("DE"), CustomerTier.STANDARD, True)
    inv = Invoice(cu, issue_date=date(2026, 1, 1) + timedelta(days=rnd.randrange(0, 100)), number=f"LI{i}")
    inv.add(LineItem("x", D(rnd.randrange(1, 100000)) / 100, 1, sku="X"))
    try:
        led.record_invoice(inv); invs.append(inv)
    except Exception as e:
        rec("rec", type(e).__name__)
for i in range(80):
    try:
        res = led.record_payment(Payment(f"L{rnd.randrange(7)}", D(rnd.randrange(1, 80000)) / 100, date(2026, 1, 1) + timedelta(days=rnd.randrange(0, 200))))
        rec("pay", res)
    except Exception as e:
        rec("payerr", type(e).__name__, str(e))
for d in range(0, 260, 17):
    on = date(2026, 1, 1) + timedelta(days=d)
    rec("agg", aging_report(led, on))
    rec("rem", reminders_due(led, on), reminders_due(led, on, skip_sent=True))
    rec("open", [i.number for i in led.open_invoices(on=on)])
    for cid in range(7):
        try:
            rec("st", customer_statement(led, f"L{cid}", date(2026, 1, 1), on))
        except Exception as e:
            rec("sterr", type(e).__name__, str(e))
rec("rev", revenue_report(led, date(2026, 1, 1), date(2026, 12, 31)), tax_report(led, date(2026, 1, 1), date(2026, 12, 31)))
try:
    led.write_off(invs[0].number, date(2026, 8, 1), "x"); rec("wo ok")
except Exception as e:
    rec("woerr", str(e))
try:
    led.record_refund(Refund("L1", D("1.00"), date(2026, 8, 1)))
except Exception as e:
    rec("refunderr", type(e).__name__, str(e))
import hashlib
print(len(out), hashlib.md5("\n".join(out).encode()).hexdigest())
open(sys.argv[1], "w").write("\n".join(out))
