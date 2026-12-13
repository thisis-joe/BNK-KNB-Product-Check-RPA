#!/bin/sh
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp data/download.XXXXXX)
trap 'rm -f "$tmp"' EXIT
curl --fail --show-error --silent --location --proto '=https' --max-time 60   'https://m.knbank.co.kr/ib20/fil/ADMCSC143MNGA3TM?action_type=act&ib20_cur_mnu=MBWSFM020101000&BHP_ACTION_TYPE=F&ANEX_FIL_SRNO=210855&BRD_ANEX_FIL_DIS_CD=19&ib20_cur_mnu_file=MBWSFM020101000&updownloadType=download' -o "$tmp"
echo "30d868f09682cd42bb4b65b81a1f98528d9d909c18381e547d660e8e485d01b4  $tmp" | shasum -a 256 -c - || {
  echo '공식 파일이 변경되었습니다. 기존 파일을 유지합니다.' >&2
  exit 1
}
mv "$tmp" data/product.pdf
