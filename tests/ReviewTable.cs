#nullable enable
using System.Diagnostics;
using System.Text;
using System.Text.Json;

namespace Disclosure;

public record ReviewRow(string Item, string Pdf, string Ocr, string State, string Rule,
    string Excerpt, bool NeedsReview)
{
    public string Note { get; set; } = "";
}

public record ModelReply(string Status, string Text);

public class ReviewTable
{
    public List<ReviewRow> Rows { get; } = new();
    private readonly List<object> requests = new();
    private Dictionary<string, ModelReply> replies = new();
    public int RequestCount => requests.Count;

    public void Request(ReviewRow row) =>
        requests.Add(new { item = row.Item.Normalize(), rule = row.Rule, excerpt = row.Excerpt });

    public ModelReply? Reply(string item) => replies.GetValueOrDefault(item.Normalize());

    public void Run(WorkflowSettings settings)
    {
        using var process = Process.Start(new ProcessStartInfo("/usr/bin/swift", "RAG.swift") {
            RedirectStandardInput = true, RedirectStandardOutput = true, UseShellExecute = false
        })!;
        try
        {
            var output = process.StandardOutput.ReadToEndAsync();
            var input = process.StandardInput.BaseStream;
            input.WriteAsync(JsonSerializer.SerializeToUtf8Bytes(requests)).AsTask()
                .WaitAsync(TimeSpan.FromSeconds(settings.ModelInputSeconds)).GetAwaiter().GetResult();
            input.Close();
            if (!process.WaitForExit(settings.ModelResponseSeconds * 1000)) throw new TimeoutException("RAG 응답 시간 초과");
            if (process.ExitCode != 0) throw new IOException($"RAG 종료 코드 {process.ExitCode}");
            replies = JsonSerializer.Deserialize<Dictionary<string, ModelReply>>(output.GetAwaiter().GetResult(),
                new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.CamelCase })
                ?? throw new JsonException("RAG 응답 누락");
        }
        finally
        {
            if (!process.HasExited)
            {
                process.Kill(entireProcessTree: true);
                process.WaitForExit();
            }
        }
    }

    // Markdown compatibility for preview/build.swift until report composition moves to XAML.
    public void Save(WorkflowSettings settings)
    {
        var sources = settings.Sources;
        var comparisons = JsonSerializer.Deserialize<Dictionary<string,string>[]>(
            File.ReadAllText("comparison.json"))!;
        var first = comparisons[0];
        var date = first["date"] == "" ? "미확인" : first["date"];
        var md = new StringBuilder()
            .AppendLine("# 다시 ON 정기예금 점검표").AppendLine()
            .AppendLine($"[홈페이지]({sources[0]}) · 금리표 조회일 {date} · [설명서]({sources[1]}) {first["edition"]} · [1쪽](data/product.pdf#page=1)").AppendLine()
            .AppendLine("### 거래 조건 비교").AppendLine()
            .AppendLine("| 항목 | 홈페이지 | 설명서 | 결과 | 조건 |")
            .AppendLine("|---|---|---|---|---|");
        foreach (var row in comparisons)
            md.AppendLine($"| {row["name"]} | {row["web"]} | {row["pdf"]} | {row["state"]} | {row["reason"]} |");
        md.AppendLine().AppendLine("금리표 조회일은 상단 요약의 적용일을 보장하지 않습니다. 신규일 고시와 개정 이력을 확인하세요. [양쪽 발췌](comparison.csv)")
            .AppendLine().AppendLine("### 필수 안내 검색").AppendLine()
            .AppendLine("[실습 기준](data/criteria.md) · 같은 쪽에서 검색돼도 질문의 모든 조건이 충족됐는지는 사람이 확인합니다. 법적 판단 제외.")
            .AppendLine($"전체 {Rows.Count}건 중 담당자 확인 {Rows.Count(r => r.NeedsReview)}건 · 본문 우선 발췌");
        foreach (var row in Rows.OrderByDescending(r => r.NeedsReview))
        {
            md.AppendLine().AppendLine($"## {row.Item} · {row.State}").AppendLine()
                .AppendLine($"실습 기준 · {row.Rule}").AppendLine();
            foreach (var (channel, page) in new[] { ("본문", row.Pdf), ("OCR", row.Ocr) })
                md.AppendLine(page == "0" ? $"- {channel} 검색 근거 없음" :
                    $"- [{channel} {page}쪽](data/product.pdf#page={page})");
            if (row.Excerpt != "") md.AppendLine().AppendLine("> " + row.Excerpt);
            md.AppendLine().AppendLine(row.Note);
        }
        OutputFile.WriteAtomic("review.md", md.ToString(), new UTF8Encoding(false));
    }
}
