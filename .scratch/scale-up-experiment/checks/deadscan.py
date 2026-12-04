"""Find functions, methods and constants that nothing in the package references and the root does not export."""
import ast, glob, sys, collections
root = sys.argv[1]
files = [f for f in glob.glob(root + '/**/*.py', recursive=True)]
refs = collections.Counter()
defs = []
allnames = set()
for f in files:
    tree = ast.parse(open(f).read())
    if f.endswith('invoicing/__init__.py'):
        for n in tree.body:
            if isinstance(n, ast.Assign) and n.targets[0].id == '__all__':
                allnames = {e.value for e in n.value.elts}
        continue
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            refs[n.id] += 1
        elif isinstance(n, ast.Attribute):
            refs[n.attr] += 1
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value.isidentifier():
            refs[n.value] += 1
    def visit(node, cls=None):
        for n in node.body:
            if isinstance(n, ast.FunctionDef):
                defs.append((f.split('invoicing/')[-1], (cls + '.' if cls else '') + n.name, n.name, bool(cls)))
            elif isinstance(n, ast.ClassDef):
                defs.append((f.split('invoicing/')[-1], n.name, n.name, False))
                visit(n, n.name)
            elif isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Name) and not cls:
                        defs.append((f.split('invoicing/')[-1], t.id, t.id, False))
    visit(tree)
rename = {'fmt': 'format_amount'}
for f, q, n, is_method in defs:
    if n.startswith('__') and n.endswith('__'):
        continue
    if n in allnames or rename.get(n) in allnames:
        continue
    if refs[n] == 0:
        print(f, q)
