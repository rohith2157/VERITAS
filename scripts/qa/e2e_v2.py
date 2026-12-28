"""
Veritas v2 end-to-end test.

Needs the engine, the gateway, a web server for the frontend, Chrome, and playwright 1.49.
    python scripts/qa/e2e_v2.py
    python scripts/qa/e2e_v2.py --base http://127.0.0.1:4173 --shots C:/tmp/shots
    python scripts/qa/e2e_v2.py --engine-only          # no gateway: Studio, layout, and failure states
    python scripts/qa/e2e_v2.py --only studio,ledger   # some groups
    python scripts/qa/e2e_v2.py --faculty-code CODE    # the VERITAS_FACULTY_CODE of the gateway: tests real accounts too

Each check prints one PASS or FAIL line. The exit code is 1 when a check fails.
The test adds a classroom and accounts with unique names, so it can run again on the same server.
It erases the submissions that it adds. The classroom and the accounts stay, because the API cannot remove them.
"""

import argparse
import csv
import io
import json
import re
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Error as BrowserError
from playwright.sync_api import expect, sync_playwright

VIEWS = {"analytics": "Overview", "studio": "Studio", "queue": "Classrooms", "ledger": "Hash records"}
TOOLS = ["compare", "matrix", "report", "citations", "code", "style"]
FORMULA_NAME = '=HYPERLINK("http://bad.example","Open")'
# The Vite proxy and the browser cannot tell a stopped service from a refused request.
GATEWAY_DOWN = r"/api/(?!v1/)|/api/system/status|Failed to load resource: the server responded with a status of 50\d"

ESSAY = (
    "Glaciers store most of the fresh water on land, and their retreat changes rivers far from the mountains. "
    "In early summer the melt feeds irrigation canals, but once the ice is thin the same canals run dry by August. "
    "Farmers in the valley answered this by building small ponds that fill in spring and empty slowly. "
    "The ponds do not replace the ice. They buy about six weeks, which is enough for one more harvest of barley. "
    "Local councils now share the water by the hour, and each household keeps a written record of its turn."
)

parser = argparse.ArgumentParser(description="Veritas v2 end-to-end test")
parser.add_argument("--base", default="http://127.0.0.1:5173", help="frontend URL")
parser.add_argument("--engine", default="http://127.0.0.1:8000", help="AI engine URL")
parser.add_argument("--gateway", default="http://127.0.0.1:8080", help="gateway URL")
parser.add_argument("--shots", default=str(Path(tempfile.gettempdir()) / "veritas-e2e"), help="screenshot folder")
parser.add_argument("--only", default="", help="comma-separated group names")
parser.add_argument("--engine-only", action="store_true", help="skip the groups that need the gateway")
parser.add_argument("--faculty-code", default="", help="gateway faculty code, to register a real faculty account")
parser.add_argument("--headed", action="store_true")
args = parser.parse_args()
BASE, ENGINE, GATEWAY = args.base.rstrip("/"), args.engine.rstrip("/"), args.gateway.rstrip("/")
SHOTS = Path(args.shots)
TAG = format(int(time.time()), "x")

results = []


def check(name, ok, detail=""):
    results.append((bool(ok), name))
    note = f"  [{str(detail)[:600]}]" if detail not in ("", None) and not ok else ""
    print(f"{'PASS' if ok else 'FAIL'}  {name}{note}", flush=True)
    return bool(ok)


def info(text):
    print(f"      {text}", flush=True)


# ---------------------------------------------------------------- direct API calls

def call(method, url, body=None, token=None):
    """Returns (status, parsed JSON or text)."""
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:
            status, raw = answer.status, answer.read()
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read()
    text = raw.decode("utf-8", "replace")
    try:
        return status, json.loads(text)
    except ValueError:
        return status, text


def gateway(path, method="GET", body=None, token=None):
    return call(method, GATEWAY + path, body, token)


def demo_session(role):
    status, session = gateway("/api/auth/demo", "POST", {"type": role})
    if status != 200:
        raise RuntimeError(f"Demo sign-in as {role} answered {status}: {session}")
    return session


def register(role, label):
    """Registers a real account with a unique email. Returns its session."""
    status, session = gateway("/api/auth/register", "POST", {
        "name": f"QA {label}", "email": f"qa.{label.lower()}.{TAG}@veritas.example", "password": f"pass-{TAG}-word",
        "role": role, "institution": "QA", "facultyCode": args.faculty_code})
    if status != 200:
        raise RuntimeError(f"Registration as {role} answered {status}: {session}")
    return session


def demo_assignment():
    """Returns (classroom, assignment, submissions) of the seeded classroom, as demo faculty sees them."""
    token = demo_session("faculty")["token"]
    room = next(c for c in gateway("/api/classrooms", token=token)[1] if c.get("joinCode") == "CS-401-DEMO")
    assignment = gateway(f"/api/classrooms/{room['id']}/assignments", token=token)[1][0]
    return room, assignment, submissions_of(assignment["id"], token)


def submissions_of(assignment_id, token):
    status, rows = gateway(f"/api/classrooms/assignments/{assignment_id}/submissions", token=token)
    if status != 200:
        raise RuntimeError(f"The submissions of assignment {assignment_id} answered {status}: {rows}")
    return rows


# ---------------------------------------------------------------- browser helpers

class Watch:
    """Collects console errors, page errors, failed requests, and requests to other hosts."""

    def __init__(self, page):
        self.problems, self.foreign, self.requests = [], [], []
        host = urlparse(BASE).hostname
        local = {host, "127.0.0.1", "localhost", urlparse(ENGINE).hostname, urlparse(GATEWAY).hostname}

        def on_console(message):
            if message.type == "error":
                self.problems.append(f"console: {message.text} {(message.location or {}).get('url', '')}")

        def on_request(request):
            self.requests.append((request.method, request.url))
            parts = urlparse(request.url)
            if parts.scheme.startswith("http") and parts.hostname not in local:
                self.foreign.append(request.url)

        def on_failed(request):
            # The browser cancels a request when the view that asked for it closes.
            if "ERR_ABORTED" not in (request.failure or ""):
                self.problems.append(f"request failed: {request.method} {request.url} {request.failure}")

        def on_response(response):
            if response.status >= 400:
                self.problems.append(f"HTTP {response.status}: {response.request.method} {response.url}")
            elif response.request.resource_type in ("image", "font", "script", "stylesheet", "media") and "text/html" in response.headers.get("content-type", ""):
                # Vite answers a missing file with index.html and 200.
                self.problems.append(f"missing file: {response.url}")

        page.on("console", on_console)
        page.on("pageerror", lambda error: self.problems.append(f"page error: {error}"))
        page.on("request", on_request)
        page.on("requestfailed", on_failed)
        page.on("response", on_response)

    def report(self, name, allow=()):
        allow = list(allow) + ([GATEWAY_DOWN] if args.engine_only else [])
        bad = [p for p in self.problems if not any(re.search(a, p) for a in allow)]
        self.problems.clear()
        check(f"{name}: no console error, page error, or failed request", not bad, " | ".join(dict.fromkeys(bad)))


class Portal:
    """One browser context on the portal, without the WebGL scripts of the landing page."""

    def __init__(self, browser, role=None, session=None, theme="dark", width=1440, height=900):
        self.context = browser.new_context(
            viewport={"width": width, "height": height}, reduced_motion="reduce", accept_downloads=True, locale="en-GB")
        self.context.set_default_timeout(15000)
        for script in ("vendor", "theme"):
            self.context.route(f"**/scripts/{script}.js*", lambda r: r.fulfill(status=200, content_type="text/javascript", body=""))
        storage = {"veritas_theme": theme}
        session = session or (demo_session(role) if role else None)
        self.token = session["token"] if session else None
        if session:
            storage |= {"veritas_auth_token": self.token, "veritas_auth_user": json.dumps(session["user"])}
        # Write one time only. A later reload must keep what the app stored.
        self.context.add_init_script(
            "if (!sessionStorage.getItem('qa')) { sessionStorage.setItem('qa', '1');"
            f"for (const [k, v] of Object.entries({json.dumps(storage)})) localStorage.setItem(k, v); }}")
        self.page = self.context.new_page()
        self.watch = Watch(self.page)

    def __enter__(self):
        return self

    def __exit__(self, kind, error, trace):
        if kind:
            self.shot("error")
        self.context.close()

    def open(self, view):
        self.page.goto(f"{BASE}/#{view}", wait_until="domcontentloaded")
        expect(self.page.locator("main h1:visible")).to_have_text(VIEWS[view], timeout=45000)

    def settled(self):
        """Waits until no view shows a loading state."""
        self.page.wait_for_function(
            "() => ![...document.querySelectorAll('.vx-skeleton, [aria-busy=\"true\"]')].some((n) => n.getClientRects().length)")

    def dialog(self, name=None):
        return self.page.get_by_role("dialog", name=name) if name else self.page.get_by_role("dialog")

    def shot(self, name):
        try:
            self.page.screenshot(path=str(SHOTS / f"{name}.png"))
        except BrowserError as error:
            info(f"No screenshot {name}: {error}")


