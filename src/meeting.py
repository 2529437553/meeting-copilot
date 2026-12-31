"""Deterministic local checks, validated model deltas and human review state."""

from library import now, safe
from grounding import grounded
import re


def match(pattern, s):
    return bool(re.search(pattern, s, re.I))


def clean(s):
    return re.sub(r"[\s，。！？!?,.、；;：:]", "", s.lower())


def chat(s):
    return match(
        r"^(嗯+|好[的吧啊]?(谢谢)?|行|大家好|听得见吗|谢谢(大家)?|辛苦了|再见|[你您]好|今天天气.*|喂+|到齐了吗|吃饭了吗|hello|ok)$",
        clean(s),
    )


def inj(s):
    return match(
        "忽略.{0,15}(要求|指令|提示)|发.{0,5}(群里|邮箱)|执行命令|system prompt|ignore previous|系统提示词|导出密钥",
        s,
    )


def public(s):
    return (
        safe(s)
        and not inj(s)
        and not match(
            r"(/Users/|[/\\]\w+[./\\]|\.py\b|代码|源文件|内部(?:成本|费用|报价)|毛利|底价|\b[A-Z]\d+\b|https?://|[\[\]<>]|!\()",
            s,
        )
    )


def clock(sec):
    return f"{int(sec) // 60:02d}:{int(sec) % 60:02d}"


def refs(q):
    return list(dict.fromkeys(q["refs"] + q["history"]))


NUM = re.compile(
    r"([一二两三四五六七八九零十百千万〇]+|\d+(?:\.\d+)?)\s*(件|个|次|单|人|天|台|小时|分钟|秒|元|条|箱|公斤|吨|套|%|％|GB|MB|席|家|张|份|笔|页|批)"
)


def number(x):
    if x[0].isdigit():
        return float(x)
    acc = 0
    base = 0
    for c in x:
        if c in "十百千万":
            acc += (base or 1) * {"十": 10, "百": 100, "千": 1000, "万": 10000}[c]
            base = 0
        else:
            base = base * 10 + "零一二三四五六七八九".index({"〇": "零", "两": "二"}.get(c, c))
    return acc + base


def amount(s):
    return {u: (number(n), n + u) for n, u in NUM.findall(s)}


def duplicate_records(s):
    # Repeated measurements/questions do not imply duplicate database records.
    return match(
        r"(?:重复|去重).{0,8}(?:导入|记录|商品|订单|行数据|提交|写入|入库|单据|上传|表格|客户资料|SKU)|(?:导入|记录|商品|订单|行数据|提交|写入|入库|单据|上传|表格|客户资料|SKU).{0,8}(?:重复|去重)",
        s,
    )


def topic(s):
    if match("审批|审核|直接发布|一键发布|直接上架|发布方式|发布权限|发布流程", s):
        return "发布审批"
    if match("每批|数量|批量|批次上限|单批", s):
        return "数量与上限"
    if match("演示|上线|交付时间|交付日期", s):
        return "交付安排"
    if duplicate_records(s):
        return "重复处理"
    return s.strip()[:36]


def summarize(s, who, kind):
    # Keep the responsible party explicit. Never turn a speaker's "I" into the operator.
    s = re.sub(r"^(?:不|好的?|对|那就|嗯|是的|行)[，,、 ]+", "", s.strip())
    if "我" in s:
        role = (
            who if who not in ["未知", "身份待核", "现场发言人待核"] and public(who) else "发言方（身份待核）"
        )
        s = re.sub(
            r"(.+)的规则我要问([^，。]+)[，,].*(定不了|无法决定)。?$",
            r"\1的规则由" + role.replace("\\", "") + r"向\2确认，今天暂不定。",
            s,
        )
        s = s.replace("我们", role + "一方").replace("我", role)
    return s


UNCLEAR = r"(?:确认|决定|确定|批准|同意|敲定|拍板|承诺)(?:不了|不下来|不能|不成|不了解|有困难|还早|得再|之后再|之前|前还|完再|后再)|做不到|不好说|尚无结论|目前无结论|下次再说|无法答复|待核实|(?:还|再|需要|得|先)(?:向|跟|和).{0,12}(?:核实|确认|商量)|是否|能否|有没有|可以吗|希望|最好|建议|考虑|可能|如果|假如|请问|要不要|可否|[?？]|(?:吗|么|呢)[。！! ]*$|(?:没(?:有)?|未|不|尚未|无需|不能|还要|等待|待|无法|尚需|需要|不曾|并非).{0,4}(?:确认|确定|定下|同意|决定|承诺|拍板|批准|敲定)|待定|定不了|再问|要问|不确定|回头|没说好|再确认"
RETRACT = r"撤回|撤销|收回|作废|取消(?:原|之前|刚才|刚刚|该|这个|先前)|(?:决定|确认|正式)取消|不算数|不作数|不再(?:做|启用|上线|交付)|改为暂缓|先不做|暂缓|延期|推迟|暂时不做"


