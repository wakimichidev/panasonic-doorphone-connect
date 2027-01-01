# The Supervisor sends only this folder as the build context, so the source is
# fetched here. It is pinned to the tag that matches the add-on version.
FROM rust:1-bookworm AS build
ARG BUILD_VERSION
ARG SRC_REPO=https://github.com/wakimichidev/panasonic-doorphone-connect
RUN apt-get update && apt-get install -y --no-install-recommends pkg-config libssl-dev && rm -rf /var/lib/apt/lists/*
RUN git clone -q --depth 1 --branch "v${BUILD_VERSION}" "${SRC_REPO}" /src
WORKDIR /src
RUN cargo build --release --locked -p viana-ha

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates libssl3 ffmpeg jq tzdata && rm -rf /var/lib/apt/lists/*
COPY --from=build /src/target/release/viana-ha /opt/viana-ha/bin/viana-ha
COPY --from=build /src/assets/panasonic-ca.pem /opt/viana-ha/assets/panasonic-ca.pem
COPY run.sh /run.sh
RUN chmod 755 /run.sh
CMD ["/run.sh"]
