"""Sample only the local application's health and protocol. Append anonymous JSON lines."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import httpx


def sample(client, port, live):
    started = time.monotonic()
    result = {'utc': datetime.now(timezone.utc).isoformat(), 'ok': False}
    try:
        response = client.get(f'http://127.0.0.1:{port}/health')
        result['http'] = response.status_code
        response.raise_for_status()
        body = response.json()
        if not isinstance(body,dict) or body.get('status') != 'ok':
            result['action'] = '核对应用日志和服务版本'
        elif live and (body.get('patient_adapter'), body.get('patient_protocol'), body.get('feedback_protocol')) != ('nexent','single','compact'):
            result['action'] = '核对正式启动环境、患者单次调用与反馈协议，重启后复测问诊'
        else:
            result.update(ok=True, action='')
    except (ValueError, httpx.HTTPError) as exc:
        result.update(error=type(exc).__name__, action='检查服务进程、端口及应用日志；恢复后核对未完成训练')
    result['probe_ms'] = round((time.monotonic()-started)*1000)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--port',type=int,default=8000)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--samples',type=int,default=1,help='0: 持续监测至 Ctrl+C')
    parser.add_argument('--interval',type=int,default=30)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or args.samples < 0 or args.interval < 1:
        parser.error('端口、次数或间隔无效')
    bad = False
    count = 0
    with httpx.Client(timeout=5, trust_env=False) as client, args.output.open('a', encoding='utf8') as out:
        while True:
            row = sample(client,args.port,args.live)
            bad |= not row['ok']
            text = json.dumps(row,ensure_ascii=False)
            print(text,file=out,flush=True)
            print(text,flush=True)
            count += 1
            if count == args.samples:
                break
            time.sleep(args.interval)
    raise SystemExit(int(bad))
