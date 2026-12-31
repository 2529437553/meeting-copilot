"""Project-scoped readback and append-only post-meeting drafts."""

import datetime
import json
import os
import re
import tempfile

import library

RECORD = "本场逐字稿.json"
NOTES = "本机摘记.md"
REPORTS = ("客户确认稿.md", "内部变更与验收.md")
KEY = re.compile(r"(\d{4}-\d\d-\d\d)/([0-9a-f]{32})")


def base(pid):
    if library.DATA.is_symlink():
        raise ValueError("记录目录不可用")
    path = (
        library.DATA / "temporary"
        if not pid or pid == "temporary"
        else (library.DATA / "demo" if pid == "demo" else library.folder(pid))
    )
    if path.is_symlink():
        raise ValueError("不读取链接目录")
    return path


def locate(pid, key):
    m = KEY.fullmatch(key)
    if not m:
        raise ValueError("请选择本项目的历史会议")
    day = base(pid) / m[1]
    target = day / m[2]
    if day.is_symlink() or target.is_symlink() or not target.is_dir():
        raise ValueError("会议目录不可用")
    return target


def valid(p):
    return p.is_file() and not p.is_symlink() and p.stat().st_nlink == 1


def text(p):
    if not valid(p):
        raise ValueError("记录不完整或包含文件链接")
    return p.read_text(encoding="utf-8")


def recent(pid):
    root = base(pid)
    if not root.exists():
        return []
    entries = []
    # Do not follow a symlink into another project, even just to list metadata.
    for d in root.iterdir():
        if d.is_symlink() or not re.fullmatch(r"\d{4}-\d\d-\d\d", d.name) or not d.is_dir():
            continue
        for p in d.iterdir():
            if p.is_symlink() or not p.is_dir() or not re.fullmatch(r"[0-9a-f]{32}", p.name):
                continue
            try:
                report = p / REPORTS[1]
                if not valid(report):
                    continue
                name = report.open(encoding="utf-8")
                with name:
                    title = name.readline(260).strip().removeprefix("# ").removesuffix(" · 内部变更与验收")
                when = (
                    report.stat().st_birthtime
                    if hasattr(report.stat(), "st_birthtime")
                    else report.stat().st_mtime
                )
                entries.append(
                    dict(
                        key=d.name + "/" + p.name,
                        day=d.name,
                        name=title or "未命名会议",
                        at=when,
                        kept=valid(p / RECORD),
                    )
                )
            except (OSError, UnicodeError):
                continue
    return sorted(entries, key=lambda e: (e["day"], e["at"]), reverse=True)


def read_session(pid, key):
    root = locate(pid, key)
    reports = [text(root / f) for f in REPORTS]
    events = []
    if (root / RECORD).exists():
        raw = json.loads(text(root / RECORD))
        if not isinstance(raw, list):
            raise ValueError("逐字稿格式异常")
        seen = set()
        for e in raw:
            if (
                not isinstance(e, dict)
                or any(not isinstance(e.get(k), str) for k in ("id", "speaker", "text", "stamp"))
                or not re.fullmatch(r"A[1-9]\d*", e["id"])
                or e["id"] in seen
            ):
                raise ValueError("逐字稿格式或发言编号异常")
            seen.add(e["id"])
            events.append({k: e[k] for k in ("id", "stamp", "speaker", "text")} | {"tag": e.get("tag", "")})
    notes = text(root / NOTES) if (root / NOTES).exists() else ""
    latest = max((p for p in root.glob("会议纪要*.md") if valid(p)), key=lambda p: p.stem, default=None)
    gaps = reports[1].partition("## 记录缺口\n")[2].strip()
    gaps = [line for line in gaps.splitlines() if line.startswith("- ") and "未标记缺口" not in line]
    return root, reports, events, gaps, notes, text(latest) if latest else ""


def save_minutes(pid, key, content):
    # Publish a complete draft under a new name. Never replace an edited/local version.
    root = locate(pid, key)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    dest = root / ("会议纪要-" + stamp + ".md" if (root / "会议纪要.md").exists() else "会议纪要.md")
    with tempfile.NamedTemporaryFile(dir=root, mode="w", encoding="utf-8", delete=True) as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
        os.link(f.name, dest)
    return dest
