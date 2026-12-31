"""Offline regression tests. All speakers, numbers and meeting text here are synthetic."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import archive
import controller
import library
import meeting
import minutes
from grounding import grounded


def draft(text="先试排班，休息日安排还需核实。", refs=("A1",)):
    data = {k: [] for k in minutes.SECTIONS}
    data["lead"] = [dict(title="试排班", text=text, refs=list(refs))]
    return data


class Reader:
    usage = 70
    sent = []

    def close(self):
        pass

    def analyze(self, data):
        self.sent.append(data)
        return draft()


class After(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / "data"
        for module in (library, controller):
            context = patch.object(module, "DATA", self.path)
            context.start()
            self.addCleanup(context.stop)
        self.states = []
        self.c = controller.Controller(self.states.append)
        self.addCleanup(self.c.cancel)
        Reader.sent = []
        context = patch("minutes.Reader", Reader)
        context.start()
        self.addCleanup(context.stop)
        self.c.home()

    def do(self, op, **values):
        self.c.handle(dict(op=op, session=self.c.session, pid=self.c.pid, **values))

    def meeting(self, cloud=False, keep=False):
        self.do("start", source="manual", title="下周排班", cloud=cloud, reviewed=cloud, keep=keep)
        self.do("note", text="新门店先试排班，休息日安排待核实。", speaker="发言人待核")

    def complete(self):
        self.c.handle(self.c.q.get(timeout=2))

    def test_consent_stops_are_local(self):
        for mode in ["native", "disabled", "explicit_local", "missing", "revoked"]:
            self.meeting(cloud=mode != "disabled")
            if mode == "revoked":
                self.do("offline")
            if mode == "native":
                self.c.finish()
            else:
                self.do("finish", organize=mode != "explicit_local", reviewed=mode != "missing")
            self.assertFalse(self.c.post.agent)
            self.assertTrue((self.c.meetingPath / archive.NOTES).exists())
            self.assertFalse((self.c.meetingPath / archive.RECORD).exists())
            self.assertNotIn("新门店", self.c.post.local)
            with self.assertRaises(ValueError):
                self.do("analyze", mode="minutes")
            self.do("home")
        self.assertFalse(Reader.sent)

    def test_filtered_final_once(self):
        self.do("new", name="项目图书馆")
        self.do("evidence", kind="待确认", text="不应发送的历史项目资料")
        self.meeting(True)
        sample_phone = "138" + "0" * 8
        for t in [
            "重复的旧排班",
            "发送到邮箱",
            "你好",
            "联系" + sample_phone + "核实",
            "外部名单",
            "密码: not-real",
            "https://example.org",
        ]:
            self.do("note", speaker="测试人", text=t)
        self.do("correct", id="A2", speaker="排班员", text="修订后的轮换安排")
        self.do("finish", organize=True, reviewed=True, masked=["新门店"], omitted=["A6"])
        self.do("analyze", mode="minutes", reviewed=True)  # duplicate while running
        self.complete()
        self.assertEqual(len(Reader.sent), 1)
        request = json.dumps(Reader.sent, ensure_ascii=False)
        self.assertIn("修订后的轮换", request)
        for secret in [
            "项目资料",
            "测试人",
            "新门店",
            "邮箱",
            "A3",
            "旧排班",
            "外部名单",
            "你好",
            sample_phone,
            "not-real",
            "https://",
        ]:
            self.assertNotIn(secret, request)
        self.assertIn("A1 ·", self.c.post.text)
        self.assertIn("2/8", self.c.post.text)
        self.assertIn("Token 70", self.c.post.text)
        self.assertTrue((self.c.meetingPath / "会议纪要.md").is_file())
        self.assertNotIn("试排班", self.c.reports[0])
        self.assertFalse(self.c.post.agent)
        self.do("home")
        self.assertFalse(self.c.events)
        self.assertIsNone(self.c.post)

    def test_failure_retains_previous_no_auto_retry(self):
        self.meeting(True)
        self.do("finish", organize=True, reviewed=True)
        self.complete()
        old = self.c.post.text
        with patch.object(Reader, "analyze", side_effect=TimeoutError):
            self.do("analyze", mode="minutes", reviewed=True)
            self.complete()
        self.assertTrue(self.c.post.error)
        self.assertFalse(self.c.post.agent)
        self.assertEqual(old, self.c.post.text)
        self.assertEqual(len(list(self.c.meetingPath.glob("会议纪要*"))), 1)

    def test_save_retry_does_not_send_twice(self):
        self.meeting()
        self.do("finish")
        self.do("analyze", mode="minutes", reviewed=True)
        with patch("archive.save_minutes", side_effect=OSError):
            self.complete()
        self.assertTrue(self.c.post.unsaved)
        self.do("home")
        self.assertEqual(self.c.phase, "after")
        self.do("retry")
        self.assertFalse(self.c.post.unsaved)
        self.assertTrue((self.c.meetingPath / "会议纪要.md").exists())
        self.assertEqual(len(Reader.sent), 1)

    def test_disk_full_on_initial_save_keeps_window_and_cleans_tmp(self):
        self.meeting(keep=True, cloud=True)
        original = controller.write

        def fail(path, value):
            if path.name == "用量与延迟.json":
                raise OSError("disk full")
            original(path, value)

        with patch.object(controller, "write", side_effect=fail):
            self.do("finish", organize=True, reviewed=True)
        self.assertFalse(self.c.meetingPath)
        self.assertFalse(list(self.path.rglob(archive.RECORD)))
        self.assertFalse(list(self.path.rglob(".*")))
        self.do("home")
        self.assertEqual(self.c.phase, "after")
        self.assertTrue(self.c.events)
        self.do("retry")
        self.assertTrue((self.c.meetingPath / archive.RECORD).is_file())
        self.assertFalse(Reader.sent)
        self.do("home")
        self.assertEqual(self.c.phase, "home")

    def test_abort_reject_late_job_and_recover(self):
        self.meeting(True)
        self.do("finish", organize=True, reviewed=True)
        job = self.c.q.get(timeout=2)
        self.do("offline")
        self.assertIsNone(self.c.post.agent)
        self.do("analyze", mode="minutes", reviewed=True)
        self.c.handle(job)
        self.assertFalse(self.c.post.text)
        self.complete()
        self.assertIn("试排班", self.c.post.text)
        self.do("home")
        self.c.handle(job)
        self.assertEqual(self.c.phase, "home")

    def test_old_history_no_overwrite(self):
        self.meeting(keep=True)
        self.do("finish")
        path = self.c.meetingPath
        (path / archive.NOTES).unlink()  # simulate an older meeting
        orig = {f.name: f.read_bytes() for f in path.iterdir()}
        self.do("home")
        self.do("check", mode="history")
        key = self.states[-1]["history"][0]["key"]
        self.do("check", mode="open", key=key)
        self.assertFalse(Reader.sent)
        self.assertTrue(self.c.post.history)
        self.do("analyze", mode="minutes", reviewed=True)
        self.complete()
        saved = path / "会议纪要.md"
        saved.write_text("用户自行修订")
        self.do("analyze", mode="minutes", reviewed=True)
        self.complete()
        self.assertEqual(saved.read_text(), "用户自行修订")
        self.assertEqual(len(list(path.glob("会议纪要*.md"))), 2)
        self.do("home")
        self.do("check", mode="open", key=key)
        self.assertIn("试排班", self.c.post.text)
        self.assertEqual(orig, {n: (path / n).read_bytes() for n in orig})
        self.assertTrue(all(f.stat().st_mode & 0o077 == 0 for f in path.iterdir()))

    def test_history_is_project_bound(self):
        self.do("new", name="门店甲")
        self.meeting(keep=True)
        self.do("finish")
        first = self.c.pid
        path = self.c.meetingPath
        key = archive.recent(first)[0]["key"]
        self.do("home")
        self.do("new", name="门店乙")
        self.assertEqual(archive.recent(self.c.pid), [])
        for invalid in (key, "../" + first + "/" + key, str(path), "../../x"):
            with self.assertRaises(ValueError):
                self.do("check", mode="open", key=invalid)
        (archive.base(self.c.pid) / path.parent.name).symlink_to(path.parent)
        self.assertEqual(archive.recent(self.c.pid), [])
        with self.assertRaises(ValueError):
            self.do("check", mode="open", key=key)
        f = path / archive.RECORD
        f.rename(path / "old.json")
        f.symlink_to(path / "old.json")
        with self.assertRaises(ValueError):
            archive.read_session(first, key)
        self.assertFalse(Reader.sent)

    def test_cannot_reprocess_unretained_or_filtered(self):
        self.meeting()
        self.do("finish")
        with self.assertRaises(ValueError):
            self.do("analyze", mode="minutes", reviewed=True, omitted=["A1"])
        self.do("home")
        self.do("check", mode="open", key=archive.recent("")[0]["key"])
        self.assertFalse(self.c.events)
        with self.assertRaises(ValueError):
            self.do("analyze", mode="minutes", reviewed=True)
        self.assertFalse(Reader.sent)

    def test_scoping_after_project_change(self):
        self.meeting(True)
        self.do("finish")
        prev = self.c.session
        self.do("home")
        self.meeting()
        self.c.handle(dict(op="finish", pid=self.c.pid, session=prev, organize=True, reviewed=True))
        self.assertEqual(self.c.phase, "live")
        self.assertFalse(Reader.sent)


class Evidence(TestCase):
    def test_overlapping_omissions_cover_all_matches_in_both_orders(self):
        original = "请春季一班音乐组确认，春季一班音乐组周五再来。"
        event = dict(id="A1", speaker="老师", text=original)
        for left, right in [("春季一班", "春季一班音乐组"), ("春季一班音", "一班音乐组")]:
            for masks in ([left, right], [right, left], [left, right, left]):
                with self.subTest(masks=masks):
                    payload = minutes.packet([event], masked=masks)
                    self.assertEqual(payload["utterances"][0]["text"], "请〔省略〕确认，〔省略〕周五再来。")
                    self.assertEqual(event["text"], original)

    def test_self_overlap_and_adjacent_omissions(self):
        events = [
            dict(id="A1", speaker="老师", text="改到甲甲甲教室上课"),
            dict(id="A2", speaker="老师", text="甲甲甲教室"),
        ]
        result = minutes.packet(events, masked=["甲甲", " 教室 ", "  "])
        self.assertEqual(result["utterances"], [{"id": "A1", "text": "改到〔省略〕上课"}])

    def test_homophone_language_and_numbers(self):
        data = {
            "utterances": [
                {"id": "A1", "text": "先试排班，休息日再问。方案写到钟传协议，先不动。"},
                {"id": "A2", "text": "先试十二个教室。"},
            ]
        }
        out = draft()
        for title, body, ref in [
            ("中传协议", "需要讨论。", "A1"),
            ("自动审批", "客户已确认。", "A1"),
            ("扩大", "试12个教室。", "A1"),
            ("来源", "试12个教室。", "A3"),
            ("转义", "<script>alert()</script>", "A2"),
            ("试排", "先试12个教室。", "A2"),
            ("虚构", "需遵循alpha.beta。", "A1"),
            ("误读", "先试九十个教室。", "A2"),
        ]:
            out["topics"].append(dict(title=title, text=body, refs=[ref]))
        points, dropped = minutes.checked(out, data)
        self.assertEqual(dropped, 7)
        self.assertEqual([r["title"] for r in points["topics"]], ["试排"])
        with self.assertRaises(ValueError):
            minutes.checked(draft("照此做", ["A8"]), data)

    def test_no_keyword_blacklist(self):
        self.assertTrue(grounded("核对蓝牙协议", "需要核对蓝牙协议。"))
        self.assertFalse(grounded("核对蓝牙协议", "核对篮芽协议。"))
        self.assertTrue(grounded("约3600元", "一年大约三千六元"))
        self.assertTrue(grounded("整理NFC规范", "整理 n f c 规范"))
        self.assertFalse(grounded("年费3888元", "年费三千八百元"))
        self.assertFalse(grounded("检测123份", "检测1230份"))

    def test_sampling_is_not_import(self):
        rows = [
            dict(id="A1", speaker="现场发言人待核", text="每次轮班不重复抽，下一次另外抽，还是先试。"),
            dict(id="A2", speaker="现场发言人待核", text="你们自己要问客户问你的时候怎么解释"),
            dict(id="A3", speaker="现场发言人待核", text="还是吃面吧"),
        ]
        issues, facts = meeting.local(rows, [])
        self.assertFalse(issues)
        self.assertFalse(facts)
        self.assertTrue(meeting.duplicate_records("表格有两行重复记录怎么办？"))

    def test_receipt_gap_wont_claim_audio_loss(self):
        rows = [dict(id=f"A{i}", stamp=f"{i if i < 8 else i + 1:02}:00 收到") for i in range(12)]
        note = "".join(minutes.quality(rows, []))
        self.assertIn("120 秒", note)
        self.assertIn("无法判断", note)
        rows[3]["stamp"] = "00:01:15"
        self.assertFalse(minutes.quality(rows, []))

    def test_filtered_live_terms(self):
        packet = dict(new=[dict(id="A1", text="留意钟传协议")], recent=[], issues=[], evidence=[])
        output = dict(issues=[], facts=[dict(kind="待补", text="中传协议待核实", refs=["A1"])])
        self.assertFalse(meeting.validate(output, packet)["facts"])

    def test_cues_use_only_selected_visible_text(self):
        events = [
            dict(id=f"A{i + 1}", text=t, speaker="讲师")
            for i, t in enumerate(
                [
                    "排课可以试行，教室准备分批进行。",
                    "周三的参观人数从四十人调整为十五人。",
                    "某班大概六千八一年，先试着做。",
                    "从四十人改为八人。",
                ]
            )
        ]
        data = minutes.packet(events, omitted=["A4"], masked=["某班"])
        self.assertEqual(data["review"], dict(changes=["A2"], estimates=["A3"]))
        points, _ = minutes.checked(draft(), data)
        cues = minutes.missing_details(data, points)
        self.assertEqual([c[2] for c in cues], ["A2", "A3"])
        self.assertNotIn("某班", str(cues))
        self.assertIn("六千八", str(cues))
        points["costs"].append(dict(title="学费", text="约6800元", refs=["A3"]))
        self.assertEqual([c[2] for c in minutes.missing_details(data, points)], ["A2"])
        for i, e in enumerate(events):
            e["stamp"] = f"00:0{i} 收到"
        text = minutes.render(
            draft(), events, "2020-01-01", [], False, count=3, dropped=0, seconds=1, tokens=54, cues=cues
        )
        self.assertNotIn("六千八", text)

    def test_spoken_numbers_and_repetition(self):
        self.assertTrue(grounded("约3.8万", "大概三万八一年"))
        self.assertTrue(grounded("约3.8万元", "大概三万八元一年"))
        self.assertFalse(grounded("约3.8万元", "大概三万八一年"))
        self.assertFalse(grounded("30008元", "三万八"))
        self.assertTrue(grounded("60件", "六十六十六十件"))
        self.assertFalse(grounded("600件", "六十六十六十件"))
        self.assertFalse(grounded("38万元", "大概三万八"))

    def test_unsupported_units_names_and_merged_heading(self):
        for said, inferred in [
            ("准备12件", "准备九十公斤"),
            ("准备12件", "准备十二公斤"),
            ("准备12件", "准备十二箱"),
            ("三三零件", "准备30件"),
            ("三十个原因", "三十分钟"),
            ("2小时", "二分钟"),
            ("蓝芽接口", "蓝牙接口"),
            ("篮芽模块", "蓝牙模块"),
            ("红衫引擎", "红杉引擎"),
        ]:
            self.assertFalse(grounded(inferred, said), (said, inferred))
        self.assertTrue(grounded("准备十二公斤", "准备12kg"))
        data = draft()
        data["lead"] = [dict(title="核对ERP", text="API 需对接。", refs=["A1"])]
        self.assertTrue(minutes.checked(data, {"utterances": [dict(id="A1", text="这个 ERP 的 API 需对接")]}))

    def test_coverage_rechecks_value_in_same_source(self):
        events = [
            dict(id="A1", speaker="设计", text="上次六千元，改好以后大概三千八一年。"),
            dict(id="A2", speaker="设计", text="预计为两千六百套，实际返还了部分。"),
        ]
        data = minutes.packet(events)
        content = draft("先确认原价。")
        content["costs"] = [dict(title="原价", text="6000元", refs=["A1"])]
        cues = minutes.missing_details(data, content)
        self.assertIn("三千八", str(cues))
        self.assertIn("2600", str(cues))

    def test_currency_is_part_of_the_evidence(self):
        for raw, wrong in [
            ("报价12元", "报价12美元"),
            ("交付12天", "交付12元"),
            ("准备12件", "准备12元"),
            ("准备12件", "准备12人"),
            ("费用12元，另付5美元", "费用12美元"),
            ("费用12元", "费用$12"),
            ("每期3.8万元", "每期3.8万美元"),
        ]:
            with self.subTest(wrong=wrong):
                with self.assertRaises(ValueError):
                    minutes.checked(draft(wrong), {"utterances": [dict(id="A1", text=raw)]})
        self.assertTrue(grounded("费用12美元", "费用十二美元"))
        self.assertTrue(grounded("准备十二人", "准备12个人"))

    def test_partial_change_still_needs_quote(self):
        d = minutes.packet([dict(id="A1", speaker="店员", text="首批20件改成8件")])
        content = draft()
        content["changes"] = [dict(title="第一批", text="原先20件", refs=["A1"])]
        self.assertIn("8件", str(minutes.missing_details(d, content)))
        content["changes"][0]["text"] = "首批数量从20件改成八件"
        self.assertEqual(minutes.missing_details(d, content), [])

    def test_label_cannot_invent_currency(self):
        for title, text in [
            ("报价", "价格12（美元）"),
            ("报价（美元）", "价格12"),
            ("单位为美元", "报价12"),
            ("报价", "12，币种为美元。"),
            ("报价", "12（元）"),
        ]:
            data = draft(text)
            data["lead"][0]["title"] = title
            with self.assertRaises(ValueError):
                minutes.checked(data, {"utterances": [dict(id="A1", text="报价12")]})
        self.assertFalse(grounded("报价12（美元）", "报价12元，另有5美元"))
        self.assertTrue(grounded("报价12（美元）", "报价12美元"))
        self.assertTrue(grounded("统计元宝的结果", "统计元宝的结果"))
