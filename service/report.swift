// Standalone, printable evidence. Links in the original Markdown depend on local files.
import AppKit
import PDFKit

struct Item: Decodable {
    let group, name, state, label, why, note: String
    let script: String?
    let pending: Bool
    let values, excerpts: [String]
}
struct Report: Decodable {
    let product, completed, date, edition, source: String
    let items: [Item]
    let family: String?
    let batch: Bool?
}
let report = try JSONDecoder().decode(Report.self, from: FileHandle.standardInput.readDataToEndOfFile())
let file = URL(fileURLWithPath: "상품점검보고서.pdf")
var paper = CGRect(x: 0, y: 0, width: 595, height: 842)
let ctx = CGContext(file as CFURL, mediaBox: &paper, nil)!
let blue = NSColor(srgbRed: 0.06, green: 0.32, blue: 0.68, alpha: 1)
let ink = NSColor(srgbRed: 0.10, green: 0.19, blue: 0.30, alpha: 1)
let muted = NSColor(srgbRed: 0.30, green: 0.38, blue: 0.47, alpha: 1)
let amber = NSColor(srgbRed: 0.62, green: 0.25, blue: 0.03, alpha: 1)
let count = report.items.filter(\.pending).count
var page = 0, y: CGFloat = 0

func line(_ value: String, _ size: CGFloat = 10, _ color: NSColor = ink, bold: Bool = false) -> NSAttributedString {
    let style = NSMutableParagraphStyle()
    style.lineSpacing = 2
    return NSAttributedString(string: value, attributes: [
        .font: NSFont.systemFont(ofSize: size, weight: bold ? .semibold : .regular),
        .foregroundColor: color, .paragraphStyle: style])
}
func height(_ text: NSAttributedString) -> CGFloat {
    ceil(text.boundingRect(with: CGSize(width: 511, height: 10000),
                           options: [.usesLineFragmentOrigin, .usesFontLeading]).height) + 5
}
func write(_ text: NSAttributedString) {
    let h = height(text)
    text.draw(in: CGRect(x: 42, y: y, width: 511, height: h))
    y += h
}
func finish() {
    NSGraphicsContext.restoreGraphicsState()
    ctx.restoreGState()
    ctx.endPDFPage()
}
func begin() {
    if page > 0 { finish() }
    page += 1
    ctx.beginPDFPage(nil)
    ctx.saveGState()
    ctx.translateBy(x: 0, y: paper.height)
    ctx.scaleBy(x: 1, y: -1)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: true)
    NSColor.white.setFill()
    paper.fill()
    y = 36
    write(line("BNK경남은행 금융상품 점검 자동화 RPA   /   상품 점검 보고서          \(report.completed)", 11, blue, bold: true))
    write(line(report.product, 19, ink, bold: true))
    let details = report.family ?? "금리표 조회일 \(report.date)    ·    설명서 작성일 \(report.edition)"
    write(line("\(details)    ·    전체 \(report.items.count)건 중 확인 요청 \(count)건", 10, muted))
    let link = CGRect(x: 42, y: paper.height - y - 15, width: 100, height: 15)
    if !report.source.isEmpty, let url = URL(string: report.source) {
        ctx.setURL(url as CFURL, for: link)
        write(line("공식 상품 페이지 ↗", 10, blue))
    }
    let start = y
    y = 790
    write(line("표시값 차이와 검색 실패만으로 오류를 확정할 수 없습니다. 가입일 고시와 원문을 확인하세요.                \(page)  /  내부 검토용", 9, muted))
    y = start
}

for pending in [true, false] {
    for item in report.items where item.pending == pending {
        let labels = report.family != nil ? ["공시", "첨부"] : item.group == "거래 조건" ? ["홈페이지", report.batch == true ? "상품설명서" : "설명서 1쪽"] : ["PDF 본문", "이미지 OCR"]
        let status = pending ? "확인 요청" : "점검 완료"
        var block = [
            line("\(item.group)   /   \(item.name)      ·      \(status)    (\(pending ? item.state : item.label))", 12, pending ? amber : blue, bold: true),
            line("\(labels[0])   \(item.values[0])      |      \(labels[1])   \(item.values[1])", 11, ink, bold: true),
            line(item.why)]
        if report.family != nil, let script = item.script {
            block.append(line("상담 문구   " + script, 10, blue))
        }
        if !item.note.isEmpty { block.append(line(item.note, 10, muted)) }
        for (label, text) in zip(labels, item.excerpts) {
            block.append(line("\(label) 발췌    \(text.isEmpty ? "검색 근거 없음" : text)", 9.5, muted))
        }
        if page == 0 || y + block.map(height).reduce(0, +) + 16 > 774 { begin() }
        NSColor(white: 0.86, alpha: 1).setFill()
        NSRect(x: 42, y: y+3, width: 511, height: 1).fill()
        y += 16
        for text in block { write(text) }
        y += 6
    }
}
finish()
ctx.closePDF()
guard let pdf = PDFDocument(url: file), pdf.pageCount == page, page > 0 else { exit(1) }
