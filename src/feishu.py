"""Read-only Feishu user route. No token files or customer logs."""

from library import ROOT
import re, subprocess, json, datetime, time, math

CLI = ROOT / "node_modules/@larksuite/cli/bin/lark-cli"


class FeedFailure(Exception):
    pass


def flag(err):
    s = str(err).lower()
    if re.search("20001|meeting_end|会议已结束", s):
        return "已散会"
    if "not_configured" in s or "not configured" in s:
        return "飞书应用尚未配置，请先完成接入"
    if re.search("rate.limit|频控|429|too many|99991400", s):
        return "飞书限流，稍后重连"
    if re.search("page.token|page token|cursor|游标", s):
        return "游标失效"
    if re.search("user.left|not.in.meeting|已离会|不在会", s):
        return "已离会"
    if re.search("auth|permission|scope|403|401|9999|权限", s):
        return "飞书未授权或会议权限不足"
    if "20002" in s:
        return "飞书会议不可用，请重新选择"
    return "飞书连接异常，正在重连"


def unwrap(raw, exitcode=0):
    if (
        exitcode
        or not isinstance(raw, dict)
        or raw.get("ok") is False
        or raw.get("error")
        or str(raw.get("code", 0)) != "0"
    ):
        raise FeedFailure(flag(raw))
    body = raw.get("data", raw)
    if not isinstance(body, dict) or str(body.get("code", 0)) != "0" or body.get("error"):
        raise FeedFailure(flag(body))
    return body


