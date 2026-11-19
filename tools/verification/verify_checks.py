'''
    The checks behind `verify_service.py`, one function per rule. Each takes
    the directory it inspects and answers `(passed, detail)`; the entry point
    decides which ones run and how the report reads.
'''
import ast
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# The services BearSoft owns, in the four groups of SMARTDECISIONS.md: FINANCE
# joined on 15-10-2026.
# AUTH, EVENTS, FILES and ML_FUNCTIONS were missing until 27-09-2026, so they
# accumulated findings nobody ever saw: a sweep that skips a service is a
# sweep that certifies it by omission.
PRODUCT_SERVICES = (
    # SmartDecisions (COMMERCIAL joined INGEST, ANALYTICS and OPTIMIZATION on 23-10-2026)
    'commercial', 'mining_analysis', 'finance',
    # SmartBilling
    'billing',
    # WMS, BearSoft's warehouse product (9-11-2026)
    'wms',
    # Independent: neither base nor of a single product (26-10-2026)
    'quotes',
    # Base: generic, for any product
    'auth', 'events', 'files', 'ml_functions', 'ai',
)
BOILERPLATE = {'api_exceptions.py', 'crud.py', 'crud_dydb.py', 'db_connection.py',
               'db_connection_dydb.py',
               'environment.py', 'exceptions.py', 'logger_config.py', 'security.py',
               'utils.py'}
SPLIT_AT = 800
LINT_TARGETS = ('core', 'services', 'controllers', 'routes', 'schemas', 'tests')


def own_files(service: Path) -> list[Path]:
    '''
        The service's own Python files: no boilerplate, no tests, no venv.

        Args:
            service (Path): Service directory.

        Returns:
            list[Path]: Files to check.
    '''
    return [
        path for path in service.rglob('*.py')
        if path.name not in BOILERPLATE
        and 'tests' not in path.parts
        and '.venv' not in path.parts
        and '__pycache__' not in path.parts
    ]


def run_command(
    service: Path,
    *command: str
) -> tuple[int, str]:
    '''
        Runs a command inside the service directory.

        Args:
            service (Path): Working directory.
            *command (str): Command and arguments.

        Returns:
            tuple[int, str]: Exit code and combined output.
    '''
    completed = subprocess.run(
        command, cwd = service, capture_output = True, text = True, check = False
    )
    return completed.returncode, completed.stdout + completed.stderr


def check_tests(service: Path) -> tuple[bool, str]:
    '''pytest over tests/, all green.'''
    if not (service / 'tests').is_dir():
        return False, 'no tests/ directory'
    code, output = run_command(service, sys.executable, '-m', 'pytest', 'tests/', '-q')
    summary = next((line for line in reversed(output.splitlines()) if 'passed' in line
                    or 'failed' in line or 'error' in line), output[-200:])
    return code == 0, summary.strip()


def check_imports(service: Path) -> tuple[bool, str]:
    '''
        The service actually starts, and every route it declares resolves.

        The check that was missing, and the one that cost the most: a
        duplicated keyword argument in `routes/ingest.py` was a SyntaxError,
        so the service did not import at all — while its 83 tests passed and
        Pylint rated it 10.00, because nothing in the suite imports the
        routes. Green meant nothing.

        Building the OpenAPI schema is what makes it real: FastAPI includes
        routers lazily, so importing `main` alone would not have resolved a
        route whose response model or controller is broken.

        Args:
            service (Path): Service directory.

        Returns:
            tuple[bool, str]: Whether it starts, and how many endpoints it
                serves, or the first line of the failure.
    '''
    if not (service / 'main.py').is_file():
        return True, 'no main.py'
    # It starts as the tests start it: with their configuration (a service on
    # the private PostgreSQL cannot be reached from here) and the business
    # values loaded from docs/parametros.md, which the modules read on import.
    setup = 'import tests.conftest\n' if (service / 'tests' / 'conftest.py').is_file() else ''
    probe = (
        'import sys; sys.path.insert(0, ".")\n'
        f'{setup}'
        'import main\n'
        'paths = main.app.openapi()["paths"]\n'
        # Operations, not paths: one path can serve GET and PUT, and counting
        # paths made the service look like it declared more than it served.
        'print(f"{sum(len(methods) for methods in paths.values())} endpoint(s)")\n'
    )
    code, output = run_command(service, sys.executable, '-c', probe)
    if code == 0:
        # The last line is not reliably the answer: an import that emits a
        # DeprecationWarning would otherwise be reported as its warning.
        counted = [line for line in output.splitlines() if 'endpoint(s)' in line]
        return True, counted[-1] if counted else 'imported'
    failure = [line for line in output.splitlines() if line.strip()]
    return False, failure[-1] if failure else 'import failed'


