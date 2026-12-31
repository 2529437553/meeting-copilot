from meeting import chat, inj, clean, match, clock, public, validate, topic, merge_state, speech, docs
from library import (
    DATA,
    DEMO,
    projects,
    get,
    create,
    erase,
    add,
    changed,
    save,
    now,
    folder,
    safe,
    recheck,
    relevant,
    write,
    atomic,
    compare,
)
from pathlib import Path
import base64, queue, threading, sys, time, datetime, json, uuid, os
import tempfile, shutil
from analyst import Analyst, Unavailable
import archive, minutes
from postmeeting import PostMeeting
from feishu import Feed, FeedFailure, active


def bg(fn):
    threading.Thread(target=fn, daemon=True).start()


def output(d):
    print(json.dumps(d, ensure_ascii=False, separators=(",", ":")), flush=True)


def ms():
    return int(time.time() * 1000)


def launch_speech(stop, pcm, send):
    from speech import Decoder, ROOT as model_root

    if any(
        not (model_root / name).is_file()
        for name in (
            "live/encoder.int8.onnx",
            "live/decoder.int8.onnx",
            "live/tokens.txt",
            "final/model.int8.onnx",
            "final/tokens.txt",
        )
    ):
        send(
            "status",
            msg="请先在项目目录运行 .venv/bin/python scripts/models.py 下载语音模型，再恢复",
            fatal=True,
        )
        return

    try:
        d = Decoder()
        send("micReady")
        while not stop.is_set():
            try:
                data = pcm.get(timeout=0.3)
            except queue.Empty:
                continue
            s = d.feed(data)
            if s:
                send("phrase", text=s)
    except Exception:
        send("status", msg="语音模型载入或识别失败，可结束后改为手记", fatal=True)


