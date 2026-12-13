import PDFKit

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
    if let hit = document.findString(anchor,withOptions:[]).first(where: { $0.pages.first == page }) {
        y = (box.maxY - hit.bounds(for:page).midY) / box.height
    }
    return ["name":row["name"]!, "state":row["state"]!, "pdf":1, "y":y,
            "web":row["web"]!, "value":row["pdf"]!, "note":row["reason"]!,
            "excerpt":[row["left"]!,row["right"]!]]
}
let source = try read("data/sources.txt").components(separatedBy:"\n")[0]
let json = try JSONSerialization.data(withJSONObject: ["items":items, "checks":checks, "pages":pages, "source":source, "date":comparison[0]["date"]!, "edition":comparison[0]["edition"]!], options: [.withoutEscapingSlashes])
let data = String(decoding: json, as: UTF8.self).replacingOccurrences(of: "<", with: "\\u003c")
try read("preview/template.html").replacingOccurrences(of: "/*DATA*/", with: data)
    .write(toFile: "preview.html", atomically: true, encoding: .utf8)

// Share the same PDF rendering and anchor positions with the local consultation view.
if CommandLine.arguments.contains("--desk") {
    let positions = (checks + items).map { ["name": $0["name"]!, "y": $0["y"]!] }
    try JSONSerialization.data(withJSONObject: ["pages": pages, "positions": positions])
        .write(to: URL(fileURLWithPath: "viewer.json"), options: .atomic)
}
