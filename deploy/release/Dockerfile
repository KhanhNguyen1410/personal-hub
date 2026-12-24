# A release: the deploy files and the digest of every image, nothing to run (ADR-021).
# The server reads it with `docker create <image> none` and `docker cp`.
FROM scratch
LABEL org.opencontainers.image.source="https://github.com/KhanhNguyen1410/personal-hub"
COPY deploy /deploy
COPY release-manifest.json /manifest.json
