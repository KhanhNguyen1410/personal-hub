# age has no official image. This one holds the two official release binaries and nothing else; the
# checksum is the one GitHub publishes for the asset. Built by hub_tools.age_key:
# `age-keygen` for `make age-key`, `age` (--entrypoint /age) for the restore commands.
FROM alpine:3.23@sha256:469c9ea410b9215eaee7976ba6c0639039b444be8e5d638f7abbada189971eb2 AS download
ADD --checksum=sha256:63d2f666efd5456eff86c956449ecb322f2b6eb6c5a5af4714ebb318650867cd \
    https://github.com/FiloSottile/age/releases/download/v1.4.0/age-v1.4.0-linux-amd64.tar.gz /age.tar.gz
RUN tar -xzf /age.tar.gz -C /

FROM scratch
COPY --from=download /age/age /age/age-keygen /
ENTRYPOINT ["/age-keygen"]
