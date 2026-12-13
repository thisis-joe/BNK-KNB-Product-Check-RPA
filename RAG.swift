import Foundation
import FoundationModels

func grams(_ text: String) -> Set<String> {
    let chars = text.filter { !$0.isWhitespace }
    return Set(zip(chars, chars.dropFirst()).map { String([$0, $1]) })
}

struct Clause {
    let title: String
    let body: String
    func score(_ query: Set<String>) -> Double {
        let terms = grams(String(title.drop(while: { !$0.isWhitespace })))
        return Double(terms.intersection(query).count) / Double(max(1, terms.union(query).count))
    }
}

let manual = try String(contentsOfFile: "data/manual.md", encoding: .utf8)
let clauses = manual.components(separatedBy: "## ").dropFirst().compactMap { chunk -> Clause? in
    let parts = chunk.split(separator: "\n", maxSplits: 1)
    guard parts.count == 2 else { return nil }
    return Clause(title: String(parts[0]), body: parts[1].trimmingCharacters(in: .whitespacesAndNewlines))
}

func retrieve(_ reason: String) -> Clause? {
    let query = grams(reason)
    let ranked = clauses.map { ($0, $0.score(query)) }.sorted { $0.1 > $1.1 }
    guard let first = ranked.first, first.1 >= 0.35,
          ranked.count == 1 || first.1 - ranked[1].1 > 0.05 else { return nil }
    return first.0
}

func generate(_ reason: String, _ clause: Clause) async -> String {
    switch SystemLanguageModel.default.availability {
    case .available:
        do {
            let session = LanguageModelSession(instructions: """
            가상 서류 점검 담당자에게 아래 근거에서 지시한 후속 조치만 한국어 한 문장으로 안내하세요.
            새로운 규정, 기한, 대출 승인이나 거절 여부를 추가하지 마세요.
            """)
            let reply = try await session.respond(to: "점검 사유: \(reason)\n근거: \(clause.title)\n\(clause.body)",
                                                  options: GenerationOptions(sampling: .greedy, maximumResponseTokens: 150))
            let text = reply.content.trimmingCharacters(in: .whitespacesAndNewlines)
            return text.isEmpty ? "미생성 (빈 응답)" : "AI 초안 · 담당자 확인 필요 — " + text
        } catch { return "미생성 (로컬 생성 오류)" }
    case .unavailable(.appleIntelligenceNotEnabled): return "미생성 (모델 비활성)"
    default: return "미생성 (로컬 모델 사용 불가)"
    }
}

let rows = try String(contentsOfFile: "report.csv", encoding: .utf8).split(whereSeparator: \.isNewline)
var review = "# 기업여신 접수 검토표\n\n실습용 가상 규정 · 생성 의견은 처리 상태에 반영하지 않습니다.\n"
for row in rows.dropFirst() {
    let fields = row.components(separatedBy: ",")
    guard fields.count == 3 else { throw CocoaError(.fileReadCorruptFile) }
    review += "\n## \(fields[0]) · \(fields[1]) · \(fields[2])\n\n"
    guard let clause = retrieve(fields[2]) else {
        review += "근거 미확인 · 생성 생략, 담당자 확인 필요\n"
        continue
    }
    review += "**\(clause.title)**\n\n> \(clause.body)\n\n"
    review += await generate(fields[2], clause) + "\n"
}
try review.write(toFile: "review.md", atomically: true, encoding: .utf8)
