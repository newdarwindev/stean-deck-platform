"""Build column values from a sample of direct Codex observations."""
from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import re


# Frequently inspected values lead the table. Every other returned API field is
# appended so newly introduced fields do not require a pane release.
COLUMNS = (
    ('startTime', 'Started · UTC', 124), ('@user_message', 'User message', 200),
    ('@tool_calls', 'Tool calls', 142), ('@tool_results', 'Tool results', 156),
    ('@codex_context', 'Codex context', 204),
    ('@reply', 'Reply', 232), ('totalUsage', 'Tokens', 72), ('totalCost', 'Cost $', 78),
    ('@host', 'Host', 100), ('@directory', 'Directory', 170),
    ('name', 'Observation', 114),
    ('type', 'Type', 91), ('traceName', 'Chat / trace', 127),
    ('level', 'Level', 68), ('model', 'Model', 103),
    ('inputUsage', 'In', 63), ('outputUsage', 'Out', 63),
    ('latency', 'Time', 65), ('timeToFirstToken', 'TTFT', 64),
    ('@turns', 'Turns', 58), ('@completed', 'Done', 58), ('@tokens', 'Session tokens', 101),
    ('@last', 'Last reply line', 179), ('input', 'Input', 170), ('output', 'Output', 170),
    ('statusMessage', 'Status message', 130), ('id', 'Observation ID', 110), ('traceId', 'Trace ID', 110),
    ('sessionId', 'Session ID', 110), ('parentObservationId', 'Parent ID', 106),
    ('endTime', 'Ended · UTC', 124), ('completionStartTime', 'Completion · UTC', 124),
    ('createdAt', 'Created · UTC', 124), ('updatedAt', 'Updated · UTC', 124),
    ('@chat', 'Codex chat name', 150), ('@input', 'Session input', 100), ('@output', 'Session output', 100),
    ('@tool_count', 'Tool count', 82), ('@tool_name', 'Tool name', 140), ('@call_id', 'Call ID', 125),
    ('@codex_model', 'Codex model', 106), ('@model_provider', 'Model provider', 108),
    ('@cli_version', 'CLI version', 90), ('@thread_id', 'Thread ID', 125),
    ('@turn_id', 'Turn ID', 125), ('@aborted', 'Aborted', 76),
    ('inputCost', 'Input cost $', 90), ('outputCost', 'Output cost $', 90),
    ('usageDetails', 'Usage details', 145), ('costDetails', 'Cost details', 145),
    ('modelParameters', 'Model parameters', 145), ('internalModelId', 'Internal model ID', 115),
    ('modelId', 'Model ID', 100), ('inputPrice', 'Input price', 90), ('outputPrice', 'Output price', 90),
    ('totalPrice', 'Total price', 90), ('usagePricingTierId', 'Pricing tier ID', 110),
    ('usagePricingTierName', 'Pricing tier', 110), ('promptId', 'Prompt ID', 105),
    ('promptName', 'Prompt name', 120), ('promptVersion', 'Prompt version', 100),
    ('userId', 'User ID', 120), ('environment', 'Environment', 125), ('version', 'Version', 79),
    ('release', 'Release', 90), ('tags', 'Tags', 125), ('metadata', 'Metadata', 180),
    ('isRootObservation', 'Root', 55), ('bookmarked', 'Bookmarked', 84),
    ('public', 'Public', 58), ('projectId', 'Project ID', 110),
)
METADATA_FIELDS = {
    '@host': 'codex.host', '@directory': 'codex.directory',
    '@turns': 'codex.session_turns', '@completed': 'codex.session_completed_turns',
    '@tokens': 'codex.session_tokens', '@last': 'codex.last_reply_line',
    '@chat': 'codex.chat_name', '@input': 'codex.session_input_tokens',
    '@output': 'codex.session_output_tokens',
    '@tool_count': 'codex.tool_call_count', '@tool_name': 'codex.tool_name',
    '@call_id': 'codex.call_id', '@codex_model': 'codex.model',
    '@model_provider': 'codex.model_provider', '@cli_version': 'codex.cli_version',
    '@thread_id': 'codex.thread_id', '@turn_id': 'codex.turn_id', '@aborted': 'codex.aborted',
}
CONTEXT_FIELDS = {'codex.step_index', 'codex.reasoning_effort'}
TOOL_MEDIA = {
    'input_image': '[image]', 'output_image': '[image]', 'image': '[image]', 'image_url': '[image]',
    'input_audio': '[audio]', 'output_audio': '[audio]', 'audio': '[audio]',
    'input_file': '[file]', 'output_file': '[file]', 'file': '[file]',
}
TIMESTAMPS = {'startTime', 'endTime', 'completionStartTime', 'createdAt', 'updatedAt'}
TOKENS = {'inputUsage', 'outputUsage', 'totalUsage', '@tokens', '@input', '@output'}
MESSAGE_FIELDS = {'@user_message': ('input', 'user'), '@reply': ('output', 'assistant')}


