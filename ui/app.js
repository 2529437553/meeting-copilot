"use strict";
const $ = (s) => document.querySelector(s),
  main = $("#app"),
  sheet = $("#sheet"),
  toast = $("#toast");
let s = { phase: "", pid: "", session: "" },
  source = "manual",
  mic = "",
  devices = [],
  mid = "",
  tab = 0,
  modal = "",
  toastTimer,
  suspended = false,
  previous = "",
  editId = "",
  selectedKind = "客户已确认",
  savedTitle = "",
  lastPaint = -1;
const mini = window.floating;
if (mini) document.body.className = "mini";
const h = (t) =>
  String(t ?? "").replace(
    /[&<>"']/g,
    (k) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        k
      ],
  );
const btn = (key, text, cls = "", arg = "", off = false) =>
  `<button data-action="${key}" data-val="${h(arg)}" class="${cls}" ${off ? "disabled" : ""}>${text}</button>`;
const opt = (id, text, sel) =>
  `<option value="${h(id)}" ${sel == id ? "selected" : ""}>${h(text)}</option>`;
const send = (op, data = {}) =>
  window.webkit.messageHandlers.host.postMessage({
    op,
    pid: s.pid,
    session: s.session,
    ...data,
  });
const foot = (t, k, cls = "primary") =>
  `<div class="foot">${btn("close", "取消", "ghost")}${btn(k, t, cls)}</div>`;
const check = (id, label, checked = false) =>
  `<label class="check"><input type=checkbox id="${id}" ${checked ? "checked" : ""}><span>${label}</span></label>`;