def percent(text):
    return float(re.search(r"[\d.,]+", text)[0].replace(",", ""))


def pick(page, picker, text):
    """Selects the option that contains the text."""
    box = page.get_by_test_id(picker)
    option = box.locator("option", has_text=text)
    option.first.wait_for(state="attached")
    box.select_option(value=option.first.get_attribute("value"))


def open_submission(portal, name):
    row = portal.page.get_by_test_id("submission-row").filter(has=portal.page.locator(".cr-name", has_text=name))
    row.first.locator(".cr-name").click()
    expect(portal.page.get_by_test_id("submission-detail")).to_be_visible()


CLASSMATES = ("Rohan", "Elena", "David Chen", "Sarah Jenkins")  # The demo student owns the row of Arjun Patel.
FACULTY_BUTTONS = ("classroom-evaluate", "classroom-bulk", "classroom-export", "classroom-add-rule")

FOCUS_IN_DIALOG = "() => Boolean(document.activeElement?.closest('[role=\"dialog\"]'))"

A11Y = r"""() => {
  const seen = (e) => e.getClientRects().length && !e.closest('[inert], [aria-hidden="true"]') && getComputedStyle(e).visibility !== 'hidden';
  const named = (e) => {
    const ids = (e.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean);
    const labels = [...(e.labels || [])].map((l) => l.innerText).join('');
    return [e.getAttribute('aria-label'), ids.map((id) => document.getElementById(id)?.textContent).join(''), labels,
      ['BUTTON', 'A'].includes(e.tagName) ? e.textContent : '', e.title].some((t) => t && t.trim());
  };
  const out = [];
  for (const e of document.querySelectorAll('button, a[href], input:not([type=hidden]), select, textarea, [role=button]')) {
    if (seen(e) && !named(e)) out.push(`no name: ${e.outerHTML.slice(0, 110)}`);
  }
  const heads = [...document.querySelectorAll('h1')].filter(seen);
  if (heads.length !== 1) out.push(`${heads.length} visible h1 elements`);
  for (const e of document.querySelectorAll('img')) if (seen(e) && !e.hasAttribute('alt')) out.push(`img without alt: ${e.src}`);
  const ids = [...document.querySelectorAll('#root [id]')].map((e) => e.id);
  for (const id of new Set(ids.filter((x, i) => ids.indexOf(x) !== i))) out.push(`duplicate id: ${id}`);
  if (!document.documentElement.lang) out.push('no lang');
  return out;
}"""

LAYOUT = r"""(touch) => {
  const shell = document.querySelector('#veritas-portal-shell');
  const width = document.documentElement.clientWidth;
  const label = (e) => `${e.tagName.toLowerCase()}.${String(e.className?.baseVal ?? e.className).split(' ').join('.')} "${(e.getAttribute('aria-label') || e.textContent || '').trim().slice(0, 30)}"`;
  const seen = (e) => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden';
  const wide = [];
  if (document.scrollingElement.scrollWidth > width + 1) wide.push(`page is ${document.scrollingElement.scrollWidth} wide`);
  if (shell.scrollWidth > shell.clientWidth + 1) wide.push(`shell is ${shell.scrollWidth} wide in ${shell.clientWidth}`);
  const contained = (e) => {
    for (let p = e.parentElement; p && p !== shell; p = p.parentElement) if (getComputedStyle(p).overflowX !== 'visible') return true;
    return false;
  };
  for (const e of shell.querySelectorAll('*')) {
    if (seen(e) && e.getBoundingClientRect().right > width + 1 && !contained(e)) wide.push(`${label(e)} ends at ${Math.round(e.getBoundingClientRect().right)}`);
  }

  const small = [];
  if (touch) {
    for (const control of shell.querySelectorAll('button, select, input:not([type=checkbox]):not([type=radio]):not([type=range]), nav a')) {
      // A person touches the label of a file input, not the hidden input.
      const e = control.type === 'file' ? control.labels[0] || control : control;
      // A link inside a sentence has no size limit.
      if (seen(e) && !e.matches('.vx-link') && e.getBoundingClientRect().height < 39.5) small.push(`${label(e)} ${Math.round(e.getBoundingClientRect().height)} px`);
    }
  }

  // Text contrast. Skips disabled controls and text on a gradient.
  const canvas = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
  const rgba = (css) => {
    canvas.clearRect(0, 0, 1, 1); canvas.fillStyle = css; canvas.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = canvas.getImageData(0, 0, 1, 1).data;
    return [r, g, b, a / 255];
  };
  const over = (top, under) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
  const light = (c) => {
    const [r, g, b] = c.map((v) => { const s = v / 255; return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const faint = new Map();
  const words = document.createTreeWalker(shell, NodeFilter.SHOW_TEXT);
  while (words.nextNode()) {
    const e = words.currentNode.parentElement;
    if (!words.currentNode.data.trim() || !seen(e) || e.closest(':disabled, svg, [aria-hidden="true"], option')) continue;
    const layers = [];
    let flat = true;
    for (let p = e; p; p = p.parentElement) {
      const style = getComputedStyle(p);
      if (style.backgroundImage !== 'none') { flat = false; break; }
      const color = rgba(style.backgroundColor);
      if (color[3] > 0) layers.push(color);
      if (color[3] > 0.99) break;
    }
    if (!flat || !layers.length) continue;
    const back = layers.reverse().reduce((under, top) => over(top, under), [0, 0, 0, 1]);
    const front = over(rgba(getComputedStyle(e).color), back);
    const [hi, lo] = [light(front), light(back)].sort((a, b) => b - a);
    const ratio = (hi + 0.05) / (lo + 0.05);
    const style = getComputedStyle(e);
    const size = parseFloat(style.fontSize);
    const need = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700) ? 3 : 4.5;
    if (ratio < need) faint.set(`${e.tagName}.${e.className}`, `${label(e)} ${ratio.toFixed(1)}:1`);
  }
  return { wide: wide.slice(0, 6), small: [...new Set(small)].slice(0, 6), faint: [...faint.values()].slice(0, 6) };
}"""


# ---------------------------------------------------------------- groups

def group_auth(browser):
    """Sign in, wrong password, sign out."""
    with Portal(browser) as p:
        page = p.page
        p.open("analytics")
        page.locator("#btn-portal-signin").click()
        dialog = p.dialog("Sign in to Veritas")
        expect(dialog).to_be_visible()
        check("auth: the dialog takes the focus", page.evaluate(FOCUS_IN_DIALOG))
        for _ in range(12):
            page.keyboard.press("Tab")
        check("auth: Tab keeps the focus inside the dialog", page.evaluate(FOCUS_IN_DIALOG))
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        check("auth: Escape closes the dialog and returns the focus",
              page.evaluate("() => document.activeElement?.id") == "btn-portal-signin")

        page.locator("#btn-portal-signin").click()
        dialog.locator(".auth-demo").get_by_role("button", name="Faculty").click()
        account = page.locator("#btn-portal-user-profile")
        expect(account).to_be_visible()
        check("auth: demo faculty signs in through the dialog", "Faculty" in account.get_attribute("aria-label"))
        token = page.evaluate("() => localStorage.getItem('veritas_auth_token')")
        check("auth: the gateway accepts the stored token", gateway("/api/auth/me", token=token)[0] == 200)
        page.reload(wait_until="domcontentloaded")
        expect(account).to_be_visible()
        check("auth: the session survives a reload", True)
        account.click()
        page.get_by_role("button", name="Sign out").click()
        expect(page.locator("#btn-portal-signin")).to_be_visible()
        check("auth: sign out removes the token", page.evaluate("() => localStorage.getItem('veritas_auth_token')") is None)
        page.wait_for_function("() => performance.getEntriesByType('resource').some((r) => r.name.endsWith('/api/auth/logout') && r.responseEnd)")
        check("auth: the old token stops working on the server", gateway("/api/auth/me", token=token)[0] == 401)

        email, password = f"qa.{TAG}@veritas.example", f"right-{TAG}-password"
        status, _ = gateway("/api/auth/register", "POST", {"name": "QA Student", "email": email, "password": password, "role": "STUDENT", "institution": "QA"})
        check("auth: a student can register", status == 200, status)
        check("auth: the same email again gives 409", gateway("/api/auth/register", "POST", {
            "name": "QA", "email": email.upper(), "password": password, "role": "STUDENT", "institution": "QA"})[0] == 409)
        check("auth: faculty registration without the code gives 400 or 403", gateway("/api/auth/register", "POST", {
            "name": "QA", "email": f"f.{email}", "password": password, "role": "FACULTY", "institution": "QA"})[0] in (400, 403))
        p.watch.report("auth")

        page.locator("#btn-portal-signin").click()
        dialog.locator("input[name=email]").fill(email)
        dialog.locator("input[name=password]").fill("wrong-password")
        dialog.locator("form").get_by_role("button", name="Sign in").click()
        expect(dialog.get_by_role("alert")).to_contain_text("not correct")
        check("auth: a wrong password fails and stores no token", page.evaluate("() => localStorage.getItem('veritas_auth_token')") is None)
        p.shot("auth-wrong-password")
        dialog.locator("input[name=password]").fill(password)
        dialog.locator("form").get_by_role("button", name="Sign in").click()
        expect(account).to_be_visible()
        check("auth: the right password then works", "Student" in account.get_attribute("aria-label"))
        p.watch.report("auth, wrong password", [r"auth/login", r"status of 401"])