_TEST_CALL = re.compile(
    r'client\.(get|post|put|patch|delete)\(\s*(f?\'[^\']*\'|[A-Z_]+\b)'
)
_TEST_CONSTANT = re.compile(r'^([A-Z_]+) = \'([^\']*)\'$', re.MULTILINE)
_ROUTE = re.compile(
    r'@router\.(get|post|put|patch|delete)\(\s*\'([^\']*)\''
    r'(?:(?!@router).)*?\nasync def (\w+_endpoint)\(',
    re.DOTALL
)


def _called_urls(tests: Path) -> set[tuple[str, str]]:
    '''
        The (method, path) pairs the tests request through a TestClient.

        A module constant such as `BASE = '/v1/x/routes'` is resolved where a
        call or an f-string uses it; any other placeholder stands for one path
        segment, and the query string is dropped.

        Args:
            tests (Path): The service's tests directory.

        Returns:
            set[tuple[str, str]]: Upper-case method and path of every call.
    '''
    called: set[tuple[str, str]] = set()
    for path in sorted(tests.rglob('*.py')):
        source = path.read_text(encoding = 'utf-8')
        constants = dict(_TEST_CONSTANT.findall(source))
        for method, target in _TEST_CALL.findall(source):
            url = constants.get(target, '') if target.isupper() else target.lstrip('f')[1:-1]
            for name, value in constants.items():
                url = url.replace('{' + name + '}', value)
            url = re.sub(r'\{[^}]*\}', 'segment', url).split('?')[0]
            if url:
                called.add((method.upper(), url))
    return called


def _route_is_called(
    method: str,
    route: str,
    called: set[tuple[str, str]]
) -> bool:
    '''
        Whether a test requests this route, its path parameters taken as any
        one segment.

        Args:
            method (str): Upper-case HTTP method of the route.
            route (str): Full path, router prefix included.
            called (set[tuple[str, str]]): What `_called_urls` found.

        Returns:
            bool: True when some call matches method and path.
    '''
    pattern = re.compile(re.sub(r'\\\{[^}]*\\\}', '[^/]+', re.escape(route)) + '/?')
    return any(verb == method and pattern.fullmatch(url) for verb, url in called)


