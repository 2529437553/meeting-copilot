"use strict";
// Only the Markdown subset written by the local renderer. All record content is escaped.
function formattedMinutes(md) {
  const rows = md.split("\n").filter((line) => line.trim());
  let html = "",
    heading = 0,
    lead = false;
  for (let line of rows) {
    if (line.startsWith("# ")) {
      html += "<h1>" + h(line.slice(2)) + "</h1>";
      continue;
    }
    if (line.startsWith("## ")) {
      lead = line.includes("这次会在解决什么");
      html +=
        '<h3 class="subhead">' +
        (lead
          ? ""
          : "<span>" + String(++heading).padStart(2, "0") + "</span>") +
        h(line.slice(3)) +
        "</h3>";
      continue;
    }
    if (line.startsWith("> ")) {
      html += '<div class="annotation">' + h(line.slice(2)) + "</div>";
      continue;
    }
    if (!line.startsWith("- ")) {
      html += '<div class="dateline">' + h(line) + "</div>";
      continue;
    }
    const citations = [
      ...line.matchAll(
        /\[(A\d+)(?: · (\d+:\d\d(?::\d\d)?)(?: 收到| 记录)?)?\]/g,
      ),
    ];
    const ids = citations.map((m) => m[1]);
    const ref = citations[0];
    const anchor = ref
      ? (ref[2] || ref[1]) + (ids.length > 1 ? " · " + ids.length + " 处" : "")
      : "";
    let title = "",
      body = line
        .slice(2)
        .replace(/^\[ \] /, "")
        .replace(
          /(?:\s*\[A\d+(?: · \d+:\d\d(?::\d\d)?(?: 收到| 记录)?)?\])+\s*$/,
          "",
        )
        .trim();
    if (body.startsWith("**") && body.indexOf("**", 2) > 2) {
      const end = body.indexOf("**", 2);
      title = body.slice(2, end);
      body = body.slice(end + 2).trim();
    }
    const canRead = ids.some((id) => s.events.some((e) => e.id === id));
    html +=
      '<p class="point' +
      (lead ? " lead" : "") +
      '">' +
      (title ? "<b>" + h(title) + "</b> " : "") +
      h(body) +
      (ref
        ? canRead
          ? btn("quote", h(anchor), "ghost stamp", ids.join(","))
          : " <small>" + h(ids.join(" · ")) + "</small>"
        : "") +
      "</p>";
  }
  return html;
}
function showSources(ids) {
  const pick = ids.split(",");
  const rows = s.events.filter((e) => pick.includes(e.id));
  if (!rows.length) return notice("本场没有保留可核对的原话");
  dialog(
    "sourceLines",
    "核对原话",
    '<div class="stack"><small>“收到”是本机接收时间。可省略误听的词句后重新整理，原稿不变。</small>' +
      rows
        .map(
          (e) =>
            '<div class="sourceLine"><small>' +
            h(e.id + "　" + e.stamp + "　" + e.speaker) +
            "</small><p>" +
            h(e.text) +
            "</p></div>",
        )
        .join("") +
      (s.post.running || s.post.unsaved
        ? ""
        : '<div class="foot">' +
          btn("organize", "排除误听并重新整理") +
          "</div>") +
      "</div>",
    true,
  );
}
function showHistory(entries) {
  dialog(
    "history",
    (s.name || "临时会议") + " · 历史会议",
    entries.length
      ? '<div class="stack tight"><small>只读本项目。保留了逐字稿的会议可以重新整理。</small>' +
          entries
            .map(
              (item) =>
                '<button class="past" data-action="openSaved" data-val="' +
                h(item.key) +
                '"><span class="flex">' +
                h(item.name) +
                "</span><small>" +
                h(item.day) +
                "　" +
                (item.kept ? "含逐字稿" : "仅草稿") +
                "　›</small></button>",
            )
            .join("") +
          "</div>"
      : "<p>此项目还没有保存过会议。</p>",
    true,
  );
}
function ending() {
  if (!s.cloud)
    return (
      '<div class="foot">' +
      btn("close", "取消", "ghost") +
      btn("end", "结束并保存", "primary") +
      "</div>"
    );
  return (
    '<p class="annotation">先停止采集，再用当前订阅整理本场通过过滤的发言全文。只存本机可稍后再整理。</p><div class="foot">' +
    btn("end", "仅存本机", "ghost") +
    btn("endFull", "结束并用 Codex 整理", "primary") +
    "</div>"
  );
}
function reviewScope() {
  const p = s.post;
  dialog(
    "reviewScope",
    "用 Codex 整理这场会议",
    '<div class="stack"><p>将选中的发言文字、编号、手动标记和待核编号交给当前 ChatGPT 订阅处理一次。可能含个人或商业信息。不会发送音频、发言人字段、项目资料和上次纪要。原稿不变。</p>' +
      "<details><summary>核对发言范围 · " +
      p.eligible.length +
      " / " +
      s.total +
      ' 段</summary><div class="scopeScroll">' +
      s.events
        .filter((e) => p.eligible.includes(e.id))
        .map(
          (e) =>
            '<label class="check"><input type="checkbox" data-include="' +
            h(e.id) +
            '" ' +
            (p.excluded.includes(e.id) ? "" : "checked") +
            "><span><small>" +
            h(e.id + " " + e.stamp) +
            "</small>　" +
            h(e.text) +
            "</span></label>",
        )
        .join("") +
      "</div></details>" +
      "<label>省略词句 <small>可留空。每行一个原词，例如误听的术语或人名，仅本次窗口有效。</small></label>" +
      '<textarea id="masks" rows="2" placeholder="粘贴要从发言中遮去的文字">' +
      h(p.masked.join("\n")) +
      "</textarea>" +
      check("minutesConsent", "已核对发送范围并取得本场云端整理许可") +
      "</div>" +
      foot(p.text ? "另存一版" : "开始整理", "confirmMinutes"),
    true,
  );
}
function submitScope() {
  if (!$("#minutesConsent").checked) return notice("请先核对范围并取得许可");
  const omitted = [
    ...document.querySelectorAll("[data-include]:not(:checked)"),
  ].map((i) => i.dataset.include);
  if (omitted.length === s.post.eligible.length)
    return notice("请至少保留一段可整理的发言");
  const masked = $("#masks")
    .value.split("\n")
    .map((t) => t.trim())
    .filter(Boolean);
  if (masked.some((t) => !s.events.some((e) => e.text.includes(t))))
    return notice("有省略词句未在逐字稿中找到，请核对原字");
  send("analyze", { mode: "minutes", reviewed: true, omitted, masked });
  close();
}
function after() {
  const p = s.post,
    canRead = !!s.events.length,
    busy = p.running,
    blocked = busy || p.unsaved || !s.exported,
    saved = s.exported && !p.unsaved,
    ready = !!p.text;
  let summary = p.text || p.local;
  const subtitle = busy
    ? "正在通读本场发言，请保持窗口打开…"
    : !saved
      ? "有草稿尚未保存"
      : p.file
        ? "已存至本机 · " + p.file
        : ready
          ? "已保存会议纪要 · 仅供内部复核"
          : "已保存本机草稿";
  const extra = p.error
    ? '<div class="postError">' + h(p.error) + " " + h(p.usage) + "</div>"
    : "";
  main.innerHTML =
    '<div class="after"><header><div class="flex"><h2 class="ell">' +
    h(s.title || s.name || "临时会议") +
    '</h2><small role="status">' +
    h(subtitle) +
    "</small></div>" +
    (saved
      ? btn("folder", "打开文件夹", "ghost sm")
      : btn("retry", "重试保存", "primary sm")) +
    (busy
      ? btn("offline", "停止整理", "sm")
      : canRead && saved
        ? btn(
            "organize",
            ready ? "重新整理" : "用 Codex 整理",
            ready ? "sm" : "primary sm",
            "",
            !p.eligible.length,
          )
        : "") +
    btn("home", "返回首页", "sm", "", blocked) +
    "</header>" +
    '<div class="space postNav"><div class="tabbar">' +
    ["会议纪要", "客户确认稿", "内部变更与验收"]
      .map((t, i) => btn("tab", t, tab === i ? "active" : "", String(i)))
      .join("") +
    '</div><div class="actions">' +
    (canRead ? btn("compare", "比对 TXT / SRT", "sm ghost") : "") +
    btn("discard", "清除本场…", "sm ghost danger", "", !s.exported || blocked) +
    "</div></div>" +
    extra +
    '<div class="report section">' +
    (tab
      ? "<pre>" + h(s.reports[tab - 1]) + "</pre>"
      : '<article class="minutes">' +
        formattedMinutes(summary) +
        "</article>") +
    "</div><footer>" +
    h(
      p.history
        ? "历史草稿保留当时的版本。"
        : "客户稿和内部清单保留散会时的记录。",
    ) +
    (s.keep
      ? "逐字稿已保留。"
      : canRead
        ? "返回首页后将释放完整稿。"
        : "未保留逐字稿。") +
    "请核对后再分享。</footer></div>";
}