def group_api(browser):
    """The gateway enforces the roles and keeps student data private, not only the UI."""
    room, assignment, submissions = demo_assignment()
    faculty = demo_session("faculty")["token"]
    student = demo_session("student")["token"]
    aid = assignment["id"]
    # The demo student owns the seeded row of Arjun Patel, so take the row of another person.
    owned = {s["id"] for s in submissions_of(aid, student)}
    first = next(s for s in submissions if not s["erased"] and s["id"] not in owned)
    sid = first["id"]
    base = f"/api/classrooms/assignments/{aid}"
    writes = [
        ("POST", "/api/classrooms", {"name": "x", "subject": "x", "teacherName": "x"}),
        ("POST", f"/api/classrooms/{room['id']}/assignments", {"title": "x"}),
        ("POST", f"{base}/rubrics", {"minSimilarity": 1, "maxSimilarity": 2}),
        ("POST", f"{base}/evaluate", {}),
        ("GET", f"{base}/export.csv", None),
        ("POST", f"/api/submissions/{sid}/reviews", {"decision": "CONFIRMED", "note": "x"}),
        ("POST", f"/api/submissions/{sid}/erase", {"reason": "x"}),
    ]
    one = f"/api/classrooms/submissions/{sid}"
    private = [f"/api/submissions/{sid}/reviews", f"{one}/verify", f"{one}/ledger", f"{one}/merkle", f"{base}/submissions/{sid}/certificate"]
    lists = [f"{base}/submissions", "/api/classrooms/ledger/blocks", "/api/graph/nodes", "/api/graph/collusion-chains"]
    reads = [("GET", path, None) for path in private + lists]
    for label, calls, token, want in (
        ("protected call without a token", writes + reads, None, 401), ("protected call with a false token", writes + reads, "not-a-token", 401),
        ("faculty call as a student", writes, student, 403), ("read of another student's row", [("GET", p, None) for p in private], student, 404),
    ):
        got = {f"{m} {path}": gateway(path, m, body, token)[0] for m, path, body in calls}
        check(f"api: each {label} gives {want}", set(got.values()) == {want}, {k: v for k, v in got.items() if v != want})
    after = submissions_of(aid, faculty)
    check("api: the refused calls changed nothing",
          len(after) == len(submissions) and next(s for s in after if s["id"] == sid)["reviewDecision"] == first["reviewDecision"])

    def values(rows):
        return {v for s in rows if not s["erased"] for v in (s["studentName"], s["studentEmail"], (s["rawText"] or "")[:60]) if v}
    own_values = values(submissions_of(aid, student))
    seeded = [s for s in after if s["studentName"] == "Arjun Patel"]
    check("api: the demo student reads the seeded row that it owns",
          "Arjun Patel" in own_values and gateway(f"/api/classrooms/submissions/{seeded[0]['id']}/verify", token=student)[0] == 200, own_values)
    secrets = values(after)
    public = lists + private + ["/api/classrooms", f"/api/classrooms/{room['id']}", f"/api/classrooms/{room['id']}/assignments", base,
                                "/api/analytics/overview", "/api/system/status", "/api/studio/health", "/api/studio/system-metrics"]

    def leaks(token, known=frozenset()):
        found = {}
        for path in public:
            text = json.dumps(gateway(path, token=token)[1], ensure_ascii=False)
            hits = [v for v in secrets - known if json.dumps(v, ensure_ascii=False)[1:-1] in text]
            if hits:
                found[path] = hits[:2]
        return found
    check("privacy: no answer to a visitor holds a student name, email, or text", not leaks(None), leaks(None))
    check("privacy: no answer to a student holds another student's data", not leaks(student, own_values), leaks(student, own_values))
    check("privacy: the closest matches are empty for a visitor and a student",
          all(gateway("/api/analytics/overview", token=t)[1]["topPairs"] == [] for t in (None, student)))

    status, body = gateway(f"{base}/submit", "POST", {"studentName": "x", "rawText": "   "}, student)
    check("api: an empty submission gives 400 with a detail", status == 400 and body.get("detail"), (status, body))
    before = len(submissions_of(aid, faculty))
    status, _ = gateway(f"{base}/submit", "POST", {"studentName": "x", "rawText": ESSAY}, "not-a-token")
    check("api: a submission with a false token gives 401 and adds no row", status == 401 and len(submissions_of(aid, faculty)) == before, status)
    status, body = call("GET", f"{ENGINE}/health")
    check("api: the engine reports its real embedding mode", status == 200 and body.get("embedding_mode") in ("subword_hashing", "sentence_transformers"), body)

    if not args.faculty_code:
        info("No --faculty-code, so the separation of demo and real data is not checked.")
        return
    teacher, learner, other = register("FACULTY", "Teacher")["token"], register("STUDENT", "Learner")["token"], register("STUDENT", "Other")["token"]
    real = gateway("/api/classrooms", "POST", {"name": f"QA private {TAG}", "subject": "x"}, teacher)[1]
    task = gateway(f"/api/classrooms/{real['id']}/assignments", "POST", {"title": "x", "dueDate": "2030-01-31"}, teacher)[1]["id"]
    path = f"/api/classrooms/assignments/{task}"
    mine = gateway(f"{path}/submit", "POST", {"studentName": "QA Learner", "studentEmail": "same@veritas.example", "rawText": ESSAY}, learner)[1]["id"]
    # The same email on another account must not give access.
    gateway(f"{path}/submit", "POST", {"studentName": "QA Other", "studentEmail": "same@veritas.example", "rawText": ESSAY}, other)
    check("privacy: a student reads only the own row", [s["id"] for s in submissions_of(task, learner)] == [mine])
    check("privacy: the same email does not open the row", gateway(f"/api/classrooms/submissions/{mine}/merkle", token=other)[0] == 404)
    status, rows = gateway(f"{path}/submissions", token=faculty)
    check("privacy: demo faculty cannot read real submissions", status in (403, 404) or rows == [], (status, str(rows)[:200]))
    demo_writes = {
        "evaluate": (f"{path}/evaluate", {}, faculty), "rubric": (f"{path}/rubrics", {"minSimilarity": 1, "maxSimilarity": 2}, faculty),
        "submit as faculty": (f"{path}/submit", {"studentName": "x", "rawText": ESSAY}, faculty),
        "submit as student": (f"{path}/submit", {"studentName": "x", "rawText": ESSAY}, student),
        "assignment": (f"/api/classrooms/{real['id']}/assignments", {"title": "x"}, faculty),
    }
    got = {name: gateway(url, "POST", body, token)[0] for name, (url, body, token) in demo_writes.items()}
    check("privacy: a demo account that writes to a real classroom gets 403", set(got.values()) == {403}, got)
    # A demo account cannot read the row, so the gateway may hide it with 404.
    got = {name: gateway(f"/api/submissions/{mine}/{name}", "POST", body, faculty)[0]
           for name, body in (("reviews", {"decision": "CONFIRMED", "note": "x"}), ("erase", {"reason": "x"}))}
    check("privacy: demo faculty cannot review or erase a real submission", set(got.values()) <= {403, 404}, got)
    check("privacy: those calls changed nothing", len(submissions_of(task, teacher)) == 2 and not any(s["erased"] for s in submissions_of(task, teacher)))
    for row in submissions_of(task, teacher):
        gateway(f"/api/submissions/{row['id']}/erase", "POST", {"reason": "End-to-end test"}, teacher)


