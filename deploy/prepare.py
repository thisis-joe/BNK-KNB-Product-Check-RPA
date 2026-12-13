"""Generate the private local files for a MacBook Pro installation."""
import os
import plistlib
import secrets
import shutil
from pathlib import Path

os.umask(0o077)
app = Path(__file__).resolve().parents[1]
home = app.parent
private = home / 'private'
private.mkdir(mode=0o700, exist_ok=True)
node = Path(shutil.which('node') or '').resolve()
if not node.is_file() or not (home / 'dotnet/dotnet').is_file():
    raise SystemExit('Set PATH for Node and install the .NET 8 SDK in ../dotnet first')


key_file = private / 'proxy.key'
if not key_file.exists():
    with key_file.open('x') as out:
        out.write(secrets.token_hex(32) + '\n')
key = key_file.read_text().strip()
(private / 'upstream.conf').write_text(f'proxy_set_header X-KNB-Key "{key}";\n')
(home / 'compose.env').write_text(f'KNB_UID={os.getuid()}\nKNB_GID={os.getgid()}\n')

label = 'local.joseph.knb-rpa'
agent = Path.home() / 'Library/LaunchAgents' / (label + '.plist')
agent.parent.mkdir(parents=True, exist_ok=True)
env = dict(PATH=f"{home}/dotnet:{node.parent}:/usr/bin:/bin:/usr/sbin:/sbin",
           DOTNET_ROOT=str(home / 'dotnet'), DOTNET_CLI_TELEMETRY_OPTOUT='1',
           DOTNET_GENERATE_ASPNET_CERTIFICATE='false',
           DISCLOSURE_PORT='18765', DISCLOSURE_PROXY_SECRET=str(private / 'proxy.key'))
agent.write_bytes(plistlib.dumps(dict(
    Label=label, ProgramArguments=['/usr/bin/python3', str(app / 'service/server.py')],
    WorkingDirectory=str(app), EnvironmentVariables=env, RunAtLoad=True,
    KeepAlive=True, ThrottleInterval=10, StandardOutPath=str(home / 'runner.log'),
    StandardErrorPath=str(home / 'runner.log'))))