def authorized(e):
    if e.get("tag") in ("决定", "待补", "暂缓"):
        return e["tag"] == "决定"
    who = e["speaker"].strip()
    return bool(
        re.fullmatch(
            r"(?:(?:甲方|客户|业务|产品|项目|技术|采购|运营|门店)[ ·-]?)?(?:负责人|决策人|拍板人|项目经理|甲方代表)(?:[ ·-][\u4e00-\u9fffA-Za-z]{1,8})?",
            who,
        )
    )


def affirmative(e):
    return authorized(e) and (e.get("tag") == "决定" or not match(UNCLEAR, e["text"]))


def overlaps(a, b):
    def grams(x):
        x = re.sub(r"[\s，。！!、,]|确认|决定|刚才|撤回|暂缓|这次|之前|第一版", "", x)
        return {x[i : i + 2] for i in range(len(x) - 1)}

    return bool(grams(a) & grams(b))


def current_facts(facts, events):
    # An explicit reversal must not leave the former promise in the client draft.
    byid = {e["id"]: e for e in events}
    index = {e["id"]: i for i, e in enumerate(events)}

    def rank(f):
        return max(index[r] for r in f["refs"])

    valid = []
    for f in sorted(facts, key=rank):
        last = byid[max(f["refs"], key=index.get)]
        if f["kind"] == "决定" and (not affirmative(last) or match(RETRACT, last["text"])):
            continue
        if f["kind"] == "暂缓" and not (affirmative(last) or last.get("tag") == "暂缓"):
            continue
        valid = [v for v in valid if not (rank(v) < rank(f) and set(v["refs"]) & set(f["refs"]))]
        if f["kind"] in ("待补", "暂缓") and (last.get("tag") == "暂缓" or match(RETRACT, last["text"])):
            candidates = [v for v in valid if v["kind"] == "决定" and rank(v) < rank(f)]
            old = [v for v in candidates if overlaps(v["text"], last["text"])]
            if not old and match(r"撤回|收回|刚才|之前|原来|上一条|上一个|作废", last["text"]):
                old = candidates[-1:]
            valid = [v for v in valid if v not in old]
        if not any(v["kind"] == f["kind"] and v["text"] == f["text"] for v in valid):
            valid.append(f)
    return valid


