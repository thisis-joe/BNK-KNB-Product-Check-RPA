using System.Activities;
using System.Text.Json;
using System.Activities.XamlIntegration;
using Disclosure;

internal static class EvidenceSearch
{
    internal static void CheckExcerpts(Dictionary<string, string[]> expected)
    {
        var actual = JsonSerializer.Deserialize<Dictionary<string, string[]>>(File.ReadAllText("evidence.json"))!;
        if (actual.Count != expected.Count) throw new Exception("근거 항목 수 오류");
        foreach (var (key, pair) in expected)
            if (!actual[key].SequenceEqual(pair)) throw new Exception($"본문 또는 Vision 발췌 오류 · {key}");
    }

    // Run last in the isolated fixture directory. Replace only OCR and generation.
    internal static void CheckBoundaries(Activity workflow)
    {
        File.WriteAllText("OCR.swift", "// data/pages.json supplied by fixture\n");
        File.WriteAllText("RAG.swift", "// no generation for synthetic data\n");
        var pages = new[] {
            new { page = 1, text = "9% 기준 %\n길고 긴 상품 조건\n동점A\n경계" + new string('\n', 23) + "도달\n분리",
                  ocr = "상품 조건\n동점B\n경계" + new string('\n', 24) + "도달" },
            new { page = 2, text = "반대편\n상 품\n조 건\n동점B",
                  ocr = "기 준\n2.5 %\n동점A" }
        };
        File.WriteAllText("data/pages.json", JsonSerializer.Serialize(pages));
        const string header = "항목,검색조건\n";
        File.WriteAllText("data/checklist.csv", header +
            "금리,기 준|%\n\n최단,상품|조건\n동률,동점\n줄수,경계|도달\n쪽분리,분리|반대편\n");
        WorkflowInvoker.Invoke(workflow);
        CheckExcerpts(new() {
            ["금리"] = new[] { "", "기 준 2.5 %" },
            ["최단"] = new[] { "상 품 조 건", "상품 조건" },
            ["동률"] = new[] { "동점A", "동점B" },
            ["줄수"] = new[] { "경계" + new string(' ', 23) + "도달", "" },
            ["쪽분리"] = new[] { "", "" }
        });
        if (File.ReadAllText("ocr.csv") != "금리,0,2\n최단,2,1\n동률,1,1\n줄수,1,0\n쪽분리,0,0" ||
            !File.ReadAllLines("report.csv").Skip(1).SequenceEqual(new[] {
                "금리,0,2,본문 재검토", "최단,2,1,페이지 불일치", "동률,1,1,내용 재검토",
                "줄수,1,0,OCR 재검토", "쪽분리,0,0,근거 미확인" }))
            throw new Exception("채널별 근거 위치 또는 검토 상태 오류");

        var search = ActivityXamlServices.Load("workflows/Search.xaml",
            new ActivityXamlServicesSettings { CompileExpressions = true });
        var table = new EvidenceTable();
        File.Delete("ocr.csv");
        WorkflowInvoker.Invoke(search, new Dictionary<string, object> { ["Evidence"] = table });
        if (!table.GetExcerpts("최단").SequenceEqual(new[] { "상 품 조 건", "상품 조건" }) ||
            File.ReadAllLines("ocr.csv").Length != 5)
            throw new Exception("Search 독립 호출 결과 오류");
        Console.WriteLine("PASS Search 모듈 독립 호출 및 근거 인수 전달");

        File.Delete("ocr.csv");
        File.Delete("evidence.json");
        foreach (var invalid in new[] { "오류,열\n가,나", header, header + "가,나,다", header + "1가,나",
                     header + "가,나\n가,다", header + "가,나|  |다" })
        {
            File.WriteAllText("data/checklist.csv", invalid);
            try
            {
                WorkflowInvoker.Invoke(workflow);
                throw new Exception("잘못된 체크리스트 허용");
            }
            catch (InvalidDataException ex) when (ex.Message.Contains("체크리스트"))
            {
                if (File.Exists("ocr.csv") || File.Exists("evidence.json"))
                    throw new Exception("잘못된 체크리스트의 부분 결과 저장");
            }
        }
        Console.WriteLine("PASS 금리 위치, 최단·동률, 24/25줄, 페이지 분리, 5개 상태 및 체크리스트 오류 6종");
    }
}