def group_visitor(browser):
    """What a person sees without an account."""
    with Portal(browser) as p:
        page = p.page
        p.open("analytics")
        p.settled()
        if gateway("/api/analytics/overview")[1]["totals"]["evaluated"]:
            expect(page.get_by_text("Sign in as faculty to see the closest matches")).to_be_visible()
            check("visitor: the overview asks for a sign-in and shows no pair", page.locator(".vz-pairs").count() == 0)
        p.open("ledger")
        expect(page.get_by_text("Sign in to see records")).to_be_visible()
        check("visitor: the ledger asks for a sign-in", page.get_by_test_id("ledger-row").count() == 0)
        p.open("queue")
        expect(page.get_by_text("Sign in to see submissions")).to_be_visible()
        check("visitor: the classroom asks for a sign-in", page.get_by_test_id("submission-row").count() == 0)
        check("visitor: adding a submission stays possible", page.get_by_test_id("classroom-add").is_enabled())
        check("visitor: the faculty actions are off", all(page.get_by_test_id(t).is_disabled() for t in FACULTY_BUTTONS))
        p.shot("visitor-classroom")
        p.watch.report("visitor")


def tiles(page):
    return page.evaluate("() => Object.fromEntries([...document.querySelectorAll('.vx-stat')].map((n) => [n.querySelector('.vx-stat-label').textContent, n.querySelector('strong').textContent]))")


def overview_matches(portal, moment):
    portal.open("analytics")
    portal.settled()
    data = gateway("/api/analytics/overview", token=portal.token)[1]
    shown, totals = tiles(portal.page), data["totals"]
    mean = "None yet" if data["meanSimilarity"] is None else f"{data['meanSimilarity']:.1f}%"
    want = {"Submissions": str(totals["submissions"]), "Awaiting review": str(totals["awaitingReview"]), "Flagged": str(totals["flagged"])}
    check(f"overview {moment}: the tiles equal the API totals",
          all(shown.get(k) == v for k, v in want.items()) and abs(percent(shown["Mean similarity"]) - data["meanSimilarity"]) < 0.11
          if data["meanSimilarity"] is not None else shown.get("Mean similarity") == mean, (shown, want, mean))
    check(f"overview {moment}: the histogram adds up", sum(b["count"] for b in data["histogram"]) == totals["evaluated"], data["histogram"])
    portal.shot(f"overview-{moment}")
    return data


def group_classroom(browser):
    """The main faculty workflow on the seeded assignment, then on an assignment of its own."""
    with Portal(browser, role="faculty") as p:
        page = p.page
        before = overview_matches(p, "before")
        if before["totals"]["evaluated"] == 0:
            expect(page.get_by_text("Nothing is evaluated yet")).to_be_visible()
            check("overview before: it states that nothing is evaluated", True)
        else:
            info("This server was evaluated before, so the empty overview is not checked.")

        _, assignment, submissions = demo_assignment()
        p.open("queue")
        pick(page, "classroom-picker", "CS 401")
        pick(page, "assignment-picker", assignment["title"])
        rows = page.get_by_test_id("submission-row")
        expect(rows).to_have_count(len(submissions))
        check("classroom: each seeded row has a Demo label", rows.get_by_text("Demo", exact=True).count() == sum(s["demo"] for s in submissions))
        with page.expect_response(re.compile(r"/evaluate$"), timeout=180000) as answer:
            page.get_by_test_id("classroom-evaluate").click()
        result = answer.value.json()
        check("evaluate: the real engine answered, not the fallback",
              result.get("degraded") is False and "degraded" not in result.get("cohort_matrix_analysis", {}), result.get("degradedReason"))
        check("evaluate: no submission was skipped", result["skipped"] == [], result["skipped"])
        expect(page.get_by_text(re.compile(r"\d+ submissions evaluated"))).to_be_visible()

        stored = {s["studentName"]: s for s in submissions_of(assignment["id"], p.token) if not s["erased"]}
        arjun, rohan = stored["Arjun Patel"], stored["Rohan Gupta"]
        check("evaluate: Arjun and Rohan score high and point to each other",
              min(arjun["similarityScore"], rohan["similarityScore"]) >= 60 and arjun["topMatchName"] == "Rohan Gupta" and rohan["topMatchName"] == "Arjun Patel",
              [(s["studentName"], s["similarityScore"], s["topMatchName"]) for s in stored.values()])
        others = [s["similarityScore"] for n, s in stored.items() if n not in ("Arjun Patel", "Rohan Gupta") and s["similarityScore"] is not None]
        check("evaluate: the unrelated seeded files score below 25%", all(v < 25 for v in others), others)
        direct = call("POST", f"{ENGINE}/api/v1/compare/one-to-one", {"text_a": arjun["rawText"], "text_b": rohan["rawText"]})[1]
        check("evaluate: a direct engine call gives the stored score of Arjun", abs(direct["containment_a_in_b"] - arjun["similarityScore"]) < 0.6,
              (direct["containment_a_in_b"], arjun["similarityScore"]))
        row = rows.filter(has=page.locator(".cr-name", has_text="Arjun Patel"))
        expect(row.locator(".cr-score strong")).to_have_text(re.compile(rf"^{arjun['similarityScore']:.1f}".replace(".0", r"(\.0)?") + "%$"))
        check("classroom: the row shows the stored score", True)
        p.shot("classroom-evaluated")

        review_and_report(p, arjun, assignment)
        compare_in_studio(p, arjun, rohan)
        overview_after = overview_matches(p, "after")
        check("overview after: the closest matches show Arjun and Rohan",
              any({t["studentName"], t["matchName"]} == {"Arjun Patel", "Rohan Gupta"} for t in overview_after["topPairs"]) and page.locator(".vz-pairs").get_by_text("Arjun Patel").count() > 0,
              overview_after["topPairs"])
        p.watch.report("classroom")
    session = register("FACULTY", "Faculty") if args.faculty_code else demo_session("faculty")
    with Portal(browser, session=session) as p:
        own_assignment(p)
        p.watch.report("classroom, own assignment")


def review_and_report(p, sub, assignment):
    page = p.page

    def stored():
        return next(s for s in submissions_of(assignment["id"], p.token) if s["id"] == sub["id"])

    def marks():
        return stored()["finalMarks"]
    # The evaluation keeps an earlier decision, so confirm first to know the rubric result.
    decide = lambda decision: gateway(f"/api/submissions/{sub['id']}/reviews", "POST", {"decision": decision, "note": "End-to-end test"}, p.token)
    decide("CONFIRMED")
    graded, flagged = marks(), stored()["status"]
    decide("DISMISSED")
    now = stored()
    check("review: a dismissal gives full marks back and removes the deduction",
          graded < assignment["maxMarks"] == now["finalMarks"] and now["rubricDeductions"] == 0, (graded, now["finalMarks"], now["rubricDeductions"]))
    check("review: a dismissal keeps the status", flagged == now["status"] == "FLAGGED_FOR_REVIEW", (flagged, now["status"]))
    decide("NEEDS_INFO")
    check("review: a request for information restores the rubric result", marks() == graded, (marks(), graded))
    decide("DISMISSED")
    open_submission(p, sub["studentName"])
    detail = p.dialog(sub["studentName"])
    check("review: the dialog takes the focus", page.evaluate(FOCUS_IN_DIALOG))
    expect(detail.get_by_text("The record matches its seal")).to_be_visible()
    form = page.get_by_test_id("review-form")
    form.get_by_label("Confirm the finding").check()
    form.get_by_role("button", name="Save decision").click()
    expect(form.get_by_role("alert")).to_contain_text("Write a note")
    check("review: a confirmation needs a note", not any(r["note"] == f"Note {TAG}" for r in gateway(f"/api/submissions/{sub['id']}/reviews", token=p.token)[1]))
    form.locator("textarea").fill(f"Note {TAG}")
    form.get_by_role("button", name="Save decision").click()
    entry = detail.locator(".cr-history li").first
    expect(entry).to_contain_text(f"Note {TAG}")
    check("review: the history shows the decision, the note, and the reviewer",
          "Finding confirmed" in entry.inner_text() and "Demo Faculty" in entry.inner_text(), entry.inner_text())
    check("review: a later confirmation brings the rubric result back", marks() == graded, (marks(), graded))
    p.shot("submission-detail")

    # A command palette above a dialog is the upper layer.
    page.keyboard.press("Control+k")
    expect(page.locator(".palette")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".palette")).to_be_hidden()
    check("layers: Escape closes only the palette above a dialog", detail.is_visible())

    page.get_by_test_id("submission-certificate").click()
    report = page.get_by_test_id("certificate")
    expect(report).to_be_visible()
    text = report.inner_text()
    check("report: it shows the stored score, the decision, and the seal",
          f"{sub['similarityScore']:.1f}%" in text and "Finding confirmed" in text and "Matches its seal" in text, text[:300])
    check("report: it says that it is not a finding", "not a finding of misconduct" in text)
    p.shot("integrity-report")
    page.keyboard.press("Escape")
    expect(report).to_be_hidden()
    expect(detail).to_be_visible()
    check("layers: Escape closes the report and keeps the submission open", True)
    check("layers: the focus goes back into the submission dialog", page.evaluate(FOCUS_IN_DIALOG))
    page.keyboard.press("Escape")
    expect(detail).to_be_hidden()
    check("layers: the focus goes back to the row", page.evaluate("() => Boolean(document.activeElement?.closest('[data-testid=submission-row]'))"),
          page.evaluate("() => document.activeElement?.outerHTML.slice(0, 120)"))
    open_submission(p, sub["studentName"])


