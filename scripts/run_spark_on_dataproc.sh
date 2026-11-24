#!/usr/bin/env bash
# Run the Spark job src/spark/extract_ai_passages.py (README pipeline step 3,
# execution plan Step 8) on a Dataproc cluster for the full cloud run, then
# delete the cluster.
#
# Usage, from the repository folder:
#   scripts/run_spark_on_dataproc.sh <number of workers> [job options]
#   scripts/run_spark_on_dataproc.sh 8     # the full run
#   scripts/run_spark_on_dataproc.sh 0     # one machine only (the speed test's smallest size)
#   scripts/run_spark_on_dataproc.sh 4 --year 2024 --output-folder gs://$BUCKET/scratch/w4-run1
#                                          # a timing run of the speed test (Step 21)
# Job options are passed on to the job unchanged; see the top of
# src/spark/extract_ai_passages.py for what each one does.
#
# Before running:
#   - REGION and BUCKET are set in the shell (README, "Running on Google Cloud");
#   - config/cloud.yaml's data_root is gs://$BUCKET and that change is committed;
#   - the SEC filings are already in the bucket (README pipeline step 2).
#
# What the script does, in order:
#   1. Packs the committed `src` folder into src.zip. The job imports
#      src.common and src.ingest, so the whole package must reach the cluster,
#      not just the one script.
#   2. Copies src.zip, the job script and config/cloud.yaml to
#      gs://$BUCKET/code/<cluster name>/, a folder of this run's own, so two
#      teammates' runs never overwrite each other's code.
#   3. Creates a cluster with a name of its own, which installs our pinned
#      Python packages on every machine.
#   4. Submits the job and streams its output to this terminal.
#   5. Deletes the cluster, also when the job fails, so it stops costing money.

# -e: stop at the first failing command. -u: an unset variable is an error,
# not an empty string. pipefail: a pipeline fails if any part of it fails.
set -euo pipefail

# A new name on every run, e.g. capex-spark-jianyang-143005. With one shared
# name, a teammate's run would fail to create "capex-spark" and its clean-up
# step would then delete the cluster that is running YOUR job.
CLUSTER=capex-spark-$(echo "$USER" | tr 'A-Z' 'a-z' | tr -cd 'a-z0-9')-$(date +%H%M%S)
IMAGE_VERSION=2.2-debian12   # Spark 3.5 and Python 3.11, the versions requirements.txt pins
MASTER_MACHINE=e2-standard-4
WORKER_MACHINE=e2-standard-2
MASTER_DISK_GB=100
WORKER_DISK_GB=50
# Safety nets in case this script is stopped before its own delete step runs:
# the cluster deletes itself after 30 minutes with no job running, and after
# 6 hours in any case. The second catches a job that hangs, since a running
# job keeps the idle timer from starting. The trial's Spark job took minutes,
# so 6 hours is far above a normal full run.
DELETE_WHEN_IDLE_FOR=30m
DELETE_AFTER=6h
# A standard Dataproc cluster has at least 2 workers. 0 means a one-machine
# cluster (--single-node), where the master machine does all the work.
MIN_WORKERS=2
JOB_SCRIPT=src/spark/extract_ai_passages.py
CONFIG_FILE=config/cloud.yaml
# The packages the job imports that requirements.txt pins. They are installed
# with the exact versions from requirements.txt, so the cluster runs the same
# library versions as the laptop. pyspark is not in the list: the cluster's
# own Spark provides it.
CLUSTER_PACKAGES="numpy pandas pyarrow fsspec pyyaml requests tqdm"

