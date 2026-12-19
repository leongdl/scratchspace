#!/usr/bin/env bash
# Starts or stops the container a step runs its commands in.
#
#   container.sh start IMAGE PREFIX SESSION_DIR [EXTRA_PATH...]
#   container.sh stop PREFIX SESSION_DIR
#
# The container is named PREFIX-<session directory name>.
#
# start pulls IMAGE (logging in to ECR with the queue role's credentials when
# it is an ECR image), runs it detached with SESSION_DIR and every extra path
# bind mounted at the same path, and prints `openjd_env: CONTAINER=NAME` so the
# step's tasks can `docker exec` into it. On a farm with job attachments every
# path is under SESSION_DIR; with `openjd run` or shared storage they are not.
set -euo pipefail

case "${1:-}" in
stop)
    docker rm -f "$2-$(basename "$3")" > /dev/null 2>&1 || true
    exit 0
    ;;
start) ;;
*)
    echo "usage: $0 start IMAGE PREFIX SESSION_DIR [PATH...] | stop PREFIX SESSION_DIR" >&2
    exit 2
    ;;
esac

IMAGE=$2 SESSION_DIR=$4
NAME=$3-$(basename "$SESSION_DIR")
shift 4

# An ECR image is always pulled (a no-op when the host has the current
# digest), so a re-pushed tag reaches a reused worker. Any other image already
# on the host is used as is.
if [[ "$IMAGE" =~ ^[0-9]{12}\.dkr\.ecr\.([a-z0-9-]+)\.amazonaws\.com/ ]]; then
    region=${BASH_REMATCH[1]}
    aws ecr get-login-password --region "$region" \
        | docker login --username AWS --password-stdin "${IMAGE%%/*}" > /dev/null
    echo "Pulling $IMAGE"
    time docker pull --quiet "$IMAGE"
elif ! docker image inspect "$IMAGE" > /dev/null 2>&1; then
    echo "Pulling $IMAGE"
    time docker pull --quiet "$IMAGE"
fi
docker images --digests "${IMAGE%:*}" | head -n 3 || true

mounts=(-v "$SESSION_DIR:$SESSION_DIR")
for p in "$@"; do
    [[ -n "$p" ]] || continue
    case "$p/" in "$SESSION_DIR"/*) continue ;; esac
    mkdir -p "$p" 2> /dev/null || true
    mounts+=(-v "$p:$p")
done

docker rm -f "$NAME" > /dev/null 2>&1 || true
docker run -d --name "$NAME" "${mounts[@]}" -w "$SESSION_DIR" "$IMAGE" sleep infinity > /dev/null
echo "Started $NAME from $IMAGE"
echo "openjd_env: CONTAINER=$NAME"