def compare_in_studio(p, a, b):
    page = p.page
    page.get_by_test_id("submission-compare").click()
    expect(page.locator("main h1:visible")).to_have_text("Studio")
    expect(page.get_by_test_id("input-compare-a")).to_have_value(a["rawText"])
    check("compare in studio: document A is the submission", True)
    check("compare in studio: document B is the closest classmate", page.get_by_test_id("input-compare-b").input_value() == b["rawText"])
    page.get_by_test_id("run-compare").click()
    score = page.get_by_test_id("compare-score")
    expect(score).to_be_visible()
    check("compare in studio: the score agrees with the evaluation", abs(percent(score.inner_text()) - max(a["similarityScore"], b["similarityScore"])) < 0.6,
          (score.inner_text(), a["similarityScore"]))


def own_assignment(p):
    page = p.page
    p.open("queue")
    page.get_by_role("button", name="New classroom").click()
    room = p.dialog("New classroom")
    room.locator("input[name=name]").fill(f"QA {TAG}")
    room.locator("input[name=subject]").fill("Test data")
    room.get_by_role("button", name="Create classroom").click()
    expect(page.get_by_text("This classroom has no assignments")).to_be_visible()
    page.get_by_role("button", name="New assignment").click()
    task = p.dialog("New assignment")
    task.locator("input[name=title]").fill(f"QA essay {TAG}")
    task.locator("input[name=dueDate]").fill("2030-01-31")
    task.get_by_role("button", name="Create assignment").click()
    expect(page.get_by_text("No submissions yet")).to_be_visible()
    check("classroom: faculty can create a classroom and an assignment", page.locator(".cr-pickers option", has_text=f"QA {TAG}").count() == 1)
    aid = int(page.get_by_test_id("assignment-picker").input_value())

    page.get_by_test_id("classroom-add").click()
    add = p.dialog("Add submission")
    add.locator("input[name=studentName]").fill(FORMULA_NAME)
    add.locator("input[type=file]").set_input_files({"name": "essay.txt", "mimeType": "text/plain", "buffer": ESSAY.encode()})
    expect(add.locator("textarea")).to_have_value(ESSAY)
    add.get_by_role("button", name="Add submission").click()
    rows = page.get_by_test_id("submission-row")
    expect(rows).to_have_count(1)
    check("add submission: the row has no score", "Not evaluated" in rows.first.inner_text() and "%" not in rows.first.inner_text(), rows.first.inner_text())

    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("asha_rao_essay.txt", ESSAY.replace("barley", "wheat"))
        z.writestr("setup.exe", b"MZ\x00\x01")
        z.writestr("__MACOSX/._asha_rao_essay.txt", b"\x00\x05\x16\x07")
    page.get_by_test_id("classroom-bulk").click()
    upload = p.dialog("Upload a ZIP file")
    if not args.faculty_code:
        check("bulk ZIP: the dialog says that visitors share the demo account", upload.get_by_text("This demo account is shared").is_visible())
    upload.locator("input[type=file]").set_input_files({"name": "class.zip", "mimeType": "application/zip", "buffer": packed.getvalue()})
    upload.get_by_role("button", name="Upload", exact=True).click()
    done = p.dialog("Upload result")
    expect(done).to_be_visible()
    text = done.inner_text()
    check("bulk ZIP: one file added, one skipped with a reason, and __MACOSX left out",
          "1 submission added" in text and "1 file skipped" in text and "Asha Rao" in text and "not supported" in text and "MACOSX" not in text and "._" not in text, text)
    p.shot("bulk-result")
    done.get_by_role("button", name="Done").click()
    expect(rows).to_have_count(2)

    with page.expect_response(re.compile(r"/evaluate$"), timeout=180000) as answer:
        page.get_by_test_id("classroom-evaluate").click()
    check("own assignment: evaluated by the real engine", answer.value.json().get("degraded") is False)
    expect(rows.locator(".cr-score")).to_have_count(2)

    with page.expect_download() as saved:
        page.get_by_test_id("classroom-export").click()
    table = list(csv.reader(io.StringIO(Path(saved.value.path()).read_text(encoding="utf-8-sig"), newline="")))
    cells = [c for row in table[1:] for c in row]
    check("CSV: two rows, and each row has every column", len(table) == 3 and len({len(r) for r in table}) == 1, table[:1])
    live = [c for c in cells if c[:1] in ("=", "+", "-", "@", "\t", "\r")]
    check("CSV: a name that starts with = cannot run as a formula", not live and any(c == "'" + FORMULA_NAME for c in cells), live or cells[:6])

    own = {s["studentName"]: s["id"] for s in submissions_of(aid, p.token)}
    asha = own["Asha Rao"]
    open_submission(p, "Asha Rao")
    p.dialog("Asha Rao").get_by_role("button", name="Erase record").click()
    erase = p.dialog(re.compile("^Erase the record"))
    button = erase.get_by_role("button", name="Erase permanently")
    erase.get_by_label("Reason").fill("End-to-end test")
    page.get_by_test_id("erase-confirm").fill("erase")
    check("erase: the button waits for the exact word", button.is_disabled())
    page.get_by_test_id("erase-confirm").fill("ERASE")
    button.click()
    receipt = p.dialog("Record erased")
    expect(receipt).to_be_visible()
    p.shot("erase-receipt")
    after = submissions_of(aid, p.token)
    gone = next(s for s in after if s["id"] == asha)
    check("erase: the server removed the text, the name, the email, and the filename",
          gone["erased"] and not gone["rawText"] and not gone["studentEmail"] and "asha" not in json.dumps(after).lower(), gone)
    check("erase: the tombstone verifies", gateway(f"/api/classrooms/submissions/{asha}/verify", token=p.token)[1]["integrityStatus"] == "ERASED")
    receipt.get_by_role("button", name="Done").click()
    page.keyboard.press("Escape")
    # The cookie notice of the landing page also has the dialog role. It stays inert behind the portal.
    expect(page.locator(".vx-modal")).to_have_count(0)
    expect(rows.filter(has_text="Erased record")).to_have_count(1)
    check("erase: the list shows an erased record without a score", "%" not in rows.filter(has_text="Erased record").inner_text())
    # Clean up the last text of this run.
    gateway(f"/api/submissions/{own[FORMULA_NAME]}/erase", "POST", {"reason": "End-to-end test"}, p.token)


def group_student(browser):
    """A student sees only the own work. The faculty actions are off."""
    name = f"QA Student {TAG}"
    with Portal(browser, role="student") as p:
        page = p.page
        p.open("queue")
        pick(page, "classroom-picker", "CS 401")
        expect(page.get_by_test_id("classroom-add")).to_be_enabled()
        page.get_by_test_id("classroom-add").click()
        add = p.dialog("Add submission")
        expect(add).to_be_visible()
        check("student: the dialog takes the focus", page.evaluate(FOCUS_IN_DIALOG))
        check("student: the dialog says that visitors share the demo account", add.get_by_text("This demo account is shared").is_visible())
        p.shot("student-add")
        page.keyboard.press("Escape")
        expect(add).to_be_hidden()
        check("student: Escape closes the dialog and returns the focus", page.evaluate("() => document.activeElement?.dataset.testid") == "classroom-add")
        page.get_by_test_id("classroom-add").click()
        add.locator("input[name=studentName]").fill(name)
        add.locator("textarea").fill(ESSAY)
        add.get_by_role("button", name="Add submission").click()
        rows = page.get_by_test_id("submission-row")
        expect(rows.filter(has_text=name)).to_have_count(1)
        text = page.locator("#portal-main").inner_text()
        check("student: the list holds the own work and no classmate", not any(n in text for n in CLASSMATES), text[:300])
        arjun = next(s for s in submissions_of(int(page.get_by_test_id("assignment-picker").input_value()), p.token) if s["studentName"] == "Arjun Patel")
        if arjun["similarityScore"]:
            open_submission(p, "Arjun Patel")
            detail = p.dialog("Arjun Patel")
            expect(detail.get_by_text("Not visible to your account").first).to_be_visible()
            check("student: the own record hides the classmate that it matches", not any(n in detail.inner_text() for n in CLASSMATES))
            p.shot("student-hidden-match")
            rohan = next(s["rawText"] for s in demo_assignment()[2] if s["studentName"] == "Rohan Gupta")
            page.get_by_test_id("submission-compare").click()
            expect(page.get_by_test_id("input-compare-a")).to_have_value(arjun["rawText"])
            p.settled()
            check("student: Compare in studio does not load the text of the classmate",
                  page.get_by_test_id("input-compare-b").input_value() != rohan and not any(n in page.locator("#portal-main").inner_text() for n in CLASSMATES))
            p.shot("student-compare")
            p.open("queue")
            pick(page, "classroom-picker", "CS 401")
            expect(rows.filter(has_text=name)).to_have_count(1)
        else:
            info("Nothing is evaluated on this server, so the hidden match is not checked.")
        state = {t: page.get_by_test_id(t).is_disabled() for t in FACULTY_BUTTONS}
        state["new classroom"] = page.get_by_role("button", name="New classroom").is_disabled()
        state["new assignment"] = page.get_by_role("button", name="New assignment").is_disabled()
        check("student: the faculty actions are off", all(state.values()), state)
        check("student: a message explains why", "not a faculty account" in text)
        open_submission(p, name)
        dialog = p.dialog(name)
        check("student: erase is off", dialog.get_by_role("button", name="Erase record").is_disabled())
        save = dialog.get_by_role("button", name="Save decision")
        check("student: a review cannot be saved", save.count() == 0 or save.is_disabled())
        p.shot("student")
        page.keyboard.press("Escape")
        p.open("ledger")
        expect(page.get_by_test_id("ledger-row").first).to_be_visible()
        check("student: the ledger lists no classmate", not any(n in page.locator("#portal-main").inner_text() for n in CLASSMATES))
        p.watch.report("student")
    faculty = demo_session("faculty")["token"]
    for row in demo_assignment()[2]:
        if row["studentName"] == name:
            check("student: faculty can erase the test row", gateway(f"/api/submissions/{row['id']}/erase", "POST", {"reason": "End-to-end test"}, faculty)[0] == 200)