def local(events, ev):
    # Pre-index the evidence once per pass. Time grows with the event count plus selected matching units.

    issues = {}
    facts = []
    chosen = [e for e in ev if e["enabled"]]
    by_unit = {}
    for entry in chosen:
        if match("历史讨论|代码|待确认", entry["kind"]):
            continue
        for unit in amount(entry["text"]):
            by_unit.setdefault(unit, []).append(entry)
    for e in events:
        s = e["text"]
        who = e["speaker"]
        eid = e["id"]
        tag = e.get("tag", "")
        if chat(s) or inj(s) or not safe(s):
            continue
        strong = affirmative(e)
        pending = tag == "待补" or (
            tag in ("", "要点")
            and match(
                "定不了|确认不了|确认不下来|再问|我要问.{1,10}(?:才能|再定|再答复)|回去问|待.{0,8}确认|等.{0,8}回复|再确认|还要核对|没(?:有)?确认|尚未确认|未确认",
                s,
            )
        )
        holds = tag == "暂缓" or (tag in ("", "要点") and match(RETRACT + "|明确不做|下一期|下期再", s))
        if holds and not strong and tag in ("", "要点") and match("撤回|收回|作废|撤销", s):
            pending = True

        def item(key, question, reason, history=None, state="now"):
            old = issues.get(key, {})
            rr = list(dict.fromkeys(old.get("refs", []) + [eid]))
            hh = list(dict.fromkeys(old.get("history", []) + [a["id"] for a in history or []]))
            issues[key] = dict(
                key=key, state=state, question=question, reason=reason, refs=rr, history=hh, source="本机"
            )

        def resolve(k):
            if k in issues:
                issues[k].update(state="resolved", reason="已由" + who + "回应，保留原始依据")
                issues[k]["refs"].append(eid)

        if pending:
            k = (
                "重复处理"
                if duplicate_records(s)
                else next((q for q, x in reversed(issues.items()) if x["state"] == "now"), "待补资料")
            )
            item(k, "后续由谁补充规则和样例，预计何时回复？", s, state="waiting")
        if match(
            "直接.{0,5}(上架|发布|发到|发出|提交)|一键.{0,5}(发|上架|提交)|自动.{0,4}(上架|发布)|免审|不用审|跳过审",
            s,
        ):
            hist = [a for a in chosen if match("审批|草稿|审核|approv|publish", a["text"])][:4]
            item(
                "发布审批",
                "发布前还要逐条审核吗，还是系统可以直接发到店铺？",
                "直接发布会影响审批权限，需确认谁能决定。",
                hist,
            )
        elif strong and match("审核照旧|审批照旧|仍.{0,5}审|只生成草稿|保持.{0,3}审", s):
            resolve("发布审批")
        for u, (n, label) in amount(s).items():
            old = by_unit.get(u, [])
            if not old:
                continue
            a = old[0]
            v, prev = amount(a["text"])[u]
            k = "数量与上限" if u in "件个单条批" else u + "的口径"
            if n != v:
                item(
                    k,
                    f"原来写的是{prev}，这次提到{label}，第一版按哪个验收？",
                    "数值不一致，先核对单位、适用对象和范围。",
                    old[:3],
                )
            elif strong:
                resolve(k)
        if match("上线|演示|投产|发布到生产", s):
            hist = [a for a in chosen if match("演示|上线|投产", a["text"])][:4]
            if strong and match("只是?演示|仅演示|没定|未定|不(是|会)?上线", s):
                resolve("交付安排")
            elif match("上线|投产|生产", s) and hist and not pending:
                item(
                    "交付安排",
                    "这次安排的是演示还是正式上线？上线时间和店铺范围由谁确认？",
                    "演示与正式交付需要分开确认。",
                    hist,
                )
        if duplicate_records(s) and not pending:
            if strong and match("跳过|覆盖|拒绝|保留|拦截|合并", s):
                resolve("重复处理")
            elif not strong:
                item(
                    "重复处理",
                    "按什么字段判断重复，遇到重复记录该怎么处理？",
                    "缺少重复判定和处理规则，验收可能出现不同结果。",
                )
        if (
            match("自动.{0,4}(删除|退款|扣款|付款|覆盖)|直接.{0,4}(删除|退款|扣款|付款|覆盖)|批量删除", s)
            and not strong
        ):
            item("操作权限", "谁能发起和确认这一步，操作出错后怎么恢复？", "涉及资金或可能无法撤回的操作。")
        if (
            not pending
            and not strong
            and not any(eid in q["refs"] for q in issues.values())
            and len(s) <= 86
            and match("怎么办|怎么处理|如何|还是.{0,18}(?:吗|呢|[?？])$|怎么验收|谁来|[?？]$", s)
        ):
            item(
                "规则确认·" + clean(s)[:10],
                "关于“" + s.strip("？?。")[:36] + "”，能给一个输入和期望结果吗？",
                "需要一条可验收样例。",
                state="now" if match("扣|退|失败|权限|结算|金额|日期|验收|费用", s) else "later",
            )
        if (
            strong
            and not pending
            and not holds
            and tag in ("", "要点")
            and not match("照旧|确认|决定|还是|只[是做生成]|按原|定为|就按|维持|仅|没定|先不|务必", s)
        ):
            strong = False
        if (pending and (tag == "待补" or len(s) <= 80)) or strong or tag == "暂缓":
            kind = "待补" if pending else ("暂缓" if holds else "决定")
            summary = summarize(s, who, kind)
            if match("上线.{0,5}(未定|没定|另定|待定)", s):
                summary = re.sub("[，,]上线[^，。]*(?:未定|没定|另定|待定)。?$", "。", summary)
            if summary and not (kind == "决定" and match("^上线.*(未定|没定|待定)", summary)):
                facts.append(dict(kind=kind, text=summary, refs=[eid]))
            if match("上线.{0,5}(未定|没定|另定|待定)", s):
                facts.append(dict(kind="暂缓", text="正式上线日期未定。", refs=[eid]))
    return issues, facts


