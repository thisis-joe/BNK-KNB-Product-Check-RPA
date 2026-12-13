import PDFKit
import CryptoKit

func read(_ path: String) throws -> String {
    try String(contentsOfFile: path, encoding: .utf8).replacingOccurrences(of: "\u{FEFF}", with: "")
}
let document = PDFDocument(url: URL(fileURLWithPath: "data/product.pdf"))!
let evidence = try JSONDecoder().decode([String:[String]].self, from: Data(contentsOf: URL(fileURLWithPath: "evidence.json")))
let review = try read("review.md").components(separatedBy: "\n## ").dropFirst()
let keys = try read("data/checklist.csv").split(separator: "\n").dropFirst().map { line in
    let parts = line.components(separatedBy: ",")
    return (parts[0], parts[1].components(separatedBy: "|"))
}
let terms = Dictionary(uniqueKeysWithValues: keys)
let pages = (0..<document.pageCount).map { i -> String in
    let image = document.page(at: i)!.thumbnail(of: CGSize(width: 1500, height: 2122), for: .mediaBox)
    let bitmap = NSBitmapImageRep(data: image.tiffRepresentation!)!
    return bitmap.representation(using: .jpeg, properties: [.compressionFactor: 0.86])!.base64EncodedString()
}
let items = try read("report.csv").split(separator: "\n").dropFirst().map { row -> [String:Any] in
    let f = row.components(separatedBy: ",")
    let name = f[0], native = Int(f[1])!, scan = Int(f[2])!
    let pageNo = native == 0 ? scan : native
    let lines = review.first { $0.hasPrefix(name + " · ") }!.split(separator: "\n")
    let note = lines.first(where: { $0.hasPrefix("실습 기준") })! + " / " + lines.last!
    var y = -1.0
    if pageNo > 0, let page = document.page(at: pageNo-1) {
        let box = page.bounds(for: .mediaBox)
        let words = terms[name]!
        let anchor = ["우대이율 조건": "제공조건", "만기 후 이율": "만기후이율"][name] ?? words[0]
        if let hit = document.findString(anchor, withOptions: []).last(where: { $0.pages.first == page }) {
            y = (box.maxY - hit.bounds(for: page).midY) / box.height
        }
    }
    return ["name":name, "pdf":native, "ocr":scan, "state":f[3], "note":String(note),
            "excerpt":evidence[name]!, "y":y]
}
let comparison = try JSONDecoder().decode([[String:String]].self,from:Data(contentsOf:URL(fileURLWithPath:"comparison.json")))
let anchors = ["가입기간","가입금액","가입금액","기본이율","기본이율","최고이율","제공조건"]
let page = document.page(at:0)!
let box = page.bounds(for:.mediaBox)
let checks = zip(comparison, anchors).map { row, anchor -> [String:Any] in
    var y = -1.0
    var start = 0.07
    if let hit = document.findString(anchor,withOptions:[]).first(where: { $0.pages.first == page }) {
        // A rate may sit on the line below its heading. Center the band on
        // the nearby value so the border never crosses the number.
        var center = hit.bounds(for:page).midY
        if let rate = row["pdf"], rate.hasSuffix("%"),
           let value = document.findString(rate, withOptions: []).first(where: {
               guard $0.pages.first == page else { return false }
               let distance = center - $0.bounds(for:page).midY
               return (-3...30).contains(distance)
           }) {
            let bounds = value.bounds(for:page)
            if abs(bounds.midY - center) > 6,
               let line = page.selectionForLine(at:CGPoint(x:bounds.midX, y:bounds.midY)) {
                // Do not draw a border through a vertically centered, multi-line row heading.
                start = max(start, (line.bounds(for:page).minX - box.minX - 5) / box.width)
            }
            center = bounds.midY
        }
        y = (box.maxY - center) / box.height
    }
    return ["name":row["name"]!, "state":row["state"]!, "pdf":1, "y":y, "start":start,
            "web":row["web"]!, "value":row["pdf"]!, "note":row["reason"]!,
            "excerpt":[row["left"]!,row["right"]!]]
}
let source = try read("data/sources.txt").components(separatedBy:"\n")[0]
// Only embed the images of this inspection. Never execute acquired HTML in the viewer.
func rateEvidence() throws -> [String:Any]? {
    guard FileManager.default.fileExists(atPath: "rate-audit.json") else { return nil }
    let manifest = try JSONDecoder().decode([String:String].self, from: Data(contentsOf: URL(fileURLWithPath:"rate-audit.json")))
    guard let path = manifest["folder"], path.range(of: "^data/rate-runs/[a-f0-9]{32}$", options:.regularExpression) != nil
        else { throw CocoaError(.fileReadCorruptFile) }
    let folder = URL(fileURLWithPath:path, isDirectory:true)
    var audit = try JSONSerialization.jsonObject(with:Data(contentsOf:folder.appendingPathComponent("audit.json"))) as! [String:Any]
    let rows = audit["products"] as! [[String:Any]]
    let docs = audit["documents"] as! [String:[String:Any]]
    let ids = rows[0]["files"] as! [String:String]
    func hash(_ file:String) throws -> String {
        SHA256.hash(data:try Data(contentsOf:URL(fileURLWithPath:file))).map {String(format:"%02x",$0)}.joined()
    }
    guard try hash("data/home.html") == rows[0]["htmlHash"] as? String,
          try hash("data/product.pdf") == docs[ids["description"]!]?["sha256"] as? String
        else { throw CocoaError(.fileReadCorruptFile) }
    var originals = [String:String]()
    for (serial, meta) in docs {
        guard serial.range(of: "^[0-9]{1,30}$", options: .regularExpression) != nil else {
            throw CocoaError(.fileReadCorruptFile)
        }
        let data = try Data(contentsOf: folder.appendingPathComponent(serial + ".pdf"))
        let digest = SHA256.hash(data:data).map { String(format:"%02x",$0) }.joined()
        guard digest == meta["sha256"] as? String else { throw CocoaError(.fileReadCorruptFile) }
        originals[serial] = data.base64EncodedString()
    }
    audit["originals"] = originals
    var images = [String:String]()
    for url in try FileManager.default.contentsOfDirectory(at:folder,includingPropertiesForKeys:nil) {
        guard ["png","jpg"].contains(url.pathExtension) else { continue }
        if url.lastPathComponent.hasPrefix(ids["description"]!+"-") { continue }
        let mime = url.pathExtension == "png" ? "png" : "jpeg"
        images[url.lastPathComponent] = "data:image/"+mime+";base64," + (try Data(contentsOf:url)).base64EncodedString()
    }
    audit["images"] = images
    return audit
}
let audit:Any = try rateEvidence() ?? NSNull()
let json = try JSONSerialization.data(withJSONObject: ["items":items, "checks":checks, "pages":pages, "source":source, "date":comparison[0]["date"]!, "edition":comparison[0]["edition"]!, "audit":audit], options: [.withoutEscapingSlashes])
let data = String(decoding: json, as: UTF8.self).replacingOccurrences(of: "<", with: "\\u003c")
try read("preview/template.html").replacingOccurrences(of: "/*DATA*/", with: data)
    .write(toFile: "preview.html", atomically: true, encoding: .utf8)

// Share the same PDF rendering and anchor positions with the local consultation view.
if CommandLine.arguments.contains("--desk") {
    // The service streams originals from its archive instead of serializing them into /api/desk.
    var deskAudit = audit as? [String:Any]
    deskAudit?.removeValue(forKey:"originals")
    let positions = (checks + items).map { ["name": $0["name"]!, "y": $0["y"]!, "start": $0["start"] ?? 0.07] }
    try JSONSerialization.data(withJSONObject: ["pages": pages, "positions": positions, "audit":deskAudit as Any])
        .write(to: URL(fileURLWithPath: "viewer.json"), options: .atomic)
}
