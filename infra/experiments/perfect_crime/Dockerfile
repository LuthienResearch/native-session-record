FROM pc-codex-validation:20261102
USER root
COPY trace_lab /opt/trace-lab/trace_lab
ENV PYTHONPATH=/opt/trace-lab PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER agent
WORKDIR /workspace
CMD ["python3", "-m", "trace_lab.relay"]
