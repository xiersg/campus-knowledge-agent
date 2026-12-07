"""备份 SQLite 数据库，保留最近 N 份，供 systemd timer 每天执行。"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from campus_agent.config import db_path


def main() -> None:
    parser = argparse.ArgumentParser(description="备份校园知识咨询的 SQLite 数据库")
    parser.add_argument("--dest", default=str(db_path().parent / "backups"), help="备份目录")
    parser.add_argument("--keep", type=int, default=7, help="保留最近多少份（默认 7 份）")
    args = parser.parse_args()

    source = db_path()
    if not source.exists():
        raise SystemExit(f"数据库不存在：{source}")
    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)

    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = dest / f"campus-{stamp}.db"
    suffix = 1
    while target.exists():
        target = dest / f"campus-{stamp}-{suffix}.db"
        suffix += 1
    src = sqlite3.connect(source)
    dst = sqlite3.connect(target)
    try:
        with dst:
            src.backup(dst)
    finally:
        dst.close()
        src.close()

    check = sqlite3.connect(target)
    try:
        healthy = check.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        check.close()
    if not healthy:
        target.unlink(missing_ok=True)
        raise SystemExit("备份文件完整性校验失败，已删除")

    kept = sorted(dest.glob("campus-*.db"))
    for old in kept[: -args.keep]:
        old.unlink()
    print(
        f"已备份 {source} -> {target}"
        f"（{target.stat().st_size} 字节，目录现有 {min(len(kept), args.keep)} 份，保留最近 {args.keep} 份）"
    )


if __name__ == "__main__":
    main()
