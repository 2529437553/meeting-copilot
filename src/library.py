"""Only material explicitly selected by the operator enters the evidence index."""

from pathlib import Path
import os, re, json, datetime, uuid, difflib, hashlib, tempfile

ROOT = Path(__file__).resolve().parents[1]
DATA = Path.home() / "Library/Application Support/MeetingCopilot"
DEMO = json.loads((ROOT / "fixtures/demo.json").read_text())
KINDS = ["客户已确认", "历史讨论", "代码现状", "报价或合同原文", "待确认"]
SOURCE = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".go",
    ".java",
    ".swift",
    ".rb",
    ".rs",
    ".php",
    ".vue",
    ".cs",
    ".kt",
    ".m",
    ".cpp",
}
DOC = {".txt", ".md", ".srt", ".docx", ".pdf", ".xlsx"}
RISK = re.compile(
    r"(\.env|auth\.|private.?key|secret|password|credentials?|cookies?|session|token|\.pem|\.key|\.ssh|\.p12|database|production|\.sqlite|customer[_-]?data|\.min\.|备份|生产数据|密钥|账号|密码|订单明细|客户数据|导出数据|用户数据)",
    re.I,
)
SKIP = {
    "dist",
    "build",
    "node_modules",
    "target",
    "cache",
    "data",
    "vendor",
    "logs",
    "db",
    "storage",
    "archives",
    "temp",
    "tmp",
    "fixtures",
    "backups",
    "__pycache__",
    "customers",
    "uploads",
    "clients",
    "venv",
    "secrets",
    "config",
}
SENSITIVE = re.compile(
    r"(?:\b(?:sk-|AKIA|ghp_|Bearer\s+|eyJ)[\w.+/\-=]{9,}|(?:password|api[_ -]?key|token|secret|cookie|authorization|私钥|密钥|密码)\s*[:=：]|https?://\S+@\S+|-----BEGIN|\b1[3-9]\d{9}\b|[\w.\-]+@[\w.\-]+\.\w+)",
    re.I,
)


def safe(s):
    return isinstance(s, str) and bool(s.strip()) and not SENSITIVE.search(s)


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def atomic(path, txt):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        f.write(txt)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def read(path):
    if path.is_symlink():
        raise ValueError("不读取链接")
    return json.loads(path.read_text())


def write(path, obj):
    atomic(path, json.dumps(obj, ensure_ascii=False, indent=1))


def folder(pid):
    if not re.fullmatch("[0-9a-f]{32}", pid):
        raise ValueError("项目无效")
    path = DATA / pid
    if path.is_symlink() or DATA.is_symlink():
        raise ValueError("拒绝链接目录")
    return path


def projects():
    if DATA.is_symlink():
        raise ValueError("拒绝链接目录")
    rows = []
    for p in DATA.glob("*/index.json"):
        if not re.fullmatch("[0-9a-f]{32}", p.parent.name) or p.parent.is_symlink() or p.is_symlink():
            continue
        try:
            rows.append(dict(id=p.parent.name, name=read(p)["name"]))
        except (OSError, ValueError, KeyError):
            rows.append(dict(id=p.parent.name, name="索引异常，可尝试恢复"))
    return sorted(rows, key=lambda x: x["name"])


def create(name):
    name = name.strip()
    if not safe(name) or "\n" in name or any(p["name"].casefold() == name.casefold() for p in projects()):
        raise ValueError("请填写不重复的项目名")
    p = dict(id=uuid.uuid4().hex, name=name, evidence=[], sources={})
    save(p)
    return p


def get(pid):
    if pid == "demo":
        return dict(
            name=DEMO["project"],
            id=pid,
            sources={},
            evidence=[dict(e, enabled=True, where="内置虚构资料", date="演练版") for e in DEMO["evidence"]],
        )
    root = folder(pid)
    try:
        record = read(root / "index.json")
    except (ValueError, OSError):
        record = read(root / "previous.json")
        record["recovered"] = True
    if record["id"] != pid:
        raise ValueError("项目索引不一致")
    return record


def save(p):
    if p["id"] == "demo":
        raise ValueError("演练资料只读")
    dst = folder(p["id"]) / "index.json"
    if dst.exists() and not p.get("recovered"):
        prior = read(dst)
        if prior["id"] != p["id"]:
            raise ValueError("项目不一致")
        write(dst.with_name("previous.json"), prior)
    p.pop("recovered", None)
    write(dst, p)


