import AppKit
import ApplicationServices
import CoreGraphics
import ImageIO
import UniformTypeIdentifiers
import ScreenCaptureKit
import Foundation

func attr(_ e: AXUIElement, _ name: String) -> AnyObject? {
    var v: AnyObject?
    return AXUIElementCopyAttributeValue(e, name as CFString, &v) == .success ? v : nil
}
func asAXUIElement(_ v: AnyObject?) -> AXUIElement? {
    guard let v = v, CFGetTypeID(v) == AXUIElementGetTypeID() else { return nil }
    return unsafeBitCast(v, to: AXUIElement.self)
}
func asAXValue(_ v: AnyObject?) -> AXValue? {
    guard let v = v, CFGetTypeID(v) == AXValueGetTypeID() else { return nil }
    return unsafeBitCast(v, to: AXValue.self)
}
func axWindows(_ pid: Int32) -> [AXUIElement] {
    let app = AXUIElementCreateApplication(pid)
    return (attr(app, kAXWindowsAttribute) as? [AXUIElement]) ?? []
}
func trustCheck() -> Int32 {
    let ax = AXIsProcessTrusted()
    let sr = CGPreflightScreenCaptureAccess()
    print("ax=\(ax) screen=\(sr)")
    return 0
}
func requestTrust() {
    let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
    _ = AXIsProcessTrustedWithOptions(opts)
    let sr = CGPreflightScreenCaptureAccess()
    if !sr { _ = CGRequestScreenCaptureAccess() }
    print("requested")
}
func activate(_ pid: Int32) -> Int32 {
    if let app = NSRunningApplication(processIdentifier: pid) {
        let ok = app.activate(options: [.activateAllWindows])
        print("activate=\(ok)")
        return ok ? 0 : 1
    }
    print("no app")
    return 1
}
func place(_ pid: Int32, _ title: String, _ x: Double, _ y: Double, _ w: Double, _ h: Double) -> Int32 {
    var count = 0
    var failed = false
    for win in axWindows(pid) {
        let t = (attr(win, kAXTitleAttribute) as? String) ?? ""
        if t == title {
            var p = CGPoint(x: x, y: y); var s = CGSize(width: w, height: h)
            let pv = AXValueCreate(.cgPoint, &p)!; let sv = AXValueCreate(.cgSize, &s)!
            let r1 = AXUIElementSetAttributeValue(win, kAXPositionAttribute as CFString, pv)
            let r2 = AXUIElementSetAttributeValue(win, kAXSizeAttribute as CFString, sv)
            AXUIElementPerformAction(win, kAXRaiseAction as CFString)
            print("place '\(t)' move=\(r1.rawValue) size=\(r2.rawValue)")
            if r1 != .success || r2 != .success { failed = true }
            count += 1
        }
    }
    if count == 0 { print("no window '\(title)'"); return 1 }
    // 错误码表达失败（MC-14）：AX 权限缺失/窗口不可移动时返回 1，调用方可据此记日志或重试。
    return failed ? 1 : 0
}
func click(_ x: Double, _ y: Double) -> Int32 {
    let p = CGPoint(x: x, y: y)
    let src = CGEventSource(stateID: .hidSystemState)
    guard let move = CGEvent(mouseEventSource: src, mouseType: .mouseMoved, mouseCursorPosition: p, mouseButton: .left),
          let down = CGEvent(mouseEventSource: src, mouseType: .leftMouseDown, mouseCursorPosition: p, mouseButton: .left),
          let up = CGEvent(mouseEventSource: src, mouseType: .leftMouseUp, mouseCursorPosition: p, mouseButton: .left) else {
        print("click event creation failed")
        return 1
    }
    move.post(tap: .cghidEventTap)
    usleep(120000)
    down.post(tap: .cghidEventTap)
    usleep(80000)
    up.post(tap: .cghidEventTap)
    return 0
}
func closeWindow(_ pid: Int32, _ title: String) -> Int32 {
    var closed = 0
    for w in axWindows(pid) {
        let t = (attr(w, kAXTitleAttribute) as? String) ?? ""
        if t == title, let btn = asAXUIElement(attr(w, kAXCloseButtonAttribute)) {
            let r = AXUIElementPerformAction(btn, kAXPressAction as CFString)
            if r == .success { closed += 1 }
        }
    }
    print("closed=\(closed)")
    return closed > 0 ? 0 : 1
}
func axWindowList(_ pids: [Int32]) -> [[String: Any]] {
    var out: [[String: Any]] = []
    for pid in pids {
        for w in axWindows(pid) {
            guard let t = attr(w, kAXTitleAttribute) as? String, !t.isEmpty else { continue }
            guard let pv = asAXValue(attr(w, kAXPositionAttribute)),
                  let sv = asAXValue(attr(w, kAXSizeAttribute)) else { continue }
            var p = CGPoint.zero
            var s = CGSize.zero
            guard AXValueGetValue(pv, .cgPoint, &p), AXValueGetValue(sv, .cgSize, &s) else { continue }
            if s.width <= 0 || s.height <= 0 { continue }
            out.append(["owner": "微信", "name": t, "id": 0, "pid": Int(pid),
                        "x": Double(p.x), "y": Double(p.y), "w": Double(s.width), "h": Double(s.height)])
        }
    }
    return out
}
func wechatPidsFromWorkspace() -> [Int32] {
    let apps = NSWorkspace.shared.runningApplications.filter {
        ($0.localizedName ?? "").contains("微信") || ($0.localizedName ?? "").contains("WeChat") ||
        ($0.bundleIdentifier ?? "").contains("xinWeChat") || ($0.bundleIdentifier ?? "").contains("WeChat")
    }
    return apps.map { $0.processIdentifier }
}
func cgWechatWindows() -> (windows: [[String: Any]], pids: [Int32]) {
    let opts: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
    guard let list = CGWindowListCopyWindowInfo(opts, kCGNullWindowID) as? [[String: Any]] else { return ([], []) }
    var out: [[String: Any]] = []
    var pids: [Int32] = []
    for w in list {
        let owner = w[kCGWindowOwnerName as String] as? String ?? ""
        let layer = w[kCGWindowLayer as String] as? Int ?? 0
        if layer != 0 { continue }
        if !(owner.contains("微信") || owner.contains("WeChat") || owner.contains("Weixin")) { continue }
        let name = w[kCGWindowName as String] as? String ?? ""
        let num = w[kCGWindowNumber as String] as? Int ?? 0
        let pid = w[kCGWindowOwnerPID as String] as? Int ?? 0
        let b = w[kCGWindowBounds as String] as? [String: Any] ?? [:]
        let x = b["X"] as? Double ?? 0, y = b["Y"] as? Double ?? 0
        let width = b["Width"] as? Double ?? 0, height = b["Height"] as? Double ?? 0
        out.append(["owner": owner, "name": name, "id": num, "pid": pid, "x": x, "y": y, "w": width, "h": height])
        if pid > 0, !pids.contains(Int32(pid)) { pids.append(Int32(pid)) }
    }
    return (out, pids)
}
func axWindowTitles(_ pids: [Int32]) -> [[String: Any]] {
    var out: [[String: Any]] = []
    for pid in pids {
        for w in axWindows(pid) {
            guard let t = attr(w, kAXTitleAttribute) as? String, !t.isEmpty else { continue }
            out.append(["owner": "微信", "name": t, "pid": Int(pid)])
        }
    }
    return out
}
// macOS 未授予「屏幕录制」时 CGWindowName 为空：改用必需的辅助功能 API 读取窗口标题/尺寸，
// 否则 pupu/xmh 脚本会误判“找不到微信主窗口”而失败，走不到图标识别降级路径。
func gatherWindows() -> [[String: Any]] {
    let cg = cgWechatWindows()
    var out = cg.windows
    var pids = cg.pids
    if out.isEmpty || out.allSatisfy({ (($0["name"] as? String) ?? "").isEmpty }) {
        if pids.isEmpty { pids = wechatPidsFromWorkspace() }
        let axOut = axWindowList(pids)
        if !axOut.isEmpty { out = axOut }
    }
    return out
}
func listWindows(brief: Bool = false) -> Int32 {
    var out: [[String: Any]]
    if brief {
        // MC-13：--brief 只输出 owner/name/pid；AX 兜底也只读标题、不读位置/尺寸。
        let cg = cgWechatWindows()
        out = cg.windows.map {
            ["owner": $0["owner"] as? String ?? "微信", "name": $0["name"] as? String ?? "", "pid": $0["pid"] as? Int ?? 0]
        }
        if out.isEmpty || out.allSatisfy({ (($0["name"] as? String) ?? "").isEmpty }) {
            var pids = cg.pids
            if pids.isEmpty { pids = wechatPidsFromWorkspace() }
            let axOut = axWindowTitles(pids)
            if !axOut.isEmpty { out = axOut }
        }
    } else {
        out = gatherWindows()
    }
    if let data = try? JSONSerialization.data(withJSONObject: out, options: []), let s = String(data: data, encoding: .utf8) {
        print(s)
    } else { print("[]") }
    return 0
}
/// 轻量文件签名：缺失/不可读返回 ""；存在时返回 size + mtime(ms) + FNV-1a 64 内容哈希。
/// 仅用于 wait-window 进程内发现 token 文件变化（最终仍由 Python token_sig 与 before 复核）。
func fileSig(_ path: String) -> String {
    guard !path.isEmpty, let data = try? Data(contentsOf: URL(fileURLWithPath: path)) else { return "" }
    var hash: UInt64 = 0xcbf29ce484222325
    for b in data {
        hash ^= UInt64(b)
        hash = hash &* 0x100000001b3
    }
    var mtimeMs = 0
    if let attrs = try? FileManager.default.attributesOfItem(atPath: path),
       let date = attrs[.modificationDate] as? Date {
        mtimeMs = Int(date.timeIntervalSince1970 * 1000)
    }
    return "\(data.count):\(mtimeMs):\(String(hash, radix: 16))"
}
/// `wait-window <title> <timeout_ms> [--grace ms] [--step ms] [--token-file path] [--min-width pt]`
/// MC-13：把「等小程序窗口出现 + 等 token 文件变化 + 打开后宽限」的轮询下沉到单个 Swift 进程，
/// 不再每 0.5s spawn 一次助手。语义与 Python 旧版 wait_open_or_token 一致：先判 token 文件变化
/// （立即返回 refreshed=true），再判已打开且宽限已到（返回 opened=true），否则等到超时。
/// 输出一行 JSON：{"opened":bool,"refreshed":bool,"elapsed_ms":int}，无论是否打开均退出 0。
func waitWindow(_ title: String, _ timeoutMs: Int, _ args: [String]) -> Int32 {
    var graceMs = 0
    var stepMs = 250
    var tokenFile = ""
    var minWidth = 0.0
    var i = 0
    while i + 1 < args.count {
        switch args[i] {
        case "--grace": graceMs = Int(args[i + 1]) ?? 0
        case "--step": stepMs = Int(args[i + 1]) ?? 250
        case "--token-file": tokenFile = args[i + 1]
        case "--min-width": minWidth = Double(args[i + 1]) ?? 0
        default: break
        }
        i += 2
    }
    let step = max(50, stepMs)
    let timeout = Double(max(0, timeoutMs)) / 1000.0
    let grace = Double(max(0, graceMs)) / 1000.0
    let started = Date()
    let initialSig = fileSig(tokenFile)
    var opened = false
    var openedAt: Date? = nil
    var refreshed = false
    while Date().timeIntervalSince(started) < timeout {
        Thread.sleep(forTimeInterval: Double(step) / 1000.0)
        let wins = gatherWindows()
        if wins.contains(where: { ($0["name"] as? String) == title && (($0["w"] as? Double) ?? 0) >= minWidth }) {
            opened = true
            if openedAt == nil { openedAt = Date() }
        }
        if !tokenFile.isEmpty && fileSig(tokenFile) != initialSig {
            refreshed = true
            break
        }
        if let t0 = openedAt, Date().timeIntervalSince(t0) >= grace { break }
    }
    let elapsed = Int(Date().timeIntervalSince(started) * 1000)
    let payload: [String: Any] = ["opened": opened, "refreshed": refreshed, "elapsed_ms": elapsed]
    if let data = try? JSONSerialization.data(withJSONObject: payload, options: []),
       let s = String(data: data, encoding: .utf8) {
        print(s)
    } else {
        print("{\"opened\":false,\"refreshed\":false}")
    }
    return 0
}
final class ShotResult: @unchecked Sendable {
    var rc: Int32 = 1
}
func screenshot(_ path: String) -> Int32 {
    // SCContentFilter(desktopIndependentWindow:) 依赖 CoreGraphics 会话已初始化；
    // 纯命令行进程直接调用会触发 CGS_REQUIRE_INIT 断言崩溃，先初始化 NSApplication。
    let nsApp = NSApplication.shared
    nsApp.setActivationPolicy(.accessory)
    let sem = DispatchSemaphore(value: 0)
    let result = ShotResult()
    Task.detached {
        do {
            let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
            let wechat = content.windows.filter { w in
                guard let app = w.owningApplication else { return false }
                let an = app.applicationName
                let bid = app.bundleIdentifier
                return an.contains("微信") || an.contains("WeChat") || an.contains("Weixin") ||
                       bid.contains("xinWeChat") || bid.contains("WeChat")
            }.filter { $0.frame.width > 1 && $0.frame.height > 1 }
            guard !wechat.isEmpty else { print("no wechat window"); sem.signal(); return }
            let titled = wechat.filter { ($0.title ?? "") == "微信" }
            let candidates = titled.isEmpty ? wechat : titled
            guard let target = candidates.max(by: {
                $0.frame.width * $0.frame.height < $1.frame.width * $1.frame.height
            }) else { print("no wechat window"); sem.signal(); return }
            // 只截微信窗口（不再把整块显示器上其它 App 的内容落盘），输出按逻辑点 1x 尺寸。
            let filter = SCContentFilter(desktopIndependentWindow: target)
            let cfg = SCStreamConfiguration()
            cfg.width = Int(target.frame.width)
            cfg.height = Int(target.frame.height)
            cfg.showsCursor = false
            let image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: cfg)
            let url = URL(fileURLWithPath: path)
            if let dest = CGImageDestinationCreateWithURL(url as CFURL, UTType.png.identifier as CFString, 1, nil) {
                CGImageDestinationAddImage(dest, image, nil)
                if CGImageDestinationFinalize(dest) { result.rc = 0 }
            }
        } catch { print("screenshot error: \(error)") }
        sem.signal()
    }
    // 超时上限（MC-14）：SCK 卡住时助手主动以非 0 退出，不依赖 Python 侧 run(timeout=15) 强杀。
    if sem.wait(timeout: .now() + 10) == .timedOut {
        print("screenshot timeout")
        return 1
    }
    return result.rc
}
func screenSize() -> Int32 {
    if let s = NSScreen.main { print("\(s.frame.width) \(s.frame.height) scale=\(s.backingScaleFactor)") }
    return 0
}

