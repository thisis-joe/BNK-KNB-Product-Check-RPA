using Disclosure;

internal static class NoticeChecks
{
    public static void Check(Dictionary<string, string[]> pairs)
    {
        static void Expect(string name, string pdf, string scan, string expected)
        {
            var table = new EvidenceTable();
            table.Append(name, 1, 1, pdf, scan);
            var actual = table.CompareText(name);
            if (actual != expected) throw new Exception($"{name}: {actual} != {expected} · {scan}");
        }
        const string review = "내용 재검토";
        void Change(string name, string from, string to)
        {
            var pair = pairs[name];
            if (!pair[1].Contains(from)) throw new Exception($"테스트 근거 없음 {from}");
            Expect(name, pair[0], pair[1].Replace(from, to), review);
        }
        Expect("가입기간", "가입기간 12개월", "가입 기간 １２ 개월", "일치");
        Expect("가입기간", "가입기간 12개월", "가입기간 1년", "양쪽 확인");
        Expect("가입기간", "가입기간 12개월", "가입기간 12개월 미만", review);
        Expect("이자 지급방식", "이자지급방법 만기일시지급식", "이자지급방법 만기에 일시 지급", "양쪽 확인");
        Expect("기본이율", "12개월 2.3% 세전", "12개월 2.3% 세후", review);
        Expect("우대이율 조건", "중도해지 시 제공", "중도해지 시 제공하지 않음", review);
        Expect("기타", "", " ", review);
        foreach (var name in new[] { "가입대상", "가입기간", "이자 지급방식", "만기 후 이율", "예금자보호" })
            Expect(name, pairs[name][0], pairs[name][1], "양쪽 확인");
        Expect("기본이율", pairs["기본이율"][0], pairs["기본이율"][1], review);
        Change("가입대상", "제외", "포함");
        Change("가입대상", "금융기관", "일부 금융기관");
        Change("가입금액", "50억", "5억");
        Change("가입기간", "12개월", "24개월");
        Change("이자 지급방식", "만기일시지급식", "월지급식");
        Change("예금자보호", "합산", "미합산");
        Change("민원 연락처", "8282", "8283");
        Change("만기 후 이율", "20%", "21%");
        Change("만기 후 이율", "이내", "미만");
        Console.WriteLine("PASS 문구 정규화, 조건 동치, 금액·기간·예외·연락처·세금·부정 표현 검증");
    }
}
