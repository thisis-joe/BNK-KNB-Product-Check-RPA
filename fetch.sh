#!/bin/sh
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d data/download.XXXXXX)
trap 'rm -f "$tmp/home" "$tmp/pdf"; rmdir "$tmp"' EXIT
download() {
  # Preserve transport errors. Distinguish temporary HTTP failures from other curl 22s.
  status=$(curl -fsSL --proto '=https' --max-time 60 "$1" -o "$2" -w '%{http_code}') || {
    code=$?
    if [ "$code" -eq 22 ]; then
      echo "HTTP $status" >&2
      case "$status" in 408|429|500|502|503|504) exit 175 ;; esac
    fi
    exit "$code"
  }
}
download "$(head -1 data/sources.txt)" "$tmp/home"
grep -F '<h2 class="lead">경남은행 다시 ON 정기예금</h2>' "$tmp/home" >/dev/null &&
grep -F "fileDown2('210855','19')" "$tmp/home" | grep -F '경남은행 다시 ON 정기예금 상품설명서' >/dev/null || {
  echo '상품 또는 설명서 링크 변경. 개정 여부를 확인하세요.' >&2
  exit 165
}
download "$(tail -1 data/sources.txt)" "$tmp/pdf"
digest=$(shasum -a 256 "$tmp/pdf")
[ "${digest%% *}" = "30d868f09682cd42bb4b65b81a1f98528d9d909c18381e547d660e8e485d01b4" ] || exit 166
echo "$tmp/pdf: OK"
mv "$tmp/home" data/home.html
mv "$tmp/pdf" data/product.pdf
