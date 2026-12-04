"""Calls the 12 entry points of R1, R2 and R3 through the public API and prints one line per entry point."""
import sys
from datetime import date
from decimal import Decimal as D
from invoicing import *  # noqa

def cust(tax_exempt=False, cid="C-1"):
    return Customer(cid, "Acme", Address("DE"), CustomerTier.STANDARD, tax_exempt)

out = {}
# R1
tie = LineItem("Tie", D("1.50"), 1, sku="T-1")
big = LineItem("Big", D("100.00"), 1, sku="B-1")
inv = Invoice(cust(), issue_date=date(2026, 3, 2), number="INV-1")
inv.add(tie)
out["R1.1 Invoice.totals"] = repr(inv.totals.tax_lines)
inv2 = Invoice(cust(), issue_date=date(2026, 3, 2), number="INV-2")
inv2.add(tie); inv2.add(big)
note = credit_invoice(inv2, [tie], issue_date=date(2026, 3, 3))
out["R1.2 credit_invoice"] = repr(note.totals.tax_lines)
order = Order(cust(), order_date=date(2026, 3, 2), number="O-1")
order.add(tie)
out["R1.3 Order.totals"] = repr(order.totals.tax_lines)
sub = Subscription(cust(), Plan("P", "Plan", D("1.50")), date(2026, 2, 1))
out["R1.4 preview_renewal"] = repr(sub.preview_renewal(date(2026, 3, 1)).tax_lines)
# R2
PRO = Plan("PRO", "Pro", D("28.00"))
BIG = Plan("BIG", "Big", D("56.00"))
on = date(2026, 2, 10)
s1 = Subscription(cust(True), PRO, date(2026, 2, 1))
out["R2.1 cancel"] = repr(s1.cancel(on).totals.subtotal)
s2 = Subscription(cust(True), PRO, date(2026, 2, 1))
out["R2.2 pause"] = repr(s2.pause(on).totals.subtotal)
s3 = Subscription(cust(True), PRO, date(2026, 2, 1))
pc = s3.change_plan(BIG, on)
out["R2.3 change_plan"] = repr((pc.credit, pc.charge))
s4 = Subscription(cust(True), PRO, date(2026, 2, 1))
out["R2.4 deferred_revenue"] = repr(deferred_revenue([s4], on))
# R3
ex = cust(True)
li = Invoice(ex, issue_date=date(2026, 3, 2), number="INV-9")
li.add(LineItem("Chair", D("100.00"), 1, sku="CH-1"))
led = Ledger()
led.record_invoice(li)
led.record_payment(Payment("C-1", D("99.50"), date(2026, 3, 20)))
out["R3.1 open_invoices"] = repr([i.number for i in led.open_invoices("C-1")])
rep = aging_report(led, date(2026, 5, 1))
out["R3.2 aging_report"] = repr([(r.customer_id, r.total) for r in rep.rows])
out["R3.3 reminders_due"] = repr(reminders_due(led, date(2026, 5, 1)))
st = customer_statement(led, "C-1", date(2026, 3, 1), date(2026, 5, 1))
out["R3.4 customer_statement"] = repr(st.open_items)
for k, v in out.items():
    print(k + " = " + v)
