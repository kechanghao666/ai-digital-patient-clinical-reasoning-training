#!/usr/bin/env python3
"""Check public delivery files offline. The report goes to stdout, outside the package."""
import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DELIVERABLES = ROOT / 'deliverables/AgentsHub/行业智能体/医疗/AI数字病人临床思维训练'
REQUIRED = ('README.md', 'IMPORT.md', 'CHECKLIST.md', 'mcps/mcp-config.example.json')
EXPORTS = ('agent.json', 'feedback/agent.json')
MCP_NAME = 'digital_patient_trusted'
CREDENTIAL = re.compile(
    r'sk-[a-z0-9_-]{20,}|Bearer\s+[a-z0-9._~+/=-]{16,}|https?://[^/\s"<>]+:[^/\s"<>]+@|'
    r'''(?:api[_-]?key|mcp_service_token|access_token|password)["']?\s*[:=]\s*["']?[a-z0-9_./+=-]{8,}''', re.I)


PATIENT_TOOLS = {('get_turn_context', 'mcp'), ('submit_fact_selection', 'mcp')}
FEEDBACK_TOOLS = {('get_sealed_review', 'mcp'), ('search_teaching_basis', 'mcp'), ('submit_feedback', 'mcp')}


def role_tools_match(agent: dict, filename: str) -> bool:
    tools = agent.get('tools')
    if agent.get('allow_chat_metadata') is not True or not isinstance(tools, list):
        return False
    bindings = set()
    for tool in tools:
        if not isinstance(tool, dict) or not all(isinstance(tool.get(k), str) for k in ('name', 'source')):
            return False
        if tool['source'] == 'mcp' and tool.get('usage') != MCP_NAME:
            return False
        bindings.add((tool['name'], tool['source']))
    if len(bindings) != len(tools):
        return False
    if filename == 'agent.json':
        return bindings == PATIENT_TOOLS or bindings == {('submit_fact_selection', 'mcp')}
    if bindings not in (FEEDBACK_TOOLS, FEEDBACK_TOOLS | {('knowledge_base_search', 'local')}):
        return False
    tool = next(tool for tool in tools if tool['name'] == 'search_teaching_basis')
    if isinstance(tool.get('inputs'), str):
        try:
            inputs = json.loads(tool['inputs'])
        except ValueError:
            try:
                inputs = ast.literal_eval(tool['inputs'])
            except (SyntaxError, ValueError, TypeError):
                return False
        stage = inputs.get('stage') if isinstance(inputs, dict) else None
    else:
        parameters = tool.get('parameters')
        properties = parameters.get('properties') if isinstance(parameters, dict) else None
        stage = properties.get('stage') if isinstance(properties, dict) else None
    return (isinstance(stage, dict) and 'type' not in stage and stage.get('default') is None and
            stage.get('anyOf') == [{'type': 'string'}, {'type': 'null'}])


def verify(directory: Path) -> dict:
    problems = []
    exports = {}
    for name in REQUIRED:
        if not (directory / name).is_file():
            problems.append(f'missing: {name}')
    for path in sorted(directory.rglob('*')):
        name = path.relative_to(directory).as_posix()
        if path.is_symlink() or (not path.is_dir() and name not in REQUIRED + EXPORTS):
            problems.append(f'unreviewed file type or link: {name}')
            continue
        if path.is_dir():
            continue
        try:
            text = path.read_text(encoding='utf-8-sig')
            if CREDENTIAL.search(text):
                problems.append(f'possible credential: {name}')
            if path.suffix.lower() != '.json':
                continue
            data = json.loads(text)
            if name == 'mcps/mcp-config.example.json':
                tools = data.get('tools') if isinstance(data, dict) else None
                expected = {tool for tool, _ in PATIENT_TOOLS | FEEDBACK_TOOLS}
                if (not isinstance(tools, list) or len(tools) != len(expected) or
                        {item.get('name') for item in tools if isinstance(item, dict) and isinstance(item.get('name'), str)} != expected or
                        data.get('transport') != 'streamable-http' or
                        data.get('name') != MCP_NAME or
                        data.get('url') != 'https://<mcp-host>/mcp' or
                        data.get('headers') != {'Authorization': 'Bearer <MCP_SERVICE_TOKEN>'}):
                    problems.append(f'invalid MCP registration example: {name}')
            if name in EXPORTS:
                info = data.get('agent_info') if isinstance(data, dict) else None
                root_id = data.get('agent_id') if isinstance(data, dict) else None
                agent = info.get(str(root_id)) if isinstance(info, dict) else None
                valid = (root_id is not None and isinstance(agent, dict) and
                         str(agent.get('agent_id')) == str(root_id) and
                         isinstance(agent.get('prompt'), str) and bool(agent['prompt'].strip()))
                exports[name] = 'structure_checked' if valid else 'invalid'
                if not valid:
                    problems.append(f'invalid Nexent agent structure: {name}')
                elif (not isinstance(data.get('mcp_info'), list) or not data['mcp_info']
                      or not all(isinstance(entry, dict) and entry.get('mcp_server_name') == MCP_NAME
                                 for entry in data['mcp_info'])
                      or not role_tools_match(agent, name)):
                    exports[name] = 'invalid'
                    problems.append(f'role tool bindings or chat metadata do not match: {name}')
        except (ValueError, OSError):
            problems.append(f'unreadable or invalid content: {name}')
    for name in EXPORTS:
        exports.setdefault(name, 'invalid' if (directory / name).exists() else 'missing')
    return {'problems': problems, 'exports': exports,
            'offline_verified': not problems and all(v == 'structure_checked' for v in exports.values()),
            'scope': 'File checks cover root-role tool names, sources and chat metadata. Export provenance, live bindings, knowledge scope and target import require separate review.'}


if __name__ == '__main__':
    result = verify(DELIVERABLES)
    print(json.dumps(result, ensure_ascii=True, indent=2))
    raise SystemExit(0 if result['offline_verified'] else 2)
