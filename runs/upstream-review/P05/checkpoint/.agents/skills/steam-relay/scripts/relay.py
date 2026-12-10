#!/usr/bin/env python3
"""Small, standard-Git coordinator for a trusted four-person project.

No checkout, staging, source commit, merge, force-push, or GitHub API call is
performed. Source changes remain the caller's responsibility. State writes
are append-only commits followed by an ordinary fast-forward push.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import re
import subprocess
import sys
import uuid
from pathlib import Path

STATE_BRANCH = "relay-state"
OCCUPIED = {"active", "review", "reviewing"}
HELD = {"active", "reviewing"}
ID_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,47}\Z")


class RelayError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise RelayError(message)


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def scope_valid(scope):
    return (isinstance(scope, str) and bool(scope) and "\\" not in scope
            and not scope.startswith("/") and ":" not in scope
            and not any(p in {"..", ".", ""} for p in scope.rstrip("/").split("/"))
            and "*" not in scope and "?" not in scope)


def overlaps(a, b):
    return a == "**" or b == "**" or a == b or (
        a.endswith("/") and b.startswith(a)) or (
        b.endswith("/") and a.startswith(b))


def allowed(path, scopes):
    return any(s == "**" or path == s or (s.endswith("/") and path.startswith(s))
               for s in scopes)


def validate_spec(spec):
    require(isinstance(spec, dict), "Task specification must be an object.")
    require(bool(ID_RE.fullmatch(str(spec.get("id", "")))), "Invalid task ID.")
    require(nonempty(spec.get("title")), "Task needs a title.")
    for key in ("deliverables", "acceptance", "scopes"):
        require(isinstance(spec.get(key), list) and bool(spec[key])
                and all(nonempty(x) for x in spec[key]), f"Task needs {key}.")
    require(all(s == "**" or scope_valid(s) for s in spec["scopes"]),
            "Scopes must be relative files, directory prefixes ending in /, or **.")
    require(isinstance(spec.get("deps", []), list)
            and all(isinstance(x, str) for x in spec.get("deps", [])), "Invalid deps.")
    require(spec["id"] not in spec.get("deps", []), "A task cannot depend on itself.")
    for key in ("inputs", "produces"):
        value = spec.get(key, {})
        require(isinstance(value, dict)
                and all(nonempty(k) and nonempty(v) for k, v in value.items()),
                f"{key} must map version names to nonempty version strings.")
    estimate = spec.get("estimate_minutes")
    require(isinstance(estimate, int) and not isinstance(estimate, bool) and estimate > 0,
            "Task needs a positive estimate_minutes.")
    return {k: copy.deepcopy(spec.get(k, default)) for k, default in (
        ("id", None), ("title", None), ("deps", []), ("scopes", []),
        ("deliverables", []), ("acceptance", []), ("inputs", {}),
        ("produces", {}), ("estimate_minutes", None))}


def version_problems(state, task, completed=False):
    return [f"{key}: expected {value}, current {state['versions'].get(key, '<unset>')}"
            for key, value in task["inputs"].items()
            if not (completed and key in task["produces"])
            and state["versions"].get(key) != value]


def effective_done(state, task_id, visiting=None):
    visiting = set() if visiting is None else set(visiting)
    if task_id in visiting or task_id not in state["tasks"]:
        return False
    visiting.add(task_id)
    t = state["tasks"][task_id]
    return (t["status"] == "done" and not version_problems(state, t, completed=True)
            and all(state["versions"].get(k) == v for k, v in t["produces"].items())
            and all(effective_done(state, d, visiting) for d in t["deps"]))


def waiting_on(state, task):
    return [dep for dep in task["deps"] if not effective_done(state, dep)]


def task_summary(state, task):
    return {
        "id": task["id"],
        "title": task["title"],
        "status": task["status"],
        "holder": (task.get("lease") or {}).get("member"),
        "approved": bool(task["approval"]),
        "waiting_on": waiting_on(state, task),
        "version_problems": version_problems(state, task, task["status"] == "done"),
        "blocked_reason": task.get("blocked_reason") if task["status"] == "blocked" else None,
        "effective_done": effective_done(state, task["id"]),
    }


def downstream_tasks(state, upstream):
    return [
        task_summary(state, task)
        for task in state["tasks"].values()
        if task["id"] != upstream["id"]
        and (upstream["id"] in task["deps"] or upstream["produces"].keys() & task["inputs"].keys())
    ]


def validate_graph(state):
    def visit(task_id, path):
        require(task_id in state["tasks"], f"Unknown dependency: {task_id}")
        require(task_id not in path, "Task dependencies contain a cycle.")
        for dep in state["tasks"][task_id]["deps"]:
            visit(dep, path | {task_id})
    for task_id in state["tasks"]:
        visit(task_id, set())


def load_handoff(path, final=False):
    h = read_json(path)
    require(isinstance(h, dict), "Handoff must be an object.")
    for key in ("completed", "remaining", "next_commands", "limitations"):
        require(isinstance(h.get(key), list) and all(nonempty(v) for v in h[key]),
                f"Handoff requires a string list: {key}.")
    require(isinstance(h.get("checks"), list), "Handoff needs checks.")
    for item in h["checks"]:
        require(isinstance(item, dict) and nonempty(item.get("command"))
                and nonempty(item.get("result"))
                and (item.get("exit_code") is None or
                     (isinstance(item["exit_code"], int)
                      and not isinstance(item["exit_code"], bool))), "Invalid check record.")
    if final:
        require(h["completed"] and not h["remaining"],
                "Submission needs completed work and no remaining acceptance items.")
        require(h["checks"] and all(c["exit_code"] == 0 for c in h["checks"]),
                "Submission needs successful, actually performed checks.")
    return h


def load_evidence(path, target_sha):
    e = read_json(path)
    require(isinstance(e, dict) and e.get("target_sha") == target_sha,
            "Evidence must identify the exact commit being checked.")
    require(nonempty(e.get("summary")) and nonempty(e.get("acceptance")),
            "Evidence needs summary and acceptance explanations.")
    require(isinstance(e.get("checks"), list) and e["checks"], "Evidence needs checks.")
    for c in e["checks"]:
        require(isinstance(c, dict) and nonempty(c.get("command"))
                and nonempty(c.get("result")) and type(c.get("exit_code")) is int
                and c["exit_code"] == 0, "Evidence contains an absent or failed check.")
    return e


class Repo:
    def __init__(self, directory=".", remote="origin"):
        require(bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", remote)), "Invalid remote name.")
        self.directory = str(Path(directory).resolve())
        self.remote = remote
        self.git("rev-parse", "--show-toplevel")
        self.git("remote", "get-url", remote)

    def git(self, *args, input=None, check=True):
        p = subprocess.run(["git", "-C", self.directory, *args], input=input,
                           text=True, encoding="utf-8", errors="replace",
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if check and p.returncode:
            detail = re.sub(r"https://[^\s/@]+:[^\s@]+@", "https://<redacted>@", p.stderr)
            raise RelayError(f"Git operation failed: {' '.join(args[:2])}: {detail.strip()}")
        return p

    def tip(self, branch, required=True, fetch=True):
        self.git("check-ref-format", "refs/heads/" + branch)
        p = self.git("ls-remote", "--heads", self.remote, "refs/heads/" + branch)
        lines = [x for x in p.stdout.splitlines() if x.strip()]
        if not lines:
            require(not required, f"Remote branch is absent: {branch}")
            return None
        sha = lines[0].split()[0]
        if fetch:
            self.git("fetch", "--no-tags", self.remote, "refs/heads/" + branch)
            self.git("cat-file", "-e", sha + "^{commit}")
        return sha

    def clean(self):
        require(not self.git("status", "--porcelain").stdout.strip(),
                "Working directory has uncommitted/untracked work; preserve it before claiming.")

    def read(self):
        sha = self.tip(STATE_BRANCH)
        state = json.loads(self.git("show", sha + ":state.json").stdout)
        require(state.get("format") == 1, "Unsupported state format.")
        return sha, state

    def commit_state(self, state, parent, message):
        content = json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        blob = self.git("hash-object", "-w", "--stdin", input=content).stdout.strip()
        # NUL termination avoids Windows text-mode CRLF translation being
        # interpreted as a literal carriage return in the Git tree filename.
        tree = self.git("mktree", "-z", input=f"100644 blob {blob}\tstate.json\0").stdout.strip()
        args = ["commit-tree", tree, "-m", message]
        if parent:
            args += ["-p", parent]
        return self.git(*args).stdout.strip()

    def publish(self, old_sha, state, event):
        state["revision"] += 1
        state["events"].append(event)
        new_sha = self.commit_state(state, old_sha,
                                    f"relay: {event['operation']} {event['id']}")
        p = self.git("push", self.remote, new_sha + ":refs/heads/" + STATE_BRANCH, check=False)
        if p.returncode:
            # A timeout can occur after a successful remote update. Re-read once;
            # never merge competing state snapshots or retry a mutation blindly.
            try:
                _, latest = self.read()
                if any(e["id"] == event["id"] for e in latest["events"]):
                    return new_sha
            except RelayError:
                pass
            raise RelayError("State push rejected or outcome uncertain. Do not force/retry blindly. "
                             f"Run status --operation {event['id']}. "
                             f"Local state commit: {new_sha}")
        return new_sha

    def ancestor(self, old, new):
        return self.git("merge-base", "--is-ancestor", old, new, check=False).returncode == 0

    def published(self, task, sha, main):
        require(bool(re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", sha)),
                "Use a full commit SHA.")
        branch = task["lease"]["branch"]
        require(self.tip(branch) == sha, "Checkpoint must equal this session's published branch tip.")
        require(self.ancestor(task["lease"]["start_sha"], sha),
                "Checkpoint must preserve the claimed starting commit; do not rebase this session.")
        main_sha = self.tip(main)
        files = self.git("diff", "--name-only", "--no-renames", "-z",
                         main_sha + "..." + sha).stdout.split("\0")
        outside = [f for f in files if f and not allowed(f, task["scopes"])]
        require(not outside, "Changes outside task scopes: " + ", ".join(outside))
        return branch


def check_member(state, member):
    require(member in state["members"], "Member is not in the configured four-person roster.")


def task_of(state, task_id):
    require(task_id in state["tasks"], f"Unknown task: {task_id}")
    return state["tasks"][task_id]


def available(state, task, member):
    require(not version_problems(state, task), "Task input versions are stale: "
            + "; ".join(version_problems(state, task)))
    require(not waiting_on(state, task),
            "Dependencies are unfinished or no longer valid.")
    for other in state["tasks"].values():
        if other["status"] in HELD and other.get("lease", {}).get("member") == member:
            raise RelayError("Member already holds task " + other["id"])
        if other["id"] != task["id"] and other["status"] in OCCUPIED:
            common = any(overlaps(a, b) for a in task["scopes"] for b in other["scopes"])
            common |= bool(set(task["produces"]) & set(other["produces"]))
            require(not common, "Scope/output-version conflict with " + other["id"])


def session(task, member, token, expected):
    require(task["status"] == expected, f"Task is not {expected}.")
    lease = task.get("lease") or {}
    require(lease.get("member") == member and lease.get("token") == token,
            "Stale or incorrect session token/member. Refresh status; do not overwrite.")


def transition(repo, state, args):
    op, member = args.command, args.member
    check_member(state, member)
    if op in {"add", "revise"}:
        spec = validate_spec(read_json(args.spec))
        if op == "add":
            require(spec["id"] not in state["tasks"], "Task already exists.")
            blocked_reason = args.blocked_reason
            require(blocked_reason is None or nonempty(blocked_reason),
                    "An initial block needs a specific reason.")
            task = {**spec, "status": "blocked" if blocked_reason else "ready",
                    "checkpoint": None, "code_branch": None,
                    "lease": None, "handoff": None, "submission": None, "approval": None,
                    "contributors": [], "completion": None}
            if blocked_reason:
                task["blocked_reason"] = blocked_reason
            state["tasks"][spec["id"]] = task
        else:
            task = task_of(state, spec["id"])
            require(task["status"] in {"ready", "paused", "blocked"},
                    "Revise only unheld, unfinished tasks.")
            require(nonempty(args.reason), "Revision needs a reason.")
            task.update(spec)
            task["revision_reason"] = args.reason
        validate_graph(state)
        return {"task": task}

    task = task_of(state, args.task)
    if op == "claim":
        require(task["status"] in {"ready", "paused"}, "Task is not available for implementation.")
        repo.clean()
        available(state, task, member)
        start = task["checkpoint"] or repo.tip(state["main"])
        # Fetch the published source of a paused checkpoint without checking it out.
        if task["code_branch"]:
            repo.tip(task["code_branch"], required=False)
        repo.git("cat-file", "-e", start + "^{commit}")
        token = uuid.uuid4().hex
        branch = f"work/{task['id']}/{token[:16]}"
        task.update(status="active", approval=None,
                    lease={"member": member, "token": token, "branch": branch,
                           "start_sha": start, "claimed_at": now()})
        if member not in task["contributors"]:
            task["contributors"].append(member)
        return {"task": task, "next": [f"git switch -c {branch} {start}"]}

    if op in {"pause", "submit", "block"}:
        session(task, member, args.token, "active")
        h = load_handoff(args.handoff, final=op == "submit")
        if op == "submit":
            require(not version_problems(state, task), "Inputs changed; revise/reconcile before submission.")
            require(not waiting_on(state, task), "Dependencies became stale.")
            require(nonempty(args.pr), "Record the GitHub PR URL or a durable review locator.")
        if op == "block":
            require(nonempty(args.reason), "Blocked task needs a specific reason.")
        branch = repo.published(task, args.checkpoint, state["main"])
        task.update(checkpoint=args.checkpoint, code_branch=branch, handoff=h,
                    lease=None, approval=None,
                    status={"pause": "paused", "submit": "review", "block": "blocked"}[op])
        task["handoff"]["input_versions"] = copy.deepcopy(task["inputs"])
        if op == "submit":
            task["submission"] = {"by": member, "at": now(), "sha": args.checkpoint,
                                  "branch": branch, "pr": args.pr}
        elif op == "block":
            task["blocked_reason"] = args.reason
        return {"task": task}

    if op == "unblock":
        require(task["status"] == "blocked" and nonempty(args.reason),
                "Unblock requires a blocked task and a resolution reason.")
        task.update(status="paused" if task["checkpoint"] else "ready",
                    resolution=args.reason)
        return {"task": task}

    if op == "begin-review":
        require(task["status"] == "review", "Task is not waiting for review.")
        require(task["submission"]["by"] != member, "The submitter cannot peer-review their own submission.")
        repo.clean()
        available(state, task, member)
        require(repo.tip(task["code_branch"]) == task["checkpoint"],
                "Submitted branch changed; reconcile and submit the new checkpoint.")
        task.update(status="reviewing", approval=None,
                    lease={"member": member, "token": uuid.uuid4().hex,
                           "claimed_at": now()})
        return {"task": task, "next": [f"Inspect and validate commit {task['checkpoint']}"]}

    if op in {"approve", "request-changes", "release-review"}:
        session(task, member, args.token, "reviewing")
        if op == "approve":
            require(not version_problems(state, task)
                    and not waiting_on(state, task),
                    "Input/dependency versions changed during review.")
            require(repo.tip(task["code_branch"]) == task["checkpoint"],
                    "Code changed after submission; previous checks are invalid.")
            evidence = load_evidence(args.evidence, task["checkpoint"])
            task["approval"] = {"by": member, "at": now(), "sha": task["checkpoint"],
                                "inputs": copy.deepcopy(task["inputs"]), "evidence": evidence}
            task["status"] = "review"
        elif op == "request-changes":
            task.update(status="paused", approval=None, handoff=load_handoff(args.handoff))
            task["handoff"]["input_versions"] = copy.deepcopy(task["inputs"])
        else:
            require(nonempty(args.reason), "Release needs a review handoff reason.")
            task.update(status="review", review_handoff=args.reason)
        task["lease"] = None
        return {"task": task}

    if op == "complete":
        require(task["status"] == "review" and task["approval"], "Task needs a valid peer approval.")
        approval = task["approval"]
        require(approval["sha"] == task["checkpoint"]
                and approval["by"] != task["submission"]["by"]
                and approval["inputs"] == task["inputs"], "Approval does not match this submission.")
        require(not version_problems(state, task)
                and not waiting_on(state, task),
                "Task inputs or dependencies are stale.")
        source = repo.tip(task["code_branch"], required=False)
        require(source is None or source == task["checkpoint"], "Source branch changed after approval.")
        main_sha = repo.tip(state["main"])
        require(repo.ancestor(task["checkpoint"], main_sha),
                "Approved checkpoint is not in published main. Use a normal merge/fast-forward.")
        evidence = load_evidence(args.evidence, main_sha)
        task.update(status="done", lease=None,
                    completion={"by": member, "at": now(), "main_sha": main_sha,
                                "evidence": evidence})
        state["versions"].update(task["produces"])
        return {"task": task, "published_versions": task["produces"],
                "downstream": downstream_tasks(state, task)}

    if op == "recover":
        require(task["status"] in HELD, "Recover only an interrupted active/reviewing session.")
        require(args.confirmed_stopped and nonempty(args.reason),
                "Recovery requires confirmation that the old agent stopped, and a reason.")
        require((task.get("lease") or {}).get("token") == args.expected_token,
                "Session changed; re-read before recovery.")
        old_lease = copy.deepcopy(task["lease"])
        if task["status"] == "active":
            require(nonempty(args.handoff), "Recovering implementation needs a handoff file.")
            h = load_handoff(args.handoff)
            tip = repo.tip(old_lease["branch"], required=False)
            if tip:
                require(repo.ancestor(old_lease["start_sha"], tip),
                        "Recovery branch lost starting history; inspect manually.")
                task.update(checkpoint=tip, code_branch=old_lease["branch"])
            else:
                task["checkpoint"] = old_lease["start_sha"]
            task.update(status="paused", handoff=h, approval=None)
        else:
            task.update(status="review", approval=None)
        task.update(lease=None, recovery={"by": member, "at": now(), "reason": args.reason,
                                         "old_session": old_lease})
        return {"task": task}
    raise RelayError("Unknown operation.")


def initialize(repo, members, member, main):
    require(len(members) == 4 and len(set(members)) == 4
            and all(ID_RE.fullmatch(x) for x in members), "Configure four distinct member IDs.")
    require(member in members, "Initializer must be a member.")
    require(repo.tip(STATE_BRANCH, required=False) is None, "State branch already exists; use status.")
    repo.tip(main)
    state = {"format": 1, "revision": 0, "members": members, "main": main,
             "versions": {}, "tasks": {}, "events": []}
    event = {"id": uuid.uuid4().hex, "operation": "init", "member": member, "at": now()}
    sha = repo.publish(None, state, event)
    return {"operation_id": event["id"], "state_commit": sha, "state": state}


def mutate(repo, args):
    old, state = repo.read()
    state = copy.deepcopy(state)
    result = transition(repo, state, args)
    event = {"id": uuid.uuid4().hex, "operation": args.command, "member": args.member,
             "task": result["task"]["id"], "at": now()}
    sha = repo.publish(old, state, event)
    return {"operation_id": event["id"], "state_commit": sha, **result}


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", default=".")
    p.add_argument("--remote", default="origin")
    sub = p.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--members", nargs=4, required=True)
    init.add_argument("--member", required=True)
    init.add_argument("--main", default="main")
    status = sub.add_parser("status")
    status.add_argument("--task")
    status.add_argument("--operation")
    for name in ("add", "revise"):
        s = sub.add_parser(name)
        s.add_argument("--member", required=True)
        s.add_argument("--spec", required=True)
        if name == "add":
            s.add_argument("--blocked-reason", help="Register a task that cannot be claimed yet.")
        if name == "revise":
            s.add_argument("--reason", required=True)
    for name in ("claim", "pause", "block", "unblock", "submit", "begin-review", "approve",
                 "request-changes", "release-review", "complete", "recover"):
        s = sub.add_parser(name)
        s.add_argument("task")
        s.add_argument("--member", required=True)
        if name in {"pause", "block", "submit", "approve", "request-changes", "release-review"}:
            s.add_argument("--token", required=True)
        if name in {"pause", "block", "submit", "request-changes"}:
            s.add_argument("--handoff", required=True)
        if name in {"pause", "block", "submit"}:
            s.add_argument("--checkpoint", required=True)
        if name in {"block", "unblock", "release-review", "recover"}:
            s.add_argument("--reason", required=True)
        if name in {"approve", "complete"}:
            s.add_argument("--evidence", required=True)
        if name == "submit":
            s.add_argument("--pr", required=True)
        if name == "recover":
            s.add_argument("--expected-token", required=True)
            s.add_argument("--confirmed-stopped", action="store_true")
            s.add_argument("--handoff")
    return p


def main(argv=None):
    # Keep the JSON interface portable on Windows installations using a legacy
    # console encoding. All files and subprocess payloads are already UTF-8.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        args = parser().parse_args(argv)
        repo = Repo(args.repo, args.remote)
        if args.command == "init":
            result = initialize(repo, args.members, args.member, args.main)
        elif args.command == "status":
            sha, state = repo.read()
            if args.operation:
                result = {"operation_id": args.operation,
                          "observed": [e for e in state["events"] if e["id"] == args.operation],
                          "state_commit": sha}
            elif args.task:
                t = task_of(state, args.task)
                result = {"task": t, "effective_done": effective_done(state, args.task),
                          "waiting_on": waiting_on(state, t),
                          "version_problems": version_problems(state, t, t["status"] == "done"),
                          "downstream": downstream_tasks(state, t)}
            else:
                result = {"revision": state["revision"], "versions": state["versions"],
                          "tasks": [task_summary(state, t) for t in state["tasks"].values()]}
        else:
            result = mutate(repo, args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (RelayError, OSError, ValueError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