def erase(pid):
    # Move only this generated project to Finder Trash, never delete imported sources.
    src = folder(pid)
    if not src.is_dir() or read(src / "index.json").get("id") != pid:
        raise ValueError("项目不存在")
    trash = Path.home() / ".Trash"
    dst = trash / ("需求会助手-" + pid + "-" + uuid.uuid4().hex[:6])
    if not trash.is_dir() or dst.exists():
        raise ValueError("请检查废纸篓权限")
    src.rename(dst)


def check_path(path, code=False):
    if not path.is_absolute() or path.resolve() != path or not path.exists():
        raise ValueError("请选择原文件，不能使用替身或链接")
    if (
        path == DATA
        or DATA in path.parents
        or any(a.startswith(".") or a.lower() in SKIP for a in path.parts[1:])
    ):
        raise ValueError("请避开隐藏目录、隐私资料及工具数据目录")
    if RISK.search(path.name):
        raise ValueError("请避开配置、密钥与数据目录")
    if code:
        home = Path.home()
        if (
            not path.is_dir()
            or path
            in [
                home,
                home / "Desktop",
                home / "Documents",
                home / "Downloads",
                home / "Documents/Codex",
                home / "Library",
                Path("/"),
                Path("/Users"),
                Path("/Volumes"),
            ]
            or path in home.parents
        ):
            raise ValueError("请指定单一项目的源码子目录")
    elif path.suffix.lower() not in DOC or not path.is_file():
        raise ValueError("请选择 TXT、SRT、MD、PDF、DOCX 或 XLSX")


def files(path):
    for parent, dirs, names in os.walk(path, followlinks=False):
        dirs[:] = sorted(
            n
            for n in dirs
            if not n.startswith(".")
            and n.lower() not in SKIP
            and not RISK.search(n)
            and not (Path(parent) / n).is_symlink()
        )
        for n in sorted(names):
            f = Path(parent) / n
            if (
                f.suffix.lower() in SOURCE
                and not n.startswith(".")
                and not RISK.search(n)
                and not f.is_symlink()
                and f.is_file()
            ):
                yield f


def signature(path, code):
    h = hashlib.sha256()
    for f in files(path) if code else [path]:
        st = f.stat()
        h.update(str((str(f), st.st_mtime_ns, st.st_size)).encode())
    return h.hexdigest()


def textrows(f):
    ext = f.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader

        for i, page in enumerate(PdfReader(f).pages, 1):
            for n, s in enumerate((page.extract_text() or "").splitlines(), 1):
                yield f"第{i}页 {n}行", s
    elif ext == ".docx":
        import docx

        doc = docx.Document(f)
        for i, p in enumerate(doc.paragraphs, 1):
            yield f"段{i}", p.text
        for i, t in enumerate(doc.tables, 1):
            for j, row in enumerate(t.rows, 1):
                yield f"表{i} 行{j}", " ".join(c.text for c in row.cells)
    elif ext == ".xlsx":
        from openpyxl import load_workbook

        book = load_workbook(f, read_only=True, data_only=True, keep_links=False)
        for sheet in book:
            for i, row in enumerate(sheet.values, 1):
                yield f"{sheet.title} 行{i}", " ".join(str(v) for v in row if v is not None)
        book.close()
    else:
        with f.open(encoding="utf-8-sig", errors="replace") as inp:
            for i, line in enumerate(inp, 1):
                yield f"L{i}", line


def segments(s, width=155):
    for i in range(0, len(s), width):
        yield s[i : i + width]


ACTION = re.compile(
    r"approve|reject|permission|publish|validate|limit|quota|assert|raise |throw |forbidden|denied|retry|duplicate|submit|require|check|return.+error|审批|上架|校验|权限|限额|失败|重复|验证|拒绝|重试|不允许|不可|通过|必须|最多|验收|上线|测试",
    re.I,
)
SYMBOL = re.compile(
    r"(?:(?:func|function|class|def|fn|const|let|public|private)\s+)(?:\w+\s+)?([$\w]+)|^\s*(\w+)\s*\([^)]*\)\s*\{"
)


def action(s):
    words = [
        ("权限与审批", "approv|permission|审核|审批|权限"),
        ("发布条件", "publish|发布|上架"),
        ("容量限制", "limit|quota|上限|最多|限额"),
        ("去重", "duplicate|重复"),
        ("失败处理", "reject|raise |throw|forbidden|denied|error|失败|拒绝|不可"),
        ("验证方式", "assert|test|验证|测试|验收"),
        ("重试", "retry|重试"),
    ]
    return "、".join(name for name, pat in words if re.search(pat, s, re.I)) or "业务校验"


def recheck(e):
    if not e.get("file"):
        return True
    try:
        root = Path(e["src"])
        check_path(root, True)
        file = root / e["file"]
        if file.resolve() != file or root not in file.parents:
            return False
        for i, line in textrows(file):
            if i == "L" + str(e["line"]):
                return e["digest"] == hashlib.sha256(" ".join(line.split()).encode()).hexdigest()
    except (OSError, ValueError):
        pass
    return False


