"""Frozen multi-turn checks. Verify the visible reply and the persisted answer independently."""
import argparse
import json
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]


def check(client, output, plan_path):
    plan = json.loads(plan_path.read_text(encoding='utf8'))
    with output.open('x', encoding='utf8') as stream:
        for case, turns in plan:
            created = client.post('/api/sessions?case_id=' + case)
            created.raise_for_status()
            url = '/api/sessions/' + created.json()['session_id']
            for question, wanted, banned in turns:
                key = uuid.uuid4().hex
                response = client.post(url + '/ask', json={'question': question, 'request_id': key})
                row = dict(case=case, question=question, status=response.status_code, passed=False)
                if response.status_code == 200:
                    body = response.json()
                    answer = body['answer']
                    events = [e for e in client.get(url).json()['state']['events'] if e['request_id'] == key]
                    saved = len(events) == 1 and events[0]['result']['answer'] == answer and events[0]['intent'] == question
                    row.update(answer=answer, saved=saved, ms=body['timing']['api_ready_ms'],
                               passed=saved and all(x in answer for x in wanted) and not any(x in answer for x in banned))
                print(json.dumps(row, ensure_ascii=False), file=stream, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--plan', type=Path, default=ROOT / 'evaluation/history_focus_20261216.json')
    parser.add_argument('--nexent-local', action='store_true', help='use isolated live demo on port 8018')
    args = parser.parse_args()
    if args.nexent_local:
        import httpx
        with httpx.Client(base_url='http://127.0.0.1:8018', timeout=65,
                          headers={'X-Owner-Id': 'demo-focus-' + uuid.uuid4().hex[:9]}) as client:
            health = client.get('/health').json()
            assert health['patient_adapter'] == 'nexent' and health['patient_protocol'] == 'single'
            check(client, args.output, args.plan)
    else:
        import os
        import tempfile
        from fastapi.testclient import TestClient
        sys.path.insert(0, str(ROOT / 'backend'))
        with tempfile.TemporaryDirectory() as folder:
            os.environ.update(APP_ENV='development', APP_AUTH_MODE='demo', NEXENT_MODE='simulator',
                              APP_DATA_DIR=folder, INTEGRATION_DB_PATH=str(Path(folder) / 'integration.db'))
            from app import main
            from app.department_config import save_department_config
            save_department_config(Path(folder) / 'department-catalog.json', {'03', '04'},
                                   {'03.01', '03.02', '03.03', '03.04', '03.05', '03.07', '04.01'}, 'focus-test')
            with TestClient(main.app, headers={'X-Owner-Id': 'demo-focus'}) as client:
                check(client, args.output, args.plan)
    rows = [json.loads(line) for line in args.output.read_text(encoding='utf8').splitlines()]
    print(sum(r['passed'] for r in rows), '/', len(rows))
    for row in rows:
        if not row['passed']:
            print(row)
    sys.exit(int(not all(r['passed'] for r in rows)))