let a = CommandLine.arguments
let cmd = a.count > 1 ? a[1] : ""
switch cmd {
case "trustcheck": exit(trustCheck())
case "requesttrust": requestTrust(); exit(0)
case "activate": exit(a.count >= 3 ? activate(Int32(a[2]) ?? 0) : 1)
case "place": exit(a.count >= 8 ? place(Int32(a[2]) ?? 0, a[3], Double(a[4]) ?? 0, Double(a[5]) ?? 0, Double(a[6]) ?? 0, Double(a[7]) ?? 0) : 1)
case "click": exit(a.count >= 4 ? click(Double(a[2]) ?? 0, Double(a[3]) ?? 0) : 1)
case "close": exit(a.count >= 4 ? closeWindow(Int32(a[2]) ?? 0, a[3]) : 1)
case "windows": exit(listWindows(brief: a.count >= 3 && a[2] == "--brief"))
case "wait-window":
    guard a.count >= 4, let timeoutMs = Int(a[3]) else {
        print("usage: WeChatAuto wait-window <title> <timeout_ms> [--grace ms] [--step ms] [--token-file path] [--min-width pt]")
        exit(1)
    }
    exit(waitWindow(a[2], timeoutMs, Array(a.dropFirst(4))))
case "screenshot": exit(a.count >= 3 ? screenshot(a[2]) : 1)
case "screensize": exit(screenSize())
default: print("usage: WeChatAuto trustcheck|requesttrust|activate|place|click|close|windows [--brief]|wait-window <title> <timeout_ms> [--grace ms] [--step ms] [--token-file path] [--min-width pt]|screenshot|screensize"); exit(1)
}