def extract(path, kind):
    code = kind == "代码现状"
    check_path(path, code)
    data = []
    stamp = now()
    for f in files(path) if code else [path]:
        symbol = ""
        rel = str(f.relative_to(path)) if code else f.name
        for loc, line in textrows(f):
            s = " ".join(line.split())
            if not safe(s) or len(s) < 3 or re.search(r"\b[A-Za-z0-9+/=_-]{40,}\b", s):
                continue
            if code:
                m = SYMBOL.search(line)
                if m:
                    symbol = next(x for x in m.groups() if x)
                if not ACTION.search(s) or len(s) > 600:
                    continue
            for i, t in enumerate(segments(s)):
                where = f"{rel} {loc} {symbol}".strip() + (" 续" + str(i) if i else "")
                entry = dict(text=t, where=where, date=stamp, enabled=True, kind=kind)
                if code:
                    entry["line"] = int(loc[1:])
                    entry["file"] = rel
                    entry["digest"] = hashlib.sha256(s.encode()).hexdigest()
                    entry["text"] = "代码显示 · " + action(s) + " ｜ " + t
                data.append(entry)
    if not data:
        raise ValueError("没有可提取的依据。扫描件需先转文字，或手动摘录")
    return data, signature(path, code)


def add(p, kind, text="", path=None):
    if kind not in KINDS:
        raise ValueError("请选择证据类型")
    if path:
        src = str(path)
        rows, version = extract(path, kind)
        if p["sources"].get(src) == dict(version=version, kind=kind):
            raise ValueError("已导入同一版本")
        p["sources"][src] = dict(version=version, kind=kind)
        for e in p["evidence"]:
            if e.get("src") == src:
                e["enabled"] = False
    else:
        if not safe(text):
            raise ValueError("请填写脱敏的简短依据")
        rows = [
            dict(text=s, kind=kind, date=now(), where="手动摘录", enabled=True)
            for s in segments(text.strip())
        ]
        src = ""
    for e in rows:
        e.update(id="E" + str(1 + len(p["evidence"])), src=src)
        p["evidence"].append(e)
    save(p)
    return len(rows)


def changed(p):
    result = []
    for src, record in p["sources"].items():
        try:
            path = Path(src)
            code = record["kind"] == KINDS[2]
            check_path(path, code)
            if signature(path, code) != record["version"]:
                result.append(path.name)
        except Exception:
            result.append(Path(src).name)
    return result


def relevant(text, rows):
    def grams(s):
        t = re.sub(r"[^\w]", "", s.lower())
        return set(t[i : i + 2] for i in range(len(t) - 1))

    g = grams(text)

    def score(e):
        s = e["text"]
        synonyms = [
            "审批|审核|发布|草稿|上架|发到|approve|publish",
            "数量|批|件|上限|限额|limit",
            "演示|上线|交付|延期",
            "重复|覆盖|跳过|duplicate",
        ]
        return len(g & grams(s)) + sum(
            3 for pat in synonyms if re.search(pat, s, re.I) and re.search(pat, text, re.I)
        )

    ranked = sorted(((score(e), e) for e in rows if e["enabled"]), key=lambda x: -x[0])
    return [row for v, row in ranked if v > 0][:6]


def transcript(path):
    check_path(path)
    if path.suffix.lower() not in (".srt", ".txt"):
        raise ValueError("请选择 TXT 或 SRT")
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    stamp = ""
    result = []
    for l in lines:
        l = l.strip()
        if not l or l.isdecimal():
            continue
        if "-->" in l:
            stamp = l.split("-->")[0].strip()
            continue
        t = re.search(r"\d{1,2}:\d\d(?::\d\d)?(?:[.,]\d+)?", l)
        if t:
            stamp = t[0]
            l = l.replace(t[0], "").strip(" []【】")
        m = re.match(r"([^:：]{1,30})[:：](.+)", l)
        who, s = m.groups() if m else ("身份待核", l)
        result.append(f"{stamp or '缺时间'} {who}  {s}")
        if path.suffix.lower() == ".txt":
            stamp = ""
    if not result:
        raise ValueError("没有可比对的文字")
    return result


def compare(path, events):
    old = [f"{e['stamp']} {e['speaker']}  {e['text']}" for e in events]
    return (
        "\n".join(
            difflib.unified_diff(old, transcript(path), fromfile="本场记录", tofile="导入原稿", lineterm="")
        )
        or "未发现文字差异"
    )
