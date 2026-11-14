"""Bounded static import candidates over frozen Python text, never runtime edges."""
import ast
from pathlib import PurePosixPath

from .retrieval import Hit, _check, definitions, symbol_hits


def _module(path):
    parts = list(PurePosixPath(path).with_suffix('').parts)
    if len(parts) > 1 and parts[0] == 'src':
        parts.pop(0)
    if parts[-1] == '__init__':
        parts.pop()
    return '.'.join(parts)


def navigation_hits(snapshot, symbol, *, depth=1, limit=20, deadline=None):
    if not symbol or any(not part.isidentifier() for part in symbol.split('.')):
        raise ValueError('symbol must be an identifier or qualified Python name')
    if type(depth) is not int or depth not in (0, 1, 2) or type(limit) is not int or limit < 1:
        raise ValueError('depth must be 0–2 and result limit must be positive')
    seeds = symbol_hits(snapshot, symbol, path_filter='*.py', limit=limit, deadline=deadline)
    hits = {(hit.path, hit.start): hit for hit in seeds}
    if depth == 0:
        return seeds
    modules, files = {}, {}
    for path in sorted(snapshot.files()):
        _check(deadline)
        if not path.endswith('.py'):
            continue
        lines = snapshot.lines(path)
        try:
            tree = ast.parse('\n'.join(lines))
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            continue
        refs, imports = [], []
        for node in ast.walk(tree):
            _check(deadline)
            if isinstance(node, ast.Name):
                refs.append((node.id, node.lineno))
            elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                refs.append((f'{node.value.id}.{node.attr}', node.lineno))
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                imports.append(node)
        files[path] = (list(definitions(lines, deadline=deadline)), refs, imports)
        modules.setdefault(_module(path), []).append(path)
    edges = []
    for path, (_, _, imports) in files.items():
        package = _module(path).split('.')
        if PurePosixPath(path).name != '__init__.py':
            package = package[:-1]
        for node in imports:
            _check(deadline)
            for alias in node.names:
                if isinstance(node, ast.ImportFrom):
                    if node.level > len(package) + 1:
                        continue
                    base = package[:len(package) - node.level + 1] if node.level else []
                    module = '.'.join(base + ([node.module] if node.module else []))
                    name, local = alias.name, alias.asname or alias.name
                else:
                    module, name = alias.name, '*'
                    local = alias.asname or alias.name.split('.')[0]
                for target in modules.get(module, []):
                    edges.append((path, target, name, local, node.lineno))
                if isinstance(node, ast.ImportFrom) and name != '*':
                    for target in modules.get(f'{module}.{name}', []):
                        edges.append((path, target, '*', local, node.lineno))
    frontier = {(hit.path, symbol.split('.')[-1]) for hit in seeds if hit.kind == 'definition'}
    seen = set(frontier)
    for _ in range(depth):
        following = set()
        for target, name in sorted(frontier):
            for path, imported, original, local, line in edges:
                _check(deadline)
                if imported != target or original not in (name, '*'):
                    continue
                hits.setdefault((path, line), Hit(snapshot.commit, path, line, line, 0.0, 'import_candidate'))
                lookup = f'{local}.{name}' if original == '*' else local
                declarations, refs, _ = files[path]
                for reference, number in refs:
                    if reference != lookup:
                        continue
                    kind = 'related_test_candidate' if 'tests' in PurePosixPath(path).parts or PurePosixPath(path).name.startswith('test_') else 'reference_candidate'
                    hits[(path, number)] = Hit(snapshot.commit, path, number, number, 0.0, kind)
                    owners = [(qualified, start, end) for qualified, start, end in declarations if start <= number <= end]
                    if owners:
                        qualified, start, _ = min(owners, key=lambda value: value[2] - value[1])
                        hits.setdefault((path, start), Hit(snapshot.commit, path, start, start, 1.0, 'definition'))
                        candidate = (path, qualified.split('.')[-1])
                        if candidate not in seen:
                            following.add(candidate)
        seen.update(following)
        frontier = following
    return sorted(hits.values(), key=lambda hit: (-hit.score, hit.path, hit.start, hit.end))[:limit]
