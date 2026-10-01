import json


def dump_json(value) -> str:
    return json.dumps(value if value is not None else [])


def load_json(value: str | None, default):
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default
