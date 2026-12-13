import AppKit

// Synthetic application scans. A008 intentionally disagrees with the ledger.
for n in 1...8 {
    let id = String(format: "A%03d", n)
    let code = n == 8 ? "C908" : "C10\(n)"
    let image = NSImage(size: NSSize(width: 1080, height: 580))
    image.lockFocus()
    NSColor.white.setFill()
    NSRect(x: 0, y: 0, width: 1080, height: 580).fill()
    for (i, line) in ["기업여신 신청서   |   실습용", "APPLICATION   \(id)", "COMPANY   \(code)", "가상 데이터 · 접수 확인용"].enumerated() {
        let font = NSFont.monospacedSystemFont(ofSize: i == 3 ? 28 : 52, weight: .medium)
        (line as NSString).draw(at: NSPoint(x: 66, y: 440 - 118*i),
                                withAttributes: [.font: font, .foregroundColor: NSColor.black])
    }
    image.unlockFocus()
    let bitmap = NSBitmapImageRep(data: image.tiffRepresentation!)!
    try bitmap.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: "data/forms/\(id).png"))
}
