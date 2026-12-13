import Foundation
import Vision

// Normalized screenshot coordinates only. OCR output is never a comparison value.
struct Line: Encodable {
    let text: String
    let x, y, w, h: Double
}
var pages = [String: [Line]]()
for file in CommandLine.arguments.dropFirst() {
    let url = URL(fileURLWithPath: file)
    autoreleasepool {
        let request = VNRecognizeTextRequest()
        request.recognitionLanguages = ["ko-KR", "en-US"]
        request.recognitionLevel = .accurate
        request.usesLanguageCorrection = false
        do {
            try VNImageRequestHandler(url: url).perform([request])
        } catch { return }
        pages[url.lastPathComponent] = (request.results ?? []).compactMap { result in
            guard let candidate = result.topCandidates(1).first else { return nil }
            let b = result.boundingBox
            return Line(text:candidate.string, x:b.minX, y:1-b.maxY, w:b.width, h:b.height)
        }
    }
}
FileHandle.standardOutput.write(try JSONEncoder().encode(pages))
