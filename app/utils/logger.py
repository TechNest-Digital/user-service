import sys
from pathlib import Path

from app.utils.context_for_middleware import get_request_id
from loguru import logger

current_file = Path(__file__).resolve()
project_root = current_file.parent.parent.parent

log_path = project_root / "logs" / "app.log"
log_path.parent.mkdir(parents=True, exist_ok=True)
log_path.touch(exist_ok=True)


def setup_logger():
    logger.remove()

    import traceback

    def format_record(record):
        base = (
            f"{record['time']:DD-MM-YYYY HH:mm:ss} | "
            f"{record['level']} - "
            f"{record['message']}"
        )

        extras = (
            " | ".join(f"{k}={v}" for k, v in record["extra"].items())
            if record["extra"]
            else ""
        )

        log_line = f"{base} | {extras}" if extras else base

        if record["exception"] is not None:
            exc = record["exception"]
            traceback_str = "".join(
                traceback.format_exception(exc.type, exc.value, exc.traceback)
            )
            log_line += "\n" + traceback_str

        return log_line + "\n"

    # stdout (docker / k8s)
    logger.add(sys.stdout, format=format_record, enqueue=True)
    logger.add(
        log_path,
        format=format_record,
        rotation="10 MB",
        retention="7 days",
        enqueue=True,
    )  # enqueue — потокобезопасность

    def patch(record):
        record["extra"]["request_id"] = (
            get_request_id()
        )  # сквозная трассировка запросов

    logger.configure(patcher=patch)
