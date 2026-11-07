FROM python@sha256:cce12316475d7d56d605f76e1d811d0dc4e7227f2d4afd29951521264f504ff8
COPY relay.py /opt/nsr/relay.py
USER 1000:1000
ENTRYPOINT ["python3", "/opt/nsr/relay.py"]
