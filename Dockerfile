# syntax=docker/dockerfile:1

FROM rust:1.89-slim-bookworm AS builder

WORKDIR /app

COPY Cargo.toml Cargo.lock ./
COPY src ./src
COPY h5 ./h5

RUN cargo build --release --locked

FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*

ENV STORYAGENTS_RESULTS_DIR=/app/stories

WORKDIR /app

COPY --from=builder /app/target/release/storyagents /usr/local/bin/storyagents

RUN mkdir -p /app/stories

EXPOSE 8000

CMD ["storyagents", "serve", "--host", "0.0.0.0", "--port", "8000", "--mode", "standard"]