def check_endpoint_coverage(service: Path) -> tuple[bool, str]:
    '''
        Every endpoint is exercised by a test.

        Twice in one session a route or controller named something its schema
        no longer had, and neither the domain tests nor Pylint could see it:
        the defect lived in a layer the suite never ran. An endpoint nobody
        calls in a test is an endpoint whose first caller is the client.

        It looks for the controller each route delegates to, which is what a
        controller test invokes, and for a TestClient call to the route's own
        URL, which is how the endpoint-level tests reach it. A route that is
        found by neither is reported.

        Args:
            service (Path): Service directory.

        Returns:
            tuple[bool, str]: Whether every endpoint is covered, and the ones
                that are not.
    '''
    routes = service / 'routes'
    tests = service / 'tests'
    if not routes.is_dir() or not tests.is_dir():
        return True, 'no routes or no tests'

    exercised = '\n'.join(
        path.read_text(encoding = 'utf-8') for path in sorted(tests.rglob('*.py'))
    )
    called = _called_urls(tests)
    uncovered: list[str] = []
    for path in sorted(routes.glob('*.py')):
        source = path.read_text(encoding = 'utf-8')
        prefix = re.search(r'APIRouter\(\s*prefix\s*=\s*\'([^\']*)\'', source)
        urls = {endpoint: (method.upper(), (prefix.group(1) if prefix else '') + route)
                for method, route, endpoint in _ROUTE.findall(source)}
        for endpoint, body in re.findall(
            r'async def (\w+_endpoint)\(((?:.|\n)*?)(?=\n@router|\nasync def |\Z)', source
        ):
            controllers = re.findall(r'await (\w+_controller)\(', body)
            if any(name in exercised for name in controllers) or endpoint in exercised:
                continue
            if endpoint in urls and _route_is_called(*urls[endpoint], called):
                continue
            uncovered.append(f'{path.name}:{endpoint}')

    if uncovered:
        shown = ', '.join(uncovered[:3])
        more = f' (+{len(uncovered) - 3})' if len(uncovered) > 3 else ''
        return False, f'{len(uncovered)} endpoint(s) with no test: {shown}{more}'
    return True, 'every endpoint reached by a test'


def check_pylint(service: Path) -> tuple[bool, str]:
    '''Pylint 10.00 over the five layers, the tests and the top-level modules.'''
    # `main.py` included: it is where the app and the Lambda handler live,
    # and leaving it out is how EVENTS scored 10.00 here and 9.99 in the CI.
    targets = [target for target in LINT_TARGETS if (service / target).is_dir()]
    targets += sorted(path.name for path in service.glob('*.py'))
    # The config is passed explicitly: Pylint runs with the service as its
    # root, and a .pylintrc at the repository root is NOT discovered from
    # there. Without this the lxml C-extension warnings come back.
    code, output = run_command(service, sys.executable, '-m', 'pylint',
                        f'--rcfile={ROOT / ".pylintrc"}', *targets)
    rated = re.search(r'rated at ([0-9.]+)/10', output)
    findings = [line for line in output.splitlines() if re.match(r'^[a-z_/]+\.py:\d+', line)]
    score = rated.group(1) if rated else '?'
    detail = f'{score}/10' + (f' — {findings[0]}' if findings else '')
    return code == 0 and score == '10.00', detail


def check_signatures(service: Path) -> tuple[bool, str]:
    '''One parameter per line in every multi-line signature.'''
    code, output = run_command(ROOT, sys.executable,
                               'tools/verification/check_signatures.py', str(service))
    return code == 0, output.strip().splitlines()[-1] if output.strip() else 'ok'


def check_size(service: Path) -> tuple[bool, str]:
    '''No own file at or above the split threshold.'''
    sizes = sorted(
        ((sum(1 for _ in path.open()), path) for path in own_files(service)), reverse = True
    )
    if not sizes:
        return True, 'no files'
    biggest, path = sizes[0]
    over = [f'{p.relative_to(service)} ({n})' for n, p in sizes if n >= SPLIT_AT]
    return not over, (', '.join(over) + ' — partir por funcionalidad') if over \
        else f'largest {path.relative_to(service)} ({biggest})'


def _body_signature(node: ast.AST) -> str:
    '''Function body without its docstring, as a comparable dump.'''
    body = node.body
    if body and isinstance(body[0], ast.Expr) and isinstance(
            getattr(body[0], 'value', None), ast.Constant):
        body = body[1:]
    return ast.dump(ast.Module(body = body, type_ignores = []), annotate_fields = False)


