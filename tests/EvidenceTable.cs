using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace Disclosure;

public record ExtractedPage(int Page, string Text, string Ocr)
{
    public static ExtractedPage[] Load() =>
        JsonSerializer.Deserialize<ExtractedPage[]>(File.ReadAllBytes("data/pages.json"),
            new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.CamelCase })!;

    public static string Compact(string text) => Regex.Replace(text, @"\s+", "").Normalize();

    // Keep original lines for excerpts and normalized text for ordinal matching.
    public IEnumerable<LineWindow> Windows(string source, int limit)
    {
        var lines = Regex.Split(source, @"[\r\n\v\f\u0085\u2028\u2029]");
        var compact = lines.Select(Compact).ToArray();
        for (int start = 0; start < lines.Length; start++)
        {
            var text = "";
            for (int end = start; end < Math.Min(start + limit, lines.Length); end++)
            {
                text += compact[end];
                yield return new(Page, lines, start, end - start + 1, text);
            }
        }
    }
}

public record LineWindow(int Page, string[] Lines, int Start, int Count, string Text)
{
    public int Length => new StringInfo(Text).LengthInTextElements;
    public string Excerpt => string.Join(" ", Lines, Start, Count);
}

public class EvidenceTable
{
    private readonly Dictionary<string, string[]> excerpts = new();
    private readonly List<string> rows = new();

    public string[] GetExcerpts(string name) => excerpts[name.Normalize()];

    public string CompareText(string name) => NoticeComparison.Compare(name.Normalize(), GetExcerpts(name));

    public bool Contains(string name) => excerpts.ContainsKey(name.Normalize());

    public void Append(string name, int pdfPage, int ocrPage, string pdfText, string ocrText)
    {
        excerpts.Add(name.Normalize(), new[] { pdfText, ocrText });
        rows.Add($"{name},{pdfPage},{ocrPage}");
    }

    public void Save()
    {
        OutputFile.WriteAtomic("evidence.json", JsonSerializer.Serialize(excerpts), new UTF8Encoding(false));
        OutputFile.WriteAtomic("ocr.csv", string.Join("\n", rows), new UTF8Encoding(false));
    }
}
