import ast
import json
from shutil import copyfile

import pytest

from scripts.verify_delivery_package import DELIVERABLES, EXPORTS, REQUIRED, verify


@pytest.fixture
def package(tmp_path):
    for name in REQUIRED:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        copyfile(DELIVERABLES / name, path)
    for name in EXPORTS:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        names = (['get_turn_context', 'submit_fact_selection'] if name == 'agent.json'
                 else ['get_sealed_review', 'search_teaching_basis', 'submit_feedback'])
        agent = {'agent_id': 1, 'prompt': 'fixture', 'allow_chat_metadata': True,
                 'tools': [{'name': n, 'source': 'mcp', 'usage': 'digital_patient_trusted'} for n in names]}
        if name == 'feedback/agent.json':
            agent['tools'][1]['inputs'] = repr({
                'turn_token': {'type': 'string'}, 'query': {'type': 'string'},
                'stage': {'anyOf': [{'type': 'string'}, {'type': 'null'}], 'default': None},
            })
        path.write_text(json.dumps({'agent_id': 1, 'agent_info': {'1': agent},
                                    'mcp_info': [{'mcp_server_name': 'digital_patient_trusted'}]}), encoding='utf-8')
    return tmp_path


@pytest.mark.parametrize('body', [None, '{', 'null', '[]', '{}', '{"agent_id":1,"agent_info":{"2":{}}}'])
def test_each_export_must_be_readable_and_identify_its_root(package, body):
    assert verify(package)['offline_verified']
    path = package / EXPORTS[1]
    if body is None:
        path.unlink()
    else:
        path.write_text(body, encoding='utf-8')
    assert not verify(package)['offline_verified']


def test_nested_findings_never_echo_values_or_write_reports(package):
    marker = 'synthetic-test-value-000000'
    path = package / 'mcps/config.json'
    path.write_text(json.dumps({'Authorization': 'Bearer ' + marker}), encoding='utf-8')
    result = verify(package)
    assert not result['offline_verified'] and 'mcps/config.json' in str(result['problems'])
    assert marker not in str(result) and not (package / 'verify-report.json').exists()


def test_swapped_role_files_fail_even_when_both_are_valid_exports(package):
    patient, feedback = [package / name for name in EXPORTS]
    left, right = patient.read_bytes(), feedback.read_bytes()
    patient.write_bytes(right)
    feedback.write_bytes(left)
    report = verify(package)
    assert not report['offline_verified'] and set(report['exports'].values()) == {'invalid'}


@pytest.mark.parametrize('role,change,ok', [
    ('feedback/agent.json', 'knowledge', True), ('agent.json', 'knowledge', False),
    ('agent.json', 'single_submit', True), ('agent.json', 'missing', False),
    ('agent.json', 'wrong_source', False), ('agent.json', 'duplicate', False),
    ('feedback/agent.json', 'metadata_off', False), ('feedback/agent.json', 'missing', False),
])
def test_role_tool_contract(package, role, change, ok):
    path = package / role
    data = json.loads(path.read_text(encoding='utf-8'))
    agent = data['agent_info']['1']
    tools = agent['tools']
    if change == 'knowledge':
        tools.append({'name': 'knowledge_base_search', 'source': 'local'})
    elif change == 'wrong_source':
        tools[0]['source'] = 'local'
    elif change == 'duplicate':
        tools.append(tools[0])
    elif change == 'single_submit':
        tools.pop(0)
    elif change == 'missing':
        tools.pop()
    else:
        agent['allow_chat_metadata'] = False
    path.write_text(json.dumps(data), encoding='utf-8')
    assert verify(package)['offline_verified'] is ok


@pytest.mark.parametrize('filename', EXPORTS)
@pytest.mark.parametrize('field', ['usage', 'mcp_server_name'])
def test_mismatched_registration_blocks_delivery(package, filename, field):
    path = package / filename
    data = json.loads(path.read_text(encoding='utf8'))
    target = data['mcp_info'][0] if field == 'mcp_server_name' else data['agent_info']['1']['tools'][0]
    target[field] = 'old_registration'
    path.write_text(json.dumps(data), encoding='utf8')
    assert verify(package)['exports'][filename] == 'invalid'


def test_public_registration_name_matches_exported_bindings():
    example = json.loads((DELIVERABLES / 'mcps/mcp-config.example.json').read_text(encoding='utf-8-sig'))
    for filename in EXPORTS:
        data = json.loads((DELIVERABLES / filename).read_text(encoding='utf-8-sig'))
        assert {m['mcp_server_name'] for m in data['mcp_info']} == {example['name']}
        tools = data['agent_info'][str(data['agent_id'])]['tools']
        assert {tool['usage'] for tool in tools if tool['source'] == 'mcp'} == {example['name']}


def test_mcp_example_cannot_be_empty(package):
    (package / 'mcps/mcp-config.example.json').write_text('{}', encoding='utf-8')
    assert not verify(package)['offline_verified']


def test_feedback_stage_schema_accepts_nullable_string_without_conflicting_type(package):
    assert verify(package)['offline_verified']


def test_feedback_stage_schema_rejects_conflicting_top_level_type(package):
    path = package / 'feedback/agent.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    tool = data['agent_info']['1']['tools'][1]
    schema = ast.literal_eval(tool['inputs'])
    schema['stage']['type'] = 'string'
    tool['inputs'] = repr(schema)
    path.write_text(json.dumps(data), encoding='utf-8')
    result = verify(package)
    assert not result['offline_verified']
    assert result['exports']['feedback/agent.json'] == 'invalid'


@pytest.mark.parametrize("name", ["draft.md", "feedback/backup.json"])
def test_extra_notes_and_exports_block_publication(package, name):
    (package / name).write_text("{}", encoding="utf8")
    result = verify(package)
    assert not result["offline_verified"]
    assert name in str(result["problems"])


def test_mcp_example_matches_live_tool_discovery():
    import asyncio
    from app.mcp_server import build_mcp

    example = json.loads((DELIVERABLES / "mcps/mcp-config.example.json").read_text(encoding="utf8"))
    # Discovery does not execute tools or require credentials or a running service.
    tools = asyncio.run(build_mcp(None).list_tools())
    assert {item["name"]: item["inputs"] for item in example["tools"]} == {
        tool.name: tool.parameters for tool in tools
    }
    for name in EXPORTS:
        data = json.loads((DELIVERABLES / name).read_text(encoding="utf8"))
        agent = data["agent_info"][str(data["agent_id"])]
        for tool in agent["tools"]:
            if tool["source"] == "mcp":
                assert tool["usage"] == example["name"]
        assert [server["mcp_server_name"] for server in data["mcp_info"]] == [example["name"]]
