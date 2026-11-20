'''
    The checks that read a service's comments and docstrings: the language
    they are written in, the history they must not carry, and the pylint
    disables they may hold. Each answers `(passed, detail)` like the rest of
    `verify_checks.py`.
'''
import ast
import re
from pathlib import Path


# Spanish function words that do not also read as English, code or a quoted
# rule. A comment carrying one of them was written in the wrong language.
_SPANISH_MARKERS = re.compile(
    r'\b(el|la|los|las|del|una|unos|unas|por|para|que|con|su|sus|sin|más|'
    r'cuando|porque|esta|este|esto|acá|allá|desde|hasta|pero|aunque|cada|'
    r'como|donde|ya|así|sólo|solo|también|entre|sobre|hacia|según|debe|'
    r'puede|tiene|hay|son|está|están|ser|estar|un|unos|se|al|lo|les|ni|'
    r'muy|sus|nunca|siempre|entonces|además)\b',
    re.IGNORECASE
)
# A comment may quote the Spanish rule it implements; the quote is evidence,
# not prose. Only unquoted Spanish counts.
_QUOTED = re.compile(r'"[^"]*"|\'[^\']*\'|`[^`]*`|«[^»]*»', re.DOTALL)
# The SIN — Bolivia's tax office — is an acronym, not the preposition "sin";
# matched without case, it made every invoicing docstring read as Spanish.
_ACRONYMS = re.compile(r'\bSIN\b')
# How many Spanish markers a line needs before it is called Spanish. One is a
# borrowed noun ("la paz", "el alto"); three is a sentence.
_SPANISH_THRESHOLD = 3
_DOCSTRING_THRESHOLD = 4
# Words that exist only in Spanish: one of them is enough. The markers above
# share words with English or with a borrowed name; these do not, and
# "Endpoint para eliminar un usuario." has only two markers, below the
# threshold of three.
_SPANISH_ONLY = re.compile(
    r'\b(para|porque|cuando|también|según|aunque|desde|hasta|pero|entre|hacia|'
    r'está|están|sólo|más|así|acá|allá|nunca|siempre|entonces|además|debe|'
    r'puede|tiene|hay|cada|donde|esta|este|esto|estos|estas|una|unos|unas|'
    r'los|las|que|como|eliminar|usuario|usuarios|nuevo|nueva|cuál|qué|dónde|aquí)\b',
    re.IGNORECASE
)


def _is_spanish(
    text: str,
    threshold: int
) -> bool:
    '''
        Whether a piece of prose reads as Spanish rather than English.

        Args:
            text (str): Comment or docstring body.
            threshold (int): How many markers make it Spanish.

        Returns:
            bool: True when it is Spanish.
    '''
    stripped = _ACRONYMS.sub(' ', _QUOTED.sub(' ', text))
    return (len(_SPANISH_MARKERS.findall(stripped)) >= threshold
            or bool(_SPANISH_ONLY.search(stripped)))


def check_comment_language(service: Path) -> tuple[bool, str]:
    '''
        Comments AND docstrings in English.

        `CLAUDE.md` §1: the code and its internal documentation are in English,
        strictly; Spanish is for what the user reads. Docstrings count — they
        are the documentation, and scanning only `#` lines would let a whole
        Spanish docstring through.
    '''
    hits = []
    # Unlike every other check this one looks at EVERY file: the tests, and
    # the boilerplate too. Language is not a property of who owns the file.
    for path in sorted(service.rglob('*.py')):
        if '__pycache__' in path.parts:
            continue
        source = path.read_text()
        # Contiguous `#` lines are ONE comment and are judged as one. Judged
        # line by line, a two-line comment in plain Spanish would slip through
        # because neither half reaches the threshold on its own.
        block, block_line = [], 0
        for number, line in enumerate(source.splitlines() + [''], 1):
            stripped = line.lstrip()
            if stripped.startswith('#'):
                if not block:
                    block_line = number
                # A quote left open runs to the end of the line: the comment is
                # English quoting a Spanish rule across two lines.
                block.append(re.split(r'["\'`]', stripped.lstrip('#'), maxsplit = 1)[0])
                continue
            if block and _is_spanish(' '.join(block), _SPANISH_THRESHOLD):
                hits.append(f'{path.relative_to(service)}:{block_line}')
            block = []
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Module, ast.ClassDef,
                                     ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            doc = ast.get_docstring(node)
            # A docstring is several sentences, so it needs a higher bar than a
            # one-line comment before a borrowed noun makes it look Spanish.
            if doc and _is_spanish(doc, _DOCSTRING_THRESHOLD):
                hits.append(f'{path.relative_to(service)}:{getattr(node, "lineno", 1)}')
    return not hits, ', '.join(sorted(hits)[:5]) if hits else 'none'