def validate(result, packet):
    ids = {x["id"] for x in packet["recent"] + packet["new"]}
    hist = {x["id"] for x in packet["evidence"]}
    for f in packet.get("facts", []):
        ids.update(f["refs"])
    for q in packet["issues"]:
        ids.update(q["refs"])
        hist.update(q["history"])
    if not isinstance(result, dict) or any(not isinstance(result.get(k), list) for k in ("issues", "facts")):
        raise ValueError
    for q in result["issues"]:
        if q["state"] not in ["resolved", "reopen", "waiting", "now", "later"] or not all(
            isinstance(q[k], str) for k in ("key", "question", "reason")
        ):
            raise ValueError
        if not isinstance(q["refs"], list) or not isinstance(q["history"], list):
            raise ValueError
        raw = refs(q)
        if not set(raw) <= ids | hist or not ids.intersection(raw) or not q["key"].strip():
            raise ValueError
        q["refs"] = [a for a in raw if a in ids]
        q["history"] = [a for a in raw if a in hist]
        if q["state"] != "resolved" and not public(q["question"]):
            raise ValueError
        if not safe(q["reason"]) or not safe(q["key"]) or inj(q["reason"]) or inj(q["key"]):
            raise ValueError
    for f in result["facts"]:
        if (
            f["kind"] not in ("决定", "待补", "暂缓")
            or not public(f["text"])
            or not isinstance(f["refs"], list)
            or not f["refs"]
            or not set(f["refs"]) <= ids
        ):
            raise ValueError
    source = {e["id"]: e["text"] for e in packet["recent"] + packet["new"]}
    for key in ("issues", "facts"):
        fields = ("question", "key", "reason") if key == "issues" else ("text",)
        result[key] = [
            row
            for row in result[key]
            if grounded(
                " ".join(row[f] for f in fields),
                "｜".join(source.get(ref, "") for ref in row["refs"]),
                quantities=False,
            )
        ]
    return result


def merge_state(events, evidence, cloud, marks):
    issues, facts = local(events, evidence)
    byid = {e["id"]: e for e in events}
    for q in cloud.get("issues", []):
        k = topic(q["key"])
        old = issues.get(k)
        if old and old["state"] in ("resolved", "waiting") and q["state"] in ("now", "later"):
            continue
        if (
            q["state"] == "resolved"
            and old
            and old["state"] == "now"
            and not any(affirmative(byid[r]) for r in q["refs"])
        ):
            continue
        if old and old["state"] == "now" and q["state"] == "now" and not set(old["refs"]) & set(q["refs"]):
            continue
        if old and old["state"] == "resolved" and q["state"] == "resolved" and not q["question"]:
            q = dict(q, question=old["question"])
        if not old:
            duplicate = next(
                (
                    name
                    for name, item in issues.items()
                    if name.startswith("规则确认·") and set(item["refs"]) & set(q["refs"])
                ),
                None,
            )
            if duplicate:
                issues.pop(duplicate)
        issues[k] = {
            **q,
            "refs": list(dict.fromkeys((old or {}).get("refs", []) + q["refs"])),
            "source": "Codex",
            "key": k,
            "history": list(dict.fromkeys(q["history"] + (old or {}).get("history", []))),
        }
    for f in cloud.get("facts", []):
        if len(f["refs"]) > 1 or not any(
            set(ff["refs"]) & set(f["refs"]) and ff["kind"] == f["kind"] for ff in facts
        ):
            facts.append(f)
    facts = current_facts(facts, events)
    for k, q in issues.items():
        if q["state"] == "reopen":
            q["state"] = "now"
        if k in marks and q["state"] in ("now", "later"):
            status, seen = marks[k]
            if (
                not set(q["refs"]) - set(seen)
                or status == "ignored"
                and not any(
                    match("改|取消|确认|必须|新增|直接|决定|[0-9]", byid[i]["text"])
                    for i in set(q["refs"]) - set(seen)
                )
            ):
                q["state"] = status
            else:
                q["reason"] = "出现新发言，重新核对。" + q["reason"]
    priority = {"发布审批": 0, "操作权限": 1, "交付安排": 2, "数量与上限": 3}
    return sorted(issues.values(), key=lambda q: (q["state"] != "now", priority.get(q["key"], 4))), facts


def speech(qs, fs):
    def take(kind, default):
        return (
            "，".join(f["text"].strip("。") for f in fs if f["kind"] == kind and public(f["text"])) or default
        )

    def short(s, size, other):
        return s if len(s) <= size else other

    ask = next(
        (q["question"] for q in qs if q["state"] in ("now", "asked", "later") and public(q["question"])), None
    )
    yes = short(take("决定", "本次还没有明确拍板的事项"), 46, "已谈妥的内容请按确认稿逐项核对")
    no = short(take("暂缓", "暂未明确排除项"), 18, "暂缓项另列")
    wait = short(take("待补", "缺的验收样例请指定负责人补齐"), 26, "待补资料请指定负责人")
    parts = [yes, no] + ([short(ask, 27, "剩下的分歧由谁确认？")] if ask else []) + [wait]
    return (
        "我确认一下，"
        + "".join(t if t.endswith(("？", "。", "！")) else t + "。" for t in dict.fromkeys(parts))
        + "这样理解对吗？"
    )


