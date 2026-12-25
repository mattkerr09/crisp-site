// Reads a window through macOS Accessibility and presses a control with one real mouse click. For a throwaway GitHub Mac only.
import AppKit
import ApplicationServices
let a = CommandLine.arguments   // ax dump <bundle id> | ax click <bundle id> <name prefix> | ax escape <bundle id>
func fail(_ s: String) -> Never { FileHandle.standardError.write((s + "\n").data(using: .utf8)!); exit(1) }
guard ProcessInfo.processInfo.environment["GITHUB_ACTIONS"] == "true" else { fail("refused: runs on a GitHub Mac only") }
guard a.count > 2 else { fail("usage") }
guard AXIsProcessTrusted() else { fail("not allowed to read windows") }
guard let app = NSRunningApplication.runningApplications(withBundleIdentifier: a[2]).first else { fail("\(a[2]) is not running") }
let root = AXUIElementCreateApplication(app.processIdentifier)
AXUIElementSetMessagingTimeout(root, 10)
AXUIElementSetAttributeValue(root, "AXEnhancedUserInterface" as CFString, kCFBooleanTrue)
AXUIElementSetAttributeValue(root, "AXManualAccessibility" as CFString, kCFBooleanTrue)
func get(_ e: AXUIElement, _ n: String) -> CFTypeRef? { var v: CFTypeRef?; return AXUIElementCopyAttributeValue(e, n as CFString, &v) == .success ? v : nil }
struct Item { let role: String; let name: String; let rect: CGRect }
var items: [Item] = []
func walk(_ e: AXUIElement, _ depth: Int) {
    if depth > 60 || items.count > 6000 { return }
    let role = get(e, "AXRole") as? String ?? ""
    let words = ["AXTitle", "AXDescription", "AXValue"].compactMap { get(e, $0) as? String }.filter { !$0.isEmpty }
    var rect = CGRect.zero
    if let v = get(e, "AXFrame") { AXValueGetValue(v as! AXValue, .cgRect, &rect) }
    items.append(Item(role: role, name: words.first ?? "", rect: rect))
    for k in (get(e, "AXChildren") as? [AXUIElement]) ?? [] { walk(k, depth + 1) }
}
for w in (get(root, "AXWindows") as? [AXUIElement]) ?? [] { walk(w, 0) }
func text(_ i: Item) -> String { "\(i.role)\t\(i.name.prefix(160).replacingOccurrences(of: "\n", with: " "))\t\(Int(i.rect.minX)),\(Int(i.rect.minY)),\(Int(i.rect.width)),\(Int(i.rect.height))" }
if a[1] == "dump" { items.forEach { print(text($0)) }; exit(0) }
if a[1] == "escape" {      // one real press of the Escape key, with the app in front
    app.activate(options: [.activateAllWindows]); usleep(700_000)
    for down in [true, false] { CGEvent(keyboardEventSource: nil, virtualKey: 53, keyDown: down)?.post(tap: .cghidEventTap); usleep(80_000) }
    print("pressed Escape"); exit(0)
}
guard a.count > 3 else { fail("usage") }
// A link's own words sit in its child text; accept the text's place when the control itself has no name.
let hits = items.filter { $0.name.hasPrefix(a[3]) && $0.rect.width > 4 && $0.rect.height > 4 }
guard let hit = hits.first(where: { ["AXButton", "AXLink"].contains($0.role) }) ?? hits.first else { fail("no control named \(a[3]) among \(items.count)") }
app.activate(options: [.activateAllWindows]); usleep(700_000)
let p = CGPoint(x: hit.rect.midX, y: hit.rect.midY)
for t in [CGEventType.mouseMoved, .leftMouseDown, .leftMouseUp] {
    CGEvent(mouseEventSource: nil, mouseType: t, mouseCursorPosition: p, mouseButton: .left)?.post(tap: .cghidEventTap); usleep(80_000)
}
if a[1] == "double" {      // the second press of a real double-click, inside the system's double-click time
    for t in [CGEventType.leftMouseDown, .leftMouseUp] {
        let e = CGEvent(mouseEventSource: nil, mouseType: t, mouseCursorPosition: p, mouseButton: .left)
        e?.setIntegerValueField(.mouseEventClickState, value: 2); e?.post(tap: .cghidEventTap); usleep(60_000)
    }
}
print("\(a[1] == "double" ? "a double-click" : "one mouse click") at \(Int(p.x)),\(Int(p.y)) on \(text(hit))")
