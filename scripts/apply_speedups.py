"""Apply three speed fixes to the C-CDA to OMOP conversion package, keeping its output.

1. Runtime type checking becomes opt-in. Each module imports `typechecked` from a new
   module, typecheck.py, which returns typeguard's decorator only when the environment
   variable CCDA_TYPECHECK is set (as tests can do) and otherwise leaves functions as they are.
2. Log messages are only built when they will be logged. Every statement that is a
   single logger.<level>(...) call is wrapped in `if logger.isEnabledFor(logging.<LEVEL>):`,
   so its f-string is no longer formatted and discarded when the level is off.
3. Each field XPath is compiled once. parse_field_from_dict uses a cache of
   etree.XPath objects instead of element.xpath(), and treats a compile error
   (XPathSyntaxError) like the evaluation error it caught before: no value.

Edits are made to the source text, so comments and layout are kept.

usage: python3 apply_speedups.py <package folder, e.g. src/ccda_to_omop>
"""
import ast, os, sys

pkg = sys.argv[1]
pkg_name = os.path.basename(os.path.normpath(pkg))
MODULES = ['data_driven_parse.py', 'value_transformations.py', 'visit_reconcilliation.py', 'util.py', 'layer_datasets.py']
LEVELS = {'debug': 'DEBUG', 'info': 'INFO', 'warning': 'WARNING', 'warn': 'WARNING', 'error': 'ERROR',
          'critical': 'CRITICAL', 'exception': 'ERROR'}

# ---------------------------------------------------------------- 1. typecheck.py
open(os.path.join(pkg, 'typecheck.py'), 'w').write('''"""Runtime type checking, on only when CCDA_TYPECHECK is set (for example in tests).

typeguard's @typechecked checks every argument and return value on every call, which
about halves conversion speed. Production runs leave it off.
"""
import os

if os.environ.get('CCDA_TYPECHECK'):
    from typeguard import typechecked  # noqa: F401
else:
    def typechecked(func=None, **kwargs):
        """No-op stand-in for typeguard.typechecked."""
        if func is None:
            return lambda f: f
        return func
''')


def guard_logging(src, path):
    """Wrap each statement that is a whole logger.<level>(...) call in an isEnabledFor check."""
    tree = ast.parse(src)
    lines = src.split('\n')
    targets = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            continue
        f = node.value.func
        if not (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == 'logger'
                and f.attr in LEVELS):
            continue
        first = lines[node.lineno - 1]
        indent = first[:len(first) - len(first.lstrip())]
        if node.col_offset != len(indent):
            continue                                  # shares its line with other code: leave it
        last = lines[node.end_lineno - 1]
        if last[node.end_col_offset:].strip() not in ('',) and not last[node.end_col_offset:].strip().startswith('#'):
            continue                                  # something follows on the same line
        targets.append((node.lineno, node.end_lineno, indent, LEVELS[f.attr]))
    for start, end, indent, level in sorted(targets, reverse=True):
        body = ['    ' + l if l.strip() else l for l in lines[start - 1:end]]
        lines[start - 1:end] = [f'{indent}if logger.isEnabledFor(logging.{level}):'] + body
    out = '\n'.join(lines)
    ast.parse(out)                                    # still valid Python
    print(f'{path}: {len(targets)} logger calls guarded')
    return out


for m in MODULES:
    path = os.path.join(pkg, m)
    src = open(path).read()
    # 1. typechecked from the opt-in shim
    old = 'from typeguard import typechecked'
    if old in src:
        src = src.replace(old, f'from {pkg_name}.typecheck import typechecked', 1)
    # 2. guarded logging
    if 'logger' in src:
        if 'import logging' not in src:
            src = 'import logging\n' + src
        src = guard_logging(src, path)
    # 3. compiled XPaths
    if m == 'data_driven_parse.py':
        old_call = "field_element = root_element.xpath(field_details_dict['element'], namespaces=ns)"
        assert src.count(old_call) == 1, 'xpath call not found'
        src = src.replace(old_call, "field_element = _compiled_xpath(field_details_dict['element'])(root_element)")
        old_exc = 'except XPathEvalError as p:'
        assert src.count(old_exc) == 1, 'XPathEvalError handler not found'
        src = src.replace(old_exc, 'except (XPathEvalError, XPathSyntaxError) as p:')
        src = src.replace('from lxml.etree import XPathEvalError',
                          'from lxml.etree import XPathEvalError, XPathSyntaxError', 1)
        anchor = '\n#@typechecked\ndef create_hash('
        assert src.count(anchor) == 1, 'create_hash anchor not found'
        src = src.replace(anchor, '''
_XPATH_CACHE = {}


def _compiled_xpath(path):
    """A compiled XPath for path, made once. element.xpath() compiles its expression on
    every call; field paths are evaluated for every field of every root element."""
    x = _XPATH_CACHE.get(path)
    if x is None:
        x = _XPATH_CACHE[path] = ET.XPath(path, namespaces=ns)
    return x

''' + anchor, 1)
    ast.parse(src)
    open(path, 'w').write(src)
print('done')