if [[ $# -lt 1 ]] || ! [[ $1 =~ ^[0-9]+$ ]] || [[ $1 -ne 0 && $1 -lt $MIN_WORKERS ]]; then
    echo "Usage: $0 <number of workers: 0 for one machine, or $MIN_WORKERS or more> [job options]" >&2
    exit 1
fi
NUM_WORKERS=$1
shift
JOB_OPTIONS=("$@")
: "${REGION:?Set REGION first, e.g. export REGION=us-east1}"
: "${BUCKET:?Set BUCKET first, e.g. export BUCKET=\${PROJECT_ID}-data}"
CODE_URL=gs://$BUCKET/code/$CLUSTER

# The job reads and writes under cloud.yaml's data_root. If that still points
# at another bucket, or at the REPLACE_ME placeholder, the job would fail
# after the cluster was already paid for, so check it first.
DATA_ROOT=$(grep '^data_root:' "$CONFIG_FILE" | awk '{print $2}')
if [[ $DATA_ROOT != "gs://$BUCKET" ]]; then
    echo "$CONFIG_FILE has data_root $DATA_ROOT, expected gs://$BUCKET" >&2
    exit 1
fi
# The cluster gets the committed code (git archive below), so edited or new,
# uncommitted files would silently not run. Stop instead.
if [[ -n $(git status --porcelain -- src "$CONFIG_FILE") ]]; then
    echo "src/ or $CONFIG_FILE has uncommitted changes; commit them first" >&2
    exit 1
fi

# Step 1: pack the code. Each package's pin is looked up in requirements.txt,
# e.g. "pandas" becomes "pandas==2.3.3".
BUILD_DIR=$(mktemp -d)
git archive --format=zip --output="$BUILD_DIR/src.zip" HEAD src
PINS=""
for package in $CLUSTER_PACKAGES; do
    pin=$(grep -i "^$package==" requirements.txt) || { echo "$package is not pinned in requirements.txt" >&2; exit 1; }
    PINS="${PINS:+$PINS,}$pin"
done

# Step 2: copy the code and the config to the bucket.
gcloud storage cp "$BUILD_DIR/src.zip" "$JOB_SCRIPT" "$CONFIG_FILE" "$CODE_URL/"

# Step 3: create the cluster.
# dataproc:pip.packages installs the pinned packages on every machine when the
# cluster is created. The "^#^" at the front makes "#" the separator between
# properties, since the package list itself contains commas.
# --no-address: the machines get private addresses only. Columbia's Google
# Cloud organisation forbids public addresses on machines (the policy
# constraints/compute.vmExternalIpAccess), and a cluster that asks for them
# never starts. The machines still reach PyPI to install the packages through
# the project's Cloud NAT gateway (capex-nat on the router capex-router in
# us-east1), and reach the bucket through Private Google Access on the
# region's network. Both were set up once; see the README's one-time setup.
if [[ $NUM_WORKERS -eq 0 ]]; then
    SIZE_FLAGS=(--single-node)
else
    SIZE_FLAGS=(--num-workers="$NUM_WORKERS"
                --worker-machine-type="$WORKER_MACHINE" --worker-boot-disk-size="$WORKER_DISK_GB")
fi

# Step 5 is set up before the cluster exists: the trap runs when the script
# exits for any reason, including a failed job or Ctrl-C. The cluster name is
# this run's own, so the delete can never hit someone else's cluster.
delete_cluster() {
    echo "Deleting cluster $CLUSTER"
    gcloud dataproc clusters delete "$CLUSTER" --region="$REGION" --quiet
}
trap delete_cluster EXIT

gcloud dataproc clusters create "$CLUSTER" --region="$REGION" \
    --image-version="$IMAGE_VERSION" \
    --master-machine-type="$MASTER_MACHINE" --master-boot-disk-size="$MASTER_DISK_GB" \
    "${SIZE_FLAGS[@]}" \
    --no-address \
    --properties="^#^dataproc:pip.packages=$PINS" \
    --delete-max-idle="$DELETE_WHEN_IDLE_FOR" --delete-max-age="$DELETE_AFTER"

# gcloud printed "Create cluster failed!" once and still let the script go on
# to submit the job. Asking Dataproc for the cluster's state makes sure the
# job is only sent to a cluster that is really up.
CLUSTER_STATE=$(gcloud dataproc clusters describe "$CLUSTER" --region="$REGION" --format="value(status.state)")
if [[ $CLUSTER_STATE != RUNNING ]]; then
    echo "Cluster $CLUSTER is $CLUSTER_STATE, not RUNNING; see Logging > Logs Explorer for why" >&2
    exit 1
fi

# Step 4: submit the job.
# --py-files puts src.zip on the Python import path of the driver and of every
#   executor, so `import src.common...` works there.
# --files copies cloud.yaml into the driver's working folder, and the job's
#   own --config argument (after the "--") tells it to read that copy.
# Any job options given to this script follow --config. The ${...+...} form
# expands to nothing when there are none: macOS's bash 3.2 treats an empty
# array as unset, which set -u above would stop on.
gcloud dataproc jobs submit pyspark "$CODE_URL/$(basename "$JOB_SCRIPT")" \
    --cluster="$CLUSTER" --region="$REGION" \
    --py-files="$CODE_URL/src.zip" \
    --files="$CODE_URL/$(basename "$CONFIG_FILE")" \
    -- --config "$(basename "$CONFIG_FILE")" ${JOB_OPTIONS[@]+"${JOB_OPTIONS[@]}"}
