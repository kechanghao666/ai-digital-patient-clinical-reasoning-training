"""Local administration. Scope is the selected deployment directory, never a web session."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
from getpass import getuser
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.accounts import AccountStore
from app.department_config import config_path_for_data_dir, load_department_config, save_department_config, _validate_config
from app.integration.config import IntegrationSettings, data_directory
from app.sensitive_access import purge_expired_logins
from app.turn_budget import write_budget


MODEL_FIELDS = {
    'NEXENT_CHAT_MODEL_ID': '双角色默认型号 ID',
    'NEXENT_SPARK_NONE_ID': '关闭推理 ID',
    'NEXENT_SPARK_LOW_ID': '低推理 ID',
    'NEXENT_SPARK_HIGH_ID': '高推理 ID',
}


def model_profile(values):
    """Non-secret, opt-in uvicorn env file. Never serialize the process environment."""
    if set(values) != set(MODEL_FIELDS):
        raise ValueError('只能导出四个模型编号字段')
    rows = []
    profiles = set()
    for key, title in MODEL_FIELDS.items():
        value = values[key].strip()
        if not value:
            continue
        if not (value.isascii() and value.isdigit() and len(value) < 20 and int(value) > 0):
            raise ValueError(f'{title} 需要正整数')
        number = int(value)
        if key.startswith('NEXENT_SPARK_'):
            if number in profiles:
                raise ValueError('各推理档须使用不同编号')
            profiles.add(number)
        rows.append(f'{key}={number}')
    if not rows:
        raise ValueError('未指定型号。恢复角色默认时请停用配置文件并清除对应环境变量。')
    return '\n'.join(rows) + '\n'


def configuration():
    s = IntegrationSettings.from_env()
    return dict(directory=str(data_directory()), adapter=s.mode,
                patient=[s.effective_patient_agent, s.patient_protocol],
                feedback=[s.feedback_agent_name, s.feedback_protocol],
                timeout_seconds=s.total_timeout_s, configured_efforts=s.efforts(), chat_model_id=s.chat_model_id,
                roles_configured=bool(s.uses_nexent and s.nexent_base_url and s.nexent_api_key and
                                      s.effective_patient_agent and s.feedback_agent_name and s.mcp_service_token),
                embedding=s.embedding_model if s.embedding_enabled else None,
                rerank=s.rerank_model if s.rerank_enabled else None,
                ocr=s.ocr_model if s.ocr_enabled else None)


def start(smoke=False):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    root = tk.Tk()
    if smoke:
        root.withdraw()
    root.title('教学系统 · 本机运维')
    folder = data_directory()
    path = config_path_for_data_dir(folder)
    db = folder / 'accounts.db'
    ttk.Label(root, text=f'当前机构数据目录：{folder}').pack()
    tabs = ttk.Notebook(root)
    tabs.pack(fill='both', expand=True)

    def tab(title):
        frame = ttk.Frame(tabs, padding=12)
        tabs.add(frame, text=title)
        return frame

    def action(frame, label, callback):
        def run():
            try:
                if messagebox.askyesno('确认操作', f'{folder}\n{label}？'):
                    messagebox.showinfo('已执行', str(callback()))
            except (ValueError, KeyError, OSError, sqlite3.Error) as exc:
                messagebox.showerror('操作失败', str(exc))
        ttk.Button(frame, text=label, command=run).pack(pady=5)

    catalog = tab('科室与组织关系')
    ttk.Label(catalog, text='按编码编辑启用范围。organization 下可配置 name、aliases（数组）及二级科目 parent。').pack()
    editor = tk.Text(catalog, height=18, width=85, undo=True)
    editor.pack(fill='both', expand=True)
    original = load_department_config(path)
    editor.insert('1.0', json.dumps(dict(enabled_departments=sorted(original.enabled_departments),
                  enabled_subspecialties=sorted(original.enabled_subspecialties), organization=original.organization),
                  ensure_ascii=False, indent=2))

    def save():
        nonlocal original
        data = json.loads(editor.get('1.0','end'))
        if not isinstance(data, dict) or set(data) != {'enabled_departments','enabled_subspecialties','organization'}:
            raise ValueError('须完整填写三个目录字段')
        if load_department_config(path) != original:
            raise ValueError('目录已变化，请重新打开')
        new = _validate_config(dict(data, schema_version=1, updated_by=getuser(), updated_at='preview'))
        original = save_department_config(path, set(new.enabled_departments), set(new.enabled_subspecialties),
                                          getuser(), organization=new.organization)
        return '已校验并保存，可用目录命令回退上一版'
    action(catalog,'应用科室目录', save)
    users = tab('账号与权限')
    ttk.Label(users,text='本机构账号名（精确匹配）').pack()
    username = ttk.Entry(users)
    username.pack()

    def change(disabled):
        if not db.is_file() or not username.get().strip():
            raise ValueError('请选择已初始化的机构并填写账号名')
        store = AccountStore(db)
        user = store.find(username.get())
        if not user:
            raise ValueError('账号不存在')
        changed = store.set_disabled(user['id'],disabled,actor_id='local-ops',entry='cli')
        return '已记录审计' if changed else '状态未变'
    action(users,'停用填写的账号并结束其登录',lambda:change(True))
    action(users,'启用填写的账号',lambda:change(False))
    models = tab('模型配置与用量')
    ttk.Label(models,text='当前进程环境，不代表供应商回执。留空的编号不导出。').pack()
    ttk.Label(models,text=json.dumps(configuration(), ensure_ascii=False,indent=2)).pack()
    fields = {}
    grid = ttk.Frame(models)
    grid.pack()
    for n, (key, title) in enumerate(MODEL_FIELDS.items()):
        ttk.Label(grid, text=title).grid(row=n, column=0, sticky='w')
        fields[key] = ttk.Entry(grid)
        fields[key].insert(0, os.getenv(key, ''))
        fields[key].grid(row=n, column=1)

    def export_models():
        content = model_profile({key: entry.get() for key, entry in fields.items()})
        target = filedialog.asksaveasfilename(title='另存为新文件', defaultextension='.env')
        if not target:
            return '已取消，未写入'
        dest = Path(target).resolve()
        if dest.suffix != '.env' or dest.is_relative_to(folder):
            raise ValueError('请在教学数据目录外另存新的 .env 文件')
        with dest.open('x', encoding='ascii') as stream:
            stream.write(content)
        return '已导出。启动 API 时用 --env-file 指定；现有同名环境变量优先。'

    action(models, '导出模型编号（重启时选用）', export_models)
    ttk.Label(models, text='每日可信回合提醒阈值').pack()
    limit = ttk.Entry(models)
    limit.pack()
    action(models,'设置每日可信回合数提醒',lambda:write_budget(db,int(limit.get())))
    retention = tab('数据留存')
    ttk.Label(retention,text='只执行账号库既有到期条件，不处理教学数据、已封存成绩或审计。').pack()
    action(retention,'清理已过期登录及到期尝试计数',lambda:purge_expired_logins(db))
    if smoke:
        root.update_idletasks()
        print('tabs',len(tabs.tabs()))
        root.destroy()
    else:
        root.mainloop()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--smoke',action='store_true')
    args = parser.parse_args()
    if args.check:
        print(json.dumps(configuration(), ensure_ascii=False, indent=2))
    else:
        if not os.getenv('APP_DATA_DIR') or not data_directory().is_dir():
            parser.error('请明确指定现有机构的 APP_DATA_DIR')
        start(args.smoke)
