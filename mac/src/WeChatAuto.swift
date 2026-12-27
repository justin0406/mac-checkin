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
func listWindows() -> Int32 {
    let opts: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
    guard let list = CGWindowListCopyWindowInfo(opts, kCGNullWindowID) as? [[String: Any]] else { print("[]"); return 1 }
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
    // macOS 未授予「屏幕录制」时 CGWindowName 为空：改用必需的辅助功能 API 读取窗口标题/尺寸，
    // 否则 pupu/xmh 脚本会误判“找不到微信主窗口”而失败，走不到图标识别降级路径。
    if out.isEmpty || out.allSatisfy({ (($0["name"] as? String) ?? "").isEmpty }) {
        if pids.isEmpty {
            let apps = NSWorkspace.shared.runningApplications.filter {
                ($0.localizedName ?? "").contains("微信") || ($0.localizedName ?? "").contains("WeChat") ||
                ($0.bundleIdentifier ?? "").contains("xinWeChat") || ($0.bundleIdentifier ?? "").contains("WeChat")
            }
            pids = apps.map { $0.processIdentifier }
        }
        let axOut = axWindowList(pids)
        if !axOut.isEmpty {
            out = axOut
        }
    }
    if let data = try? JSONSerialization.data(withJSONObject: out, options: []), let s = String(data: data, encoding: .utf8) {
        print(s)
    } else { print("[]") }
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
case "windows": exit(listWindows())
case "screenshot": exit(a.count >= 3 ? screenshot(a[2]) : 1)
case "screensize": exit(screenSize())
default: print("usage: WeChatAuto trustcheck|requesttrust|activate|place|click|close|windows|screenshot|screensize"); exit(1)
}
