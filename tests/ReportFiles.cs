using System.Text;
using System.Text.Json;

namespace Disclosure;

public record ComparisonRow(string Name, string Web, string Pdf, string State, string Reason,
    string Date, string Edition);

public sealed class ReportFiles
{
    public ComparisonRow[] Conditions { get; } = JsonSerializer.Deserialize<ComparisonRow[]>(
        File.ReadAllBytes("comparison.json"), new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.CamelCase })
        ?? throw new IOException("비교 결과 누락");

    private readonly StringBuilder csv = new();
    public int RowCount { get; private set; }

    public void Append(string group, string item, string state, string evidence, string reason)
    {
        static string Quote(string value)
        {
            if (value.TrimStart().FirstOrDefault() is '=' or '+' or '-' or '@') value = "'" + value;
            return "\"" + value.Replace("\"", "\"\"") + "\"";
        }
        csv.AppendLine(string.Join(",", new[] { group, item, state, evidence, reason }.Select(Quote)));
        RowCount++;
    }

    public void Save(string markdown, string header)
    {
        OutputFile.WriteAtomic("recheck.csv", header + Environment.NewLine + csv, Encoding.UTF8);
        OutputFile.WriteAtomic("review.md", markdown, new UTF8Encoding(false));
    }
}
