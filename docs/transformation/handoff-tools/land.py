#!/usr/bin/env python3
"""Land one step: land.py --title T --body F [--pr N] sha... ; logs to stdout."""
import argparse, json, re, subprocess, sys, time
R = "repos/mylonora/lonora"
BR = "claude/project-thread-9khrqr"
def sh(*a, cwd=None, check=True):
    p = subprocess.run(a, cwd=cwd, capture_output=True, text=True)
    if check and p.returncode:
        raise SystemExit(f"FAIL {' '.join(a)}\n{p.stdout}\n{p.stderr}")
    return p.stdout.strip()
def api(*a):
    return sh("gh", "api", *a)
def log(*m):
    print(time.strftime("%H:%M:%S"), *m, flush=True)
def builds(sha):
    for i in range(6):
        try:
            d = json.loads(api(f"{R}/commits/{sha}/check-runs?per_page=100")); break
        except (SystemExit, ValueError):
            if i == 5: raise
            time.sleep(30)
    return [c for c in d["check_runs"] if c["name"] == "build"]
def wait_green(sha, need, retried=False):
    while True:
        b = builds(sha)
        if len(b) >= need and all(c["status"] == "completed" for c in b):
            bad = [c for c in b if c["conclusion"] != "success"]
            if not bad:
                log("green", sha[:8]); return True
            if retried:
                log("red again", sha[:8], [c["html_url"] for c in bad]); return False
            for c in bad:
                m = re.search(r"/actions/runs/(\d+)", c.get("details_url") or "")
                if m:
                    log("rerun failed jobs", m.group(1))
                    api("-X", "POST", f"{R}/actions/runs/{m.group(1)}/rerun-failed-jobs")
            retried = True
            time.sleep(90)
            continue
        time.sleep(30)
def main_sha():
    return api(f"{R}/commits/main", "--jq", ".sha")
ap = argparse.ArgumentParser()
ap.add_argument("--title"); ap.add_argument("--body"); ap.add_argument("--pr", type=int)
ap.add_argument("shas", nargs="*")
a = ap.parse_args()
def main_not_red():
    """Owner's choice (Dec 7): do not wait for main's CI; stop only if main's build failed."""
    m = main_sha()
    b = builds(m)
    if b and all(c["status"] == "completed" for c in b) and any(c["conclusion"] != "success" for c in b):
        log("main red", m[:8]); return wait_green(m, 1)
    log("main", m[:8], "ok" if b and all(c["status"] == "completed" for c in b) else "CI running")
    return True
if not main_not_red(): sys.exit(2)
pr = a.pr
if not pr:
    sh("git", "fetch", "-q", "origin", "main", cwd="/tmp/pr")
    sh("git", "checkout", "-q", "-B", BR, "origin/main", cwd="/tmp/pr")
    log(sh("python3", "/tmp/tools/pick.py", *a.shas, cwd="/tmp/pr"))
    sh("git", "push", "-q", "-f", "origin", BR, cwd="/tmp/pr")
    out = api(f"{R}/pulls", "-f", f"title={a.title}", "-f", f"head={BR}", "-f", "base=main",
              "-F", f"body=@{a.body}", "--jq", '[.number,.head.sha]|@tsv')
    pr = int(out.split()[0])
    log("OPENED PR", pr)
while True:
    head = api(f"{R}/pulls/{pr}", "--jq", ".head.sha")
    log("PR", pr, "head", head[:8])
    if not wait_green(head, 2): sys.exit(3)
    if not main_not_red(): sys.exit(2)
    m = main_sha()
    cmp = json.loads(api(f"{R}/compare/{m}...{head}"))
    if cmp["behind_by"] == 0:
        break
    log("main moved; merging main into branch")
    sh("git", "fetch", "-q", "origin", "main", BR, cwd="/tmp/pr")
    sh("git", "checkout", "-q", "-B", BR, f"origin/{BR}", cwd="/tmp/pr")
    sh("git", "merge", "-q", "--no-edit", "origin/main", cwd="/tmp/pr")
    sh("git", "push", "-q", "origin", BR, cwd="/tmp/pr")
merged = json.loads(api("-X", "PUT", f"{R}/pulls/{pr}/merge", "-f", f"sha={head}", "-f", "merge_method=merge"))
ms = merged["sha"]
log("MERGED PR", pr, "main", ms[:8])
