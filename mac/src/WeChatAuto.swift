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
        return 0
    }
    print("no app")
    return 1
}
func place(_ pid: Int32, _ title: String, _ x: Double, _ y: Double, _ w: Double, _ h: Double) -> Int32 {
    var count = 0
    for win in axWindows(pid) {
        let t = (attr(win, kAXTitleAttribute) as? String) ?? ""
        if t == title {
            var p = CGPoint(x: x, y: y); var s = CGSize(width: w, height: h)
            let pv = AXValueCreate(.cgPoint, &p)!; let sv = AXValueCreate(.cgSize, &s)!
            let r1 = AXUIElementSetAttributeValue(win, kAXPositionAttribute as CFString, pv)
            let r2 = AXUIElementSetAttributeValue(win, kAXSizeAttribute as CFString, sv)
            AXUIElementPerformAction(win, kAXRaiseAction as CFString)
            print("place '\(t)' move=\(r1.rawValue) size=\(r2.rawValue)")
            count += 1
        }
    }
    if count == 0 { print("no window '\(title)'"); return 1 }
    return 0
}
func click(_ x: Double, _ y: Double) -> Int32 {
    let p = CGPoint(x: x, y: y)
    let src = CGEventSource(stateID: .hidSystemState)
    CGEvent(mouseEventSource: src, mouseType: .mouseMoved, mouseCursorPosition: p, mouseButton: .left)?.post(tap: .cghidEventTap)
    usleep(120000)
    CGEvent(mouseEventSource: src, mouseType: .leftMouseDown, mouseCursorPosition: p, mouseButton: .left)?.post(tap: .cghidEventTap)
    usleep(80000)
    CGEvent(mouseEventSource: src, mouseType: .leftMouseUp, mouseCursorPosition: p, mouseButton: .left)?.post(tap: .cghidEventTap)
    return 0
}
func closeWindow(_ pid: Int32, _ title: String) -> Int32 {
    var closed = 0
    for w in axWindows(pid) {
        let t = (attr(w, kAXTitleAttribute) as? String) ?? ""
        if t == title, let btn = attr(w, kAXCloseButtonAttribute) {
            let r = AXUIElementPerformAction(btn as! AXUIElement, kAXPressAction as CFString)
            if r == .success { closed += 1 }
        }
    }
    print("closed=\(closed)")
    return closed > 0 ? 0 : 1
}
func listWindows() -> Int32 {
    let opts: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
    guard let list = CGWindowListCopyWindowInfo(opts, kCGNullWindowID) as? [[String: Any]] else { print("[]"); return 1 }
    var out: [[String: Any]] = []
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
    }
    if let data = try? JSONSerialization.data(withJSONObject: out, options: []), let s = String(data: data, encoding: .utf8) {
        print(s)
    } else { print("[]") }
    return 0
}
func screenshot(_ path: String) -> Int32 {
    let sem = DispatchSemaphore(value: 0)
    var rc: Int32 = 1
    Task {
        do {
            let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
            guard let display = content.displays.first else { print("no display"); sem.signal(); return }
            let filter = SCContentFilter(display: display, excludingWindows: [])
            let cfg = SCStreamConfiguration()
            cfg.width = display.width
            cfg.height = display.height
            cfg.showsCursor = false
            let image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: cfg)
            let url = URL(fileURLWithPath: path)
            if let dest = CGImageDestinationCreateWithURL(url as CFURL, UTType.png.identifier as CFString, 1, nil) {
                CGImageDestinationAddImage(dest, image, nil)
                if CGImageDestinationFinalize(dest) { rc = 0 }
            }
        } catch { print("screenshot error: \(error)") }
        sem.signal()
    }
    sem.wait()
    return rc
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
