using System.Text;
using System.Text.Json;
using System.Globalization;

namespace Disclosure;

// The workflow supplies the extracted values, units, periods and evidence.
public record ComparisonInput(string Label, string Web, string Pdf, string Left, string Right,
    string Note, string Unit = "", string WebMonths = "", string PdfMonths = "");

public class ComparisonTable
{
    private readonly List<Dictionary<string, string>> rows = new();

    public static long ReadInteger(string digits) =>
        long.TryParse(digits, NumberStyles.None, CultureInfo.InvariantCulture, out var n) ? n : -1;

    public static decimal? ReadDecimal(string digits) =>
        decimal.TryParse(digits, NumberStyles.AllowDecimalPoint, CultureInfo.InvariantCulture,
            out var n) ? n : null;

    public void Append(string name, string web, string pdf, string state, string reason,
        string left, string right, string date, string edition) =>
        rows.Add(new() {
            ["name"] = name, ["web"] = web, ["pdf"] = pdf, ["state"] = state,
            ["reason"] = reason, ["left"] = left, ["right"] = right,
            ["date"] = date, ["edition"] = edition
        });

    private static void WriteAtomic(string path, string content, Encoding encoding)
    {
        var temp = path + "." + Guid.NewGuid().ToString("N");
        try
        {
            File.WriteAllText(temp, content, encoding);
            File.Move(temp, path, overwrite: true);
        }
        finally
        {
            File.Delete(temp);
        }
    }

    public void Save()
    {
        string[] columns = { "name", "web", "pdf", "state", "reason", "left", "right", "date", "edition" };
        const string header = "항목,홈페이지,설명서,판정,조건,홈페이지 발췌,설명서 1쪽 발췌,금리표 조회일,설명서 작성일";
        static string Quote(string value) => "\"" + value.Replace("\"", "\"\"") + "\"";
        var lines = rows.Select(row => string.Join(",", columns.Select(key => Quote(row[key]))));
        WriteAtomic("comparison.json", JsonSerializer.Serialize(rows), new UTF8Encoding(false));
        WriteAtomic("comparison.csv", header + "\n" + string.Join("\n", lines), Encoding.UTF8);
    }
}
