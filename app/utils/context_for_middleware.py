import uuid
from contextvars import ContextVar

_request_id = ContextVar("request_id", default=None)


def set_request_id():
    value = str(uuid.uuid4())
    _request_id.set(value)
    return value


def get_request_id():
    return _request_id.get()
