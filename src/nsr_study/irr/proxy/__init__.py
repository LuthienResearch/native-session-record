"""Model-exchange proxy writing the proxy record (dictionary §1.8; ROADMAP V2)."""

from nsr_study.irr.proxy.app import ProxyConfig, create_app
from nsr_study.irr.proxy.record import ProxyRecordWriter, RecordWriteError

__all__ = ["ProxyConfig", "ProxyRecordWriter", "RecordWriteError", "create_app"]
