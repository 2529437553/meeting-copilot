"""Isolated post-meeting job. The controller thread owns cancellation, publication and UI."""

import time
import uuid
import archive
import minutes
from analyst import Unavailable


class PostMeeting:
    def __init__(self, day, local, saved="", history=False):
        self.day = day
        self.local = local
        self.text = saved
        self.history = history
        self.agent = None
        self.token = ""
        self.error = ""
        self.unsaved = False
        self.usage = ""
        self.filename = ""
        self.excluded = []
        self.masked = []

    def view(self, events):
        return dict(
            local=self.local,
            text=self.text,
            history=self.history,
            day=self.day,
            running=self.agent is not None,
            error=self.error,
            unsaved=self.unsaved,
            usage=self.usage,
            file=self.filename,
            excluded=self.excluded,
            masked=self.masked,
            eligible=[e["id"] for e in events if minutes.eligible(e)],
        )

    def start(self, events, options, queue, spawn):
        if self.agent is not None:
            return
        if self.unsaved:
            raise ValueError("请先保存上次结果")
        if options.get("reviewed") is not True:
            raise ValueError("请先核对本场会后整理范围并取得许可")
        omitted = options.get("omitted", [])
        masks = options.get("masked", [])
        data = minutes.packet(events, omitted, masks)
        if not data["utterances"]:
            raise ValueError("没有可整理的发言，已保留本机内容")
        self.excluded = list(omitted)
        self.masked = list(masks)
        self.token = job = uuid.uuid4().hex
        self.error = ""
        self.agent = agent = minutes.Reader()

        def worker():
            begin = time.monotonic()
            outcome = dict(op="_minutes", token=job, count=len(data["utterances"]))
            try:
                points, dropped = minutes.checked(agent.analyze(data), data)
                outcome.update(points=points, dropped=dropped, cues=minutes.missing_details(data, points))
            except Unavailable as exc:
                outcome.update(error=str(exc))
            except Exception:
                outcome.update(error="未得到可核实的纪要，原有草稿已保留。可检查网络、订阅或原话后重试。")
            finally:
                outcome.update(seconds=round(time.monotonic() - begin, 1), tokens=agent.usage)
                try:
                    agent.close()
                finally:
                    queue.put(outcome)

        spawn(worker)

    def stop(self):
        if self.agent is not None:
            agent = self.agent
            self.agent = None
            self.token = ""
            self.error = "已停止整理，未更改已存草稿。已发出的请求可能占用订阅额度。"
            agent.close()

    def complete(self, job, events, gaps, kept):
        if not self.agent or job["token"] != self.token:
            return False
        self.agent = None
        self.token = ""
        self.error = job.get("error", "")
        self.usage = f"本次请求 {job['seconds']} 秒 · Token " + str(
            job["tokens"] if job["tokens"] is not None else "未知"
        )
        if not self.error:
            self.text = minutes.render(
                job["points"],
                events,
                self.day,
                gaps,
                kept,
                count=job["count"],
                dropped=job["dropped"],
                seconds=job["seconds"],
                tokens=job["tokens"],
                cues=job["cues"],
            )
            self.unsaved = True
        return True

    def save(self, pid, path):
        if not self.unsaved or not path:
            return
        try:
            self.filename = archive.save_minutes(pid, self.day + "/" + path.name, self.text).name
            self.unsaved = False
            self.error = ""
        except (OSError, ValueError):
            self.error = "纪要暂存于窗口。请检查磁盘后重试保存，无需再用订阅。"
