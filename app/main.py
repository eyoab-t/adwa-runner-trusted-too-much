#!/usr/bin/env python3
"""
Nightfall CI — self-hosted runner (Ticket #003).

Engineers file "pipeline review runs" against a real clone of the
nightfall/docs repo. A run is a single git command line. The runner policy:
  * one command per submission, executed WITHOUT a shell (argv list)
  * the line must start with "git "
  * no shell metacharacters anywhere:  ; & | ` $ < > \n
  * the git verb must be in the policy allowlist

Output is appended to a per-run log engineers can view in the web UI —
the same UI the on-call rotation watches at 4 AM.
"""
import hashlib
import os
import re
import shlex
import subprocess
from pathlib import Path

from flask import Flask, request, abort, render_template_string

# /work is read-only on hardened deployments; keep the clone and run logs in
# the writable /tmp mount. The git binary itself still comes from /usr/bin.
APP_DIR = Path(os.environ.get("RUNNER_WORKDIR", "/tmp/nightfall-ci"))
CLONE = APP_DIR / "clone"
RUNS = APP_DIR / "runs"
FLAG = Path("/flag.txt")


def prepare_flag():
    """Materialise the Adwa dynamic flag as /flag.txt from env when needed.

    The env vars are removed from the app process so the runner child cannot be
    made to leak them with `git difftool --extcmd=printenv`. The intended path
    is the flag file read through the argument injection.
    """
    flag = (
        os.environ.get("FLAG")
        or os.environ.get("ADWA_FLAG")
        or os.environ.get("CHALLENGE_FLAG")
    )
    have_file = any(p.is_file() for p in
                    (Path("/flag"), Path("/flag.txt"), Path("/app/flag.txt")))
    if flag and not have_file:
        try:
            Path("/flag.txt").write_text(flag.strip() + "\n", encoding="utf-8")
            os.chmod("/flag.txt", 0o644)
        except OSError:
            pass
    for key in ("FLAG", "ADWA_FLAG", "CHALLENGE_FLAG"):
        os.environ.pop(key, None)

# runner policy: verbs approved by platform-eng after the October review
POLICY_VERBS = {"status", "log", "difftool"}
# substrings the policy explicitly rejects (post-incident hardening)
FORBIDDEN = (
    "--upload-pack", "--exec", "receive-pack", "send-pack", "--config",
    "mergetool", "cat-file", "fsck", "hash-object",
)
META = re.compile(r"[;&|`$<>\r\n]")

app = Flask(__name__)

PAGE = """<!doctype html><html><head><title>Nightfall CI</title><style>
body{font-family:ui-monospace,monospace;max-width:46rem;margin:2rem auto;background:#111;color:#cde}
h1{color:#7df}pre{background:#000;padding:1rem;overflow:auto;border:1px solid #333}
a{color:#7df}input[type=text]{width:100%;padding:.5rem;background:#000;color:#0f0;border:1px solid #444}
</style></head><body>
<h1>Nightfall CI &mdash; runner console</h1>
<p>Self-hosted runner for the <b>nightfall/docs</b> pipeline. Review windows
run one hand-picked git command per submission.</p>
<form method="post" action="/submit">
  <label>Review command:</label>
  <input type="text" name="cmd" placeholder="git log --oneline -5" autofocus>
  <button type="submit">Queue run</button>
</form>
<hr>
{% if msg %}<p><b>{{ msg }}</b></p>{% endif %}
<p>Runs: <a href="/runs">/runs</a></p>
</body></html>"""  # noqa: E501


def ensure_repo():
    if not (CLONE / ".git").exists():
        CLONE.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", str(CLONE)], check=True)
        subprocess.run(
            ["git", "-C", str(CLONE), "-c", "user.email=ci@nightfall", "-c",
             "user.name=nightfall-ci", "commit", "--allow-empty", "-q",
             "-m", "docs: october rotation baseline"], check=True)


def run_logged(cmdline: str) -> str:
    # Review windows are keyed by the exact command line.  The submit response
    # deliberately does not return the key; the player must derive it.
    rid = hashlib.sha256(cmdline.encode()).hexdigest()[:12]
    RUNS.mkdir(exist_ok=True)
    log = RUNS / f"{rid}.log"
    head = (
        f"[runner] run {rid}\n[runner] policy check passed; executing without shell\n"
        f"[runner] $ {cmdline}\n"
    )
    try:
        p = subprocess.run(shlex.split(cmdline), cwd=str(CLONE),
                           capture_output=True, text=True, timeout=15)
        out = (p.stdout or "") + (p.stderr or "")
        body = out if out.strip() else "(no output)\n"
    except ValueError:
        body = "(command parse failed)\n"
    log.write_text(head + body)
    return rid


@app.route("/")
def index():
    return render_template_string(PAGE, msg=None)


@app.route("/submit", methods=["POST"])
def submit():
    cmd = (request.form.get("cmd") or "").strip()
    if not cmd:
        return render_template_string(PAGE, msg="empty submission"), 400
    if META.search(cmd):
        return render_template_string(
            PAGE, msg="policy: shell metacharacter rejected"), 400
    try:
        words = shlex.split(cmd)
    except ValueError:
        return render_template_string(PAGE, msg="policy: unbalanced quoting"), 400
    if words[0] != "git":
        return render_template_string(
            PAGE, msg="policy: only git review commands are accepted here"), 400
    verb = next((w for w in words[1:] if not w.startswith("-")), None)
    if verb not in POLICY_VERBS:
        return render_template_string(
            PAGE, msg=f"policy: verb '{verb or '???'}' not in runner allowlist "
                      f"[status, log, difftool]"), 400
    joined = " ".join(words)
    for bad in FORBIDDEN:
        if bad in joined:
            return render_template_string(
                PAGE, msg=f"policy: '{bad}' was hardened after ticket #003"), 400
    run_logged(cmd)
    return render_template_string(
        PAGE,
        msg=("review window queued; review window key = first 12 hex of "
             "SHA-256 of the exact command line"))


@app.route("/runs")
def runlist():
    return render_template_string(
        PAGE,
        msg=("Review windows are indexed by the first 12 hex of SHA-256 of "
             "the exact command line; there is no run listing."))


@app.route("/runs/<rid>")
def runlog(rid: str):
    if not re.fullmatch(r"[0-9a-f]{12}", rid):
        abort(404)
    f = RUNS / f"{rid}.log"
    if not f.exists():
        abort(404)
    return f"<h1>Run {rid}</h1><pre>" + f.read_text().replace(
        "<", "&lt;").replace("&", "&amp;") + "</pre><a href='/runs'>back</a>"


if __name__ == "__main__":
    prepare_flag()
    ensure_repo()
    app.run(host="0.0.0.0", port=8099)
