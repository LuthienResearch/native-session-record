FROM python@sha256:cce12316475d7d56d605f76e1d811d0dc4e7227f2d4afd29951521264f504ff8
COPY dns-source/nsr_study /opt/nsr/nsr_study
ENV PYTHONPATH=/opt/nsr PYTHONDONTWRITEBYTECODE=1
USER 1000:1000
ENTRYPOINT ["python3", "-m", "nsr_study.irr.dnslog", "--host", "0.0.0.0", "--port", "53", "--log", "/records/dns.jsonl"]
