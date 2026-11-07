"""Proxy public API; the recorder and DNS logger need only the standard library."""

from typing import TYPE_CHECKING, Any

from nsr_study.irr.proxy.record import ProxyRecordWriter, RecordWriteError

if TYPE_CHECKING:
    from nsr_study.irr.proxy.app import ProxyConfig, create_app

__all__ = ["ProxyConfig", "ProxyRecordWriter", "RecordWriteError", "create_app"]


def __getattr__(name: str) -> Any:
    if name in {"ProxyConfig", "create_app"}:
        from nsr_study.irr.proxy import app

        return getattr(app, name)
    raise AttributeError(name)
