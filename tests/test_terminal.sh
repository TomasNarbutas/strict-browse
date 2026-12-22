#!/usr/bin/env bash
# Isolated HTTP stub and executable shims: never contact YouTube or play media.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "$0")/.." && pwd)"
export ROOT
for script in "$ROOT"/terminal/* "$ROOT/install.sh"; do bash -n "$script"; done
python3 - <<'PY'
import http.server
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading

root = Path(os.environ['ROOT'])
real_fzf = shutil.which('fzf')
assert real_fzf
video_id = 'dQw4w9WgXcQ'
title = "title | ' $(touch NEVER) {2}\tline\nnext"
channel = 'channel | tab\tname\nnext'
posts = []
records = []
config = dict(mode='strict', youtube_curation=True, youtube_playback=False)
reject = False

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        payload = config if self.path == '/config' else records
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode())

    def do_POST(self):
        assert self.path == '/youtube/allow'
        payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.send_response(403 if reject or not config['youtube_curation'] else 200)
        self.end_headers()
        if not reject and config['youtube_curation']:
            posts.append(payload)
        self.wfile.write(b'{}')

server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
try:
    with tempfile.TemporaryDirectory(prefix='yts-test-') as temporary:
        directory = Path(temporary)
        shim = directory / 'bin'
        shim.mkdir()
        programs = {
            'fzf': '''#!/usr/bin/env python3
import json, os, pathlib, subprocess, sys
p = pathlib.Path(os.environ['TEST_DIR'])
menu = sys.stdin.read()
log = p / 'fzf.jsonl'
calls = len(log.read_text().splitlines()) if log.exists() else 0
with log.open('a') as out: out.write(json.dumps([sys.argv[1:], menu]) + '\\n')
if 'YTS_MENU_FILE' in os.environ:
    assert pathlib.Path(os.environ['YTS_MENU_FILE']).read_text() == menu
check = subprocess.run([os.environ['REAL_FZF'], *sys.argv[1:], '--filter='], input=menu, text=True, capture_output=True)
assert check.returncode in (0, 1), check.stderr
schedule = json.loads(os.environ['PICKS'])
pick = schedule[calls] if calls < len(schedule) else None
rows = [line for line in menu.splitlines() if line]
if pick is not None:
    print(next(row for row in rows if not row.split('\\t')[1]) if pick == 'load' else rows[pick])
''',
            'mpv': '''#!/usr/bin/env python3
import os, pathlib, sys
with (pathlib.Path(os.environ['TEST_DIR']) / 'mpv.log').open('a') as out: out.write(sys.argv[1] + '\\n')
''',
            'notify-send': '''#!/usr/bin/env python3
import os, pathlib
with (pathlib.Path(os.environ['TEST_DIR']) / 'notify.log').open('a') as out: out.write('failure\\n')
''',
            'yt-dlp': '''#!/usr/bin/env python3
import json, os, pathlib, sys
with (pathlib.Path(os.environ['TEST_DIR']) / 'yt.log').open('a') as out: out.write(json.dumps(sys.argv[1:]) + '\\n')
template = sys.argv[sys.argv.index('--print') + 1]
if template == '%(playlist_count)s': print('20')
elif template == '%(id)s': print('dQw4w9WgXcQ')
elif 'channel_follower_count' in template:
    if os.environ.get('MISSING_COUNT'):
        placeholder = 'null' if '--output-na-placeholder' in sys.argv and sys.argv[sys.argv.index('--output-na-placeholder') + 1] == 'null' else 'NA'
        print('["channel",' + placeholder + ',"UCsafe"]')
    else: print(json.dumps(['channel', 1234, 'UCsafe']))
elif 'duration_string' not in template: print(json.dumps(['playlist', 'channel', 'PLsafe']))
else:
    count = int(os.environ.get('VIDEO_COUNT', '1'))
    for i in range(count): print(json.dumps(['3:33', 1907541, os.environ['CHANNEL'], os.environ['TITLE'], 'dQw4w9WgXcQ', i + 1]))
    print(json.dumps(['NA', 0, 'bad', 'bad', 'bad;touch NEVER', 1]))
''',
        }
        for name, body in programs.items():
            path = shim / name
            path.write_text(body)
            path.chmod(0o755)
        env = dict(os.environ, PATH=f'{shim}:{root / "terminal"}:' + os.environ['PATH'],
                   YTS_PORT=str(server.server_port), TEST_DIR=temporary, REAL_FZF=real_fzf,
                   TITLE=title, CHANNEL=channel, PICKS='[0, null]')

        def run(command, args=(), picks=(0, None), count=1):
            for name in ('fzf.jsonl', 'mpv.log', 'yt.log', 'notify.log'):
                (directory / name).unlink(missing_ok=True)
            result = subprocess.run([str(root / 'terminal' / command), *args], env=dict(env, PICKS=json.dumps(picks), VIDEO_COUNT=str(count)),
                                    cwd=directory, text=True, capture_output=True, timeout=20)
            calls = [json.loads(line) for line in (directory / 'fzf.jsonl').read_text().splitlines()] if (directory / 'fzf.jsonl').exists() else []
            return result, calls

        # Given curation; when selecting one search row; then add metadata and reopen.
        result, calls = run('yts', ['query'])
        assert result.returncode == 0, result.stderr
        assert len(calls) == 2
        expected = dict(videoId=video_id, title=title.replace('\t', ' ').replace('\n', ' '),
                        channel=channel.replace('\t', ' ').replace('\n', ' '), duration='3:33', views='1907541',
                        url='https://www.youtube.com/watch?v=' + video_id)
        assert posts == [expected], posts
        assert not (directory / 'mpv.log').exists()
        assert not (directory / 'notify.log').exists()
        assert not (directory / 'NEVER').exists()
        assert len(calls[0][1].strip().split('\t')) == 6
        assert '1.9M' in calls[0][1]

        # Given picker drill-downs; when selecting a video; then Esc returns to parent.
        for flag in ('-p', '-c'):
            before = len(posts)
            result, calls = run('yts', [flag, 'query'], (0, 0, None, None))
            assert result.returncode == 0, result.stderr
            assert len(calls) == 4 and len(posts) == before + 1
            assert not (directory / 'mpv.log').exists()
            if flag == '-p': assert any(arg.startswith('--header=NR ') for arg in calls[1][0])

        # Given a channel with no follower count; when browsing; then its row remains selectable.
        env['MISSING_COUNT'] = '1'
        result, calls = run('yts', ['-c', 'penguin sat prep'], (0, None))
        env.pop('MISSING_COUNT')
        assert result.returncode == 0 and len(calls) == 3, result.stderr
        assert 'NA' in calls[0][1]

        # Given a full page; when LOAD is selected; then fetch the next 15.
        result, calls = run('yts', ['query'], ('load', 0, None), count=15)
        assert result.returncode == 0 and len(calls) == 3, result.stderr
        fetches = (directory / 'yt.log').read_text()
        assert 'ytsearch15:query' in fetches and 'ytsearch30:query' in fetches
        assert calls[1][1].count('LOAD 15 MORE') == 0

        # Given all non-curation modes; when yts starts; then it refuses before search.
        for mode in ('free', 'simple', 'strict'):
            config.update(mode=mode, youtube_curation=False, youtube_playback=True)
            result, calls = run('yts', ['query'])
            assert result.returncode == 1 and not calls
            assert not (directory / 'yt.log').exists() and not (directory / 'mpv.log').exists()

        # Given approved records; when a number is entered; then only permitted modes play.
        script_bin = shutil.which('script')
        assert script_bin

        def pick_number(number='1'):
            (directory / 'mpv.log').unlink(missing_ok=True)
            return subprocess.run([script_bin, '-qec', str(root / 'terminal' / 'whitelist'), '/dev/null'],
                                  env=env, cwd=directory, input=number + '\n',
                                  text=True, capture_output=True, timeout=20)

        records.append(expected)
        for mode, curation, youtube_mode, plays in (
            ('free', False, 'off', True), ('simple', False, 'simple', True),
            ('strict', False, 'simple', True), ('strict', False, 'blocked', False),
            ('strict', True, 'curation', False)):
            config.update(mode=mode, youtube_curation=curation, youtube_mode=youtube_mode)
            result = pick_number()
            assert result.returncode == 0, result.stderr
            assert (directory / 'mpv.log').exists() == plays
            if plays: assert (directory / 'mpv.log').read_text() == expected['url'] + '\n'
        records.clear()
        result = pick_number()
        assert result.returncode == 0 and 'empty' in result.stdout
        records.append(expected)
        result = pick_number('99')
        assert result.returncode == 0 and 'enter a number' in result.stdout
        assert not (directory / 'mpv.log').exists()
        records.clear()

        # Given invalid IDs or server rejection; when adding; then fail without playback.
        result, _ = run('yts-add', ['bad;touch NEVER'])
        assert result.returncode == 1 and (directory / 'notify.log').exists()
        config.update(youtube_curation=True)
        reject = True
        before = len(posts)
        result, calls = run('yts', ['query'])
        assert result.returncode == 0 and len(calls) == 2 and len(posts) == before
        assert (directory / 'notify.log').exists()

        # Given the mpv gate; then only approved YouTube plays outside free mode.
        gate_env = dict(env, PATH=f'{root / "terminal"}:{shim}:' + os.environ['PATH'])
        listed_url = 'https://www.youtube.com/watch?v=' + video_id
        unlisted_url = 'https://youtu.be/AAAAAAAAAAA'

        def gate(args, **mode):
            config.update(mode='strict', youtube_curation=False, youtube_playback=True, youtube_mode='simple')
            config.update(**mode)
            (directory / 'mpv.log').unlink(missing_ok=True)
            return subprocess.run([str(root / 'terminal' / 'mpv'), *args], env=gate_env, cwd=directory,
                                  text=True, capture_output=True, timeout=20)

        records.append(expected)
        result = gate([listed_url], mode='free', youtube_mode='off')
        assert result.returncode == 0, result.stderr
        assert (directory / 'mpv.log').read_text() == listed_url + '\n'
        result = gate([unlisted_url], mode='free', youtube_mode='off')
        assert result.returncode == 1 and 'not in' in result.stderr
        assert not (directory / 'mpv.log').exists()
        result = gate(['/tmp/local.mp4'], mode='free', youtube_mode='off')
        assert result.returncode == 0, result.stderr
        assert (directory / 'mpv.log').read_text() == '/tmp/local.mp4\n'
        (directory / 'mpv.log').unlink(missing_ok=True)
        result = gate([listed_url, unlisted_url], mode='free', youtube_mode='off')
        assert result.returncode == 1 and 'not in' in result.stderr
        assert not (directory / 'mpv.log').exists()
        records.append(expected)
        result = gate([listed_url], mode='strict')
        assert result.returncode == 0, result.stderr
        assert (directory / 'mpv.log').read_text() == listed_url + '\n'
        result = gate([unlisted_url], mode='strict')
        assert result.returncode == 1 and 'not in' in result.stderr
        assert not (directory / 'mpv.log').exists()
        result = gate([listed_url], mode='strict', youtube_curation=True, youtube_playback=False, youtube_mode='curation')
        assert result.returncode == 1 and 'never plays' in result.stderr
        assert not (directory / 'mpv.log').exists()
        result = gate(['/tmp/local.mp4'], mode='strict', youtube_curation=True, youtube_playback=False, youtube_mode='curation')
        assert result.returncode == 0, result.stderr
        assert (directory / 'mpv.log').read_text() == '/tmp/local.mp4\n'
        records.clear()

        # Given whitelist arguments; then list and direct play skip fzf.
        records.append(expected)
        config.update(mode='strict', youtube_curation=False, youtube_playback=True, youtube_mode='simple')
        result = subprocess.run([str(root / 'terminal' / 'whitelist'), '--list'], env=env, cwd=directory,
                                text=True, capture_output=True, timeout=20)
        assert result.returncode == 0, result.stderr
        assert 'tab name n' in result.stdout and video_id not in result.stdout
        (directory / 'mpv.log').unlink(missing_ok=True)
        result = subprocess.run([str(root / 'terminal' / 'whitelist'), video_id], env=env, cwd=directory,
                                text=True, capture_output=True, timeout=20)
        assert result.returncode == 0, result.stderr
        assert (directory / 'mpv.log').read_text() == expected['url'] + '\n'
        (directory / 'mpv.log').unlink(missing_ok=True)
        result = subprocess.run([str(root / 'terminal' / 'whitelist'), 'AAAAAAAAAAA'], env=env, cwd=directory,
                                text=True, capture_output=True, timeout=20)
        assert result.returncode == 1 and 'not in' in result.stderr
        assert not (directory / 'mpv.log').exists()
        config.update(youtube_curation=True, youtube_playback=False, youtube_mode='curation')
        result = subprocess.run([str(root / 'terminal' / 'whitelist'), video_id], env=env, cwd=directory,
                                text=True, capture_output=True, timeout=20)
        assert result.returncode == 0 and 'Simple Block' in result.stdout
        assert not (directory / 'mpv.log').exists()
        records.clear()

        server.shutdown()
        server.server_close()
        for command in ('yts', 'whitelist'):
            result, calls = run(command, ['query'] if command == 'yts' else [])
            assert result.returncode == 1 and not calls
        print('PASS: terminal syntax, real fzf filters, curation/add, drill-downs, LOAD, mode guards, playback shim, empty/error paths')
finally:
    server.shutdown()
    server.server_close()
    thread.join()
PY