# A person's name or a date in a comment is the history of a decision: it
# belongs to the plans and the log, not to the code.
_HISTORY = re.compile(
    r'Rafael|\b\d{1,2}-(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)\b'
    r'|\b\d{1,2}-\d{1,2}-(19|20)\d{2}\b', re.IGNORECASE)
# What a disable may silence, and where: a parameter a decorator asks for, a
# sixth argument, a model without methods; what Alembic imposes on its
# revisions; the dependency names the base gives `db_connection.py`.
_ALLOWED_DISABLES = frozenset({'unused-argument', 'too-few-public-methods',
                               'too-many-arguments', 'too-many-positional-arguments'})
_ALLOWED_BY_FILE = {'migrations': frozenset({'invalid-name', 'no-member', 'unused-import'}),
                    'db_connection.py': frozenset({'invalid-name'})}


def _comments_and_docstrings(source: str) -> list[tuple[int, str]]:
    '''
        Every comment and docstring of a source, with its line.

        Args:
            source (str): The file's text.

        Returns:
            list[tuple[int, str]]: Line and text.
    '''
    found = [(number, line.split('#', 1)[1]) for number, line in
             enumerate(source.splitlines(), 1) if '#' in line
             and line.lstrip().startswith('#')]
    found += [(number, line[line.index('#') + 1:]) for number, line in
              enumerate(source.splitlines(), 1) if '  # ' in line
              and not line.lstrip().startswith('#')]
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return found
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            doc = ast.get_docstring(node)
            if doc:
                found.append((getattr(node, 'lineno', 1), doc))
    return found


def check_history_comments(service: Path) -> tuple[bool, str]:
    '''
        No comment or docstring names a person or a date: the code says the
        rule as it is; who decided it and when lives in the plans.
    '''
    hits = []
    for path in sorted(service.rglob('*.py')):
        if '__pycache__' in path.parts or '.venv' in path.parts:
            continue
        for number, text in _comments_and_docstrings(path.read_text()):
            if _HISTORY.search(text):
                hits.append(f'{path.relative_to(service)}:{number}')
    return not hits, (f'{len(hits)} — ' + ', '.join(hits[:5])) if hits else 'none'


def check_pylint_disables(service: Path) -> tuple[bool, str]:
    '''
        A Pylint disable only where it is strictly necessary: nothing is
        silenced to reach 10.00.
    '''
    hits = []
    for path in sorted(service.rglob('*.py')):
        if '__pycache__' in path.parts or '.venv' in path.parts or 'tests' in path.parts:
            continue
        allowed = set(_ALLOWED_DISABLES)
        for part, extra in _ALLOWED_BY_FILE.items():
            if part in path.parts or path.name == part:
                allowed |= extra
        for number, line in enumerate(path.read_text().splitlines(), 1):
            found = re.search(r'pylint:\s*disable=([\w,\s-]+)', line)
            if not found:
                continue
            names = {name.strip() for name in found.group(1).split(',') if name.strip()}
            if names - allowed:
                hits.append(f'{path.relative_to(service)}:{number} '
                            f'({", ".join(sorted(names - allowed))})')
    return not hits, (f'{len(hits)} — ' + '; '.join(hits[:4])) if hits else 'none'
