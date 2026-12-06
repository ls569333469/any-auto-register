"""核对 docs 与关键代码文件：最后修改者是谁（我=xueqiu2026 / 他人=ls569333469）。"""
import subprocess
from pathlib import Path

ROOT = Path(r"D:/Axiangmu/Snow Auto Register")
ME = "xueqiu2026"
OTHER = "ls569333469"


def git(*args) -> str:
    return subprocess.run(["git", "-c", "core.quotepath=false", *args],
                          cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace").stdout.strip()


def last_author(path: str) -> tuple:
    out = git("log", "-1", "--pretty=format:%an|%h|%ad|%s", "--date=format:%m-%d %H:%M", "--", path)
    if not out:
        return ("(未跟踪)", "", "", "")
    parts = out.split("|", 3)
    return tuple(parts + [""] * (4 - len(parts)))


def main() -> int:
    print("=== docs 目录：按最后修改者分组 ===\n")
    docs = sorted((ROOT / "docs").glob("*"))
    mine, others, untracked = [], [], []
    for path in docs:
        if path.is_dir():
            continue
        rel = path.relative_to(ROOT).as_posix()
        author, sha, date, subj = last_author(rel)
        item = (path.name, sha, date, subj[:52])
        if author == ME:
            mine.append(item)
        elif author == OTHER:
            others.append(item)
        else:
            untracked.append((path.name, author, sha, date))

    print(f"【他写的/他最后修改的】共 {len(others)} 个：")
    for name, sha, date, subj in others:
        print(f"  {name}")
        print(f"      {sha} {date}  {subj}")

    print(f"\n【我最后修改的】共 {len(mine)} 个（只列最近 10 个）：")
    for name, sha, date, subj in mine[:10]:
        print(f"  {name:48} {sha} {date}")

    if untracked:
        print(f"\n【其它作者/未跟踪】共 {len(untracked)} 个：")
        for name, author, sha, date in untracked:
            print(f"  {name:48} {author} {sha} {date}")

    print("\n=== 关键代码文件的最后修改者 ===")
    for rel in ("core/base_mailbox.py", "platforms/muse/app_protocol.py",
                "platforms/muse/app_registration_engine.py", "platforms/muse/batch.py",
                "platforms/muse/advance.py", "platforms/muse/live_state.py",
                "api/tasks.py", "api/mailtd.py", "tools/extract_request_fields.py",
                "tools/build_final_spec_doc.py"):
        author, sha, date, subj = last_author(rel)
        flag = "★他人" if author == OTHER else ("" if author == ME else "?")
        print(f"  {rel:46} {author:14} {sha} {date} {flag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