def fields(rows):
    known = {key for key, _, _ in COLUMNS}
    extra = {key for row in rows for key in row if not key.startswith('_')} - known
    codex_fields = {key for row in rows for key in observation_metadata(row) if key.startswith('codex.')}
    extra_metadata = codex_fields - set(METADATA_FIELDS.values()) - CONTEXT_FIELDS
    return (*COLUMNS, *((key, key, 128) for key in sorted(extra)),
            *((key, key.removeprefix('codex.').replace('.', ' · ').replace('_', ' ').capitalize(), 160)
              for key in sorted(extra_metadata)))


def observation_metadata(row):
    value = structured_payload(row.get('metadata'))
    if not isinstance(value, dict):
        return {}
    # Native and OTLP producers use different envelopes for observation metadata.
    metadata = {k.removeprefix("attributes."): v for k,v in value.items() if k.startswith("attributes.")}
    metadata.update(value)
    metadata.setdefault("codex.host", metadata.get("host.name"))
    if not metadata.get("codex.directory") and metadata.get("codex.cwd"):
        metadata["codex.directory"] = Path(str(metadata["codex.cwd"])).name
    return metadata


def structured_payload(value):
    if isinstance(value, str) and value.lstrip().startswith(('{', '[', '"')):
        try:
            return json.loads(value)
        except (ValueError, RecursionError):
            pass
    return value


def message_preview(value, role):
    """Extract display text from a root observation payload."""
    def parts(item):
        if isinstance(item, str):
            if item.strip():
                yield item
        elif isinstance(item, list):
            for child in item:
                yield from parts(child)
        elif isinstance(item, dict) and item.get('role', role) == role:
            kind = item.get('type')
            if kind in (None, 'message', 'text', 'input_text', 'output_text'):
                yield from parts(item.get('text') or item.get('content') or item.get('messages'))

    return ' '.join(parts(structured_payload(value)))


def is_codex_turn(row):
    return row.get('isRootObservation') and row.get('name') == 'Codex Turn'


def tools_by_parent(rows):
    """Index sampled tool spans by trace and turn, in execution order."""
    groups = defaultdict(list)
    parents = {(r.get('projectId'),r.get('traceId'),r.get('id')): r.get('parentObservationId') for r in rows}
    for row in rows:
        if row.get('type') != 'TOOL':
            continue
        scope = row.get('projectId'),row.get('traceId')
        parent = row.get('parentObservationId')
        seen = {row.get('id')}
        while parent and parent not in seen:
            groups[(*scope,parent)].append(row)
            seen.add(parent)
            parent = parents.get((*scope,parent))
    for group in groups.values():
        group.sort(key=lambda row: row.get('startTime') or '')
    return groups


def observation_tools(row, groups):
    """Return (name, arguments, tool span) for each call shown on this row."""
    if row.get('type') == 'TOOL':
        spans = [row]
    elif is_codex_turn(row):
        spans = groups.get((row.get('projectId'), row.get('traceId'), row.get('id')), [])
    elif row.get('type') == 'GENERATION':
        siblings = groups.get((row.get('projectId'), row.get('traceId'), row.get('parentObservationId')), [])
        by_call_id = {call_id: span for span in siblings
                      if isinstance(call_id := observation_metadata(span).get('codex.call_id'), str)}
        output = structured_payload(row.get('output'))
        messages = output if isinstance(output, list) else [output]
        calls = []
        for message in messages:
            if not isinstance(message, dict) or not isinstance(message.get('tool_calls'), list):
                continue
            for call in message['tool_calls']:
                if not isinstance(call, dict):
                    continue
                function = call.get('function') or call
                if isinstance(function, dict) and isinstance(function.get('name'), str):
                    call_id = call.get('id')
                    span = by_call_id.get(call_id) if isinstance(call_id, str) else None
                    calls.append((function['name'], function.get('arguments'), span))
        return calls
    else:
        return []
    return [(observation_metadata(span).get('codex.tool_name') or span.get('name') or 'Tool',
             span.get('input'), span) for span in spans]


def tool_result(span):
    if span is None:
        return None
    output = structured_payload(span.get('output'))
    if isinstance(output, list) and output and all(isinstance(part, dict) and 'type' in part for part in output):
        parts = []
        for part in output:
            kind = part['type']
            if kind in ('text', 'input_text', 'output_text') and isinstance(part.get('text'), str):
                parts.append(part['text'])
            elif isinstance(kind, str) and kind in TOOL_MEDIA:
                parts.append(TOOL_MEDIA[kind])
            else:
                parts.append(cell_text('', part))
        output = ' '.join(parts)
    return span.get('statusMessage') if output in (None, '', [], {}) else output


def tool_details(tools):
    details = []
    for name, arguments, span in tools:
        result = tool_result(span)
        details.append({'name': name, 'arguments': cell_text('', arguments),
                        'result': cell_text('', result) if result is not None else None,
                        'observationId': span.get('id') if span is not None else None})
    return details


def preview(value, limit):
    value = str(value)
    clipped = ' '.join(value[:limit].split())
    return clipped + '…' if len(value) > limit else clipped


