"""usage: pick.py SHA... — cherry-pick into /tmp/pr; a conflict only in floorplan/recent-work.json
is resolved by keeping HEAD's file and adding the commit's own new entries on top."""
import json, subprocess, sys
import os
R = os.environ.get("PICK_REPO", "/tmp/pr")
def git(*a, check=True):
    return subprocess.run(["git", "-C", R, *a], capture_output=True, text=True, check=check)
def tasks(rev):
    try:
        return json.loads(git("show", f"{rev}:floorplan/recent-work.json").stdout)["tasks"]
    except Exception:
        return []
for sha in sys.argv[1:]:
    r = git("cherry-pick", sha, check=False)
    if r.returncode == 0:
        print("picked", sha); continue
    conflicted = git("diff", "--name-only", "--diff-filter=U").stdout.split()
    if conflicted != ["floorplan/recent-work.json"]:
        print("CONFLICT", sha, conflicted); sys.exit(1)
    before = {t["title"] for t in tasks(sha + "^")}
    new = [t for t in tasks(sha) if t["title"] not in before]
    git("checkout", "--ours", "floorplan/recent-work.json")
    p = R + "/floorplan/recent-work.json"
    d = json.load(open(p))
    have = {t["title"] for t in d["tasks"]}
    d["tasks"] = [t for t in new if t["title"] not in have] + d["tasks"]
    json.dump(d, open(p, "w"), indent=2, ensure_ascii=False); open(p, "a").write("\n")
    git("add", "-f", "floorplan/recent-work.json")
    subprocess.run(["git", "-C", R, "-c", "core.editor=true", "cherry-pick", "--continue"], check=True, capture_output=True)
    print("picked (recent-work merged)", sha, len(new))