def check_duplicates(service: Path) -> tuple[bool, str]:
    '''No two functions with the same body (four lines or more).'''
    seen = defaultdict(list)
    for path in own_files(service):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                    and node.end_lineno - node.lineno >= 4:
                seen[_body_signature(node)].append(f'{path.relative_to(service)}:{node.name}')
    dupes = [' = '.join(places) for places in seen.values() if len(places) > 1]
    # The companion controllers are the same adapter on purpose and say so.
    dupes = [d for d in dupes if 'controllers/' not in d or 'ingest_' not in d]
    return not dupes, ('; '.join(dupes) + ' — parametrizar una sola función') if dupes else 'none'


# A function has to be this long before the same body in two services means
# duplication rather than coincidence: a three-line getter repeats honestly.
_CROSS_SERVICE_MIN_LINES = 8

# Copied into several services and genuinely duplicated, but they are
# boilerplate that was never promoted to `utils.py`: the Decimal conversion
# DynamoDB forces on everyone. Listed here so the debt is visible instead of
# drowning every other finding. Promoting them touches the boilerplate, which
# needs Rafael's go-ahead.
_PENDING_BOILERPLATE = ('to_dynamo', 'from_dynamo', 'get_caller')

def _service_bodies(service: Path) -> tuple[tuple[str, str], ...]:
    '''
        The comparable body of every own function of a service.

        Args:
            service (Path): Service directory.

        Returns:
            tuple[tuple[str, str], ...]: Pairs of body dump and where it lives.
    '''
    bodies = []
    for path in own_files(service):
        # `main.py` is the service shell —health check, CORS, the scheduled
        # entry point— and it is identical on purpose: that is the uniformity
        # rule, not duplication.
        if 'tests' in path.parts or path.name == 'main.py':
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                    and node.name not in _PENDING_BOILERPLATE \
                    and node.end_lineno - node.lineno >= _CROSS_SERVICE_MIN_LINES:
                bodies.append((_body_signature(node),
                               f'{path.relative_to(service)}:{node.name}'))
    return tuple(bodies)


def check_cross_service_duplicates(service: Path) -> tuple[bool, str]:
    '''
        No function of this service repeated in another one.

        `check_duplicates` only ever looked inside a single service, so on
        27-09-2026 a client master copied into a second microservice —571
        lines, the business rule among them— passed every check. Two services
        holding one rule is not DRY, it is two rules waiting to disagree:
        whoever owns the capability serves it and the rest ask.
    '''
    mine = dict(_service_bodies(service))
    hits = []
    for other in (ROOT / 'services' / name for name in PRODUCT_SERVICES):
        if other.name == service.name or not other.is_dir():
            continue
        for body, where in _service_bodies(other):
            if body in mine:
                hits.append(f'{mine[body]} = {other.name}/{where}')
    return not hits, ('; '.join(sorted(set(hits))[:4])
                      + ' — un dueño lo sirve, el resto lo piden') if hits else 'none'


# FILES is the bucket's owner, so it is the one service that holds an S3
# client. The single line allowed elsewhere is COMMERCIAL reading a STATIC
# template: FILES cannot hand a file back AS a file —its reader parses and
# returns rows— and `CLAUDE.md` §9 names exactly that case.
_S3_ALLOWED: dict[str, tuple[str, ...]] = {
    'files': ('services/files.py',),
}


def check_direct_s3(service: Path) -> tuple[bool, str]:
    '''
        Only FILES talks to the bucket.

        Every other service asks FILES, forwarding the caller's token. INGEST
        grew its own S3 client because the four-sheet workbook it used to read
        could not come back through a reader that returns one flat table; the
        workbook is gone and so is the reason.
    '''
    allowed = _S3_ALLOWED.get(service.name, ())
    hits = []
    for path in own_files(service):
        where = str(path.relative_to(service))
        if where in allowed:
            continue
        for number, line in enumerate(path.read_text().splitlines(), 1):
            if "boto3.client('s3')" in line or 'boto3.resource(\'s3\')' in line:
                hits.append(f'{where}:{number}')
    return not hits, (', '.join(hits) + ' — se pide a FILES') if hits else 'none'