class Controller:
    def __init__(self, out=output):
        self.out = out
        self.q = queue.Queue()
        self.phase = "home"
        self.pid = ""
        self.project = None
        self.session = ""
        self.libraryRev = 0
        self.listing = []
        self.busyLib = False
        self.generation = 0
        self.busy = False
        self.client = None
        self.stop = None
        self.pcm = None
        self.meetingPath = None
        self.capture = ""
        self.stale = []
        self.post = None

    def msg(self, text):
        self.out(dict(notice=text))

    def job(self, fn, name):
        pid = self.pid
        rev = self.libraryRev
        self.busyLib = True

        def worker():
            try:
                self.q.put(dict(op="_job", rev=rev, pid=pid, job=name, value=fn()))
            except Exception as exc:
                self.q.put(
                    dict(
                        op="_job",
                        rev=rev,
                        pid=pid,
                        job=name,
                        error=str(exc)
                        if type(exc) in (ValueError, FeedFailure)
                        else "无法读取，请检查格式与本机权限",
                    )
                )

        bg(worker)

    def home(self, pid=None):
        if self.phase == "live":
            raise ValueError("请先结束当前会议")
        if self.post:
            self.post.stop()
        self.post = None
        self.phase = "home"
        self.session = ""
        self.reports = []
        self.title = ""
        self.identity = None
        self.keys = {}
        self.mid = ""
        self.events = []
        self.issues = []
        self.facts = []
        self.cloud = {}
        self.marks = {}
        self.pending = []
        self.meetingPath = None
        self.capture = ""
        self.listing = []
        self.stale = []
        self.busyLib = False
        self.libraryRev += 1
        self.pid = pid or ""
        self.project = get(pid) if pid else None
        if self.project and self.project.get("recovered"):
            self.msg("当前索引损坏，已读上次备份。请核对后保存")
        if self.project and self.project["sources"]:
            self.job(lambda p=self.project: changed(p), "refresh")
        self.state()

    def state(self):
        d = dict(
            phase=self.phase,
            session=self.session,
            pid=self.pid,
            name=(self.project or {}).get("name", ""),
            busyLib=self.busyLib,
        )
        if self.phase == "home":
            d.update(
                projects=projects(),
                meetings=self.listing,
                stale=self.stale,
                evidence=[
                    {k: v for k, v in x.items() if k != "src"}
                    for x in (self.project or {}).get("evidence", [])
                ],
            )
        elif self.phase == "after":
            d.update(
                title=self.title,
                events=self.events,
                total=len(self.events),
                keep=self.keep,
                reports=self.reports,
                exported=bool(self.meetingPath),
                post=self.post.view(self.events),
                stats=self.stats,
                cloud=False,
                busy=False,
                paused=False,
                issues=[],
                facts=[],
            )
        else:
            cited = {i for q in self.issues for i in q["history"]}
            d.update(
                source=self.source,
                title=self.title,
                paused=self.paused,
                live=self.capture,
                cloud=self.enabled,
                mode=self.economy,
                busy=self.busy,
                problem=self.error,
                waiting=bool(self.pending),
                idx=self.idx,
                events=self.events,
                total=len(self.events),
                stats=self.stats,
                keep=self.keep,
                issues=self.issues,
                facts=self.facts,
                evidence=[x for x in self.project["evidence"] if x["id"] in cited],
                gaps=self.gaps,
                closing=speech(self.issues, self.facts),
                version=self.version,
            )
        self.out(dict(state=d))

    def interruptAnalysis(self):
        if self.busy:
            self.stats["unknown"] += 1
            self.stats["seconds"] = round(self.stats["seconds"] + time.monotonic() - self.requestStart, 2)
        if self.client:
            client = self.client
            self.client = None
            client.close()
        self.busy = False
        self.pending = []
        self.force = False

    def cancel(self):
        if self.post:
            self.post.stop()
        self.generation += 1
        if self.stop:
            self.stop.set()
        self.stop = None
        self.pcm = None
        self.interruptAnalysis()

    def start(self, x):
        if self.phase != "home" or self.busyLib:
            raise ValueError("请等待当前操作结束")
        mode = x["source"]
        if mode not in ("step", "timed", "manual", "mic", "feishu"):
            raise ValueError("来源无效")
        demo = mode in ("step", "timed")

        if not demo and mode != "manual" and not x.get("consent"):
            raise ValueError("需要参会人同意再采集")
        if x.get("cloud") and not x.get("reviewed"):
            raise ValueError("请先核对云端分析范围")
        if mode == "feishu" and not any(m["id"] == x.get("mid") for m in self.listing):
            raise ValueError("请先选择一场飞书会议")
        if demo:
            self.pid = "demo"
            self.project = get("demo")
        elif not self.project:
            self.pid = "temporary"
            self.project = dict(id=self.pid, name="临时会议", evidence=[], sources={})
        self.session = uuid.uuid4().hex
        self.phase = "live"
        self.version = 0
        self.events = []
        self.issues = []
        self.facts = []
        self.cloud = {}
        self.marks = {}
        self.gaps = []
        self.arrivals = {}
        self.source = mode
        self.mid = x.get("mid", "")
        self.identity = None
        self.keys = {}
        self.mic = x.get("device", "")
        self.title = (
            "范围确认 · 虚构演练" if demo else (x.get("title", "").strip() or "需求会 " + now()[11:16])
        )
        self.keep = bool(x.get("keep"))
        self.enabled = bool(x.get("cloud"))
        self.economy = bool(x.get("economy"))
        self.stats = dict(calls=0, seconds=0, tokens=None, unknown=0, latency=[], feed=[])
        self.paused = False
        self.busy = False
        self.force = False
        self.error = ""
        self.idx = 0
        self.pending = []
        self.lastRequest = 0
        self.startTime = time.monotonic()
        self.nextRetry = 0
        self.budgeted = False
        self.known = {}
        self.attempt = 0
        self.requestStart = 0
        self.beginCapture()
        if mode == "step":
            self.advance()
        else:
            self.state()

    def beginCapture(self):
        self.generation += 1
        gen = self.generation
        stop = self.stop = threading.Event()

        def send(kind, **kw):
            if not stop.is_set():
                self.q.put(dict(op="_in", channel=gen, kind=kind, **kw))

        self.capture = {
            "manual": "仅手记",
            "step": "逐句演练",
            "timed": "按原间隔回放",
            "mic": "加载离线模型…",
            "feishu": "正在连接飞书…",
        }[self.source]
        if self.source == "mic":
            self.pcm = queue.Queue(maxsize=200)
            bg(lambda pcm=self.pcm: launch_speech(stop, pcm, send))
        if self.source == "feishu":
            feed = Feed(self.mid, ms(), self.identity, resumed=bool(self.gaps))
            bg(lambda: feed.loop(stop, send))

    def receive(self, x):
        if self.paused or self.phase != "live" or x["channel"] != self.generation:
            return
        kind = x["kind"]
        if kind == "micReady":
            self.capture = "等待麦克风授权"
            self.out(dict(micStart=self.mic, channel=self.generation))
        elif kind == "phrase":
            return self.ingest(
                x["text"], "现场发言人待核", stamp=clock(time.monotonic() - self.startTime) + " 收到"
            )
        elif kind in ("poll", "status"):
            self.capture = x["msg"]
            if kind == "poll":
                self.identity = x["identity"]
                for r in x["rows"]:
                    stamp = datetime.datetime.fromtimestamp(r["ms"] / 1000).strftime("%H:%M:%S") + (
                        " 收到" if r["receipt"] else ""
                    )
                    if not r["receipt"]:
                        self.stats["feed"].append(round((r["received"] - r["ms"]) / 1000, 2))
                    self.ingest(
                        r["text"], r["speaker"], stamp=stamp, key=r["key"], order=r["ms"], render=False
                    )
            if x.get("ended"):
                return self.finish()
            if x.get("fatal"):
                self.gaps.append(self.capture)
                return self.pause()
        self.state()

    def advance(self):
        if self.idx >= len(DEMO["events"]) or self.paused or self.busy and self.source == "step":
            return
        x = DEMO["events"][self.idx]
        self.idx += 1
        self.ingest(x["text"], x["speaker"], stamp=clock(x["sec"]))
        if self.source == "step" and self.enabled and self.pending:
            self.force = True

    def ingest(self, text, speaker, stamp="", key="", order=0, tag="", render=True, edit=None):
        text = text.strip()
        if not text:
            return
        if self.phase != "live" or self.paused:
            raise ValueError("当前未在记录")
        speaker = speaker.strip() or "身份待核"
        eid = edit or self.keys.get(key)
        old = next((r for r in self.events if r["id"] == eid), None)
        if edit and not old:
            raise ValueError("找不到原句")
        if old and (old["speaker"], old["text"], old["tag"]) == (speaker, text, tag):
            return
        if not old:
            old = dict(
                id="A" + str(len(self.events) + 1),
                stamp=stamp or datetime.datetime.now().strftime("%H:%M:%S") + " 记录",
                order=order or ms(),
                rev=0,
            )
            self.events.append(old)
            if key:
                self.keys[key] = old["id"]
        old.update(speaker=speaker, text=text, tag=tag, rev=old["rev"] + 1)
        eid = old["id"]
        self.events.sort(key=lambda a: a["order"])
        repeat = (
            old["rev"] == 1
            and len(self.events) > 1
            and self.events[-1] is old
            and clean(text) == clean(self.events[-2]["text"])
            and speaker == self.events[-2]["speaker"]
        )
        if not repeat and (old["rev"] > 1 or not chat(text)):
            self.version += 1
            self.arrivals[self.version] = time.monotonic()
            # A correction invalidates cached advice. A later response cannot resurrect an old conflict.
            self.cloud["issues"] = [q for q in self.cloud.get("issues", []) if eid not in q["refs"]]
            self.cloud["facts"] = [f for f in self.cloud.get("facts", []) if eid not in f["refs"]]
            before = [(q["key"], q["state"]) for q in self.issues]
            self.recompute()
            if self.enabled and not inj(text) and safe(text) and safe(speaker) and not inj(speaker):
                self.pending = list(dict.fromkeys(self.pending + [eid]))
                self.budgeted |= before != [(q["key"], q["state"]) for q in self.issues] or match(
                    r"必须|[0-9]|改成|取消|确认|变更|合同|审批|验收|上线|扣款|退款|失败", text
                )
            elif self.enabled and not chat(text):
                self.msg("疑似指令或敏感字段，本句仅留在本机")
        if render:
            self.state()

    def recompute(self):
        self.issues, self.facts = merge_state(self.events, self.project["evidence"], self.cloud, self.marks)

    def packet(self):
        eligible = [
            e
            for e in self.events
            if safe(e["text"])
            and safe(e["speaker"])
            and not inj(e["speaker"])
            and not chat(e["text"])
            and not inj(e["text"])
        ]

        def ev(e):
            return {k: e[k] for k in ("id", "speaker", "text", "rev", "tag")}

        new = [ev(e) for e in eligible if e["id"] in self.pending]
        recent = [ev(e) for e in eligible if e["id"] not in self.pending][-3:]
        sel = relevant(" ".join(e["text"] for e in new), self.project["evidence"])
        proof = []
        for e in sel:
            if not safe(e["text"]) or inj(e["text"]):
                continue
            if e.get("file") and e["id"] not in self.known:
                self.known[e["id"]] = recheck(e)
            if self.known.get(e["id"], True):
                proof.append({k: e[k] for k in ("id", "kind", "text", "date")})
            else:
                self.msg(e["id"] + " 对应代码已变化，未发送。会后请刷新资料")
        allowed = {e["id"] for e in eligible}
        allowed_evidence = {
            e["id"]
            for e in self.project["evidence"]
            if e["enabled"] and safe(e["text"]) and not inj(e["text"]) and self.known.get(e["id"], True)
        }
        selected = [
            {k: q[k] for k in ("key", "state", "question", "refs", "history")}
            for q in self.issues
            if set(q["refs"]) <= allowed
            and set(q["history"]) <= allowed_evidence
            and public(q["key"])
            and public(q["question"])
        ][:12]
        facts = [f for f in self.facts if set(f["refs"]) <= allowed and public(f["text"])][-8:]
        return dict(new=new, recent=recent, evidence=proof, issues=selected, facts=facts)

    def schedule(self, t):
        if not self.enabled or self.busy or not self.pending or self.paused or self.phase != "live":
            return
        if not self.force and (
            t < self.nextRetry or t - self.lastRequest < 20 or self.economy and not self.budgeted
        ):
            return
        packet = self.packet()
        self.pending = []
        self.force = False
        self.budgeted = False
        if not packet["new"]:
            return
        self.lastRequest = t
        self.busy = True
        self.stats["calls"] += 1
        self.requestStart = t
        self.attempt += 1
        if self.client is None:
            self.client = Analyst()
        gen = self.generation
        version = self.version
        agent = self.client
        attempt = self.attempt
        self.state()

        def analyze():
            err = ""
            result = None
            try:
                result = validate(agent.analyze(packet), packet)
            except Unavailable as exc:
                err = str(exc)
            except Exception:
                err = "模型结果或连接未通过校验"
            self.q.put(
                dict(
                    op="_analyzed",
                    gen=gen,
                    attempt=attempt,
                    v=version,
                    result=result,
                    error=err,
                    packet=packet,
                    duration=round(time.monotonic() - t, 2),
                    tokens=agent.usage,
                )
            )

        bg(analyze)

    def done(self, x):
        if (
            x["gen"] != self.generation
            or self.phase != "live"
            or self.paused
            or not self.enabled
            or x["attempt"] != self.attempt
        ):
            return
        self.busy = False
        self.stats["seconds"] = round(self.stats["seconds"] + x["duration"], 2)
        if x["tokens"] is not None:
            self.stats["tokens"] = (self.stats["tokens"] or 0) + x["tokens"]
        else:
            self.stats["unknown"] += 1
        self.error = x["error"]
        if self.error:
            self.client.close()
            self.client = None
            self.nextRetry = time.monotonic() + 45
            self.pending = list(dict.fromkeys([a["id"] for a in x["packet"]["new"]] + self.pending))
        elif x["v"] == self.version:
            out = x["result"]
            keys = {topic(q["key"]) for q in out["issues"]}
            retained = [q for q in self.cloud.get("issues", []) if topic(q["key"]) not in keys]
            newfacts = out["facts"]
            previous = [
                f
                for f in self.cloud.get("facts", [])
                if not any(set(f["refs"]) & set(n["refs"]) for n in newfacts)
            ]
            self.cloud = {"issues": retained + out["issues"], "facts": previous + newfacts}
            self.recompute()
            self.nextRetry = 0
        else:
            # Re-check the latest version of stale input in one coalesced batch.
            ids = [e["id"] for e in x.get("packet", {}).get("new", [])]
            self.pending = list(dict.fromkeys(ids + self.pending))
            self.budgeted = True
        self.state()

    def tick(self):
        if self.phase != "live" or self.paused:
            return
        t = time.monotonic()
        if (
            self.source == "timed"
            and self.idx < len(DEMO["events"])
            and t - self.startTime >= DEMO["events"][self.idx]["sec"]
        ):
            self.advance()
        self.schedule(t)

    def pause(self):
        if self.paused:
            self.paused = False
            self.gaps[-1] += " → " + now()[11:] + "，未补采"
            if self.source == "timed":
                self.startTime += time.monotonic() - self.pauseTime
            self.beginCapture()
        else:
            self.paused = True
            self.pauseTime = time.monotonic()
            self.gaps.append("暂停 " + now()[11:])
            self.cancel()
            self.capture = "已暂停，恢复后从当下开始"
            self.out(dict(micStop=True))
        self.state()

    def finish(self, options=None):
        if self.phase != "live":
            return
        self.cancel()
        self.out(dict(micStop=True))
        self.phase = "after"
        self.capture = "已结束"
        self.paused = False
        self.reports = list(
            docs(
                self.title,
                self.events,
                self.project["evidence"],
                self.issues,
                self.facts,
                self.gaps,
                self.keep,
            )
        )
        day = now()[:10]
        notes = minutes.local_notes(self.events, self.facts, self.issues, day, self.gaps, self.keep)
        self.post = PostMeeting(day, notes)
        self.export()
        # Native quit, Feishu meeting end, and plain stop always take the local path.
        if (
            self.meetingPath
            and self.enabled
            and options
            and options.get("organize") is True
            and options.get("reviewed") is True
        ):
            self.post.start(self.events, options, self.q, bg)
            self.state()

    def reopen(self, key):
        root, reports, events, gaps, notes, saved = archive.read_session(self.pid, key)
        day = key[:10]
        if not notes:
            notes = (
                minutes.local_notes(events, [], [], day, gaps, bool(events))
                if events
                else "# 历史会议\n\n未保留完整稿。可查看已存草稿。"
            )
        self.session = uuid.uuid4().hex
        self.phase = "after"
        self.events = events
        self.keep = bool(events)
        self.meetingPath = root
        self.reports = reports
        self.gaps = gaps
        self.stats = {}
        self.title = reports[1].split("\n", 1)[0].removeprefix("# ").removesuffix(" · 内部变更与验收")
        self.post = PostMeeting(day, notes, saved, history=True)
        self.state()

    def export(self):
        if self.meetingPath:
            self.post.save(self.pid, self.meetingPath)
            self.state()
            return
        tmp = None
        try:
            target = archive.base(self.pid) / self.post.day / self.session
            if target.parent.is_symlink() or target.exists() or target.is_symlink():
                raise OSError()
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            tmp = Path(tempfile.mkdtemp(prefix="." + self.session + "-", dir=target.parent))
            atomic(tmp / archive.NOTES, self.post.local)
            for f, t in zip(archive.REPORTS, self.reports):
                atomic(tmp / f, t)
            if self.keep:
                write(tmp / archive.RECORD, self.events)
            write(tmp / "用量与延迟.json", self.stats)
            tmp.rename(target)
            tmp = None
            self.meetingPath = target
            self.post.save(self.pid, target)
        except (OSError, ValueError):
            self.msg("本地写入失败，内容仍在窗口，请检查磁盘后重试")
        finally:
            if tmp is not None:
                try:
                    shutil.rmtree(tmp)
                except OSError:
                    self.msg("本场未保存，暂存目录未清理，请检查会议目录权限")
        self.state()

    def handle(self, x):
        op = x["op"]
        if op == "_job":
            if x["pid"] != self.pid or x["rev"] != self.libraryRev:
                return
            self.busyLib = False
            if "error" in x:
                self.msg(x["error"])
            elif x["job"] == "list":
                self.listing = x["value"]
                if not self.listing:
                    self.msg("当前没有可用会议，请检查登录身份和主持人设置")
            elif x["job"] == "add":
                self.project = get(self.pid)
                self.msg("已导入 " + str(x["value"]) + " 条本地依据")
                self.stale = changed(self.project)
            elif x["job"] == "refresh":
                self.stale = x["value"]
            elif x["job"] == "compare":
                self.out(dict(diff=x["value"]))
            self.state()
            return
        if op == "_minutes":
            if self.phase == "after" and self.post.complete(x, self.events, self.gaps, self.keep):
                self.post.save(self.pid, self.meetingPath)
                self.state()
            return
        if op == "_analyzed":
            return self.done(x)
        if op == "_in":
            return self.receive(x)
        if op == "_quit":
            self.cancel()
            return
        if op == "hello":
            return self.state()
        if op == "device" or op == "pcm":
            if self.phase != "live" or self.paused or self.source != "mic" or x["channel"] != self.generation:
                return
            if op == "device":
                self.capture = x["msg"]
                if x.get("error"):
                    self.gaps.append(self.capture)
                    self.msg(self.capture)
                    self.pause()
                else:
                    self.state()
            elif self.pcm:
                try:
                    self.pcm.put_nowait(base64.b64decode(x["bytes"]))
                except queue.Full:
                    self.msg("本机识别积压，已暂停")
                    self.pause()
            return
        if x.get("session", "") != self.session or x.get("pid", "") != self.pid:
            return
        if self.phase == "home":
            if self.busyLib:
                return self.msg("正在读取，请稍候")
            if op == "check" and x.get("mode") == "history":
                return self.out(dict(history=archive.recent(self.pid), pid=self.pid))
            if op == "check" and x.get("mode") == "open":
                return self.reopen(x["key"])
            if op == "new":
                return self.home(create(x["name"])["id"])
            if op == "select":
                return self.home(x["id"])
            if op == "delete" and self.pid and x.get("confirm") == self.project["name"]:
                erase(self.pid)
                return self.home()
            if op == "list":
                self.listing = []
                self.job(active, "list")
            if op == "start":
                return self.start(x)
            if op == "evidence" and self.project:
                if "path" in x:
                    self.job(lambda p=get(self.pid): add(p, x["kind"], path=Path(x["path"])), "add")
                else:
                    add(self.project, x["kind"], x["text"])
            if op == "update" and self.project:
                e = next(e for e in self.project["evidence"] if e["id"] == x["id"])
                if not safe(x["text"]):
                    raise ValueError("请提供脱敏依据")
                if x["text"] != e["text"]:
                    e["date"] = now() + " 手动修订"
                e.update(text=x["text"], enabled=x["enabled"])
                save(self.project)
            if op == "folder" and self.pid:
                self.out(dict(folder=str(folder(self.pid))))
            if op == "temporary":
                tmp = DATA / "temporary"
                if tmp.exists() and not tmp.is_symlink():
                    self.out(dict(folder=str(tmp)))
                else:
                    self.msg("还没有临时会议记录")
        elif self.phase == "after":
            if op == "analyze" and x.get("mode") == "minutes":
                if not self.meetingPath:
                    raise ValueError("请先保存本场记录")
                self.post.start(self.events, x, self.q, bg)
            if op == "offline":
                self.post.stop()
            if op in ("home", "discard") and (not self.meetingPath or self.post.agent or self.post.unsaved):
                return self.msg("请先停止整理或保存纪要")
            if op == "retry":
                return self.export()
            if op == "folder" and self.meetingPath:
                self.out(dict(folder=str(self.meetingPath)))
            if op == "compare":
                self.job(lambda ev=self.events: compare(Path(x["path"]), ev), "compare")
            if op == "home":
                return self.home("" if self.pid in ("demo", "temporary") else self.pid)
            if op == "discard" and self.meetingPath:
                self.meetingPath.rename(Path.home() / ".Trash" / ("会议-" + uuid.uuid4().hex))
                return self.home("" if self.pid in ("demo", "temporary") else self.pid)
        else:
            if op == "finish":
                return self.finish(x)
            if op == "pause":
                return self.pause()
            if self.paused:
                return
            if op == "step" and self.source == "step" and x.get("idx", self.idx) == self.idx:
                return self.advance()
            if op == "note" and self.source == "manual":
                return self.ingest(x["text"], x["speaker"], tag=x.get("tag", ""))
            if op == "correct":
                return self.ingest(x["text"], x["speaker"], tag=x.get("tag", ""), edit=x["id"])
            if op == "mark":
                q = next(q for q in self.issues if q["key"] == x["key"])
                self.marks[q["key"]] = (x["mark"], q["refs"])
                self.recompute()
            if op == "paint":
                if x["version"] in self.arrivals:
                    self.stats["latency"].append(
                        round((time.monotonic() - self.arrivals.pop(x["version"])) * 1000, 1)
                    )
                return
            if op == "economy":
                self.economy = not self.economy
            if op == "offline":
                self.interruptAnalysis()
                self.enabled = False
                self.error = ""
            if op in ("analyze", "check") and self.enabled:
                if op == "analyze" and not self.pending and not self.busy:
                    self.pending = [e["id"] for e in self.events[-3:]]
                self.force = bool(self.pending)
        self.state()


def main():
    os.umask(0o077)
    c = Controller()

    def read_stdin():
        for line in sys.stdin:
            try:
                x = json.loads(line)
                if isinstance(x, dict) and not str(x.get("op", "_")).startswith("_"):
                    c.q.put(x)
            except Exception:
                pass
        c.q.put({"op": "_quit"})

    bg(read_stdin)
    while True:
        try:
            try:
                x = c.q.get(timeout=0.15)
            except queue.Empty:
                x = None
            if x:
                c.handle(x)
                if x["op"] == "_quit":
                    break
            c.tick()
        except (ValueError, FeedFailure) as exc:
            c.msg(str(exc) if type(exc) in (ValueError, FeedFailure) else "格式不匹配")
        except Exception:
            c.msg("操作未完成，请检查权限与本机文件")
            c.state()


if __name__ == "__main__":
    main()
