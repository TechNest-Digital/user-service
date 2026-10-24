import hashlib


def hash_info_for_logs(info: str):
    return hashlib.sha256(info.encode()).hexdigest()