# A table belongs to the service its name starts with (`ingest_datasets` is
# INGEST's). Anyone else reading it is coupled to it: the data is asked of its
# owner over HTTP (`CLAUDE.md` §4, Rafael, 14-10-2026).
_TABLE_VARIABLE = re.compile(r'^(DYNAMODB_TABLE_NAME_[A-Z0-9_]+)=(.*)$')
# General tables, read by more than one service in the same environment, are
# allowed (Rafael, 23-oct-2026) and declared here by the service that reads them.
_FOREIGN_TABLES_ALLOWED: dict[str, tuple[str, ...]] = {}


def _env_tables(service: Path) -> dict[str, str]:
    '''
        The DynamoDB tables a service is configured with, by table name.

        Args:
            service (Path): Service directory.

        Returns:
            dict[str, str]: Table name to the variable that names it.
    '''
    env = service / '.env'
    if not env.exists():
        return {}
    tables = {}
    for line in env.read_text().splitlines():
        match = _TABLE_VARIABLE.match(line.strip())
        if match:
            tables[match.group(2).strip().strip('\'"')] = match.group(1)
    return tables


def check_foreign_tables(service: Path) -> tuple[bool, str]:
    '''
        A service reads only its own tables.

        A table configured in more than one service is coupling unless this
        service is its owner, the one its name starts with. Without a `.env`
        (the CI) there is nothing to compare, and the check says so.
    '''
    mine = _env_tables(service)
    if not (service / '.env').exists():
        return True, 'sin .env'
    allowed = _FOREIGN_TABLES_ALLOWED.get(service.name, ())
    hits = []
    for other in (ROOT / 'services').iterdir():
        if other.name == service.name or not other.is_dir():
            continue
        for table, variable in mine.items():
            shared = table in _env_tables(other)
            owned = table.startswith(f'{service.name}_')
            if shared and not owned and table not in allowed:
                hits.append(f'{variable} ({table}, compartida con {other.name})')
    return not hits, (', '.join(sorted(set(hits)))
                      + ' — se pide al dueño por HTTP') if hits else 'none'


def check_except_pass(service: Path) -> tuple[bool, str]:
    '''No silent except.'''
    hits = []
    for path in own_files(service):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and len(node.body) == 1 \
                    and isinstance(node.body[0], ast.Pass):
                hits.append(f'{path.relative_to(service)}:{node.lineno}')
    return not hits, ', '.join(hits) if hits else 'none'


