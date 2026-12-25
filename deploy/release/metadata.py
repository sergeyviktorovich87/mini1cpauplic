"""Resolve a reviewed Mini1C sequential release from exact git objects.

Run before any packaging or signing. Only canonical values are written to the
GitHub outputs; workflow dispatch values and push metadata are never commands.
"""
import argparse
import ast
import re
import subprocess
from pathlib import Path

SHA = re.compile(r"[a-f0-9]{40}")
VERSION = re.compile(r"(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})-alpha(?:([1-9][0-9]{0,5}))?")


def git(*args):
    return subprocess.check_output(["git", *args])


def key(version):
    m = VERSION.fullmatch(version)
    if not m:
        raise ValueError("invalid pilot version")
    return tuple(int(part or 0) for part in m.groups())


def commit_sha(value):
    if not SHA.fullmatch(value) or value == "0" * 40:
        raise ValueError("full nonzero commit required")
    if git("rev-parse", "--verify", value + "^{commit}").decode().strip() != value:
        raise ValueError("exact commit required")
    return value


def version_from_commit(commit):
    commit_sha(commit)
    tree = ast.parse(git("show", commit + ":ledger/views.py"))
    values = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        try:
            value = ast.literal_eval(node)
        except (ValueError, TypeError, SyntaxError):
            continue
        if value.get("status") == "ok" and value.get("service") == "Mini1C":
            values.append(value.get("version"))
    if len(values) != 1 or not isinstance(values[0], str):
        raise ValueError("exactly one health version marker required")
    version = values[0]
    key(version)
    installer = git("show", commit + ":deploy/update-pilot.sh").decode("utf-8")
    if re.findall(r"^target=([^\r\n]+)$", installer, re.M) != [version]:
        raise ValueError("installer version mismatch")
    return version


def resolve(event, head, before, previous_commit, explicit_head="", explicit_version="", explicit_previous=""):
    head = commit_sha(head)
    if git("rev-parse", "HEAD").decode().strip() != head:
        raise ValueError("checkout does not match workflow source")
    if event == "push":
        old = commit_sha(before)
        # Do not silently package a multi-commit push or merge against an older
        # unrelated image. Main's immediate first parent is the tested base.
        if git("rev-parse", head + "^1").decode().strip() != old:
            raise ValueError("push must advance main by one first-parent commit")
    elif event == "workflow_dispatch":
        if commit_sha(explicit_head) != head:
            raise ValueError("manual reviewed commit must equal workflow HEAD")
        old = commit_sha(previous_commit)
    else:
        raise ValueError("unsupported event")
    if old == head or subprocess.run(
        ["git", "merge-base", "--is-ancestor", old, head], check=False
    ).returncode != 0:
        raise ValueError("predecessor must be an earlier ancestor")
    old_version = version_from_commit(old)
    version = version_from_commit(head)
    if event == "workflow_dispatch":
        if (explicit_version, explicit_previous) != (version, old_version):
            raise ValueError("manual versions differ from exact source")
    if event == "push" and version == old_version:
        return {"release": "false"}
    a, b = key(old_version), key(version)
    if b[:3] != a[:3] or b[3] != a[3] + 1:
        raise ValueError("release must be the immediate next alpha in same series")
    return {
        "release": "true", "version": version, "previous_version": old_version,
        "reviewed_sha": head, "previous_sha": old,
    }


def main():
    parser = argparse.ArgumentParser()
    for name in ("event", "head", "before", "previous_commit", "explicit_head",
                 "explicit_version", "explicit_previous"):
        parser.add_argument("--" + name.replace("_", "-"), default="")
    parser.add_argument("--output", required=True, type=Path)
    args = vars(parser.parse_args())
    output = args.pop("output")
    values = resolve(**args)
    with output.open("a", encoding="ascii") as f:
        for name, value in values.items():
            f.write(f"{name}={value}\n")
    print("MINI1C_RELEASE_METADATA", values["release"])


if __name__ == "__main__":
    main()