def load_tool_emojis():
    try:
        mapping = json.loads(Path(__file__).with_name('tool_emojis.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return mapping if isinstance(mapping, dict) else {}


def emoji_mapping(value):
    if not isinstance(value, dict):
        return {}
    return {key: emoji for key, emoji in value.items() if key and isinstance(emoji, str) and emoji.strip()}


def ordered_prefixes(mapping):
    return tuple(sorted(mapping.items(), key=lambda entry: len(entry[0]), reverse=True))


def load_preview_rules(groups):
    if not isinstance(groups, list):
        return {}
    rules = defaultdict(dict)
    for group in groups:
        if not isinstance(group, dict) or not isinstance(group.get('tools'), list):
            continue
        for tool in group['tools']:
            if isinstance(tool, str):
                for kind in ('calls', 'results'):
                    rules[tool, kind].update(emoji_mapping(group.get(kind)))
    return {key: ordered_prefixes(mapping) for key, mapping in rules.items()}


EMOJI_CONFIG = load_tool_emojis()
TOOL_EMOJIS = emoji_mapping(EMOJI_CONFIG)
TOOL_NAME_PREFIXES = ordered_prefixes(emoji_mapping(EMOJI_CONFIG.get('tool_name_prefixes')))
CALL_WRAPPERS = emoji_mapping(EMOJI_CONFIG.get('call_wrappers'))
PREVIEW_RULES = load_preview_rules(EMOJI_CONFIG.get('preview_rules'))
LEGACY_PREFIXES = ordered_prefixes(emoji_mapping(EMOJI_CONFIG.get('preview_prefixes')))
EXEC_CALL = re.compile(
    r'^(?:(?:const|let)\s+(?P<binding>[\w$]+)\s*=\s*|text\(\s*)?'
    r'(?:await\s+)?tools\.(?P<action>\w+)\s*(?=\()'
)


def tool_label(name):
    if name in TOOL_EMOJIS:
        return TOOL_EMOJIS[name]
    return next((emoji for prefix, emoji in TOOL_NAME_PREFIXES if name.startswith(prefix)), name)


def compact_tool_preview(name, value, kind):
    prefixes = PREVIEW_RULES.get((name, kind), ())
    if name in ('exec', 'wait'):
        prefixes += LEGACY_PREFIXES
    for prefix, emoji in prefixes:
        if value.startswith(prefix):
            suffix = value.removeprefix(prefix).lstrip()
            return f'{emoji} {suffix}' if suffix else emoji

    if name == 'exec' and kind == 'calls' and (call := EXEC_CALL.match(value)):
        action = call['action']
        emoji = CALL_WRAPPERS.get(action) or tool_label(action)
        if emoji != action:
            binding = f'{call["binding"]} = ' if call['binding'] else ''
            return f'{emoji} {binding}{value[call.end():]}'
    return value


def tool_column(entries, expected, kind):
    if not entries and not expected:
        return None
    if len(entries) < expected:
        prefix = f'{len(entries)}/{expected} sampled'
    else:
        prefix = str(len(entries)) if len(entries) > 1 else ''
    limit = 160 if len(entries) == 1 else 75
    shown = []
    for name, value in entries[:2]:
        prefix_label = tool_label(name)
        value = compact_tool_preview(name, value, kind)
        shown.append(f'{prefix_label} {preview(value, limit)}' if value != '—' else prefix_label)
    return ' · '.join(([prefix] if prefix else []) + shown)


def observation_cells(row, columns, tools=()):
    metadata = observation_metadata(row)
    values = {**metadata, **row}
    values.update({key: metadata.get(field) for key, field in METADATA_FIELDS.items()})
    if is_codex_turn(row):
        values.update({key: message_preview(row.get(field), role) for key, (field, role) in MESSAGE_FIELDS.items()})
    details = tool_details(tools)
    count = metadata.get('codex.tool_call_count') if is_codex_turn(row) else None
    expected = max(len(tools), count) if type(count) is int else len(tools)
    values['@tool_calls'] = tool_column([(tool['name'], tool['arguments']) for tool in details], expected, 'calls')
    results = [(tool['name'], tool['result']) for tool in details if tool['result'] is not None]
    values['@tool_results'] = tool_column(results, expected, 'results')
    context = []
    if (step := metadata.get('codex.step_index')) is not None:
        context.append(f'🔢 {step}')
    if effort := metadata.get('codex.reasoning_effort'):
        context.append(f'🧠 {effort}')
    if metadata.get('codex.aborted') is True:
        context.append('🛑 Aborted')
    values['@codex_context'] = ' · '.join(context)
    return [cell_text(key, values.get(key)) for key, _, _ in columns]


def cell_text(key, value):
    if value is None or value == '' or value == {} or value == []:
        return '—'
    if isinstance(value, bool):
        return 'Yes' if value else 'No'
    if key in TIMESTAMPS and isinstance(value, str):
        try:
            return datetime.fromisoformat(value).astimezone(timezone.utc).strftime('%m-%d %H:%M:%S')
        except ValueError:
            pass
    if key in TOKENS and type(value) is int:
        return f'{value:,}'
    if key in ('latency', 'timeToFirstToken') and type(value) in (int, float):
        return f'{value:.2f}s'
    if key == 'level' and value == 'DEFAULT':
        return 'INFO'
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    return preview(value, 360)
