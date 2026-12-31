import AVFoundation
import Carbon.HIToolbox
import Cocoa
import WebKit

typealias Dict = [String: Any]
let root = Bundle.main.bundleURL.deletingLastPathComponent()
final class Capture: NSObject, AVCaptureAudioDataOutputSampleBufferDelegate {
  let q = DispatchQueue(label: "local.meeting.mic")
  var session: AVCaptureSession?
  var channel = 0
  var emit: ((Dict) -> Void)?
  var peak: ((Double) -> Void)?
  var last = Date.distantPast
  static func devices() -> [AVCaptureDevice] {
    AVCaptureDevice.DiscoverySession(
      deviceTypes: [.microphone, .external], mediaType: .audio, position: .unspecified
    ).devices
  }
  func stop() {
    channel = 0
    q.async {
      self.session?.stopRunning()
      self.session = nil
    }
  }
  func start(_ id: String, _ gen: Int) {
    channel = gen
    AVCaptureDevice.requestAccess(for: .audio) { allowed in
      self.q.async {
        guard self.channel == gen else { return }
        func fail(_ s: String) {
          self.emit?(["op": "device", "channel": gen, "msg": s, "error": true])
        }
        guard allowed else {
          fail("麦克风未获授权，请到系统设置 → 隐私与安全性 → 麦克风")
          return
        }
        let dev =
          id.isEmpty
          ? AVCaptureDevice.default(for: .audio) : Capture.devices().first { $0.uniqueID == id }
        guard let dev = dev, let input = try? AVCaptureDeviceInput(device: dev) else {
          fail("找不到选定麦克风")
          return
        }
        let s = AVCaptureSession()
        let out = AVCaptureAudioDataOutput()
        out.audioSettings = [
          AVFormatIDKey: kAudioFormatLinearPCM, AVSampleRateKey: 16000, AVNumberOfChannelsKey: 1,
          AVLinearPCMBitDepthKey: 16, AVLinearPCMIsFloatKey: false,
          AVLinearPCMIsBigEndianKey: false, AVLinearPCMIsNonInterleaved: false,
        ]
        out.setSampleBufferDelegate(self, queue: self.q)
        guard s.canAddInput(input) else {
          fail("麦克风未就绪")
          return
        }
        s.addInput(input)
        guard s.canAddOutput(out) else {
          fail("无法创建音频通道")
          return
        }
        s.addOutput(out)
        self.session = s
        s.startRunning()
        guard s.isRunning else {
          fail("录音启动失败")
          return
        }
        self.emit?(["op": "device", "channel": gen, "msg": "本机听写 · " + dev.localizedName])
      }
    }
  }
  func captureOutput(
    _ output: AVCaptureOutput, didOutput sampleBuffer: CMSampleBuffer,
    from connection: AVCaptureConnection
  ) {
    guard channel > 0, let format = CMSampleBufferGetFormatDescription(sampleBuffer),
      let desc = CMAudioFormatDescriptionGetStreamBasicDescription(format)?.pointee,
      let bb = CMSampleBufferGetDataBuffer(sampleBuffer)
    else { return }
    guard desc.mSampleRate == 16000 && desc.mChannelsPerFrame == 1 && desc.mBitsPerChannel == 16
    else {
      emit?(["op": "device", "channel": channel, "msg": "麦克风格式不支持", "error": true])
      stop()
      return
    }
    let size = CMBlockBufferGetDataLength(bb)
    var data = Data(count: size)
    let status = data.withUnsafeMutableBytes { p in
      CMBlockBufferCopyDataBytes(bb, atOffset: 0, dataLength: size, destination: p.baseAddress!)
    }
    guard status == kCMBlockBufferNoErr else { return }
    if Date().timeIntervalSince(last) > 0.13 {
      last = Date()
      let a: Double = data.withUnsafeBytes { b in
        b.bindMemory(to: Int16.self).reduce(0.0) { max($0, abs(Double($1))) }
      }
      peak?(min(1, a / 10000))
    }
    emit?(["op": "pcm", "channel": channel, "bytes": data.base64EncodedString()])
  }
}
final class App: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate,
  NSWindowDelegate
{
  var window: NSWindow!
  var panel: NSPanel!
  var web: WKWebView!
  var mini: WKWebView!
  let mic = Capture()
  let worker = Process()
  let input = Pipe(), output = Pipe()
  let queue = DispatchQueue(label: "local.meeting.pipe")
  var buf = Data()
  var live = false, hidden = false, minimized = false, urgent = false, closing = false,
    miniReady = false
  var unsaved = false, organizing = false
  var last: Dict?
  var hot: EventHotKeyRef?
  var session = ""
  var pid = ""
  func send(_ d: Dict) {
    guard JSONSerialization.isValidJSONObject(d),
      var data = try? JSONSerialization.data(withJSONObject: d)
    else { return }
    data.append(10)
    queue.async { [self] in
      if worker.isRunning { try? input.fileHandleForWriting.write(contentsOf: data) }
    }
  }
  func call(_ v: WKWebView, _ d: Dict) {
    guard let data = try? JSONSerialization.data(withJSONObject: d) else { return }
    v.evaluateJavaScript(
      "window.receive && window.receive(" + String(decoding: data, as: UTF8.self) + ")",
      completionHandler: nil)
  }
  func incoming(_ d: Dict) {
    if let folder = d["folder"] as? String {
      let url = URL(fileURLWithPath: folder).resolvingSymlinksInPath()
      if url.path.hasPrefix(
        FileManager.default.homeDirectoryForCurrentUser.path
          + "/Library/Application Support/MeetingCopilot/")
      {
        NSWorkspace.shared.open(url)
      }
      return
    }
    if d["micStop"] != nil {
      mic.stop()
      return
    }
    if let id = d["micStart"] as? String, let gen = d["channel"] as? Int {
      mic.start(id, gen)
      return
    }
    if let s = d["state"] as? Dict {
      let was = live
      let review = s["post"] as? Dict
      let after = s["phase"] as? String == "after"
      unsaved = after && (s["exported"] as? Bool != true || review?["unsaved"] as? Bool == true)
      organizing = after && review?["running"] as? Bool == true
      live = s["phase"] as? String == "live"
      if was != live { minimized = false }
      session = s["session"] as? String ?? ""
      pid = s["pid"] as? String ?? ""
      urgent =
        live && s["paused"] as? Bool != true
        && (s["issues"] as? [Dict] ?? []).contains { $0["state"] as? String == "now" }
      last = d
      if miniReady { call(mini, d) }
      if !hidden && !minimized && urgent {
        if !panel.isVisible { panel.orderFrontRegardless() }
      } else {
        panel.orderOut(nil)
      }
      if was && !live && !hidden { window.makeKeyAndOrderFront(nil) }
      if closing && !live {
        closing = false
        if s["exported"] as? Bool == true { NSApp.terminate(nil) } else { restore() }
      }
    }
    call(web, d)
  }
  func makeWeb(_ isMini: Bool) -> WKWebView {
    let c = WKWebViewConfiguration()
    c.websiteDataStore = WKWebsiteDataStore.nonPersistent()
    c.userContentController.add(self, name: "host")
    c.userContentController.addUserScript(
      WKUserScript(
        source: "window.floating=" + (isMini ? "true" : "false"), injectionTime: .atDocumentStart,
        forMainFrameOnly: true))
    // Keep the signed interface in memory. WebKit never needs access to the checkout.
    func content(_ name: String) -> String? {
      guard let url = Bundle.main.resourceURL?.appendingPathComponent(name) else { return nil }
      return try? String(contentsOf: url, encoding: .utf8)
    }
    guard let html = content("index.html"), let css = content("style.css"),
      let minutes = content("minutes.js"), let script = content("app.js")
    else {
      let failure = WKWebView(frame: .zero, configuration: c)
      failure.loadHTMLString("<meta charset='utf-8'><p>应用资源缺失，请从项目目录运行安装或修复。</p>", baseURL: nil)
      return failure
    }
    c.userContentController.addUserScript(
      WKUserScript(
        source: minutes + "\n" + script, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
    let v = WKWebView(frame: .zero, configuration: c)
    v.navigationDelegate = self
    v.loadHTMLString(html.replacingOccurrences(of: "/* meeting-ui */", with: css), baseURL: nil)
    return v
  }
  func webView(
    _ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
    decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
  ) {
    decisionHandler(
      navigationAction.targetFrame?.isMainFrame == true
        && navigationAction.request.url?.absoluteString == "about:blank" ? .allow : .cancel)
  }
  func choose(_ d: Dict) {
    let p = NSOpenPanel()
    let dir = d["kind"] as? String == "代码现状"
    p.canChooseDirectories = dir
    p.canChooseFiles = !dir
    p.allowsMultipleSelection = false
    p.resolvesAliases = false
    p.message = dir ? "只选当前客户的源码子目录。请先排除生产数据和密钥。" : "选取本项目的脱敏文件"
    p.beginSheetModal(for: window) { response in
      if response == .OK, let u = p.url {
        var args = d
        args["op"] = d["target"] as? String == "compare" ? "compare" : "evidence"
        args["path"] = u.path
        self.send(args)
      }
    }
  }
  func restore() {
    hidden = false
    NSApp.activate(ignoringOtherApps: true)
    if window.isMiniaturized { window.deminiaturize(nil) }
    window.makeKeyAndOrderFront(nil)
    if urgent && !minimized { panel.orderFrontRegardless() }
  }
  @objc func toggle() {
    if hidden {
      restore()
      return
    }
    hidden = true
    window.orderOut(nil)
    panel.orderOut(nil)
  }
  func userContentController(
    _ userContentController: WKUserContentController, didReceive message: WKScriptMessage
  ) {
    guard message.frameInfo.isMainFrame, let d = message.body as? Dict, let op = d["op"] as? String
    else { return }
    switch op {
    case "hello":
      if message.webView === mini {
        miniReady = true
        if let d = last { call(mini, d) }
      } else {
        send(d)
      }
    case "devices":
      call(
        web, ["devices": Capture.devices().map { ["id": $0.uniqueID, "name": $0.localizedName] }])
    case "hide": toggle()
    case "mini":
      minimized = !minimized
      if minimized {
        panel.orderOut(nil)
      } else if urgent && !hidden {
        panel.orderFrontRegardless()
      }
      call(web, ["minimized": minimized])
    case "main": restore()
    case "pick": choose(d)
    case "setup": NSWorkspace.shared.open(root.appendingPathComponent("飞书接入.command"))
    case "copy":
      if let t = d["text"] as? String {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(t, forType: .string)
      }
    case "temporary", "note", "start", "home", "new", "select", "update", "evidence", "list",
      "correct", "check", "finish", "analyze", "economy", "mark", "offline", "step", "pause",
      "paint", "folder", "delete", "retry", "discard":
      if d["path"] == nil { send(d) }
    default: break
    }
  }
  func menuSetup() {
    let bar = NSMenu()
    func menu(_ name: String, _ items: [(String, String, String)]) {
      let m = NSMenu(title: name)
      let i = NSMenuItem()
      bar.addItem(i)
      i.submenu = m
      for (title, sel, key) in items {
        let e = m.addItem(withTitle: title, action: Selector(sel), keyEquivalent: key)
        if sel == "toggle" {
          e.target = self
          e.keyEquivalentModifierMask = [.command, .option]
        }
      }
    }
    menu("助手", [("隐藏或恢复两窗", "toggle", "k"), ("退出需求会助手", "terminate:", "q")])
    menu(
      "编辑",
      [
        ("撤销", "undo:", "z"), ("剪切", "cut:", "x"), ("复制", "copy:", "c"), ("粘贴", "paste:", "v"),
        ("全选", "selectAll:", "a"),
      ])
    menu("窗口", [("最小化", "performMiniaturize:", "m"), ("关闭窗口", "performClose:", "w")])
    NSApp.mainMenu = bar
    var type = EventTypeSpec(
      eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
    InstallEventHandler(
      GetApplicationEventTarget(),
      { _, _, ptr in
        if let p = ptr { Unmanaged<App>.fromOpaque(p).takeUnretainedValue().toggle() }
        return noErr
      }, 1, &type, Unmanaged.passUnretained(self).toOpaque(), nil)
    let id = EventHotKeyID(signature: 0x4d43_504c, id: 1)
    RegisterEventHotKey(
      UInt32(kVK_ANSI_K), UInt32(cmdKey | optionKey), id, GetApplicationEventTarget(), 0, &hot)
  }
  func applicationDidFinishLaunching(_ note: Notification) {
    signal(SIGPIPE, SIG_IGN)
    menuSetup()
    let frame = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1280, height: 800)
    window = NSWindow(
      contentRect: NSRect(
        x: 0, y: 0, width: min(frame.width - 36, 940), height: min(frame.height - 58, 654)),
      styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false
    )
    window.isReleasedWhenClosed = false
    window.title = "需求会助手"
    window.minSize = NSSize(width: 810, height: 550)
    window.center()
    window.delegate = self
    window.titlebarAppearsTransparent = true
    window.backgroundColor = NSColor(srgbRed: 0.981, green: 0.981, blue: 0.976, alpha: 1)
    web = makeWeb(false)
    window.contentView = web
    panel = NSPanel(
      contentRect: NSRect(x: frame.maxX - 376, y: frame.maxY - 355, width: 354, height: 286),
      styleMask: [.titled, .nonactivatingPanel, .closable, .resizable], backing: .buffered,
      defer: false)
    panel.title = "私密追问   ·   ⌥⌘K 隐藏"
    panel.minSize = NSSize(width: 330, height: 260)
    panel.level = .floating
    panel.isFloatingPanel = true
    panel.hidesOnDeactivate = false
    panel.delegate = self
    panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
    panel.isReleasedWhenClosed = false
    panel.sharingType = .none
    mini = makeWeb(true)
    panel.contentView = mini
    mic.emit = { [weak self] d in self?.send(d) }
    mic.peak = { [weak self] v in
      DispatchQueue.main.async { if let s = self { s.call(s.web, ["peak": v]) } }
    }
    worker.executableURL = root.appendingPathComponent(".venv/bin/python")
    worker.arguments = ["-u", "-B", root.appendingPathComponent("src/controller.py").path]
    worker.currentDirectoryURL = root
    worker.environment = [
      "HOME": FileManager.default.homeDirectoryForCurrentUser.path,
      "PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "zh_CN.UTF-8",
      "TMPDIR": NSTemporaryDirectory(),
    ].merging(
      ProcessInfo.processInfo.environment.filter {
        ["HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "NO_PROXY", "USER"].contains($0.key.uppercased())
      }
    ) { a, _ in a }
    worker.standardInput = input
    worker.standardOutput = output
    worker.standardError = FileHandle.nullDevice
    output.fileHandleForReading.readabilityHandler = { [weak self] h in
      let d = h.availableData
      if d.isEmpty {
        h.readabilityHandler = nil
        return
      }
      DispatchQueue.main.async {
        guard let self = self else { return }
        self.buf.append(d)
        while let n = self.buf.firstIndex(of: 10) {
          let part = self.buf[..<n]
          self.buf.removeSubrange(...n)
          if let x = try? JSONSerialization.jsonObject(with: part) as? Dict { self.incoming(x) }
        }
      }
    }
    worker.terminationHandler = { [weak self] _ in
      DispatchQueue.main.async {
        guard let s = self else { return }
        s.mic.stop()
        s.live = false
        s.panel.orderOut(nil)
        if !s.closing { s.call(s.web, ["fatal": "本地服务退出。请关闭后重开应用，检查项目环境。"]) }
      }
    }
    do { try worker.run() } catch {
      let a = NSAlert()
      a.messageText = "启动失败"
      a.informativeText = "请保留应用在项目根目录，并运行同目录的安装或修复脚本。"
      a.runModal()
      NSApp.terminate(nil)
    }
    restore()
  }
  func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool
  {
    restore()
    return true
  }
  func windowShouldClose(_ sender: NSWindow) -> Bool {
    if sender === panel {
      minimized = true
      panel.orderOut(nil)
      call(web, ["minimized": true])
      return false
    }
    if live {
      window.miniaturize(nil)
      return false
    }
    NSApp.terminate(nil)
    return false
  }
  func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
    if live {
      let a = NSAlert()
      a.messageText = "会议仍在记录"
      a.informativeText = "结束并保存本机摘记和草稿后退出？这不会启动会后云端整理。"
      a.addButton(withTitle: "结束并退出")
      a.addButton(withTitle: "继续会议")
      if a.runModal() == .alertFirstButtonReturn {
        closing = true
        send(["op": "finish", "pid": pid, "session": session])
      }
      return .terminateCancel
    }
    if unsaved || organizing {
      let a = NSAlert()
      a.messageText = unsaved ? "有未保存的会议内容" : "会议纪要还在整理"
      a.informativeText = unsaved
        ? "退出会丢失未写入磁盘的结果。请先回到会议，重试保存或复制需要的内容。"
        : "本机草稿已经保存。现在退出会停止整理，未保留逐字稿的会议将无法再次整理。"
      a.addButton(withTitle: "返回会议")
      let quit = a.addButton(withTitle: unsaved ? "放弃未保存内容并退出" : "停止并退出")
      quit.hasDestructiveAction = true
      if a.runModal() != .alertSecondButtonReturn {
        restore()
        return .terminateCancel
      }
    }
    closing = true
    mic.stop()
    try? input.fileHandleForWriting.close()
    if let k = hot { UnregisterEventHotKey(k) }
    return .terminateNow
  }
}
let app = NSApplication.shared
let delegate = App()
app.setActivationPolicy(.regular)
app.delegate = delegate
app.run()