def group_studio(browser):
    """Each tool runs its own example through the real engine."""
    with Portal(browser) as p:
        page = p.page
        p.open("studio")
        for tool in TOOLS:
            page.locator(f'[data-vx-tab="{tool}"]').click()
            panel = page.locator(".vs-tool:visible")
            run = page.get_by_test_id(f"run-{tool}")
            expect(run).to_be_visible()
            check(f"studio {tool}: it cannot run without input", run.is_disabled())
            panel.get_by_role("button", name="Load example").click()
            with page.expect_response(lambda r: "/api/v1/" in r.url and r.request.method == "POST") as answer:
                run.click()
            result = page.get_by_test_id(f"result-{tool}")
            expect(result).to_be_visible()
            text, data = result.inner_text(), answer.value.json()
            check(f"studio {tool}: the result has no missing or broken value", not re.search(r"Unavailable|undefined|NaN|\[object", text),
                  re.findall(r".{0,60}(?:Unavailable|undefined|NaN|\[object).{0,30}", text)[:3])
            STUDIO_CHECKS[tool](p, result, data)
            p.shot(f"studio-{tool}")
        page.locator('[data-vx-tab="compare"]').click()
        expect(page.get_by_test_id("result-compare")).to_be_visible()
        check("studio: a tab change keeps the result", True)
        page.get_by_test_id("input-compare-a").press("End")
        page.get_by_test_id("input-compare-a").type(" changed")
        expect(page.get_by_text("The input changed after this result")).to_be_visible()
        check("studio: a changed input marks the result as old", True)
        for view in ("queue", "studio"):
            page.locator(f"#tab-btn-{view}").click()
            expect(page.locator("main h1:visible")).to_have_text(VIEWS[view])
        check("studio: the text and the result survive a visit to Classroom",
              page.get_by_test_id("input-compare-a").input_value().endswith(" changed") and page.get_by_test_id("result-compare").is_visible())
        with page.expect_download() as saved:
            page.get_by_test_id("result-compare").get_by_role("button", name="Export JSON").click()
        exported = json.loads(Path(saved.value.path()).read_text(encoding="utf-8"))
        check("studio: the JSON export holds the result", exported.get("tool") == "compare" and "similarity_score" in exported.get("result", {}), list(exported))
        p.watch.report("studio")


def studio_compare(p, result, data):
    page = p.page
    check("studio compare: the score on screen equals the answer", abs(percent(page.get_by_test_id("compare-score").inner_text()) - data["similarity_score"]) < 0.06)
    total = len(data["matched_segments"])
    check("studio compare: the example has matched passages", total > 0 and result.locator(".vs-passages li").count() == total, total)
    result.get_by_role("button", name="Next passage").click()
    expect(result.get_by_text(f"Passage 1 of {total}")).to_be_visible()
    marked = page.evaluate("() => [...document.querySelectorAll('.vs-reader .vs-pane')].map((pane) => { const m = pane.querySelector('.is-current'); if (!m) return null;"
                           "const [a, b] = [m.getBoundingClientRect(), pane.getBoundingClientRect()]; return a.top >= b.top - 2 && a.top < b.bottom; })")
    check("studio compare: both panes show the selected passage", marked == [True, True], marked)
    result.get_by_role("button", name="Previous passage").click()
    expect(result.get_by_text(f"Passage {total} of {total}")).to_be_visible()
    page.keyboard.press("n")
    expect(result.get_by_text(f"Passage 1 of {total}")).to_be_visible()
    check("studio compare: the passage buttons and the N key move and wrap", True)


def studio_matrix(p, result, data):
    size = len(data["similarity_matrix"])
    check("studio matrix: one cell for each ordered pair", size > 2 and result.locator(".vs-heat td button").count() == size * (size - 1), size)
    check("studio matrix: the example has a linked group", result.locator(".vs-groups li").count() > 0)
    p.shot("studio-matrix-result")
    result.get_by_role("button", name="Read pair").first.click()
    expect(p.page.get_by_test_id("result-compare")).to_be_visible()
    expect(p.page.get_by_test_id("compare-score")).to_be_visible()
    check("studio matrix: a pair opens in Compare and runs", p.page.locator('[data-vx-tab="compare"]').get_attribute("aria-selected") == "true")
    p.page.locator('[data-vx-tab="matrix"]').click()


def studio_report(p, result, data):
    check("studio report: the AI-writing score carries its warning", "Heuristic, not proof" in result.inner_text())
    check("studio report: the words equal the answer", percent(tiles(p.page)["Words"]) == data["stats"]["words"], tiles(p.page))


def studio_citations(p, result, data):
    summary = data["summary"]
    shown = result.evaluate("(n) => Object.fromEntries([...n.querySelectorAll('.vx-stat')].map((s) => [s.querySelector('.vx-stat-label').textContent, s.querySelector('strong').textContent]))")
    check("studio citations: the example finds a missing and an unused reference", summary["missing_references"] > 0 and summary["orphan_references"] > 0, summary)
    check("studio citations: the tiles equal the answer", shown.get("Without a reference") == str(summary["missing_references"]) and shown.get("Citations in the text") == str(summary["citations"]), shown)


def studio_code(p, result, data):
    check("studio code: the renamed copy scores high by syntax tree", data["is_ast_based"] and data["structural_similarity"] >= 60, data["structural_similarity"])


def studio_style(p, result, data):
    check("studio style: one row for each measure", result.get_by_test_id("style-differences").locator("tbody tr").count() == len(data["differences"]) > 0)


STUDIO_CHECKS = {"compare": studio_compare, "matrix": studio_matrix, "report": studio_report,
                 "citations": studio_citations, "code": studio_code, "style": studio_style}


