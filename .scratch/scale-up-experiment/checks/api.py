import sys, inspect, dataclasses, enum, json
import invoicing
out = {}
def sig(f):
    try:
        return str(inspect.signature(f))
    except (ValueError, TypeError):
        return '?'
for name in invoicing.__all__:
    o = getattr(invoicing, name)
    d = {'type': type(o).__name__}
    if inspect.isclass(o):
        d['mro'] = [c.__name__ for c in o.__mro__]
        if dataclasses.is_dataclass(o):
            d['fields'] = [(f.name, str(f.type), repr(f.default) if f.default is not dataclasses.MISSING else None) for f in dataclasses.fields(o)]
        if issubclass(o, enum.Enum):
            d['members'] = [(m.name, repr(m.value)) for m in o]
        d['init'] = sig(o)
        d['members_public'] = {}
        for n, m in sorted(vars(o).items()):
            if n.startswith('_') and n != '__init__':
                continue
            if isinstance(m, property):
                d['members_public'][n] = 'property'
            elif isinstance(m, (staticmethod, classmethod)):
                d['members_public'][n] = type(m).__name__ + sig(m.__func__)
            elif callable(m):
                d['members_public'][n] = sig(m)
            else:
                d['members_public'][n] = 'attr'
    elif callable(o):
        d['sig'] = sig(o)
    else:
        d['value'] = repr(o)[:200]
    out[name] = d
print(json.dumps(out, indent=1, sort_keys=True, default=str))
