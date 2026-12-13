using System.Text;
using System.Text.RegularExpressions;

namespace Disclosure;

internal static class NoticeComparison
{
    // Never remove decimals, signs, operators, exceptions, units or negations.
    private static string Normalize(string raw) =>
        ExtractedPage.Compact(raw.Normalize(NormalizationForm.FormKC))
            .Replace('“', '"').Replace('”', '"').TrimEnd('.');

    public static string Compare(string name, string[] excerpts)
    {
        string pdf = Normalize(excerpts[0]), scan = Normalize(excerpts[1]);
        if (pdf.Length == 0 || scan.Length == 0) return "내용 재검토";
        if (pdf == scan) return "일치";

        string left = Condition(name, pdf), right = Condition(name, scan);
        return left.Length > 0 && left == right ? "양쪽 확인" : "내용 재검토";
    }

    // Only skip known adjacent table columns. Compare the entire remaining clause.
    private static string Condition(string name, string text)
    {
        switch (name)
        {
            case "가입기간":
                const string channel = @"(?:가입채널(?:영업점창구|모바일뱅킹\(개인\)|인터넷뱅킹\(개인\)|,)+)?";
                const string columns = @"(?:가입채널기본이율우대이율제한없음\([^()]*\)정기예금\(만기지급식\)제한없음)?";
                var duration = Regex.Match(text, "^가입기간" + columns + @"([0-9]+)(개월|년)" + channel + "$");
                if (!duration.Success || !int.TryParse(duration.Groups[1].Value, out int value) || value <= 0)
                    return "";
                return (value * (duration.Groups[2].Value == "년" ? 12L : 1L)).ToString();
            case "가입대상":
                return Regex.Replace(text,
                    @"^가입대상대상예금가입좌수가입금액최저[0-9,백천만억원]+이상,최대[0-9,백천만억원]+이하\(고객별[0-9,백천만억원]+이내\)가입기간가입채널기본이율우대이율",
                    "가입대상").Replace("가입대상제한이없음", "가입대상제한없음");
            case "이자 지급방식":
                const string headers = "이자지급방법이자계산방법";
                const string tableHeaders = headers + "중도해지이율(연%,세전)만기후이율(연%,세전)" +
                    "세제혜택예금담보대출자동재예치자동만기해지분할해지원금또는이자지급제한" +
                    "양도및질권설정만기후처리방법무통장거래계약의해지";
                string payment = text;
                foreach (var prefix in new[] { tableHeaders, headers, "이자지급방법" })
                {
                    if (!text.StartsWith(prefix, StringComparison.Ordinal)) continue;
                    payment = text[prefix.Length..];
                    break;
                }
                return payment is "만기일시지급식" or "만기에일시지급" or "만기일시지급" ? "만기일시지급" : "";
            case "예금자보호":
                return Regex.Replace(text, "^해당이예금은", "이예금은");
            case "만기 후 이율":
                // The scan reads the basis before the period in each row.
                var rates = Regex.Replace(text, "^경과기간이율", "경과기간").Replace('×', 'X');
                return Regex.Replace(rates, @"만기시점계약기간별(만기후[0-9]+개월(?:이내|초과))", "$1만기시점계약기간별");
            default:
                return "";
        }
    }
}