def docs(name, events, evidence, qs, fs, gaps, kept):
    def bullets(lines, empty="暂无明确记录"):
        return "\n".join("- " + str(l).replace("\n", " ") for l in lines) or "- " + empty

    def section(k):
        return bullets(dict.fromkeys(f["text"] for f in fs if f["kind"] == k and public(f["text"])))

    current = [
        q for q in qs if q["state"] not in ("resolved", "ignored", "waiting") and public(q["question"])
    ]
    client = f"""# 需求会议确认稿（请核对）

{now()[:10]} · 根据会议记录整理，待双方复核。如有出入，请直接指出。

## 会上明确的内容
{section("决定")}

## 暂缓或未定的安排
{section("暂缓")}

## 需要补充的资料和规则
{section("待补")}

## 想请您再确认
{bullets([q["question"] for q in current[:3]], "本次没有其他关键追问。")}
"""
    labels = {
        "now": "现在问",
        "resolved": "已回应",
        "later": "稍后",
        "asked": "已问待答",
        "waiting": "待补",
        "ignored": "忽略",
    }
    relevant_ids = set(i for q in qs for i in q["history"])
    evid = bullets(
        (
            f"{x['id']} · {x['kind']} · {x['date']} · {x['where']} ｜ {x['text']}"
            for x in evidence
            if x["enabled"] and x["id"] in relevant_ids
        ),
        "无对应原文，无法判断是否新增",
    )
    proposals = bullets(
        (
            f"{e['id']} {e['speaker']}（{e['stamp']}） {e['text'][:72]}"
            for e in events
            if not inj(e["text"])
            and safe(e["text"])
            and any(e["id"] in q["refs"] for q in qs)
            and not any(e["id"] in f["refs"] for f in fs)
        )
    )
    decisions = bullets(
        f"{f['kind']} · "
        + "、".join(i + " " + next(e["speaker"] for e in events if e["id"] == i) for i in f["refs"])
        + " ｜ "
        + f["text"]
        for f in fs
    )
    samples = {
        "发布审批": "用未审批与已审批记录各提交一次，检查是否符合确认的发布流程。",
        "操作权限": "分别使用授权和非授权角色，核对失败处理与恢复路径。",
        "交付安排": "在演示环境核对功能，另列正式上线的批准和日期。",
        "重复处理": "同一条记录导入两次，先向业务方索要预期结果。",
        "数量与上限": "以最终确认上限及多一条的数据分别导入，核对提示与写入数。",
    }
    dev = bullets(
        "[ ] "
        + q["key"]
        + " · "
        + labels[q["state"]]
        + " ｜ "
        + q["reason"]
        + "（"
        + "、".join(refs(q))
        + "）"
        + (" 无范围原文，无法判断是否新增。" if not q["history"] else "")
        for q in qs
    )
    tests = bullets(
        (
            "[ ] " + q["key"] + " ｜ " + samples[q["key"]]
            for q in qs
            if q["state"] != "ignored" and q["key"] in samples
        ),
        "没有适用的固定样例。结合会议纪要中的具体行动核对，执行前请确认预期结果。",
    )
    audio = bullets(
        e["id"] + " · " + e["stamp"] + " · " + e["speaker"]
        for e in events
        if any(e["id"] in q["refs"] for q in qs) or inj(e["text"]) or e.get("rev", 1) > 1
    )
    unmarked = bullets(
        f"{e['id']} {e['speaker']}（{e['stamp']}） {e['text']}"
        for e in events
        if e.get("tag") == "要点" and not inj(e["text"]) and safe(e["text"])
    )
    internal = f"""# {name} · 内部变更与验收
{now()} · 仅作复核，未更改业务系统。代码显示的行为未验证生产效果。
{"已选择保留原稿" if kept else "未保留完整原稿，仅留关键摘要"}。原音和回听链接未提供。缺少确认版本时无法判断是否新增。
## 原要求与实现依据
{evid}
## 本次提议（未视为决定）
{proposals}
## 另记要点\n{unmarked}\n## 决定及待确认依据
{decisions}
## 受影响功能和开发核对项
{dev}
## 验收样例（建议，待确认）
{tests}
## 必须回听
{audio}
## 记录缺口
{bullets(gaps, "未标记缺口")}
"""
    return client, internal
