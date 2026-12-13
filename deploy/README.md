# MacBook Pro 운영

[점검 서비스](https://knb-rpa.thisis-joe.com/)는 개인 실습용이다. Cloudflare가 하위 도메인의 밑줄을 거부해 하이픈을 사용한다. 접근 정보와 운영 로그는 공유하거나 Git에 올리지 않는다.

- Cloudflare의 `thorp` 터널에서 공개 호스트 하나를 `http://knb-rpa:8080`으로 보낸다. 기존 `thorp-cloudflared`가 `thorp-edge`에서 이름을 해석한다. 다른 서비스도 쓰는 터널과 네트워크는 유지한다.
- Docker Desktop의 `knb-rpa`가 HTTPS 요청의 Basic 인증을 확인하고 화면 파일을 제공한다. 맥북에 포트를 게시하지 않는다. API와 보고서는 `host.docker.internal:18765`로 전달한다. 컨테이너 내부 8081은 루프백 상태 확인용이다.
- 로그인 사용자의 LaunchAgent가 `127.0.0.1:18765`에서 실행된다. 별도 키로 웹 컨테이너를 확인하고 원래 Origin과 X-Run을 검사한다. Apple Vision, PDFKit, Foundation Models, Swift, Chrome과 .NET 워크플로는 macOS에서 실행한다.
- 맥북의 사용자 로그인과 Docker Desktop, 인터넷 연결이 필요하다. 잠자기나 로그아웃 중에는 중단될 수 있다. 별도 SMTP 설정은 없다.

## 설치와 업데이트

맥북의 `~/.local/knb-rpa`를 0700으로 만들고 그 안의 `app`에 Git에서 추출한 소스를 둔다. 배포용 `app`과 같은 깊이의 `dotnet`에 arm64 .NET 8 SDK를 설치한다. Node 22와 npm, Docker CLI를 PATH에 두고 macOS 26 이상에서 Chrome과 Swift 개발 도구를 준비한다. 통합 터널이 이미 `thorp-edge`에 연결되어 있어야 한다.

```sh
cd ~/.local/knb-rpa
export DOCKER_CONTEXT=desktop-linux
npm --prefix app/automation ci --ignore-scripts
dotnet/dotnet build app/tests/Verify.csproj
/usr/bin/python3 app/deploy/prepare.py
launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/local.joseph.knb-rpa.plist
docker compose --env-file compose.env -f app/deploy/compose.yaml up -d --force-recreate
```

계정은 `joseph`이고 생성한 암호는 맥북의 `~/.local/knb-rpa/private/password`에 있다. 비밀번호와 프록시 키는 기존 파일이 있으면 유지한다. 암호 교체 시 점검이 끝난 후 해당 password 파일만 새 무작위 값으로 바꾸고 prepare.py를 다시 실행한 뒤 웹 컨테이너를 재생성한다. 별도 보관한 로그인 암호 사본도 갱신한다.

업데이트 전 실행 중인 점검과 전송이 없는지 확인한다. `app/.local`을 보존하고 변경한 소스만 교체한다. 실행기 코드만 변경했다면 bootstrap 대신 `launchctl kickstart -k "gui/$(id -u)/local.joseph.knb-rpa"`로 재시작한다. plist를 변경했다면 기존 에이전트를 bootout한 뒤 bootstrap한다. 웹 파일과 설정은 개별 마운트하므로 교체한 뒤 위 Compose 명령으로 재생성한다. 자동 배포는 설정하지 않았다.

## 상태 및 데이터

```sh
docker --context desktop-linux ps --filter name=knb-rpa
docker --context desktop-linux exec knb-rpa nginx -t
launchctl print "gui/$(id -u)/local.joseph.knb-rpa"
curl -sS -o /dev/null -w '%{http_code}\n' https://knb-rpa.thisis-joe.com/
curl -fsS -u joseph https://knb-rpa.thisis-joe.com/api/status
```

인증 전 401, 인증 후 200과 점검 상태가 정상이다. 웹 로그는 `docker --context desktop-linux logs --tail 30 knb-rpa`, 실행기 로그는 `~/.local/knb-rpa/runner.log`에서 확인한다.

예금 결과는 `app/.local/deposits`, 단건 이력과 원문은 `app/.local/history/18765`에 누적한다. 정기 점검 예약은 맥 미니에 남아 있으며 맥북과 자동 동기화하지 않는다. 최초 배포 때 2026-12-13 예금 62건과 이력을 복사했다. 단건 실행 직후의 상담 화면과 보고서는 메모리에 있어 실행기 재시작 후 다시 점검해야 한다.

외부 연결만 철회하려면 Cloudflare에서 이 호스트의 공개 경로와 DNS 레코드만 제거한다. 맥북 서비스까지 내리려면 위 운영 폴더에서 `docker --context desktop-linux compose --env-file compose.env -f app/deploy/compose.yaml down`과 `launchctl bootout "gui/$(id -u)/local.joseph.knb-rpa"`를 실행한다. 다음 로그인 때도 꺼 두려면 해당 plist를 LaunchAgents 밖으로 옮긴다.
