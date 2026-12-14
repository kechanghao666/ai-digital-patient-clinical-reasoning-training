"""Exercise a locally built image without publishing ports or mounting host data."""
import argparse
import json
import subprocess
import time
from contextlib import ExitStack

# Only generated credentials enter the disposable container. No passwords in argv/logs.
CHECK = """
import httpx, json, os, secrets, sys
from app.main import ACCOUNTS
assert os.getuid() == 10001
client = httpx.Client(base_url='http://127.0.0.1:8000', timeout=15, trust_env=False)
client.get('/').raise_for_status()
assert client.get('/health').raise_for_status().json()['patient_adapter'] == 'simulator'

def post(path, **body):
    return client.post('/api/' + path, json=body).raise_for_status().json()

def login(username, password):
    token = post('auth/login', username=username, password=password)['token']
    client.headers['Authorization'] = 'Bearer ' + token

def create():
    password = secrets.token_hex(16)
    ACCOUNTS.create('teacher', password, 'teacher', '演练教师')
    login('teacher', password)
    cases = client.get('/api/cases').raise_for_status().json()
    classroom = 'teacher/classes/' + post('teacher/classes', name='演练班')['id']
    if os.environ['APP_ENV'] == 'production':
        # The supplied cases are currently all drafts.
        assert not cases
        assert client.post('/api/' + classroom + '/assignments',
                           json={'case_public_id':'CASE-004'}).status_code == 422
        return {'draft_blocked': True}
    assert [c['public_id'] for c in cases] == ['CASE-004']
    assignment = post(classroom + '/assignments', case_public_id='CASE-004')['id']
    temp = post(classroom + '/students', students=[{'username':'student'}])['results'][0]['temporary_password']
    login('student', temp)
    password = secrets.token_hex(16)
    post('auth/password', current_password=temp, new_password=password)
    login('student', password)
    path = 'sessions/' + post('assignments/' + assignment + '/start')['session_id']
    ask = post(path + '/ask', request_id='ask-demo', question='有没有气短，休息后能缓解吗？')
    assert '气短' in ask['answer']
    seal = post(path + '/seal', request_id='seal-demo')
    assert post(path + '/seal', request_id='seal-demo')['event'] == seal['event']
    score = client.get('/api/' + path + '/score').raise_for_status().json()
    assert score['total_score'] > 0
    return {'password': password, 'path': path, 'score': score}

data = json.load(sys.stdin)
if data:
    login('student', data['password'])
    assert client.get('/api/' + data['path'] + '/score').raise_for_status().json() == data['score']
    print('{}')
else:
    print(json.dumps(create()))
"""


def docker(*args, body=None):
    result = subprocess.run(['docker', *args], input=body, capture_output=True,
                            encoding='utf-8', timeout=90)
    if result.returncode:
        raise RuntimeError(result.stderr[-1200:])
    return result.stdout.strip()


def wait_ready(container):
    deadline = time.monotonic() + 65
    while time.monotonic() < deadline:
        state = json.loads(docker('inspect', '--format', '{{json .State}}', container))
        if not state['Running']:
            raise RuntimeError('container exited before ready')
        if state['Health']['Status'] == 'healthy':
            return
        time.sleep(1)
    raise TimeoutError('image health check did not pass')


def check(container, existing=None):
    return json.loads(docker('exec', '-i', container, 'python', '-c', CHECK,
                             body=json.dumps(existing)))


def run(image):
    image_id = docker('image', 'inspect', '--format', '{{.Id}}', image)
    with ExitStack() as cleanup:
        def volume():
            name = docker('volume', 'create')
            cleanup.callback(docker, 'volume', 'rm', name)
            return name

        source, target = volume(), volume()

        def start(*flags):
            cid = docker('run', '-d', '--network', 'none', *flags, image_id)
            cleanup.callback(docker, 'rm', '-fv', cid)
            wait_ready(cid)
            return cid

        def configure(cid):
            docker('exec', cid, 'python', 'scripts/configure_department_catalog.py',
                   '--enabled-departments', '03', '--enabled-subspecialties', '03.01')

        prod = start()
        configure(prod)
        if not check(prod)['draft_blocked']:
            raise RuntimeError('unexpected published draft')
        docker('stop', prod)
        print('production draft blocked', flush=True)
        demo = start('-v', source + ':/srv/data', '-e', 'APP_ENV=development')
        configure(demo)
        original = check(demo)
        docker('restart', demo)
        wait_ready(demo)
        check(demo, original)
        print('sealed score matched after restart', flush=True)
        docker('stop', demo)
        # Initialise the new volume at the image-owned path before using a subdirectory.
        mount = ['run', '--rm', '--network', 'none', '-v', source + ':/source:ro',
                 '-v', target + ':/srv/data', image_id, 'python', 'scripts/backup_restore.py']
        snap = docker(*mount, 'backup', '--data-dir', '/source', '--destination',
                      '/srv/data/snapshot', '--confirm-services-stopped')
        restored = docker(*mount, 'restore', '--source', '/srv/data/snapshot',
                          '--target-data-dir', '/srv/data/restored', '--confirm-services-stopped')
        if json.loads(snap)['file_count'] != json.loads(restored)['file_count']:
            raise RuntimeError('snapshot file count mismatch')
        other = start('-v', target + ':/srv/data', '-e', 'APP_DATA_DIR=/srv/data/restored',
                      '-e', 'APP_ENV=development')
        check(other, original)
        print('restored score matched', original['score']['total_score'], image_id)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', help='locally built clinical image')
    run(parser.parse_args().image)
