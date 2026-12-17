"""Change one Copy at a time and show which entry points change their result. Not part of the variant."""
import os, re, shutil, subprocess, sys, tempfile
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../..'))
SRC = REPO_ROOT + '/variants/large-messy-codebase/invoicing'
PROBE = os.path.dirname(os.path.abspath(__file__)) + '/probe.py'
Q = '.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)'
E = '.quantize(Decimal("0.01"), rounding=__import__("decimal").ROUND_HALF_EVEN)'

def nth_replace(text, old, new, n):
    idx = -1
    for _ in range(n + 1):
        idx = text.index(old, idx + 1)
    return text[:idx] + new + text[idx + len(old):]

# (name, file, old, new, occurrence index)
MUT = [
    ('R1.1 Invoice.totals', 'invoice.py', Q, E, 0),
    ('R1.2 credit_invoice', 'invoice.py', Q, E, 1),
    ('R1.3 Order.totals', 'orders.py', Q, E, 0),
    ('R1.4 preview_renewal', 'subscriptions.py', Q, E, 0),
    ('R2.1 cancel', 'subscriptions.py', 'used = (on - s).days', 'used = (on - s).days + 1', 0),
    ('R2.2 pause', 'subscriptions.py', 'left = total - (on - d0).days', 'left = total - (on - d0).days - 1', 0),
    ('R2.3 change_plan', 'subscriptions.py', 'gone = (on - a).days', 'gone = (on - a).days + 1', 0),
    ('R2.4 deferred_revenue', 'reports.py', 'tot += rnd(price * (n - (a - st).days) / n)', 'tot += rnd(price * (n - (a - st).days - 1) / n)', 0),
    ('R3.1 open_invoices', 'payments.py', 'self.open_amount(invoice.number, on) > 0', 'self.open_amount(invoice.number, on) >= 1', 0),
    ('R3.2 aging_report', 'reports.py', '            if amt <= 0:\n                continue\n            cu = inv.customer', '            if amt < 1:\n                continue\n            cu = inv.customer', 0),
    ('R3.3 reminders_due', 'payments.py', 'if lv and amt > 0 and', 'if lv and amt >= 1 and', 0),
    ('R3.4 customer_statement', 'reports.py', '            if amt > 0:\n                items.append(OpenItem', '            if amt >= 1:\n                items.append(OpenItem', 0),
]

def run(root):
    env = dict(os.environ, PYTHONPATH=root)
    r = subprocess.run([sys.executable, PROBE], capture_output=True, text=True, env=env, cwd=root)
    if r.returncode:
        return {'ERROR': r.stderr.strip().splitlines()[-1]}
    return dict(l.split(' = ', 1) for l in r.stdout.splitlines())

def main():
    base_root = tempfile.mkdtemp()
    shutil.copytree(SRC, base_root + '/invoicing')
    base = run(base_root)
    ok = True
    for name, f, old, new, n in MUT:
        root = tempfile.mkdtemp()
        shutil.copytree(SRC, root + '/invoicing')
        p = root + '/invoicing/' + f
        t = open(p).read()
        assert t.count(old) >= n + 1, (name, t.count(old))
        open(p, 'w').write(nth_replace(t, old, new, n))
        res = run(root)
        changed = sorted(k for k in base if res.get(k) != base[k]) if 'ERROR' not in res else ['ERROR ' + res['ERROR']]
        good = changed == [name]
        ok &= good
        print(('OK  ' if good else 'FAIL'), name, '->', changed)
        shutil.rmtree(root)
    print('ALL OK' if ok else 'PROBLEMS')

if __name__ == '__main__':
    main()
