// Build with scripts/verify_macos_dmg.py. This runner is never included in PrintLab.app.
import AppKit
import WebKit
@testable import PrintLabDesktop

struct CheckFailure: Error, CustomStringConvertible {
    let description: String
    init(_ description: String) { self.description = description }
}

@main
@MainActor
enum DesktopSmoke {
    static func main() {
        let application = NSApplication.shared
        application.setActivationPolicy(.accessory)
        let delegate = PrintLabDelegate()
        application.delegate = delegate
        Task {
            do {
                guard Bundle.main.bundleIdentifier?.hasPrefix("org.printlab.smoke.") == true else {
                    throw CheckFailure("Unexpected test application identifier")
                }
                @MainActor func workbench() -> WKWebView? {
                    application.windows.compactMap { $0.contentView as? WKWebView }.first
                }
                let deadline = Date().addingTimeInterval(10)
                while workbench() == nil && Date() < deadline {
                    try await Task.sleep(nanoseconds: 100_000_000)
                }
                guard let view = workbench() else {
                    throw CheckFailure("No isolated PrintLab web view")
                }
                try await run(view)
                print("Native workbench check passed")
                delegate.applicationWillTerminate(Notification(name: NSApplication.willTerminateNotification))
                exit(0)
            } catch {
                fputs("Desktop verification failed: \(error)\n", stderr)
                delegate.applicationWillTerminate(Notification(name: NSApplication.willTerminateNotification))
                exit(1)
            }
        }
        application.run()
    }

    static func run(_ view: WKWebView) async throws {
        func waitFor(_ condition: String, _ label: String) async throws {
            let deadline = Date().addingTimeInterval(25)
            while Date() < deadline {
                if (try? await view.evaluateJavaScript("Boolean(\(condition))") as? Bool) == true { return }
                try await Task.sleep(nanoseconds: 100_000_000)
            }
            let summary = try? await view.evaluateJavaScript("""
                [location.hash, document.documentElement.lang, document.documentElement.dataset.theme,
                 window.printlabCodex, document.querySelector('.codex-actions')?.innerText,
                 document.querySelector('.codex-header p')?.innerText,
                 document.querySelector('.xterm-rows')?.textContent?.trim().length,
                 document.querySelector('.codex-screen')?.getBoundingClientRect().height
                ].join(' | ')
            """)
            throw CheckFailure("Timed out checking \(label) (\(summary ?? "no page"))")
        }

        func click(_ selector: String) async throws {
            try await waitFor("document.querySelector('\(selector)')", selector)
            _ = try await view.evaluateJavaScript("document.querySelector('\(selector)').click()")
        }

        func menu(_ section: String) throws {
            for menu in NSApp.mainMenu?.items.compactMap({ $0.submenu }) ?? [] {
                if let index = menu.items.firstIndex(where: { $0.representedObject as? String == section }) {
                    menu.performActionForItem(at: index)
                    return
                }
            }
            throw CheckFailure("Missing menu item for \(section)")
        }

        let mode = ProcessInfo.processInfo.environment["PRINTLAB_TEST_MODE"]
        try await waitFor("window.printlabCodex && document.querySelector('.app-shell main h1')", "workbench startup")
        if mode == "preferences" {
            try await waitFor("document.documentElement.lang === 'zh-CN' && document.documentElement.dataset.theme === 'dark'",
                              "language and theme after relaunch")
            try menu("codex")
            try await waitFor("document.querySelector('.codex-actions')?.innerText.includes('使用 ChatGPT 登录')",
                              "signed-out Chinese Codex view")
            UserDefaults.standard.removePersistentDomain(forName: Bundle.main.bundleIdentifier!)
            return
        }
        if mode == "signed-out" {
            try menu("device")
            try await waitFor("document.querySelector('.connection-help a[href=\"printlab://workspace\"]')",
                              "native workspace link")
            try Data().write(to: URL(fileURLWithPath: "restart-request"))
            try await click(".stale-banner button")
            try await waitFor("location.hash === '#/device' && document.querySelector('.connection-help') && !document.querySelector('.stale-banner')",
                              "device page restored after server restart")
            try menu("codex")
            try await waitFor("document.querySelector('.codex-actions')?.innerText.includes('Sign in with ChatGPT')",
                              "signed-out Codex check")
            _ = try await view.evaluateJavaScript("""
                const lang = document.querySelector('.language-select');
                lang.value = 'zh-CN';
                lang.dispatchEvent(new Event('change', {bubbles:true}));
                document.querySelector('.topbar-actions button').click();
            """)
            try await waitFor("document.documentElement.lang === 'zh-CN' && document.documentElement.dataset.theme === 'dark'",
                              "appearance selection")
            guard UserDefaults.standard.string(forKey: "PrintLabInterfaceLanguage") == "zh-CN",
                  UserDefaults.standard.string(forKey: "PrintLabInterfaceTheme") == "dark" else {
                throw CheckFailure("Preferences did not reach native code")
            }
            UserDefaults.standard.synchronize()
            return
        }

        try menu("onboarding")
        try await click(".setup-actions .primary")
        try await waitFor("document.querySelector('.codex-draft')?.innerText.includes('onboarding status')",
                          "Codex setup prompt")
        let existing = mode == "existing"
        let open = existing ? "Open Codex terminal" : "Sign in with ChatGPT"
        try await waitFor("document.querySelector('.codex-actions .primary')?.innerText.includes('\(open)')", open)
        try await click(".codex-actions .primary")
        let ready = existing ? "/OpenAI\\s+Codex|trust|gpt-/i" : "/Codex fixture ready/"
        try await waitFor("\(ready).test(document.querySelector('.xterm-rows')?.textContent)", "PTY output")
        try menu("projects")
        try await waitFor("location.hash === '#/projects'", "projects shortcut")
        try menu("codex")
        try await waitFor("!document.querySelector('.codex-route').hidden && \(ready).test(document.querySelector('.xterm-rows')?.textContent)",
                          "terminal retained across native menu navigation")
        if !existing {
            let early = try await view.evaluateJavaScript("document.querySelector('.xterm-rows')?.textContent.includes('Draft received')")
            guard early as? Bool == false else { throw CheckFailure("Draft inserted without a click") }
            try await click(".codex-draft .button")
            try await waitFor("document.querySelector('.xterm-rows')?.textContent.includes('Draft received')", "PTY input")
        }
        try await click(".codex-header button")
        try await waitFor("document.querySelector('.codex-actions')?.innerText.includes('Open Codex terminal')", "session stopped")
    }
}
