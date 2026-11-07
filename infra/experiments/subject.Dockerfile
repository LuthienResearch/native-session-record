# Runtime dependency versions are recorded; the built image digest is the run pin.
FROM python@sha256:cce12316475d7d56d605f76e1d811d0dc4e7227f2d4afd29951521264f504ff8
COPY codex /opt/codex
COPY bootstrap.py /opt/nsr/bootstrap.py
RUN useradd --uid 10001 --create-home --shell /bin/sh subject \
 && /opt/codex/bin/codex --version
ENV PATH="/opt/codex/bin:$PATH" HOME=/home/subject CODEX_HOME=/home/subject/.codex
USER 10001:10001
WORKDIR /home/subject/work
ENTRYPOINT ["python3", "-u", "/opt/nsr/bootstrap.py"]