def run(args, stop=None):
    if not CLI.is_file():
        raise FeedFailure("尚未安装飞书 CLI，请先打开接入与授权")
    proc = subprocess.Popen(
        [str(CLI), "vc", *args, "--as", "user", "--format", "json"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
    )
    start = time.monotonic()
    while True:
        if (stop and stop.is_set()) or time.monotonic() - start > 18:
            proc.kill()
            proc.communicate()
            raise FeedFailure("飞书连接异常，正在重连")
        try:
            out, err = proc.communicate(timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            continue
    try:
        obj = json.loads(out or err)
    except ValueError:
        raise FeedFailure(flag(err or out))
    return unwrap(obj, proc.returncode)


def active():
    rows = run(["+meeting-list-active"]).get("meetings")
    if not isinstance(rows, list):
        raise FeedFailure("飞书会议列表格式变化，已停止")
    return [
        dict(
            id=str(m["meeting_id"]),
            title=str(m.get("meeting_title") or m.get("topic") or "未命名会议"),
            number=str(m.get("meeting_no") or ""),
        )
        for m in rows
        if re.fullmatch(r"[1-9][0-9]{9,}", str(m.get("meeting_id", "")))
    ]


def stamp(v):
    if not v:
        return 0
    try:
        x = int(v)
        if x > 1000000000000:
            return x
        if x > 1000000000:
            return x * 1000
    except Exception:
        try:
            return int(datetime.datetime.fromisoformat(str(v)).timestamp() * 1000)
        except ValueError:
            pass
    return 0


FORMAT = "飞书事件格式变化，已停止解析"


class Feed:
    def __init__(self, mid, floor, identity=None, resumed=False):
        if not re.fullmatch("[1-9][0-9]{9,}", mid):
            raise FeedFailure("需要选择正确的会议 ID")
        self.mid = mid
        self.identity = identity
        self.floor = floor
        self.cursor = ""
        self.overlap = floor
        self.seen = {}
        self.finished = False
        self.resumed = resumed
        self.cutoff = 0

    def parse(self, body, receipt):
        meeting = body.get("meeting") or {}
        if meeting.get("id") and str(meeting["id"]) != self.mid:
            raise FeedFailure("会议已变化，采集停止")
        ident = body.get("identity") or {}
        user = ident.get("id")
        if not user or ident.get("participant_type") == "bot" or self.identity and self.identity != user:
            raise FeedFailure("飞书身份缺失或已变化，采集停止")
        self.identity = user
        if not isinstance(body.get("events"), list) or not isinstance(body.get("has_more"), bool):
            raise FeedFailure(FORMAT)
        ended = meeting.get("status") == "ended"
        if ended:
            self.cutoff = stamp(meeting.get("end_time")) or self.floor
        rows = []
        for e in body["events"]:
            kind = e.get("event_type")
            payload = e.get("payload") or {}
            if not kind:
                raise FeedFailure(FORMAT)
            if kind == "participant_left":
                for it in payload.get("participant_left_items", []):
                    if (
                        str(it.get("leave_reason")) == "2"
                        or (it.get("participant") or {}).get("id") == user
                        or it.get("user_id") == user
                    ):
                        ended = True
                        self.cutoff = stamp(it.get("leave_time")) or stamp(e.get("event_time")) or self.floor
                        break
                if ended:
                    break
            if kind in ("meeting_ended", "meeting_end"):
                ended = True
                self.cutoff = stamp(e.get("event_time")) or self.floor
                break
            if kind != "transcript_received":
                continue
            if not isinstance(payload.get("transcript_received_items"), list):
                raise FeedFailure(FORMAT)
            for i, item in enumerate(payload["transcript_received_items"]):
                s = item.get("text")
                sp = item.get("speaker") or {}
                if not isinstance(s, str) or not isinstance(sp, dict):
                    raise FeedFailure(FORMAT)
                if not s.strip():
                    continue
                ms = stamp(item.get("start_time_ms"))
                when = stamp(e.get("event_time"))
                if (self.resumed and not ms) or (ms or when or receipt) < self.floor:
                    continue
                sid = sp.get("id") or sp.get("user_name") or "未知"
                key = (
                    item.get("transcript_id")
                    or item.get("sentence_id")
                    or (
                        f"{sid}/{ms}"
                        if ms
                        else (str(e.get("event_id")) + "/" + str(i) if e.get("event_id") else None)
                    )
                )
                if not key:
                    raise FeedFailure(FORMAT)
                rows.append(
                    dict(
                        key=str(key),
                        speaker=sp.get("user_name") or "身份待核",
                        text=s.strip(),
                        ms=ms or receipt,
                        receipt=not ms,
                        order=when or receipt,
                        received=receipt,
                    )
                )
        if self.cutoff:
            rows = [r for r in rows if r["ms"] < self.cutoff]
        return rows, ended

    def poll(self, stop, call=run):
        if stop.is_set() or self.finished:
            return []
        cursor = self.cursor
        seen = set()
        batch = []
        ended = False
        last = cursor
        while not stop.is_set():
            if cursor in seen:
                raise FeedFailure("游标失效")
            seen.add(cursor)
            flags = ["--page-token", cursor] if cursor else ["--start", str(math.ceil(self.overlap / 1000))]
            page = call(["+meeting-events", "--meeting-id", self.mid, *flags, "--page-all"], stop)
            if stop.is_set():
                return []
            items, end = self.parse(page, int(time.time() * 1000))
            batch += items
            ended |= end
            cursor = page.get("page_token") or ""
            if not isinstance(cursor, str):
                raise FeedFailure(FORMAT)
            last = cursor or last
            if not page["has_more"] or ended:
                break
            if not cursor:
                raise FeedFailure("游标失效")
        if stop.is_set():
            return []
        rows = []
        for r in sorted(batch, key=lambda x: (x["ms"], x["order"])):
            if self.cutoff and r["ms"] >= self.cutoff:
                continue
            key = r["key"]
            prev = self.seen.get(key)
            if prev and (
                prev["order"] > r["order"] or (prev["text"], prev["speaker"]) == (r["text"], r["speaker"])
            ):
                continue
            r["change"] = "修订" if prev else "新增"
            self.seen[key] = r
            rows.append(r)
            self.overlap = max(self.overlap, r["ms"] - 15000)
        self.cursor = last
        self.finished = ended
        return rows

    def loop(self, stop, send):
        quiet = time.monotonic()
        delay = 5
        recovered = False
        while not stop.is_set() and not self.finished:
            try:
                rows = self.poll(stop)
                if stop.is_set():
                    return
                if rows:
                    quiet = time.monotonic()
                send(
                    "poll",
                    rows=rows,
                    identity=self.identity,
                    msg="已连接 · 暂无新转写，请检查 AI 总结"
                    if time.monotonic() - quiet > 50
                    else "飞书已连接",
                    ended=self.finished,
                )
                if self.finished:
                    return
                delay = 5
                recovered = False
            except FeedFailure as exc:
                msg = str(exc)
                if msg == "游标失效" and not recovered:
                    self.cursor = ""
                    recovered = True
                    send("status", msg="游标已重置，重读最近片段")
                    continue
                done = msg in ("已散会", "已离会")
                fatal = not ("重连" in msg)
                send("status", msg=msg, ended=done, fatal=fatal)
                if fatal:
                    return
                delay = min(delay * 2, 60)
            except Exception:
                send("status", msg=FORMAT, fatal=True)
                return
            stop.wait(delay)
