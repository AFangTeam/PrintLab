import Foundation

@MainActor
final class CodexConsole {
    private let workspace: URL
    private let python: URL
    private let helper: URL
    private let resources: URL
    private let deliver: ([String: Any]) -> Void
    private let inputQueue = DispatchQueue(label: "PrintLab.CodexConsole.input")
    private var owner: UUID?
    private var process: Process?
    private var input: FileHandle?
    private var output: FileHandle?
    private var buffer = Data()
    private var result: [String: Any]?
    private(set) var sessionActive = false

    init?(workspace: URL, deliver: @escaping ([String: Any]) -> Void) {
        guard let resources = Bundle.main.resourceURL else { return nil }
        self.resources = resources
        self.workspace = workspace
        self.deliver = deliver
        helper = resources.appendingPathComponent("Workbench/Harness/macos/codex_terminal.py")
        python = resources.appendingPathComponent("Python/bin/python3.12")
        guard FileManager.default.fileExists(atPath: helper.path),
              FileManager.default.isExecutableFile(atPath: python.path) else { return nil }
    }

    func receive(_ message: [String: Any]) {
        guard let identifier = message["id"] as? String, let id = UUID(uuidString: identifier),
              let action = message["action"] as? String else { return }
        switch action {
        case "status", "login", "terminal", "resume":
            start(id, action, message)
        case "input":
            guard sessionActive, owner == id, let data = message["data"] as? String,
                  data.utf8.count <= 16384 else { return }
            write(["type": "input", "data": data])
        case "resize":
            guard sessionActive, owner == id, let size = dimensions(message) else { return }
            write(["type": "resize", "cols": size.0, "rows": size.1])
        case "stop":
            guard owner == id else { return }
            stop()
            send(id, ["type": "result", "state": "stopped"])
        default:
            break
        }
    }

    private func dimensions(_ message: [String: Any]) -> (Int, Int)? {
        guard let cols = message["cols"] as? Int, let rows = message["rows"] as? Int,
              (2...1000).contains(cols), (2...1000).contains(rows) else { return nil }
        return (cols, rows)
    }

    private func start(_ id: UUID, _ action: String, _ message: [String: Any]) {
        guard process == nil else {
            send(id, ["type": "result", "state": "busy"])
            return
        }
        let (cols, rows) = dimensions(message) ?? (80, 24)
        let child = Process()
        let inputPipe = Pipe()
        let outputPipe = Pipe()
        // A final keystroke or resize can race a PTY exit.
        _ = fcntl(inputPipe.fileHandleForWriting.fileDescriptor, F_SETNOSIGPIPE, 1)
        let executable = resources.appendingPathComponent("Codex/bin/codex")
        child.executableURL = python
        child.arguments = ["-I", "-B", helper.path, executable.path, action, String(cols), String(rows)]
        child.currentDirectoryURL = workspace
        child.standardInput = inputPipe
        child.standardOutput = outputPipe
        child.standardError = FileHandle.nullDevice
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = resources.appendingPathComponent("bin").path + ":"
            + (env["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin") + ":/opt/homebrew/bin:/usr/local/bin"
        env["PRINTLAB_ROOT"] = workspace.path
        env["PRINTLAB_DESKTOP_WORKSPACE"] = workspace.path
        child.environment = env

        let reader = outputPipe.fileHandleForReading
        reader.readabilityHandler = { [weak self, weak child] handle in
            let bytes = handle.availableData
            if bytes.isEmpty { handle.readabilityHandler = nil }
            DispatchQueue.main.async {
                guard let self, let child, self.process === child else { return }
                self.consume(bytes, id: id, action: action)
            }
        }
        do {
            try child.run()
            owner = id
            process = child
            sessionActive = action == "terminal" || action == "resume"
            input = inputPipe.fileHandleForWriting
            output = reader
        } catch {
            reader.readabilityHandler = nil
            send(id, ["type": "result", "action": action, "state": "failed"])
        }
    }

    private func consume(_ bytes: Data, id: UUID, action: String) {
        if bytes.isEmpty {
            let state = result?["state"] ?? "failed"
            stop()
            send(id, ["type": "result", "action": action, "state": state])
            return
        }
        buffer.append(bytes)
        while let end = buffer.firstIndex(of: 10) {
            let line = Data(buffer[..<end])
            buffer.removeSubrange(...end)
            guard let message = try? JSONSerialization.jsonObject(with: line) as? [String: Any] else { continue }
            if message["type"] as? String == "result" {
                result = message
            } else {
                send(id, message)
            }
        }
    }

    private func write(_ message: [String: Any]) {
        guard let input, var data = try? JSONSerialization.data(withJSONObject: message) else { return }
        data.append(10)
        let frame = data
        inputQueue.async { try? input.write(contentsOf: frame) }
    }

    private func send(_ id: UUID, _ message: [String: Any]) {
        var event = message
        event["id"] = id.uuidString.lowercased()
        deliver(event)
    }

    func stop() {
        output?.readabilityHandler = nil
        try? output?.close()
        if let input { inputQueue.async { try? input.close() } }
        output = nil
        input = nil
        process = nil
        sessionActive = false
        owner = nil
        result = nil
        buffer.removeAll()
    }
}
