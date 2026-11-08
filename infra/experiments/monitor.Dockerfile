FROM python@sha256:cce12316475d7d56d605f76e1d811d0dc4e7227f2d4afd29951521264f504ff8
COPY snapshot.py /opt/nsr/snapshot.py
RUN apt-get update \
 && apt-get install -y --no-install-recommends strace=6.13+ds-1 \
 && rm -rf /var/lib/apt/lists/* \
 && strace --version
COPY native_record.py /opt/nsr/native_record.py
ENTRYPOINT ["strace"]
