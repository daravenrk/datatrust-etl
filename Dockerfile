# Dependency-free synthetic Python runtime; optional .NET/SQL adapters remain separate.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN groupadd --gid 10001 datatrust && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin datatrust \
    && mkdir -p /state /reviews /backups \
    && touch /state/.datatrust-volume /reviews/.datatrust-volume /backups/.datatrust-volume \
    && chown -R 10001:10001 /state /reviews /backups
COPY datatrust/ /app/datatrust/
COPY config/ /app/config/
COPY fixtures/ /app/fixtures/
COPY sql/ /app/sql/
USER 10001:10001
EXPOSE 8765
CMD ["python", "-m", "datatrust.ops", "run", "--state", "/state"]