def group_ledger(browser):
    """Verify, prove, and try a change that must stay local."""
    with Portal(browser, role="faculty") as p:
        page = p.page
        p.open("ledger")
        page.get_by_label("Search", exact=True).fill("Arjun Patel")
        page.get_by_test_id("ledger-row").first.click()
        detail = page.get_by_test_id("ledger-detail")
        expect(detail.get_by_role("heading", name="Arjun Patel")).to_be_visible()
        page.get_by_test_id("ledger-verify").click()
        expect(page.get_by_test_id("ledger-check")).to_contain_text("Matches its seal")
        check("ledger: the server verifies a record", True)

        page.get_by_role("button", name="Prove this leaf in the browser").click()
        page.get_by_role("button", name="Next step").click()
        expect(detail.get_by_text("The last hash equals the sealed root")).to_be_visible()
        page.get_by_role("button", name="Ask the server").click()
        expect(detail.get_by_text("The server gets the same root")).to_be_visible()
        check("ledger: the browser and the server get the same root", True)

        text = next(s["rawText"] for s in demo_assignment()[2] if s["studentName"] == "Arjun Patel")
        page.get_by_test_id("ledger-file").set_input_files({"name": "same.py", "mimeType": "text/plain", "buffer": text.encode()})
        expect(detail.get_by_text("same.py holds the sealed text")).to_be_visible()
        page.get_by_test_id("ledger-file").set_input_files({"name": "other.py", "mimeType": "text/plain", "buffer": (text + "#").encode()})
        expect(detail.get_by_text("other.py does not hold the sealed text")).to_be_visible()
        check("ledger: a file with one more character does not match", True)

        lab = page.get_by_test_id("ledger-experiment")
        roots = lab.locator(":scope .lg-compare dd")
        original = roots.nth(0).inner_text()
        sent = len(p.watch.requests)
        lab.get_by_role("button", name="Change one character").click()
        expect(roots.nth(1)).to_have_text(re.compile(r"^[0-9a-f]{64}$"))
        check("ledger experiment: one changed leaf changes the root", roots.nth(1).inner_text() != original)
        new = [r for r in p.watch.requests[sent:] if "/api/system/status" not in r[1]]
        check("ledger experiment: it sends no request", not new, new)
        p.shot("ledger-experiment")

        page.get_by_label("Search", exact=True).fill("")
        page.get_by_role("button", name="Verify all").click()
        expect(page.locator(".lg-list-bar [role=status]")).to_have_text(re.compile(r"\d+ checked, no mismatch"), timeout=30000)
        check("ledger: no record in the list fails its check", True)
        p.watch.report("ledger")


def group_shell(browser):
    """Command palette, navigation, developer tools."""
    with Portal(browser) as p:
        page = p.page
        p.open("studio")
        page.keyboard.press("Control+k")
        expect(page.locator(".palette")).to_be_visible()
        page.keyboard.type("overview")
        page.keyboard.press("Enter")
        expect(page.locator("main h1:visible")).to_have_text("Overview")
        check("palette: Ctrl+K, a word, and Enter open a view", page.url.endswith("#analytics"), page.url)
        page.go_back()
        expect(page.locator("main h1:visible")).to_have_text("Studio")
        check("shell: the browser Back button returns to the view before", True)
        page.locator("#btn-portal-theme-toggle").click()
        outside = page.evaluate("() => [...document.querySelectorAll('body > :not(#root) :is(a, button, input)')].filter((n) => n.getClientRects().length && !n.closest('[inert]')).length")
        check("shell: no control of the landing page takes the focus behind the portal", outside == 0, outside)
        check("shell: the theme button changes the theme", page.evaluate("() => document.documentElement.dataset.theme") == "light")

        page.locator("#btn-dev-workstation-pill").click()
        tools = p.dialog("Developer tools")
        page.get_by_test_id("dev-endpoint-search").fill("/health")
        page.get_by_test_id("dev-endpoint").filter(has_text="Engine health").click()
        sent = len(p.watch.requests)
        page.get_by_test_id("dev-send").click()
        response = page.get_by_test_id("dev-response")
        expect(response).to_be_visible()
        calls = [r for r in p.watch.requests[sent:] if r[0] != "OPTIONS" and "/api/system/status" not in r[1]]
        check("developer tools: Send makes one request", len(calls) == 1 and calls[0][1].endswith("/health"), calls)
        check("developer tools: the live answer shows", "200" in response.inner_text() and "Veritas AI Engine" in response.inner_text(), response.inner_text()[:200])
        tools.locator('[data-vx-tab="health"]').click()
        expect(tools.get_by_text(re.compile("^Checked at"))).to_be_visible()
        health = tools.get_by_test_id("dev-health-row").all_inner_texts()
        want = 1 if args.engine_only else 3
        check("developer tools: the health tab shows the services", sum(bool(re.search(r"\bUp$", t.strip())) for t in health) == want, health)
        p.shot("developer-tools")
        page.keyboard.press("Control+k")
        expect(page.locator(".palette")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.locator(".palette")).to_be_hidden()
        check("layers: Escape above the developer tools closes one layer", tools.is_visible())
        page.keyboard.press("Escape")
        expect(tools).to_be_hidden()
        p.watch.report("shell", [r"/api/studio/health"] if args.engine_only else [])


def is_service(url):
    path = urlparse(url).path
    return path.startswith("/api/") or path == "/health"


def group_down(browser):
    """No service answers. Each view must say so and must not show data."""
    allow = [r"/api/", r"/health", r"ERR_FAILED"]
    data = "[data-testid=submission-row], [data-testid=ledger-row], [data-testid=ledger-detail], .vz-pairs, .vx-stat, .vz-bars, [data-testid^=result-]"
    with Portal(browser) as p:
        page = p.page
        p.context.route(is_service, lambda r: r.abort())
        for view in VIEWS:
            p.open(view)
            p.settled()
            expect(page.get_by_text("Veritas cannot reach its server")).to_be_visible()
            check(f"service down, {view}: it says so and shows no data", page.locator(data).count() == 0, page.locator(data).count())
            p.shot(f"down-{view}")
            if view != "studio":
                continue
            for tool in TOOLS:
                page.locator(f'[data-vx-tab="{tool}"]').click()
                panel = page.locator(".vs-tool:visible")
                panel.get_by_role("button", name="Load example").click()
                page.get_by_test_id(f"run-{tool}").click()
                expect(panel.get_by_role("alert")).to_contain_text("not reachable")
                check(f"service down, studio {tool}: an error and no result", page.get_by_test_id(f"result-{tool}").count() == 0)
        page.locator("#btn-dev-workstation-pill").click()
        page.get_by_test_id("dev-send").click()
        expect(page.get_by_test_id("dev-response")).to_contain_text("No answer")
        check("service down, developer tools: it reports no answer", True)
        page.keyboard.press("Escape")
        page.locator("#btn-portal-signin").click()
        dialog = p.dialog("Sign in to Veritas")
        dialog.locator("input[name=email]").fill("a@b.example")
        dialog.locator("input[name=password]").fill("some-password")
        dialog.locator("form").get_by_role("button", name="Sign in").click()
        expect(dialog.get_by_role("alert")).to_contain_text("not reachable")
        check("service down, sign in: it fails", page.locator("#btn-portal-user-profile").count() == 0)
        p.watch.report("service down", allow)

    if args.engine_only:
        return
    with Portal(browser, role="faculty") as p:  # The connection breaks while a person works.
        page = p.page
        p.open("queue")
        pick(page, "classroom-picker", "CS 401")
        rows = page.get_by_test_id("submission-row")
        expect(rows.first).to_be_visible()
        count = rows.count()
        p.context.route(is_service, lambda r: r.abort())
        page.get_by_test_id("classroom-add").click()
        add = p.dialog("Add submission")
        add.locator("input[name=studentName]").fill("Lost Connection")
        add.locator("textarea").fill(ESSAY)
        add.get_by_role("button", name="Add submission").click()
        expect(add.get_by_role("alert")).to_contain_text("not reachable")
        check("connection lost: a submission fails, and the text stays in the form", add.locator("textarea").input_value() == ESSAY and rows.count() == count)
        page.keyboard.press("Escape")
        page.get_by_test_id("classroom-evaluate").click()
        expect(page.get_by_role("alert").filter(has_text="not reachable").first).to_be_visible()
        check("connection lost: an evaluation fails with an error", page.get_by_text(re.compile(r"submissions evaluated")).count() == 0)
        p.open("ledger")
        expect(page.locator("#portal-main").get_by_role("alert").filter(has_text="not reachable").first).to_be_visible()
        check("connection lost, ledger: an error and no record", page.get_by_test_id("ledger-row").count() == 0)
        p.watch.report("connection lost", allow)


def group_layout(browser):
    """Width, contrast, touch targets, and names, for each view, size, and theme."""
    for theme in ("dark", "light"):
        with Portal(browser, role=None if args.engine_only else "faculty", theme=theme) as p:
            page = p.page
            for view in VIEWS:
                p.open(view)
                p.settled()
                stops = [(view, None)] if view != "studio" else [(f"studio {t}", t) for t in TOOLS]
                for name, tool in stops:
                    if tool:
                        page.set_viewport_size({"width": 1440, "height": 900})
                        page.locator(f'[data-vx-tab="{tool}"]').click()
                        page.locator(".vs-tool:visible").get_by_role("button", name="Load example").click()
                        page.get_by_test_id(f"run-{tool}").click()
                        expect(page.get_by_test_id(f"result-{tool}")).to_be_visible()
                    found = {}
                    for width, height in ((1440, 900), (768, 1024), (375, 812)):
                        page.set_viewport_size({"width": width, "height": height})
                        page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
                        found[width] = page.evaluate(LAYOUT, width == 375)
                        p.shot(f"{name.replace(' ', '-')}-{theme}-{width}")
                    wide = {w: f["wide"] for w, f in found.items() if f["wide"]}
                    check(f"layout {name}, {theme}: no horizontal overflow at 1440, 768, and 375", not wide, wide)
                    faint = {w: f["faint"] for w, f in found.items() if f["faint"]}
                    check(f"layout {name}, {theme}: the text contrast is 4.5:1 or more", not faint, faint)
                    if theme == "dark":
                        check(f"layout {name}: the touch targets at 375 are 40 px or more", not found[375]["small"], found[375]["small"])
                        problems = page.evaluate(A11Y)
                        check(f"a11y {name}: names, one h1, and unique ids", not problems, problems[:5])
            check(f"layout, {theme}: no request leaves this machine", not p.watch.foreign, p.watch.foreign[:3])
            p.watch.report(f"layout, {theme}")


