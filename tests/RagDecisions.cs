using System.Activities;
using System.Text.Json;

internal static class RagDecisions
{
    // Reuse the isolated working directory and first-page fixture after the PDF checks.
    internal static void Check(Activity workflow)
    {
        File.WriteAllText("OCR.swift", "// supplied pages");
        string[] requested = { "정상", "공백", "비활성", "불가", "오류", "누락" };
        var items = requested.Concat(new[] { "중복", "없음", "빈질문", "빈출처", "초과", "스캔" }).ToArray();
        File.WriteAllText("data/checklist.csv", "항목,검색조건\n" +
            string.Join("\n", items.Select(item => $"{item},{item}")));
        File.WriteAllText("data/pages.json", JsonSerializer.Serialize(new[] {
            new { page = 1, text = string.Join("\n", items.SkipLast(1).Select(i => i + " 본문")),
                  ocr = string.Join("\n", items.Select(i => i + (i == "스캔" ? " 이미지" : " 본문"))) }
        }));
        const string header = "| 항목 | 질문 | 위치 |\n| --- | --- | --- |\n";
        File.WriteAllText("data/criteria.md", header +
            string.Join("\n", requested.Select(i => $"| {i} | {i} 질문 | 출처 |")) + "\n" + """
            | 중복 | 질문 | 출처 |
            | 중복 | 질문 | 출처 |
            | 없음추가 | 질문 | 출처 |
            | 빈질문 |  | 출처 |
            | 빈출처 | 질문 |  |
            | 초과 | 질문 | 출처 | 더 |
            | 스캔 | 질문 | 출처 |
            """);
        File.WriteAllText("RAG.swift", """
            import Foundation
            try FileHandle.standardInput.readDataToEndOfFile().write(to: URL(fileURLWithPath: "requests.json"))
            print(#"{"오류":{"status":"error"},"불가":{"status":"unavailable"},"비활성":{"status":"disabled"},"공백":{"status":"ok","text":"  "},"정상":{"status":"ok","text":"  확인\n질문  "}}"#)
            """);
        WorkflowInvoker.Invoke(workflow);
        var calls = JsonSerializer.Deserialize<Dictionary<string,string>[]>(File.ReadAllText("requests.json"))!;
        if (!calls.Select(c => c["item"]).SequenceEqual(requested) ||
            calls.Any(c => c["rule"] != c["item"] + " 질문 · 출처" || c["excerpt"] != c["item"] + " 본문"))
            throw new Exception("추론 대상, 기준 또는 본문 우선 발췌 오류");

        var review = File.ReadAllText("review.md");
        var sections = review.Split("\n## ").Skip(1).ToArray();
        string Section(string item) => sections.Single(s => s.StartsWith(item + " · "));
        if (!review.Contains("전체 12건 중 담당자 확인 6건") || !sections[0].StartsWith("중복 · ") ||
            items.Skip(6).Any(i => !Section(i).Contains("생성 생략")) ||
            items.Skip(6).Take(5).Any(i => !Section(i).Contains("기준 미확인")) ||
            !Section("스캔").Contains("> 스캔 이미지") ||
            !Section("정상").Contains("AI 초안 · 담당자 확인 필요 — 확인 질문") ||
            !Section("공백").Contains("미생성 (빈 응답)") ||
            !Section("비활성").Contains("미생성 (모델 비활성)") ||
            !Section("불가").Contains("미생성 (로컬 모델 사용 불가)") ||
            !Section("오류").Contains("미생성 (로컬 생성 오류)") ||
            !Section("누락").Contains("미생성 (로컬 생성 오류)"))
            throw new Exception("기준 검증, 검토 순서, OCR 대체 또는 응답 분류 오류");

        var flagged = File.ReadAllLines("recheck.csv").Where(line => line.StartsWith("\"필수 안내\"")).ToArray();
        if (flagged.Length != 6 || !flagged[0].Contains("기준 미확인") || !flagged[5].Contains("OCR 1쪽"))
            throw new Exception("기준 누락 또는 OCR 단독 근거 재검토 오류");
        var report = File.ReadAllText("report.csv");
        foreach (var stub in new[] { "import Darwin\nexit(2)", "print(\"invalid\")" })
        {
            File.WriteAllText("RAG.swift", stub);
            WorkflowInvoker.Invoke(workflow);
            if (File.ReadAllText("report.csv") != report ||
                File.ReadAllText("review.md").Split("미생성 (로컬 생성 오류)").Length != 7)
                throw new Exception("추론 실패 시 점검 결과 보존 오류");
        }

        File.Delete("requests.json");
        File.WriteAllText("RAG.swift", "import Foundation\ntry Data().write(to: URL(fileURLWithPath: \"requests.json\"))");
        File.WriteAllText("data/criteria.md", header);
        WorkflowInvoker.Invoke(workflow);
        if (File.Exists("requests.json") || File.ReadAllText("review.md").Split("생성 생략").Length != 13)
            throw new Exception("대상 없는 추론 호출 또는 생략 오류");
        Console.WriteLine("PASS 단일 기준, 본문 우선·OCR 대체, 추론 대상·응답 분류, 실패 복구 및 호출 생략");
    }
}
