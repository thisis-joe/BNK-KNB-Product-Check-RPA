import Foundation
import Vision

// Only the two fixed fields are read. Never store the raw recognized text.
func inspect(_ id: String, _ company: String) -> String {
    let url = URL(fileURLWithPath: "data/forms/\(id).png")
    guard FileManager.default.fileExists(atPath: url.path) else { return "신청서 없음" }
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["en-US"]
    request.usesLanguageCorrection = false
    do {
        try VNImageRequestHandler(url: url).perform([request])
    } catch { return "신청서 인식 실패" }
    let lines = (request.results ?? []).filter { $0.topCandidates(1).first != nil }
    func field(_ label: String, _ prefix: String) -> String? {
        let hits = lines.filter { $0.topCandidates(1)[0].string.hasPrefix(label) }
        guard hits.count == 1 else { return nil }
        let box = hits[0].boundingBox
        let row = lines.filter { abs($0.boundingBox.midY - box.midY) < box.height / 2 }
            .sorted { $0.boundingBox.minX < $1.boundingBox.minX }
            .map { $0.topCandidates(1)[0] }
        guard row.allSatisfy({ $0.confidence >= 0.8 }) else { return nil }
        let parts = row.map { $0.string }.joined(separator: " ").split(separator: " ")
        guard parts.count == 2, parts[0] == label,
              parts[1].range(of: "^\(prefix)[0-9]{3}$", options: .regularExpression) != nil else { return nil }
        return String(parts[1])
    }
    guard let number = field("APPLICATION", "A"), let code = field("COMPANY", "C") else {
        return "신청서 인식 실패"
    }
    if number != id { return "신청서 접수번호 불일치" }
    return code == company ? "일치" : "신청서 기업코드 불일치"
}

let ledger = try String(contentsOfFile: "data/applications.csv", encoding: .utf8)
let checks = ledger.split(whereSeparator: \.isNewline).dropFirst().map { row -> String in
    let parts = row.split(separator: ",").map(String.init)
    precondition(parts.count == 2 && parts[0].range(of: "^A[0-9]{3}$", options: .regularExpression) != nil)
    return parts[0] + "," + autoreleasepool { inspect(parts[0], parts[1]) }
}
try checks.joined(separator: "\n").write(toFile: "ocr.csv", atomically: true, encoding: .utf8)