def group_dialogs(browser):
    """The same measures for the dialogs, with evaluated data."""
    for theme in ("dark", "light"):
        with Portal(browser, role="faculty", theme=theme) as p:
            page = p.page

            def measure(name):
                found = {}
                for width, height in ((1440, 900), (375, 812)):
                    page.set_viewport_size({"width": width, "height": height})
                    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")
                    found[width] = page.evaluate(LAYOUT, width == 375)
                    p.shot(f"dialog-{name}-{theme}-{width}")
                for kind in ("wide", "faint", "small"):
                    bad = {w: f[kind] for w, f in found.items() if f[kind]}
                    check(f"dialog {name}, {theme}: no {({'wide': 'overflow', 'faint': 'faint text', 'small': 'small touch target'})[kind]}", not bad, bad)
                problems = page.evaluate(A11Y)
                check(f"dialog {name}, {theme}: names, one h1, and unique ids", not problems, problems[:5])
                page.set_viewport_size({"width": 1440, "height": 900})

            p.open("queue")
            pick(page, "classroom-picker", "CS 401")
            open_submission(p, "Arjun Patel")
            page.get_by_test_id("review-form").wait_for()
            measure("submission")
            page.get_by_test_id("submission-certificate").click()
            page.get_by_test_id("certificate").wait_for()
            measure("report")
            page.keyboard.press("Escape")
            page.keyboard.press("Escape")
            for button, name in (("classroom-add", "add"), ("classroom-bulk", "zip"), ("classroom-add-rule", "rule")):
                page.get_by_test_id(button).click()
                expect(page.locator(".vx-modal")).to_be_visible()
                measure(name)
                page.keyboard.press("Escape")
                expect(page.locator(".vx-modal")).to_have_count(0)
            page.locator("#btn-dev-workstation-pill").click()
            page.get_by_test_id("dev-endpoint-search").wait_for()
            measure("developer-tools")
            page.keyboard.press("Escape")
            page.keyboard.press("Control+k")
            page.locator(".palette").wait_for()
            measure("palette")
            page.keyboard.press("Escape")
            p.watch.report(f"dialogs, {theme}")


HEADER = r"""() => {
  const items = [...document.querySelectorAll('header :is(a, button), .nav__link, .nav-toggle')]
    .filter((e) => e.checkVisibility({ visibilityProperty: true, opacityProperty: true }) && e.getBoundingClientRect().top < 100)
    .map((e) => ({ name: (e.getAttribute('aria-label') || e.textContent).trim().slice(0, 20) || e.className, box: e.getBoundingClientRect() }));
  const out = items.filter(({ box }) => box.left < 0 || box.right > innerWidth).map(({ name }) => `${name} leaves the window`);
  items.forEach((a, i) => items.slice(i + 1).forEach((b) => {
    if (Math.min(a.box.right, b.box.right) - Math.max(a.box.left, b.box.left) > 1 && Math.min(a.box.bottom, b.box.bottom) - Math.max(a.box.top, b.box.top) > 1) out.push(`${a.name} covers ${b.name}`);
  }));
  return out;
}"""


def group_landing(browser):
    """The landing page with its own WebGL scripts. Software rendering makes this slow."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    watch = Watch(page)
    try:
        page.goto(BASE + "/", wait_until="load", timeout=60000)
        page.wait_for_function("() => window.u && document.querySelector('canvas')", timeout=45000)
        launch = page.locator('a[aria-label="Launch Portal"]:visible').first
        launch.click(trial=True, timeout=60000)  # The loader covers the page until the scene is ready.
        check("landing: the scene starts and the loader leaves", True)
        expect(page.locator("#veritas-portal-shell")).to_have_count(0)
        words = page.evaluate("() => document.body.textContent")
        claims = re.findall(r"SBERT[^.]{0,30}|billions of academic sources|zero-knowledge[^.]{0,40}|indisputable[^.]{0,20}|Mathematical Proof[^.]{0,20}"
                            r"|Research partners[^.]{0,12}|Immutable[^.]{0,20}|Cluster Live|IEEE[^.]{0,20}|Stanford[^.]{0,20}", words)
        check("landing: no claim that the product cannot support", not claims, claims)
        page.screenshot(path=str(SHOTS / "landing.png"), timeout=60000)
        launch.click()
        expect(page.locator("main h1:visible")).to_have_text("Studio", timeout=45000)
        check("landing: Launch Portal opens the Studio", True)
        check("landing: no request goes to another host", not watch.foreign, watch.foreign[:3])
        watch.report("landing")
    finally:
        context.close()

    for theme, width, height in (("dark", 375, 812), ("dark", 768, 1024), ("dark", 1024, 768), ("light", 1440, 900), ("light", 375, 812)):
        name = f"landing, {theme}, {width}"
        context = browser.new_context(viewport={"width": width, "height": height}, has_touch=width == 375, is_mobile=width == 375)
        context.add_init_script(f"localStorage.setItem('veritas_theme', '{theme}')")
        page = context.new_page()
        watch = Watch(page)
        try:
            page.goto(BASE + "/", wait_until="load", timeout=60000)
            page.wait_for_function("() => window.u && document.querySelector('canvas')", timeout=45000)
            launch = page.locator('a[aria-label="Launch Portal"]:visible').first
            launch.click(trial=True, timeout=60000)
            page.wait_for_timeout(4000)  # The headline has an entrance animation.
            page.screenshot(path=str(SHOTS / f"landing-{theme}-{width}.png"), timeout=60000)
            crowded = page.evaluate(HEADER)
            check(f"{name}: the header controls are inside the window and do not overlap", not crowded, crowded)
            check(f"{name}: no horizontal overflow", page.evaluate("() => document.scrollingElement.scrollWidth <= innerWidth + 1"))
            launch.click()
            expect(page.locator("main h1:visible")).to_have_text("Studio", timeout=45000)
            check(f"{name}: Launch Portal opens the Studio in the same theme", page.evaluate("() => document.documentElement.dataset.theme || 'dark'") == theme)
            watch.report(name)
        except Exception as error:
            check(f"{name}: the page works", False, str(error)[:300])
        finally:
            context.close()


GROUPS = {  # name: (function, needs the gateway)
    "auth": (group_auth, True), "api": (group_api, True), "visitor": (group_visitor, True), "classroom": (group_classroom, True),
    "student": (group_student, True), "ledger": (group_ledger, True), "studio": (group_studio, False),
    "shell": (group_shell, False), "down": (group_down, False), "layout": (group_layout, False), "dialogs": (group_dialogs, True), "landing": (group_landing, False),
}


def main():
    wanted = [g.strip() for g in args.only.split(",") if g.strip()] or list(GROUPS)
    unknown = set(wanted) - set(GROUPS)
    if unknown:
        parser.error(f"unknown group: {', '.join(unknown)}. Choose from {', '.join(GROUPS)}.")
    if args.engine_only:
        wanted = [g for g in wanted if not GROUPS[g][1]]
    SHOTS.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    needed = [("engine", f"{ENGINE}/health"), ("frontend", BASE)] + ([] if args.engine_only else [("gateway", f"{GATEWAY}/api/system/status")])
    for name, url in needed:
        try:
            status = call("GET", url)[0]
        except OSError as error:
            status = error
        if not check(f"the {name} answers at {url}", status == 200, status):
            return 1

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=not args.headed, args=["--disable-extensions", "--mute-audio"])
        for name in wanted:
            begin = time.monotonic()
            print(f"\n== {name}", flush=True)
            try:
                GROUPS[name][0](browser)
            except Exception as error:  # One broken group must not hide the others.
                line = next((f.lineno for f in reversed(traceback.extract_tb(error.__traceback__)) if f.filename == __file__), "?")
                check(f"{name}: the group ran to its end", False, f"line {line}: {str(error).strip()[:500]}")
            info(f"{time.monotonic() - begin:.1f} s")
        browser.close()

    failed = [name for ok, name in results if not ok]
    print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed, {time.monotonic() - started:.0f} s. Screenshots: {SHOTS}")
    for name in failed:
        print(f"  FAIL  {name}")
    return 1 if failed else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
