import AppKit
import WebKit

@MainActor
final class BundledWorkbench {
    let workspace: URL
    var onUnexpectedExit: (() -> Void)?
    private let script: URL
    private let python: URL
    private var process: Process?
    private var input: Pipe?
    private var runDirectory: URL?

    init?() {
        guard let resources = Bundle.main.resourceURL else { return nil }
        script = resources.appendingPathComponent("Workbench/Harness/macos/desktop.py")
        guard FileManager.default.fileExists(atPath: script.path) else { return nil }
        python = resources.appendingPathComponent("Python/bin/python3.12")
        let support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        workspace = ProcessInfo.processInfo.environment["PRINTLAB_DESKTOP_WORKSPACE"]
            .map { URL(fileURLWithPath: $0, isDirectory: true).standardizedFileURL }
            ?? support.appendingPathComponent("PrintLab/Workspace", isDirectory: true)
    }

    var baseURL: URL? {
        guard process?.isRunning == true,
              let file = runDirectory?.appendingPathComponent("port"),
              let text = try? String(contentsOf: file, encoding: .ascii),
              let port = UInt16(text), port > 0 else { return nil }
        return URL(string: "http://127.0.0.1:\(port)/")
    }

    func start() throws {
        guard process?.isRunning != true else { return }
        stop()
        let files = FileManager.default
        let run = files.temporaryDirectory.appendingPathComponent("PrintLab-\(UUID())", isDirectory: true)
        try files.createDirectory(at: run, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        runDirectory = run
        let logs = workspace.appendingPathComponent("Runtime/logs", isDirectory: true)
        try files.createDirectory(at: logs, withIntermediateDirectories: true)
        let log = logs.appendingPathComponent("desktop.log")
        if !files.fileExists(atPath: log.path) { files.createFile(atPath: log.path, contents: nil) }
        let output = try FileHandle(forWritingTo: log)
        defer { try? output.close() }
        try output.seekToEnd()

        let child = Process()
        let pipe = Pipe()
        child.executableURL = python
        child.arguments = ["-I", "-B", script.path, "serve", workspace.path, run.appendingPathComponent("port").path]
        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = (environment["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin")
            + ":/opt/homebrew/bin:/usr/local/bin"
        child.environment = environment
        child.currentDirectoryURL = workspace
        child.standardInput = pipe
        child.standardOutput = output
        child.standardError = output
        child.terminationHandler = { [weak self] child in
            DispatchQueue.main.async {
                guard let self, self.process === child else { return }
                self.onUnexpectedExit?()
            }
        }
        try child.run()
        input = pipe
        process = child
    }

    func stop() {
        try? input?.fileHandleForWriting.close()
        if let runDirectory { try? FileManager.default.removeItem(at: runDirectory) }
        runDirectory = nil
        input = nil
        process = nil
    }
}

@MainActor
final class PrintLabDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, NSWindowDelegate, WKScriptMessageHandler, WKDownloadDelegate {
    private var window: NSWindow!
    private var web: WKWebView!
    private var codexConsole: CodexConsole?
    private let bundled = BundledWorkbench()
    private var baseURL: URL? {
        if let bundled { return bundled.baseURL }
        return URL(string: "http://127.0.0.1:8018/")
    }
    private var readinessGeneration = 0
    private let languageKey = "PrintLabInterfaceLanguage"
    private let themeKey = "PrintLabInterfaceTheme"
    private var theme: String { UserDefaults.standard.string(forKey: themeKey) == "dark" ? "dark" : "light" }
    private var language: String { UserDefaults.standard.string(forKey: languageKey) == "zh-CN" ? "zh-CN" : "en" }

    private func localized(_ english: String, _ chinese: String) -> String {
        language == "zh-CN" ? chinese : english
    }

    private func injectPreferences(_ controller: WKUserContentController) {
        controller.removeAllUserScripts()
        let availability = codexConsole != nil ? "true" : "false"
        let script = "window.printlabLanguage = '\(language)'; window.printlabTheme = '\(theme)'; window.printlabCodex = \(availability)"
        controller.addUserScript(WKUserScript(source: script,
                                             injectionTime: .atDocumentStart, forMainFrameOnly: true))
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame,
              let url = message.frameInfo.request.url, isWorkbench(url),
              let page = web.url, isWorkbench(page) else { return }
        if message.name == "printlabTheme" {
            guard let next = message.body as? String,
                  ["light", "dark"].contains(next), next != theme else { return }
            UserDefaults.standard.set(next, forKey: themeKey)
            injectPreferences(userContentController)
            updateAppearance()
            return
        }
        if message.name == "printlabCodex" {
            if let action = message.body as? [String: Any] { codexConsole?.receive(action) }
            return
        }
        guard message.name == "printlabLanguage",
              let next = message.body as? String, ["en", "zh-CN"].contains(next), next != language else { return }
        UserDefaults.standard.set(next, forKey: languageKey)
        injectPreferences(userContentController)
        setupMenus()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        if let bundled {
            codexConsole = CodexConsole(workspace: bundled.workspace) { [weak self] event in
                self?.web?.callAsyncJavaScript("window.dispatchEvent(new CustomEvent('printlab:codex', {detail: event}))",
                                               arguments: ["event": event], in: nil, in: .page,
                                               completionHandler: nil)
            }
        }
        setupMenus()
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .default()
        injectPreferences(config.userContentController)
        config.userContentController.add(self, name: "printlabLanguage")
        config.userContentController.add(self, name: "printlabTheme")
        if codexConsole != nil { config.userContentController.add(self, name: "printlabCodex") }
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        web.uiDelegate = self
        web.allowsBackForwardNavigationGestures = true
        window = NSWindow(contentRect: NSRect(x:0,y:0,width:1240,height:860), styleMask:[.titled,.closable,.miniaturizable,.resizable], backing:.buffered, defer:false)
        window.title = "PrintLab"
        window.minSize = NSSize(width:720,height:560)
        window.setFrameAutosaveName("PrintLabStudioWindow")
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.contentView = web
        updateAppearance()
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        bundled?.onUnexpectedExit = { [weak self] in
            // Keep the existing page and any draft intact until the user reconnects.
            self?.web.evaluateJavaScript("window.dispatchEvent(new Event('printlab:disconnected'))")
        }
        connect()
    }

    private func updateAppearance() {
        window.appearance = NSAppearance(named: theme == "dark" ? .darkAqua : .aqua)
    }

    private func setupMenus() {
        let bar = NSMenu()
        let appItem = NSMenuItem();bar.addItem(appItem)
        let appMenu = NSMenu();appItem.submenu = appMenu
        appMenu.addItem(withTitle:localized("About PrintLab", "关于 PrintLab"), action:#selector(about), keyEquivalent:"")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle:localized("Hide PrintLab", "隐藏 PrintLab"), action:#selector(NSApplication.hide(_:)), keyEquivalent:"h")
        let hideOthers=appMenu.addItem(withTitle:localized("Hide Others", "隐藏其他"),action:#selector(NSApplication.hideOtherApplications(_:)),keyEquivalent:"h")
        hideOthers.keyEquivalentModifierMask=[.command,.option]
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle:localized("Quit PrintLab", "退出 PrintLab"),action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        let editItem=NSMenuItem();bar.addItem(editItem)
        let edit=NSMenu(title:localized("Edit", "编辑"));editItem.submenu=edit
        for (title,action,key) in [(localized("Undo", "撤销"),"undo:","z"),(localized("Cut", "剪切"),"cut:","x"),(localized("Copy", "复制"),"copy:","c"),(localized("Paste", "粘贴"),"paste:","v"),(localized("Select All", "全选"),"selectAll:","a")] {
            edit.addItem(withTitle:title,action:Selector(action),keyEquivalent:key)
        }
        let viewItem=NSMenuItem();bar.addItem(viewItem)
        let view=NSMenu(title:localized("Studio", "工作室"));viewItem.submenu=view
        var sections = [
            (localized("Overview", "总览"), "overview", "1"),
            (localized("Setup & Team", "配置与队伍"), "onboarding", "7"),
            (localized("Prepared Prints", "待打印"), "prepared", "8"),
            (localized("Projects", "项目"), "projects", "2"),
            (localized("Print History", "打印历史"), "history", "9"),
            (localized("Favorites", "灵感收藏"), "favorites", "0"),
            (localized("Shopping List", "购物清单"), "shop", "3"),
            (localized("Library", "资料与经验"), "library", "4"),
            (localized("Device & Materials", "设备与材料"), "device", "5")
        ]
        if codexConsole != nil { sections.append((localized("Codex Terminal", "Codex 终端"), "codex", "6")) }
        for (title, section, key) in sections {
            let item = view.addItem(withTitle: title, action: #selector(goToSection(_:)), keyEquivalent: key)
            item.representedObject = section
            item.target = self
        }
        view.addItem(.separator())
        let reload=view.addItem(withTitle:localized("Reload", "重新载入"),action:#selector(reload),keyEquivalent:"r");reload.target=self
        let browser=view.addItem(withTitle:localized("Open in Browser", "在浏览器中打开"),action:#selector(openInBrowser),keyEquivalent:"");browser.target=self
        let folder=view.addItem(withTitle:localized("Open Workspace Folder", "打开工作空间文件夹"),action:#selector(openWorkspace),keyEquivalent:"");folder.target=self
        let windowItem=NSMenuItem();bar.addItem(windowItem)
        let winMenu=NSMenu(title:localized("Window", "窗口"));windowItem.submenu=winMenu
        winMenu.addItem(withTitle:localized("Minimize", "最小化"),action:#selector(NSWindow.performMiniaturize(_:)),keyEquivalent:"m")
        winMenu.addItem(withTitle:localized("Close Window", "关闭窗口"),action:#selector(NSWindow.performClose(_:)),keyEquivalent:"w")
        NSApp.windowsMenu=winMenu
        NSApp.mainMenu=bar
    }

    @objc private func about() {
        NSApp.orderFrontStandardAboutPanel(options:[.applicationName:"PrintLab",.credits:NSAttributedString(string:localized("PrintLab by AFangTeam\nLocal workspace for 3D design and printing", "PrintLab by AFangTeam\n本地 3D 设计与打印工作空间"))])
    }
    @objc private func goToSection(_ item:NSMenuItem) {
        guard let section=item.representedObject as? String else{return}
        window.makeKeyAndOrderFront(nil)
        guard let page = web.url, isWorkbench(page) else {
            if confirmEndSession() { connect(route: "/" + section) }
            return
        }
        // A same-document route change preserves the live terminal and forms.
        web.callAsyncJavaScript("location.hash = '/' + section", arguments: ["section": section],
                                in: nil, in: .page, completionHandler: nil)
    }
    private func confirmEndSession() -> Bool {
        guard codexConsole?.sessionActive == true else { return true }
        let alert = NSAlert()
        alert.messageText = localized("End the active Codex session?", "结束当前 Codex 会话？")
        alert.informativeText = localized("This will interrupt any work in progress in the terminal.",
                                          "这将中断终端内正在进行的工作。")
        alert.addButton(withTitle: localized("Keep session", "保留会话"))
        alert.addButton(withTitle: localized("End session", "结束会话"))
        return alert.runModal() == .alertSecondButtonReturn
    }
    @objc private func reload() {
        if confirmEndSession() { connect() }
    }
    @objc private func openInBrowser() {
        if let url = web.url, internalURL(url) {
            NSWorkspace.shared.open(url)
        } else if let baseURL {
            NSWorkspace.shared.open(baseURL)
        }
    }
    private var workspaceURL: URL {
        let checkout = Bundle.main.object(forInfoDictionaryKey: "PrintLabWorkspace") as? String
            ?? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("PrintLab").path
        return bundled?.workspace ?? URL(fileURLWithPath: checkout, isDirectory: true)
    }
    @objc private func openWorkspace() { NSWorkspace.shared.open(workspaceURL) }

    private func startExistingService(_ label:String) {
        let proc=Process();proc.executableURL=URL(fileURLWithPath:"/bin/launchctl")
        // No -k: an already-running service, including an active print, stays running.
        proc.arguments=["kickstart","gui/\(getuid())/\(label)"]
        proc.standardOutput=FileHandle.nullDevice;proc.standardError=FileHandle.nullDevice
        try? proc.run()
    }
    private func connect(route: String? = nil) {
        codexConsole?.stop()
        // The server may restart on a different port. Restore only the hash route.
        let destination = route ?? web.url?.fragment
        readinessGeneration+=1
        let generation=readinessGeneration
        message(localized("Opening the workbench", "正在打开工作台"), detail:localized("Loading local projects and materials…", "正在读取本地项目与材料…"), retry:false)
        do {
            try bundled?.start()
        } catch {
            unavailable()
            return
        }
        if bundled == nil { startExistingService("com.afang.printlab.studio") }
        checkReady(attempt:0,generation:generation,destination:destination)
    }
    private func checkReady(attempt:Int,generation:Int,destination:String?) {
        guard readinessGeneration == generation else { return }
        guard let baseURL else {
            retryCheck(attempt: attempt, generation: generation, destination: destination)
            return
        }
        var request=URLRequest(url:baseURL.appendingPathComponent("api/health"))
        request.timeoutInterval=2
        URLSession.shared.dataTask(with:request){[weak self] data,response,error in
            let health = data.flatMap{try? JSONSerialization.jsonObject(with:$0) as? [String:Any]}
            let ready=(response as? HTTPURLResponse)?.statusCode==200 && health?["ok"] as? Bool==true
            DispatchQueue.main.async {
                guard let self=self,self.readinessGeneration==generation else{return}
                if ready {
                    if self.bundled == nil { self.startExistingService("com.afang.printlab.bambuddy") }
                    var target = URLComponents(url: baseURL, resolvingAgainstBaseURL: false)
                    target?.fragment = destination?.hasPrefix("/") == true ? destination : "/overview"
                    self.web.load(URLRequest(url: target?.url ?? baseURL))
                } else {
                    self.retryCheck(attempt: attempt, generation: generation, destination: destination)
                }
            }
        }.resume()
    }
    private func retryCheck(attempt: Int, generation: Int, destination: String?) {
        guard attempt < 30 else { unavailable(); return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
            self.checkReady(attempt: attempt + 1, generation: generation, destination: destination)
        }
    }

    private func unavailable() {
        let detail = bundled == nil
            ? localized("Start the local PrintLab service and try again.", "启动本地 PrintLab 服务后重试。")
            : localized("Try again or open your workspace and check Runtime/logs/desktop.log.", "请重试，或打开工作空间并检查 Runtime/logs/desktop.log。")
        message(localized("Workbench unavailable", "工作台暂时无法连接"), detail: detail, retry: true)
    }
    private func message(_ title:String,detail:String,retry:Bool) {
        let actions=retry ? "<a href='printlab://retry'>\(localized("Reconnect", "重新连接"))</a><a class='secondary' href='printlab://workspace'>\(localized("Open Workspace", "打开工作空间"))</a>" : ""
        web.loadHTMLString("""
        <!doctype html><html lang="\(language)"><meta charset="utf-8"><style>
        :root{color-scheme:light dark}body{font-family:-apple-system,BlinkMacSystemFont,sans-serif;margin:0;min-height:100vh;display:grid;place-items:center;background:#f7f8f5;color:#28332b}main{text-align:center;max-width:480px;padding:32px}h1{font-size:28px;font-weight:600}p{line-height:1.8;color:#757e73}a{display:inline-block;margin:24px 8px 0;padding:12px 24px;border-radius:8px;text-decoration:none;background:#456c4c;color:white}.secondary{background:#e6eddf;color:#456c4c}@media(prefers-color-scheme:dark){body{background:#191e1a;color:#e1e8dc}p{color:#a1aa9a}}
        </style><main><h1>\(title)</h1><p>\(detail)</p>\(actions)</main></html>
        """,baseURL:nil)
    }
    private func internalURL(_ url:URL)->Bool {
        guard let baseURL else { return false }
        return url.scheme == baseURL.scheme && url.host == baseURL.host && url.port == baseURL.port
            && url.user == nil && url.password == nil
    }
    private func isWorkbench(_ url: URL) -> Bool {
        internalURL(url) && ["/", "/index.html"].contains(url.path)
    }
    private func isArtifact(_ url: URL) -> Bool {
        internalURL(url) && (url.path.hasPrefix("/api/files/") || url.path.hasPrefix("/api/documents/"))
    }
    func webView(_ webView:WKWebView,decidePolicyFor navigationAction:WKNavigationAction,decisionHandler:@escaping(WKNavigationActionPolicy)->Void) {
        guard let url=navigationAction.request.url else{decisionHandler(.cancel);return}
        if url.scheme=="printlab" {
            guard navigationAction.sourceFrame.isMainFrame else {decisionHandler(.cancel);return}
            if url.host=="retry" {reload()}
            if url.host=="workspace" {openWorkspace()}
            decisionHandler(.cancel);return
        }
        if navigationAction.shouldPerformDownload {
            decisionHandler(isArtifact(url) ? .download : .cancel)
            return
        }
        if isWorkbench(url) || url.scheme == "about" { decisionHandler(.allow); return }
        if isArtifact(url) || (internalURL(url) && url.path.hasPrefix("/api/print-manager/")) {
            NSWorkspace.shared.open(url)
            decisionHandler(.cancel)
            return
        }
        if navigationAction.navigationType == .linkActivated, ["http","https"].contains(url.scheme ?? "") {NSWorkspace.shared.open(url)}
        decisionHandler(.cancel)
    }
    func webView(_ webView:WKWebView,createWebViewWith configuration:WKWebViewConfiguration,for navigationAction:WKNavigationAction,windowFeatures:WKWindowFeatures)->WKWebView? {
        if let url=navigationAction.request.url {
            if isWorkbench(url), let fragment = url.fragment {
                webView.callAsyncJavaScript("location.hash = fragment", arguments: ["fragment": fragment],
                                            in: nil, in: .page, completionHandler: nil)
            } else if ["http", "https"].contains(url.scheme ?? "") { NSWorkspace.shared.open(url) }
        }
        return nil
    }
    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }
    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String,
                  completionHandler: @escaping (URL?) -> Void) {
        guard let url = response.url, isArtifact(url),
              (response as? HTTPURLResponse)?.statusCode == 200 else {
            completionHandler(nil)
            downloadFailed()
            return
        }
        let save = NSSavePanel()
        save.nameFieldStringValue = url.lastPathComponent
        save.beginSheetModal(for: window) { result in
            completionHandler(result == .OK ? save.url : nil)
        }
    }
    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        if (error as NSError).code != NSURLErrorCancelled { downloadFailed() }
    }
    private func downloadFailed() {
        let alert = NSAlert()
        alert.messageText = localized("Could not save this file.", "无法保存此文件。")
        alert.informativeText = localized("Refresh the workbench and choose a new filename.",
                                          "请刷新工作台后选择新的文件名。")
        alert.beginSheetModal(for: window)
    }
    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) {
        // A new document has no owner for the previous document's PTY.
        codexConsole?.stop()
    }
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        codexConsole?.stop()
        unavailable()
    }
    func webView(_ webView:WKWebView,didFailProvisionalNavigation navigation:WKNavigation!,withError error:Error) {
        if (error as NSError).code != NSURLErrorCancelled {message(localized("Page unavailable", "页面暂时无法打开"),detail:localized("Choose Studio > Reload to reconnect.", "请选择“工作室 → 重新载入”重新连接。"),retry:true)}
    }
    func applicationShouldHandleReopen(_ sender:NSApplication,hasVisibleWindows flag:Bool)->Bool {
        window.makeKeyAndOrderFront(nil);return true
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool {false}
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        confirmEndSession() ? .terminateNow : .terminateCancel
    }
    func applicationWillTerminate(_ notification: Notification) {
        web?.configuration.userContentController.removeScriptMessageHandler(forName: "printlabTheme")
        web?.configuration.userContentController.removeScriptMessageHandler(forName: "printlabLanguage")
        web?.configuration.userContentController.removeScriptMessageHandler(forName: "printlabCodex")
        codexConsole?.stop()
        bundled?.stop()
    }
}
@main
enum PrintLabApp {
    @MainActor
    static func main() {
        let application = NSApplication.shared
        application.setActivationPolicy(.regular)
        let delegate = PrintLabDelegate()
        application.delegate = delegate
        application.run()
    }
}
