#!/usr/bin/env bash
# Run one suite of "python -m crp verify" on the working tree and keep its output in .local/verify/.
#   bash .claude/skills/verify-crp/verify.sh doctor    is everything there? changes nothing
#   bash .claude/skills/verify-crp/verify.sh fast      without containers
#   bash .claude/skills/verify-crp/verify.sh full      inside the container image, with Kafka and SeaweedFS
# Works in Linux, in WSL and from Git Bash on Windows.
set -euo pipefail

action="${1:-help}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repository="$(cd "$here/../../.." && pwd)"
results="$repository/.local/verify"

compose() {
    # A project of its own: containers and volumes of your own work stay as they are.
    docker compose --project-name crp-verify --project-directory "$repository" \
        --file "$repository/compose.yaml" --file "$repository/compose.dev.yaml" "$@"
}

doctor() {
    python --version
    python -c "import pyspark, pyarrow, confluent_kafka, pytest; print('Spark', pyspark.__version__)"
    java -version 2>&1 | head -1
    ls "${CRP_JARS_DIR:-$HOME/.crp/jars}"/delta-spark_*.jar
    if docker info > /dev/null 2>&1; then echo "Docker answers"; else echo "Docker does not answer: only the suite fast"; fi
}

fast() {
    local folder="$repository"
    if [[ "$repository" == /mnt/* ]]; then
        # Python and Spark are many times slower on a Windows drive. The file with the keys stays where it is.
        folder="$HOME/.cache/crp-verify"
        mkdir -p "$folder"
        rsync --archive --delete --exclude /.env --exclude .venv --exclude .local "$repository/" "$folder/"
    fi
    cd "$folder"
    # The tests can run beside the other runs. That takes two Spark sessions, up to 6 GB together.
    if (($(awk '/^MemAvailable/ {print int($2 / 1048576)}' /proc/meminfo) >= 6)); then
        export CRP_VERIFY_PARALLEL="${CRP_VERIFY_PARALLEL:-1}"
    fi
    PYTHONPATH=src python -m crp verify --suite fast --env dev 2>&1 | tee "$results/fast.txt"
}

full() {
    # Keys that live as long as this run. The settings of your own .env are not used.
    CRP_S3_ACCESS_KEY="$(openssl rand -hex 16)"
    CRP_S3_SECRET_KEY="$(openssl rand -hex 16)"
    export CRP_S3_ACCESS_KEY CRP_S3_SECRET_KEY BLS_API_KEY=""
    trap 'compose down --volumes --timeout 20' EXIT
    compose build pipeline
    compose up --detach --wait kafka seaweedfs
    compose run --rm pipeline python -m crp verify --suite full --env ci 2>&1 | tee "$results/full.txt"
}

case "$action" in
    doctor | fast)
        if [[ "$(uname -s)" == MINGW* ]]; then
            # Spark needs Linux, so the same script starts again in WSL.
            MSYS_NO_PATHCONV=1 exec wsl.exe --cd "$(cygpath -w "$here")" -- bash ./verify.sh "$action"
        fi
        # This file can prepare Python 3.12, Java 17 and CRP_JARS_DIR. Without it, the active environment is used.
        if [[ -f "$HOME/.crp/activate" ]]; then source "$HOME/.crp/activate"; fi
        ;;
    full) ;;
    *)
        sed -n '2,6s/^# //p' "${BASH_SOURCE[0]}"
        exit 2
        ;;
esac
mkdir -p "$results"
"$action"
