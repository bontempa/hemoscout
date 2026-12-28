FROM alpine:3.23
RUN apk add --no-cache curl ca-certificates tzdata su-exec
ARG VERSION=dev
ARG REVISION=unknown
LABEL org.opencontainers.image.title="hemoscout" \
      org.opencontainers.image.description="Schedule limited searches for missing media and upgrades" \
      org.opencontainers.image.source="https://github.com/bontempa/hemoscout" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="$VERSION" \
      org.opencontainers.image.revision="$REVISION"
COPY hemoscout docker/entrypoint.sh /usr/local/bin/
RUN chmod 755 /usr/local/bin/hemoscout /usr/local/bin/entrypoint.sh && hemoscout --help >/dev/null
ENV PUID=1000 PGID=1000 UMASK=077 TZ=UTC HOME=/config
VOLUME ["/config"]
EXPOSE 8877
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD ["/usr/local/bin/entrypoint.sh", "healthcheck"]
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