const tag = (str, cls = "") => `<span class="tag ${cls}">${h(str)}</span>`;
const src = {
  feishu: "飞书视频会议",
  mic: "本机麦克风",
  manual: "手动记要点",
  step: "逐句演练",
  timed: "计时回放",
};
const labels = {
  now: "现在问",
  later: "稍后",
  waiting: "待补",
  asked: "已问待答",
  resolved: "已回应",
  ignored: "已忽略",
};
function notice(t) {
  clearTimeout(toastTimer);
  (sheet.open ? sheet : document.body).appendChild(toast);
  toast.hidden = false;
  toast.textContent = t;
  toastTimer = setTimeout(() => (toast.hidden = true), 5000);
}
function close() {
  document.body.appendChild(toast);
  toast.hidden = true;
  sheet.close();
  sheet.innerHTML = "";
  modal = "";
}
function dialog(key, title, body, wide = false) {
  const y = modal === key ? sheet.scrollTop : 0;
  modal = key;
  document.body.appendChild(toast);
  sheet.className = wide ? "wide" : "";
  sheet.innerHTML = `<div class="space modalHead"><h2>${h(title)}</h2>${btn("close", "关闭", "ghost sm")}</div>${body}`;
  if (!sheet.open) sheet.showModal();
  sheet.scrollTop = y;
}
sheet.addEventListener("cancel", (e) => {
  e.preventDefault();
  close();
});
function home() {
  const count = s.evidence.filter((e) => e.enabled).length;
  const date = new Date().toLocaleDateString("zh-CN", {
    month: "long",
    day: "numeric",
    weekday: "short",
  });
  const busy = s.busyLib;
  main.innerHTML = `<div class="lobby">
 <div class="mast"><div class="recordmark" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div>
 <div><h1>新会议</h1><div class="date">${date}</div></div><div class="flex"></div>${btn("help", "使用说明", "ghost sm")}</div>
 <div class="picker">
 <div class="line"><label for="project">项目</label>
 <select class="flex" id="project" ${busy ? "disabled" : ""}>${opt("", "临时会议", s.pid)}${s.projects.map((p) => opt(p.id, p.name, s.pid)).join("")}</select>
 ${btn("new", "＋ 新建", "ghost sm")}</div>
 ${s.pid ? `<div class="space under"><small>${busy ? "正在读取…" : s.stale.length ? "资料有变，请刷新" : count ? count + " 条项目依据" : "无历史资料"}</small>${btn("library", "会前简报与资料", "ghost sm")}</div>` : ""}
 <div class="line"><label for="source">来源</label><select class="flex" id="source">${["feishu", "mic", "manual"].map((k) => opt(k, src[k], source)).join("")}</select>
 ${source === "feishu" ? btn("list", "查找会议", "ghost sm", "", busy) : source === "mic" ? btn("devices", "刷新", "ghost sm") : "<small>不录音</small>"}</div>
 ${source === "feishu" ? `<div class="stack tight under">${s.meetings.length ? `<select id="mid">${opt("", "选择正在参加的会议", mid)}${s.meetings.map((m) => opt(m.id, m.title + " · " + m.number + " · " + m.id, mid)).join("")}</select>` : ""}<div class="space"><small>需主持人开启 AI 总结</small>${btn("setup", "接入与授权", "ghost sm")}</div></div>` : ""}
 ${source === "mic" ? `<div class="under"><select id="mic">${opt("", "系统默认麦克风", mic)}${devices.map((d) => opt(d.id, d.name, mic)).join("")}</select></div>` : ""}
 </div>
 <div class="row startline"><div class="flex">${btn("options", "会议设置", "ghost sm")}<span class="sub">仅本机</span></div>${btn("quick", "开始会议", "primary big", "", busy)}</div>
 <div class="tryline">${btn("trial", "试用示例", "ghost sm", "step", busy)}<span class="sub">七句虚构对话</span><div class="flex"></div>${btn("otherTrial", "回放选项", "ghost sm", "step", busy)}</div>
 </div>`;
}
function brief() {
  const ev = s.evidence.filter((e) => e.enabled);
  const group = (kind, empty) =>
    ev
      .filter((e) => e.kind === kind)
      .slice(0, 3)
      .map(
        (e) =>
          `<p class="evline">${h(e.id)}　${h(e.text)}<br><small>${h(e.where)} · ${h(e.date)}</small></p>`,
      )
      .join("") || `<small>${empty}</small>`;
  let asks = ev.filter((e) => e.kind === "待确认").map((e) => e.text);
  for (const e of ev.filter((e) =>
    ["客户已确认", "报价或合同原文"].includes(e.kind),
  ))
    asks.push("“" + e.text.slice(0, 42) + "”这次是否沿用？");
  asks.push(
    "这次交付范围由谁拍板，哪些暂不做？",
    "能提供一条正常和一条失败的验收样例吗？",
    "演示和正式上线分别安排在什么时候？",
  );
  const kinds = [
    "客户已确认",
    "历史讨论",
    "报价或合同原文",
    "待确认",
    "代码现状",
  ];
  dialog(
    "library",
    s.name + " · 会前简报",
    `<div class="stack"><div class="note"><b>今天优先确认</b><ol class="bullet">${asks
      .slice(0, 3)
      .map((x) => "<li>" + h(x) + "</li>")
      .join(
        "",
      )}</ol>缺少资料　${kinds.filter((k) => !ev.some((e) => e.kind === k)).join("、") || "各类均有，仍需核对版本"}</div>
 ${s.stale.length ? `<div class="note caution">已变动或不可读，请重新选择原资料刷新　${h(s.stale.join("、"))}</div>` : ""}
 <div class="panes"><div class="stack tight"><b>上次已确认</b>${group("客户已确认", "缺少确认单，无法判断是否新增")}</div><div class="stack tight"><b>代码显示 · 未验证生产</b>${group("代码现状", "暂未选择源码")}</div></div>
 <hr class="divider"><h3>添加依据</h3><div class="row"><select id="kind" class="flex">${kinds.map((k) => opt(k, k, selectedKind)).join("")}</select>${btn("pick", selectedKind === "代码现状" ? "选源码目录" : "导入文档", "primary", "", s.busyLib)}</div>
 <small>仅选本项目已脱敏的 TXT、MD、SRT、PDF、DOCX、XLSX 或源码子目录。重新导入同一路径会停用旧版。扫描件请手动摘录。</small>
 <div class="row"><input class="flex" id="evNote" placeholder="也可以直接输入一条依据">${btn("add", "添加摘录")}</div>
 <details ${ev.length && ev.length < 12 ? "open" : ""}><summary>依据清单 · ${ev.length} 条启用　${s.busyLib ? "正在读取…" : ""}</summary><div class="refs">${s.evidence.map((e) => `<div class="evidence">${check("en" + e.id, h(e.id + "  " + e.kind + " · " + e.where + " · " + e.date), e.enabled)}<textarea rows="2" id="t${e.id}">${h(e.text)}</textarea>${btn("saveEv", "保存修改", "sm", e.id)}</div>`).join("")}</div></details>
 <div class="space">${btn("folder", "打开本项目记录", "sm")}${btn("delete", "清除项目记录…", "sm danger")}</div></div>`,
    true,
  );
}
function prepare(mode) {
  const demo = ["step", "timed"].includes(mode),
    audio = ["mic", "feishu"].includes(mode);

  if (mode === "feishu" && !s.meetings.some((m) => m.id === mid))
    return notice("请查找并选择你正在参加的飞书会议");
  const ev = demo ? [] : s.evidence.filter((e) => e.enabled);
  dialog(
    "prepare",
    demo ? "演练店铺甲 · 虚构示例" : (s.name || "临时会议") + " · " + src[mode],
    `<div class="stack">
 ${demo ? `<p>七条虚构发言按到达顺序输入，不读取你的项目资料。</p><select id="demoMode">${opt("step", "逐句推进 · 首句立即出现", mode)}${opt("timed", "按原间隔回放 · 首句 12 秒，全部 167 秒", mode)}</select>` : `<input id="title" placeholder="本次会议主题（可选）" value="${h(savedTitle)}">`}
 <div class="note">默认仅在本机做有限的规则判断，场次结束自动生成两份本地草稿。分享屏幕请只共享业务窗口，按 ⌥⌘K 隐藏或恢复助手。</div>
 ${audio ? check("consent", mode === "mic" ? "已取得参会人同意录音和本机转写，且组织允许。原音不另存，多人身份待核。" : "已取得参会人同意接收本场实时转写。原音及原稿由飞书管理。") : ""}
 ${check("cloud", "启用 Codex 语义分析 · 使用当前 ChatGPT 订阅额度")}
 <div id="scope" class="note" hidden><p>仅发送新增发言、发言人、必要前文、问题状态及相关摘要。云端处理遵循账号的数据策略。原始文件、目录和音频不发送。</p>
 <div class="refs">${demo ? "虚构资料包括每批上限、发布前审批及演示安排。" : ev.map((e) => `<p class="evline">${h(e.id + " · " + e.date + " · " + e.kind + "　" + e.text)}</p>`).join("") || "无历史资料"}</div>
 ${check("reviewed", demo ? "同意发送这些虚构资料和发言" : "已核对上述范围，取得了相关人员的云端分析许可")}
 ${check("eco", "省额度 · 只在关键变化、手动分析和散会前判断")}</div>
 ${check("keep", "结束后额外保留完整逐字稿（默认仅存草稿和统计）")}
 <small>未获录音或转写同意时请使用手动记要点，勿粘贴敏感信息。</small></div>
 <div class="foot">${btn("close", "取消", "ghost")}${btn("start", demo ? "开始演练" : "开始会议", "primary", mode)}</div>`,
  );
}
function newProject() {
  dialog(
    "new",
    "新建独立项目",
    `<div class="stack"><input id="projectName" placeholder="例如　门店预约改版"><small>每个客户单独保存资料和会议结果。空白项目可以直接开会。</small></div>${foot("创建项目", "create")}`,
  );
  $("#projectName").focus();
}
function setup() {
  dialog(
    "setup",
    "接入飞书视频会议",
    `<div class="stack"><p>1　准备飞书自建应用，申请用户身份只读权限 <code>vc:meeting.meetingevent:read</code>，由管理员按租户要求发布生效。</p>
 <p>2　打开本机飞书 CLI 向导，按官方页面完成绑定和授权。授权码、应用密钥只在官方流程输入。</p>
 <p>3　本人加入群组会议，主持人打开 AI 总结，在会议安全中允许智能体加入。获得参会人同意后，回到这里点“查找会议”，核对标题和编号。</p>
 <div class="note caution">配置向导可选择绑定或新建应用，不会派机器人参会。尚未验证真实租户权限和转写延迟，外部会议需单独测试。</div>${btn("authorize", "打开官方授权向导", "primary")}</div>`,
  );
}
function question(q, small = false) {
  let items = [...s.events, ...s.evidence];
  let proof = [...q.refs, ...q.history]
    .map((k) => {
      let x = items.find((a) => a.id === k);
      return x
        ? `<p><b>${h(k)}　${h(x.speaker ? x.speaker + " " + x.stamp : x.kind + " · " + x.where + " " + x.date)}</b><br>${h(x.text)}</p>`
        : `<p>${h(k)} · 原句请查本场记录</p>`;
    })
    .join("");
  return `<div class="ask"><div class="space"><b>现在问　·　${h(q.key)}</b>${tag(q.source)}</div><h2>${h(q.question)}</h2>
 <div class="actions">${btn("asked", "已问", "sm", q.key)}${btn("later", "稍后", "sm", q.key)}${btn("ignored", "忽略", "sm", q.key)}${small ? btn("main", "主窗口", "sm") : ""}</div>
 <details id="basis"><summary>查看依据　${h([...q.refs, ...q.history].join(" · "))}</summary><p>${h(q.reason)}</p>${proof}</details></div>`;
}
function qrows(rows) {
  return rows
    .map(
      (q) =>
        `<div class="qrow"><div class="space">${tag(labels[q.state], q.state === "waiting" ? "warn" : "pale")}<b class="flex">${h(q.key)}</b><small>${h(q.refs.join(" / "))}</small></div><p>${h(["waiting", "resolved"].includes(q.state) ? q.reason : q.question)}</p>${["later", "ignored", "asked"].includes(q.state) ? btn("now", "恢复提醒", "ghost sm", q.key) : ""}</div>`,
    )
    .join("");
}
function showCheck() {
  dialog(
    "check",
    "散会前 · 复述约 30 秒",
    `<div class="stack"><div class="note"><h3>${h(s.closing)}</h3></div><small>先核对再念。未确认的范围、日期和处理规则不能代客户决定。</small>
 ${s.busy ? "<small>Codex 分析中，当前显示本机版本…</small>" : ""}
 <div class="refs">${qrows(s.issues.filter((q) => !["ignored", "resolved"].includes(q.state))) || "<small>没有待追问项。</small>"}</div>
 <div class="space">${btn("copySpeech", "复制话术")}${btn("end", "结束并整理", "primary")}</div></div>`,
  );
}
function stats() {
  let st = s.stats;
  return `分析请求 ${st.calls} 次 · 累计等待 ${st.seconds}s · Token ${st.tokens ?? "未知"}${st.unknown && st.tokens ? "（部分未知）" : ""}`;
}
function live() {
  const cur = s.issues.filter((q) => q.state === "now"),
    wasOpen = $("#basis")?.open,
    wasKey = $(".ask b")?.textContent;
  if (mini) {
    if (!cur.length || s.paused) {
      main.innerHTML = "";
      return;
    }
    main.innerHTML = question(cur[0], true);
    if (wasOpen && wasKey === $(".ask b")?.textContent) $("#basis").open = true;
    if (lastPaint !== s.version) {
      lastPaint = s.version;
      let version = s.version;
      requestAnimationFrame(() =>
        requestAnimationFrame(() => send("paint", { version })),
      );
    }
    return;
  }
  const last = s.events.at(-1),
    offline = !s.cloud,
    st = s.paused
      ? "已暂停"
      : offline
        ? "仅本机规则"
        : s.problem
          ? "转写正常，分析暂停 · " + s.problem
          : s.busy
            ? "Codex 分析中…"
            : s.waiting
              ? "已合并，等待分析"
              : "Codex 已启用";
  const same = previous === s.session,
    saved = {};
  for (const id of ["note", "speaker", "tag"])
    saved[id] = same ? $("#" + id)?.value : "";
  const focus = document.activeElement?.id,
    sc = $("#log"),
    follow = !sc || sc.scrollHeight - sc.scrollTop - sc.clientHeight < 50,
    old = sc?.scrollTop;
  previous = s.session;
  main.innerHTML = `<div class="wrap activeMeeting">
 <header><div class="flex"><h3 class="ell">${h(s.name)}　<span class="sub">${h(s.title)}</span></h3><small>${h(s.live)}　·　${h(st)}　·　${h(last?.stamp || "等待发言")}</small></div>
 ${s.source === "mic" ? '<div class="meter"><div id="peak"></div></div>' : ""}
 <div class="actions">${btn("hide", "隐藏　⌥⌘K", "ghost sm")}${btn("more", "更多", "sm")}${btn("pause", s.paused ? "恢复记录" : "暂停", "sm")}${s.cloud ? btn("analyze", "立即分析", "sm", null, s.paused || s.busy) : ""}${btn("check", "散会前检查", "primary sm")}${btn("finish", "结束", "sm danger")}</div></header>
 ${s.paused || s.problem || s.gaps.length ? `<div class="status warn">${s.paused ? "记录和分析已暂停，恢复时将标记缺口。" : s.problem ? h(s.problem) : "有记录缺口 · 详见更多"}</div>` : ""}
 <div class="panes"><div class="section feed"><div class="space"><h3>本场记录</h3><small>${s.total + " 条　·　" + (s.keep ? "保留原稿" : "不另存原稿")}</small></div>
 <div class="scroll" id="log">${s.events.map((e) => `<div class="trans"><div class="space"><small>${h(e.id + "　" + e.stamp + "　" + e.speaker)}${e.rev > 1 ? " · 已修订" : ""}${e.tag ? " · " + h(e.tag) : ""}</small>${btn("edit", "修正", "sm ghost", e.id, s.paused)}</div><p>${h(e.text)}</p></div>`).join("") || '<p class="empty">尚无发言。稳定的句子会显示在这里。</p>'}</div>
 ${
   s.source === "manual"
     ? `<div class="compose stack tight"><textarea rows="2" id="note" placeholder="要点记入内部稿，可选“决定”　⌘ + 回车记录">${h(saved.note)}</textarea><div class="row"><input class="flex" id="speaker" value="${h(saved.speaker)}" placeholder="发言人或角色"><select id="tag">${["要点", "决定", "暂缓", "待补", ""].map((k) => opt(k, k || "仅作发言", same ? saved.tag : "要点")).join("")}</select>${btn("note", "记录", "primary", "", s.paused)}</div></div>`
     : ["step", "timed"].includes(s.source)
       ? `<div class="space compose"><small>虚构对话　${s.idx} / 7</small>${s.idx === 7 ? btn("check", "核对结论", "primary") : s.source === "step" ? btn("step", s.busy ? "等待本轮分析" : "下一句 →", "primary", "", s.busy || s.paused) : "<small>按原间隔推进</small>"}</div>`
       : '<p class="sub">点“修正”可更正发言人或原句。</p>'
 }
 </div>
 <div class="shelf">${cur.length && !s.paused ? question(cur[0]) : `<div class="section stack tight"><div class="quiet">${s.paused ? "记录和分析已暂停" : "暂无追问"}</div><small>${s.paused ? "恢复时将明确标记缺口。" : "有重要分歧时会自动提醒。"}</small></div>`}
 ${cur.length > 1 && !s.paused ? `<div class="section"><h4>其他关键疑点</h4>${qrows(cur.slice(1, 3))}</div>` : ""}
 <div class="section stack tight"><div class="space"><h4>本场结论</h4>${btn("all", "查看全部问题 · " + s.issues.length, "sm ghost")}</div>${
   s.facts
     .slice(-4)
     .map(
       (f) =>
         `<p>${tag(f.kind, f.kind === "待补" ? "warn" : "")}　${h(f.text)}</p>`,
     )
     .join("") || "<small>明确回答后，已解决的提醒会自动收起。</small>"
 }
 ${s.issues.filter((q) => ["waiting", "asked", "later"].includes(q.state)).length ? "<small>有待补充或已问未答的事项，散会前请核对。</small>" : ""}</div></div></div><footer>只共享业务窗口　·　隐藏不会暂停记录</footer></div>`;
  if (wasOpen && $("#basis") && wasKey === $(".ask b")?.textContent)
    $("#basis").open = true;
  if ($("#log")) $("#log").scrollTop = follow ? $("#log").scrollHeight : old;
  if (["note", "speaker", "tag"].includes(focus)) $("#" + focus)?.focus();
  if (modal === "check") showCheck();
}
function after() {
  main.innerHTML = `<div class="after"><header><div class="flex"><h2 class="ell">${h(s.name)}　·　会后整理</h2><small>${s.exported ? "已保存在本机 · 未发送" : "写入失败，请重试"}</small></div>${s.exported ? btn("folder", "打开文件夹") : btn("retry", "重试保存")}${btn("home", "返回首页", "primary")}</header><div class="space" style="margin-top:22px"><div class="tabbar">${btn("tab", "客户确认稿", tab === 0 ? "active" : "", "0")}${btn("tab", "内部变更与验收", tab === 1 ? "active" : "", "1")}</div><div class="actions">${btn("compare", "比对 TXT / SRT", "sm")}${btn("discard", "清除本场…", "sm danger", "", !s.exported)}</div></div>
 <div class="report section"><pre>${h(s.reports[tab])}</pre></div><footer>请先核对草稿再自行发送。${s.keep ? "逐字稿已单独保留。" : "返回首页后释放完整稿，需比对请现在导入。"}清除本地记录不影响飞书或云端。</footer></div>`;
}
function edit(id) {
  const e = s.events.find((r) => r.id === id);
  if (!e) return;
  editId = id;
  dialog(
    "edit",
    "修正本场记录 " + id,
    `<div class="stack"><input id="who" value="${h(e.speaker)}"><textarea rows="4" id="fix">${h(e.text)}</textarea><select id="fixTag">${["", "要点", "决定", "暂缓", "待补"].map((k) => opt(k, k || "普通发言", e.tag)).join("")}</select><small>“决定”仅用于有权确认的人明确答复后。修正会重新判断本场记录。</small></div>${foot("保存修正", "correct")}`,
  );
}
window.receive = (d) => {
  if (d.fatal) {
    close();
    main.innerHTML = `<p class="empty">${h(d.fatal)}</p>`;
    return;
  }
  if (d.notice) {
    notice(d.notice);
    return;
  }
  if (d.peak !== undefined) {
    if ($("#peak")) $("#peak").style.width = 100 * d.peak + "%";
    return;
  }
  if (d.devices) {
    devices = d.devices;
    if (s.phase === "home") home();
    return;
  }
  if (d.diff) {
    dialog(
      "diff",
      "逐字稿差异 · 只读预览",
      `<div class="stack"><small>减号为本场，加号为导入稿。仅在本机对比，不替换原句。时间或说话人格式不同也可能导致差异。</small><pre>${h(d.diff)}</pre></div>`,
      true,
    );
    return;
  }
  if (d.minimized !== undefined) {
    suspended = d.minimized;
    if (s.phase === "live") live();
    return;
  }
  if (!d.state) return;
  let old = s.phase,
    pid = s.pid;
  s = d.state;
  if (old !== s.phase || pid !== s.pid) {
    close();
    tab = 0;
    mid = "";
    savedTitle = "";
    suspended = false;
    lastPaint = -1;
  }
  if (mini) {
    if (s.phase === "live") live();
    else main.innerHTML = "";
    return;
  }
  if (s.phase === "home") {
    home();
    if (modal === "library") brief();
  } else if (s.phase === "live") live();
  else after();
};
document.addEventListener("change", (e) => {
  let v = e.target.value;
  switch (e.target.id) {
    case "project":
      send("select", { id: v });
      break;
    case "source":
      source = v;
      home();
      if (v === "mic") send("devices");
      break;
    case "mic":
      mic = v;
      break;
    case "mid":
      mid = v;
      break;
    case "kind":
      selectedKind = v;
      brief();
      break;
    case "cloud":
      $("#scope").hidden = !e.target.checked;
      break;
  }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.target.id === "projectName") {
    e.preventDefault();
    document.querySelector("[data-action=create]").click();
  }
  if (e.key === "Enter" && e.metaKey && e.target.id === "note") {
    e.preventDefault();
    document.querySelector("[data-action=note]").click();
  }
});
document.addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b || b.disabled) return;
  let a = b.dataset.action,
    v = b.dataset.val;
  switch (a) {
    case "close":
      close();
      break;
    case "more":
      dialog(
        "more",
        "本场设置",
        `<div class="stack"><div class="sub">${stats()}</div>
 <div class="space"><span>高优先级追问</span>${btn("mini", suspended ? "显示悬浮窗" : "收起悬浮窗", "sm")}</div>
 ${s.cloud ? `<div class="space"><span>省额度模式</span>${btn("economy", s.mode ? "关闭" : "开启", "sm")}</div><div class="space"><span>切换为仅本机，本场无法再开启</span>${btn("offline", "停用云端", "sm danger")}</div>` : '<p class="sub">只在本机做规则判断。下次可从首页的会议设置启用 Codex。</p>'}
 <p class="sub">只共享业务窗口。⌥⌘K 隐藏或恢复两窗，采集仍会继续。</p>${s.gaps.map((g) => '<p class="sub">' + h(g) + "</p>").join("")}</div>`,
      );
      break;
    case "mini":
    case "economy":
    case "offline":
      close();
      send(a);
      break;
    case "temporary":
      close();
      send("temporary");
      break;
    case "help":
      dialog(
        "help",
        "使用说明",
        `<div class="stack"><p><b>先演练</b>　试用示例，点“下一句”，观察审批、数量和演示时间的变化。也可以打开按原间隔回放。</p><p><b>会前</b>　独立创建项目，打开会前简报。导入脱敏资料，检查启用条目及快照版本。</p><p><b>会中</b>　选好来源，点击开始。需要云端分析或保留原稿，点“会议设置”。已问不等于已答。⌥⌘K 隐藏或恢复两窗，暂停才会停止采集和推理。</p><p><b>会后</b>　先核对话术，再结束。打开文件夹可编辑 Markdown 草稿。清除操作将工具记录移入废纸篓，不删除原资料或云端内容。</p><p class="note">本地规则仅识别部分风险。复杂语义建议经同意后启用 Codex。真实飞书和现场拾音仍需在你的环境中联调。</p>${btn("temporary", "查看临时会议记录", "sm")}</div>`,
      );
      break;
    case "new":
      newProject();
      break;
    case "create": {
      let name = $("#projectName").value.trim();
      if (!name) return notice("请输入项目名");
      send("new", { name });
      break;
    }
    case "library":
      brief();
      break;
    case "pick":
      send("pick", { kind: selectedKind });
      break;
    case "add":
      send("evidence", { text: $("#evNote").value, kind: selectedKind });
      break;
    case "saveEv":
      send("update", {
        id: v,
        text: $("#t" + v).value,
        enabled: $("#en" + v).checked,
      });
      break;
    case "delete":
      dialog(
        "delete",
        "清除本项目记录",
        `<div class="stack"><p>将“${h(s.name)}”的本地依据、草稿和记录移至废纸篓，可从中找回。原文件和飞书、模型服务端内容不受影响。</p><input id="confirm" placeholder="输入完整项目名确认"></div>${foot("移到废纸篓", "remove", "danger")}`,
      );
      break;
    case "remove":
      if ($("#confirm").value !== s.name) return notice("名称不一致");
      send("delete", { confirm: s.name });
      break;
    case "trial":
      send("start", { source: "step", cloud: false });
      break;
    case "otherTrial":
      prepare(v);
      break;
    case "quick":
      if (source === "manual")
        send("start", { source, cloud: false, keep: false });
      else prepare(source);
      break;
    case "options":
      prepare(source);
      break;
    case "setup":
      setup();
      break;
    case "authorize":
      send("setup");
      break;
    case "start": {
      const consent = $("#consent")?.checked,
        cloud = $("#cloud").checked,
        reviewed = $("#reviewed")?.checked;
      if ($("#consent") && !consent)
        return notice("请先取得参会人同意，或改用手动记要点");
      if (cloud && !reviewed) return notice("请先核对发送范围并取得许可");
      savedTitle = $("#title")?.value || "";
      send("start", {
        source: $("#demoMode")?.value || v,
        mid,
        device: mic,
        title: savedTitle,
        cloud,
        consent,
        reviewed,
        economy: $("#eco").checked,
        keep: $("#keep").checked,
      });
      break;
    }
    case "step":
      send("step", { idx: s.idx });
      break;
    case "note": {
      let text = $("#note").value.trim();
      if (!text) return;
      send("note", {
        text,
        speaker: $("#speaker").value,
        tag: $("#tag").value,
      });
      $("#note").value = "";
      $("#tag").value = "要点";
      $("#note").focus();
      break;
    }
    case "edit":
      edit(v);
      break;
    case "correct": {
      let text = $("#fix").value.trim();
      if (!text) return notice("原句不能为空");
      send("correct", {
        id: editId,
        text,
        speaker: $("#who").value,
        tag: $("#fixTag").value,
      });
      close();
      break;
    }
    case "all":
      dialog(
        "all",
        "所有疑点与回应",
        `<div>${qrows(s.issues) || "当前没有疑点。"}</div>`,
      );
      break;
    case "asked":
    case "later":
    case "ignored":
    case "now":
      send("mark", { key: v, mark: a });
      if (modal === "all") close();
      break;
    case "check":
      showCheck();
      send("check");
      break;
    case "copySpeech":
      send("copy", { text: s.closing });
      notice("已复制到本机剪贴板");
      break;
    case "finish":
      dialog(
        "finish",
        "结束并生成草稿？",
        `<p>立即停止采集和推理，按当前已收到的内容整理，不发送给任何人。${s.busy || s.waiting ? "仍有未完成的分析，未返回的结果不会写入。" : ""}</p>${foot("结束并整理", "end")}`,
      );
      break;
    case "end":
      send("finish");
      close();
      break;
    case "tab":
      tab = Number(v);
      after();
      break;
    case "compare":
      send("pick", { target: "compare" });
      break;
    case "discard":
      dialog(
        "discard",
        "清除本场记录？",
        `<p>草稿及本场保留的逐字稿将移至废纸篓。项目依据不受影响，不会代删飞书或云端内容。</p>${foot("移到废纸篓", "trash", "danger")}`,
      );
      break;
    case "trash":
      send("discard");
      break;
    default:
      send(a);
  }
});
send("hello");
setTimeout(() => {
  if (!s.phase && !mini && main.querySelector(".empty")) {
    main.innerHTML = '<div class="lobby"><h2>还在等待本机服务</h2><p class="sub">如果系统正在询问项目目录访问权限，请先核对应用与文件夹。若没有弹窗，请退出并在普通开发目录运行“安装或修复”。</p></div>';
    send("hello");
  }
}, 8000);