def check_env_shorthand(service: Path) -> tuple[bool, str]:
    '''
        No comma and no brace inside a .env value.

        The deploy hands the whole file to `--environment Variables={...}`,
        where a comma separates variables and a brace opens a nested
        structure. A URL template written as `LME_{symbol}_cash` aborted a
        deployment after the code had already been uploaded.
    '''
    env = service / '.env'
    if not env.exists():
        return True, 'no .env'
    bad = []
    for number, line in enumerate(env.read_text().splitlines(), 1):
        code = line.split('#', 1)[0]
        if '=' not in code:
            continue
        value = code.split('=', 1)[1]
        offenders = [name for character, name in ((',', 'coma'), ('{', 'llave'),
                                                  ('}', 'llave')) if character in value]
        if offenders:
            bad.append(f'.env:{number} ({offenders[0]})')
    return not bad, ', '.join(bad) if bad else 'none'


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
# "Endpoint para eliminar un usuario." passed the threshold of three on
# 4-nov-2026 with only two of them.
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
        are the documentation, and scanning only `#` lines let a whole Spanish
        docstring through on 27-09-2026.
    '''
    hits = []
    # Unlike every other check this one looks at EVERY file: the tests, and
    # the boilerplate too. Language is not a property of who owns the file.
    # Skipping the boilerplate is how six Spanish comments landed in
    # `services/utils.py` on 28-09-2026 with the check reporting green.
    for path in sorted(service.rglob('*.py')):
        if '__pycache__' in path.parts:
            continue
        source = path.read_text()
        # Contiguous `#` lines are ONE comment and are judged as one. Judged
        # line by line, a two-line comment in plain Spanish slipped through on
        # 28-09-2026 because neither half reached the threshold on its own —
        # and the green that check produced is what let it ship.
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


def check_getenv(service: Path) -> tuple[bool, str]:
    '''Configuration only through load_and_validate_env_vars.'''
    hits = []
    for path in own_files(service):
        for number, line in enumerate(path.read_text().splitlines(), 1):
            if re.search(r'os\.(getenv|environ)', line) and not line.lstrip().startswith('#'):
                hits.append(f'{path.relative_to(service)}:{number}')
    return not hits, ', '.join(hits) if hits else 'none'


# Names `typing` still exports but the language spells natively since 3.10:
# builtins for the containers, `X | None` and `X | Y` for the unions, and
# `collections.abc` for the abstract ones. Rafael's decision, 07-oct-2026.
OLD_TYPING = {'List', 'Dict', 'Tuple', 'Set', 'FrozenSet', 'Type', 'Optional', 'Union',
              'Callable', 'Iterable', 'Iterator', 'Awaitable', 'Sequence', 'Mapping',
              'Generator', 'AsyncIterator', 'AsyncGenerator'}


def check_modern_typing(service: Path) -> tuple[bool, str]:
    '''Modern annotation syntax in every file of the service.'''
    hits = []
    for path in service.rglob('*.py'):
        if '.venv' in path.parts or '__pycache__' in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and node.module == 'typing':
                old = sorted(alias.name for alias in node.names if alias.name in OLD_TYPING)
                if old:
                    hits.append(f'{path.relative_to(service)}:{node.lineno} ({", ".join(old)})')
    return not hits, ', '.join(hits[:5]) if hits else 'none'


def check_log_vars(service: Path) -> tuple[bool, str]:
    '''`logger.warning/error(error_msg)` and `logger.info(message)`.'''
    hits = []
    for path in own_files(service):
        for number, line in enumerate(path.read_text().splitlines(), 1):
            match = re.search(r'logger\.(info|warning|error|debug)\((\w+)\)', line)
            if not match:
                continue
            level, variable = match.groups()
            expected = 'error_msg' if level in ('warning', 'error') else 'message'
            if variable != expected:
                hits.append(f'{path.relative_to(service)}:{number} ({level} uses {variable})')
    return not hits, ', '.join(hits[:5]) if hits else 'none'


def check_type_hints(service: Path) -> tuple[bool, str]:
    '''
        Every parameter and every return annotated (`.claude/rules/python.md`).
        `self`/`cls` and `__init__` returns are exempt; endpoints are not — the
        return is the response model, and QUOTES writes it.
    '''
    hits = []
    for path in own_files(service):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            args = node.args
            params = (args.posonlyargs + args.args + args.kwonlyargs
                      + ([args.vararg] if args.vararg else [])
                      + ([args.kwarg] if args.kwarg else []))
            untyped = [param.arg for param in params
                       if param.annotation is None and param.arg not in ('self', 'cls')]
            problems = []
            if untyped:
                problems.append('params ' + ','.join(untyped))
            if node.returns is None and node.name != '__init__':
                problems.append('return')
            if problems:
                where = f'{path.relative_to(service)}:{node.lineno} {node.name}'
                hits.append(f'{where} ({"; ".join(problems)})')
    if not hits:
        return True, 'none'
    more = f' … +{len(hits) - 5}' if len(hits) > 5 else ''
    return False, ', '.join(hits[:5]) + more


# HTTP verbs that change something. What they change has to be auditable:
# who did it, to which row, and what it looked like before.
WRITING_VERBS = ('post', 'put', 'patch', 'delete')

# A POST that only reads is a query: a filter whose criteria do not fit in a
# URL, or a what-if calculation. Auditing those would fill the trail with
# reads, so the convention is that a controller that changes nothing says so
# in its name.
QUERY_PREFIXES = ('get_', 'list_', 'filter_', 'search_', 'preview_')


def _decorator_names(node: ast.AST) -> set[str]:
    '''
        The names of the decorators on a function, however they are written.

        Args:
            node (ast.AST): The function definition.

        Returns:
            set[str]: Decorator names, without their arguments.
    '''
    names = set()
    for decorator in node.decorator_list:
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        if isinstance(target, ast.Name):
            names.add(target.id)
        elif isinstance(target, ast.Attribute):
            names.add(target.attr)
    return names


def _audited_controllers(service: Path) -> tuple[set[str], set[str]]:
    '''
        Which controllers carry each decorator.

        Args:
            service (Path): Service directory.

        Returns:
            tuple[set[str], set[str]]: (with handle_service_errors, with audit_event).
    '''
    logged, audited = set(), set()
    for path in (service / 'controllers').glob('*.py'):
        tree = ast.parse(path.read_text(encoding = 'utf-8'))
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            names = _decorator_names(node)
            if 'handle_service_errors' in names:
                logged.add(node.name)
            if 'audit_event' in names:
                audited.add(node.name)
    return logged, audited


def _controllers_by_verb(service: Path) -> dict[str, set[str]]:
    '''
        The controllers each route calls, grouped by HTTP verb.

        Args:
            service (Path): Service directory.

        Returns:
            dict[str, set[str]]: {verb: controller names}.
    '''
    found: dict[str, set[str]] = defaultdict(set)
    for path in (service / 'routes').glob('*.py'):
        tree = ast.parse(path.read_text(encoding = 'utf-8'))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            verbs = {name for name in _decorator_names(node) if name in WRITING_VERBS}
            verbs |= {name for name in _decorator_names(node) if name == 'get'}
            for call in ast.walk(node):
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) \
                        and call.func.id.endswith('_controller'):
                    for verb in verbs:
                        found[verb].add(call.func.id)
    return found


# Base services that never report to EVENTS.
EVENTS_EXEMPT = ('auth', 'files', 'ml_functions')


def check_events(service: Path) -> tuple[bool, str]:
    '''
        Every controller reports to EVENTS, and every write is audited.

        AUTH, EVENTS and FILES are the three services every product leans on,
        and the two decorators of `utils.py` are how a service talks to EVENTS:
        `handle_service_errors` sends the usage log, `audit_event` sends the
        audit trail. A service that skips them is invisible: nobody can say who
        cancelled that note or how often a screen is used.

        EVENTS itself is the exception, and the only one: it is the service the
        decorators post TO. Auditing the creation of an audit record would
        write an audit record per audit record, without end.
    '''
    if service.name == 'events':
        return True, 'EVENTS no se audita a sí mismo'
    # Rafael, 17-oct-2026: signing in, moving a file or making a calculation
    # changes no business rule; auditing them is like auditing AUTH itself.
    if service.name in EVENTS_EXEMPT:
        return True, f'{service.name.upper()} es base técnica: no reporta a EVENTS'
    if not (service / 'controllers').is_dir():
        return True, 'no controllers/'

    logged, audited = _audited_controllers(service)
    by_verb = _controllers_by_verb(service)
    every = {name for names in by_verb.values() for name in names}

    missing_log = sorted(every - logged)
    writing = {name for verb in WRITING_VERBS for name in by_verb.get(verb, ())}
    writing = {name for name in writing if not name.startswith(QUERY_PREFIXES)}
    missing_audit = sorted(writing - audited)

    problems = []
    if missing_log:
        problems.append(f'sin usage_log: {", ".join(missing_log[:4])}'
                        + (f' … +{len(missing_log) - 4}' if len(missing_log) > 4 else ''))
    if missing_audit:
        problems.append(f'sin audit: {", ".join(missing_audit[:4])}'
                        + (f' … +{len(missing_audit) - 4}' if len(missing_audit) > 4 else ''))
    return not problems, '; '.join(problems) if problems else 'none'
