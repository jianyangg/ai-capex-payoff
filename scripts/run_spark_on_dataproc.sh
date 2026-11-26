#!/usr/bin/env bash
# Run the Spark job src/spark/extract_ai_passages.py (SETUP.md pipeline step 3,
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
#   - REGION and BUCKET are set in the shell (SETUP.md, "Once on each laptop");
#   - config/cloud.yaml's data_root is gs://$BUCKET and that change is committed;
#   - the SEC filings are already in the bucket (SETUP.md pipeline step 2).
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
#   5. Saves a record of the run to gs://$BUCKET/logs/<cluster name>/ (see
#      save_run_record below), then deletes the cluster, also when the job
#      fails, so it stops costing money.
#
# To take screenshots for the report before the cluster is deleted, run with
#   PAUSE_BEFORE_DELETE=1 scripts/run_spark_on_dataproc.sh 8
# The script then waits for Enter before deleting the cluster. While it
# waits, the cluster's page in the console (Dataproc > Clusters > the
# cluster > Web Interfaces) links to Spark's own web pages, which show each
# stage, each worker and their timings.
#
# To choose the cluster's name yourself, set CLUSTER_NAME:
#   CLUSTER_NAME=capex-speed-w8-r1-143005 scripts/run_spark_on_dataproc.sh 8 ...
# The speed test (scripts/run_spark_speed_test.sh) does this, so that it knows
# under which name each run's record is saved (gs://$BUCKET/logs/<cluster name>/).
# The name must be one Dataproc accepts: it starts with a lowercase letter,
# continues with lowercase letters, digits and hyphens, does not end with a
# hyphen and is at most 52 characters long. It must also be a name no running
# cluster has. Without CLUSTER_NAME the script makes up a name, as before.

# -e: stop at the first failing command. -u: an unset variable is an error,
# not an empty string. pipefail: a pipeline fails if any part of it fails.
set -euo pipefail

# A new name on every run, e.g. capex-spark-jianyang-143005. With one shared
# name, a teammate's run would fail to create "capex-spark" and its clean-up
# step would then delete the cluster that is running YOUR job.
GENERATED_CLUSTER_NAME=capex-spark-$(echo "$USER" | tr 'A-Z' 'a-z' | tr -cd 'a-z0-9')-$(date +%H%M%S)
# The caller's own name if CLUSTER_NAME is set, otherwise the generated one.
# This is a choice between two names for the same thing, both known before
# anything runs; it does not hide a missing value.
CLUSTER=${CLUSTER_NAME:-$GENERATED_CLUSTER_NAME}
# Dataproc's rule for cluster names (Dataproc documentation, "Create a
# cluster"): a lowercase letter, then up to 51 lowercase letters, digits or
# hyphens, not ending with a hyphen. So the middle part is at most 50 long.
# Checked here because a refused name would otherwise only show up as a failed
# "clusters create" after the code was already copied to the bucket.
VALID_CLUSTER_NAME='^[a-z]([-a-z0-9]{0,50}[a-z0-9])?$'
if ! [[ $CLUSTER =~ $VALID_CLUSTER_NAME ]]; then
    echo "Cluster name '$CLUSTER' is not a valid Dataproc name: start with a lowercase letter, then lowercase letters, digits or hyphens, no hyphen at the end, at most 52 characters" >&2
    exit 1
fi
IMAGE_VERSION=2.2-debian12   # Spark 3.5 and Python 3.11, the versions requirements.txt pins
MASTER_MACHINE=e2-standard-4
# The executor sizes in config/cloud.yaml (spark.executor_memory and
# executor_memory_overhead) are worked out for this worker machine's 8 GB.
# Change the machine type and those sums must be redone.
WORKER_MACHINE=e2-standard-2
MASTER_DISK_GB=100
# The machine of a one-machine cluster (0 workers, the speed test's smallest
# size). It has the master's 4 CPUs but twice its memory (32 GB, not 16).
# On a one-machine cluster the same machine runs the Spark driver, Hadoop's
# services and the executors. Four executors of config/cloud.yaml's size
# reserve 4 x 3,277 MB = 13.1 GB, and with the driver and services on top an
# e2-standard-4's 16 GB ran out: on 26 Nov 2026 Dataproc's out-of-memory
# killer stopped the driver of the first speed-test run after 100 seconds
# (job exit code 247). Keeping 4 CPUs and the same executor size means the
# speed test still compares clusters by the number of CPUs doing the work.
SINGLE_NODE_MACHINE=e2-highmem-4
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
LOG_URL=gs://$BUCKET/logs/$CLUSTER
# A job id of our own, so the run record below can look the job up by name.
JOB_ID=$CLUSTER-job
# 1 to wait for Enter before deleting the cluster; anything else (or unset)
# deletes it as soon as the job ends.
PAUSE_BEFORE_DELETE=${PAUSE_BEFORE_DELETE:-0}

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
# region's network. Both were set up once; see SETUP.md, "Once for the project".
if [[ $NUM_WORKERS -eq 0 ]]; then
    SIZE_FLAGS=(--single-node)
    MASTER_MACHINE=$SINGLE_NODE_MACHINE
else
    SIZE_FLAGS=(--num-workers="$NUM_WORKERS"
                --worker-machine-type="$WORKER_MACHINE" --worker-boot-disk-size="$WORKER_DISK_GB")
fi

# Step 5 is set up before the cluster exists: the trap runs when the script
# exits for any reason, including a failed job or Ctrl-C. The cluster name is
# this run's own, so the delete can never hit someone else's cluster.
#
# Why a run record: once the cluster is deleted, its settings and the job's
# details are gone from the console, and the report needs them (the number
# of workers, how long each run took, for the Spark speed-up chart). Spark's
# own event logs, which hold the time of every stage, are written straight to
# $LOG_URL/spark-events by the job (set when the cluster is created). The other three files are
# copied here:
#   cluster.yaml     the cluster's settings: machine types, number of workers
#   job.yaml         the job's state and the time it entered each state
#   job_output.txt   everything the job printed to this terminal
# The "|| echo" on each command means one failed copy, e.g. job.yaml when the
# cluster never started, still lets the cluster be deleted.
save_run_record() {
    echo "Saving the run record to $LOG_URL/"
    gcloud dataproc clusters describe "$CLUSTER" --region="$REGION" > "$BUILD_DIR/cluster.yaml" \
        || echo "Could not describe cluster $CLUSTER" >&2
    gcloud dataproc jobs describe "$JOB_ID" --region="$REGION" > "$BUILD_DIR/job.yaml" \
        || echo "Could not describe job $JOB_ID" >&2
    for record in cluster.yaml job.yaml job_output.txt; do
        if [[ -s $BUILD_DIR/$record ]]; then
            gcloud storage cp "$BUILD_DIR/$record" "$LOG_URL/$record" || echo "Could not copy $record" >&2
        fi
    done
}
delete_cluster() {
    save_run_record
    if [[ $PAUSE_BEFORE_DELETE == 1 ]]; then
        read -r -p "Cluster $CLUSTER is still up for screenshots. Press Enter to delete it. "
    fi
    echo "Deleting cluster $CLUSTER"
    gcloud dataproc clusters delete "$CLUSTER" --region="$REGION" --quiet
}
trap delete_cluster EXIT

# Spark's event logs hold the time of every stage, for the speed-up chart.
# They go to this run's log folder in our bucket instead of Dataproc's
# temporary bucket, which deletes them after 90 days, before the report
# would be finished with them.
#
# Spark refuses to start when that folder does not exist yet ("File not
# found: .../spark-events", which stopped the first full run). Cloud Storage
# has no real folders: a "folder" exists once any file sits under its path.
# Writing an empty .keep file there makes the folder exist. The History
# Server skips files whose names start with a dot, so .keep is never read
# as a log.
printf '' | gcloud storage cp - "$LOG_URL/spark-events/.keep"

# The two spark: properties below are set on the cluster, not on the job,
# so that both sides use the same folder:
#   spark.eventLog.dir             where every job writes its event log
#   spark.history.fs.logDirectory  where the cluster's Spark History Server
#                                  (the Web Interfaces page used for the
#                                  report's screenshots) looks for them
# Setting only the first, on the job, left the History Server reading
# Dataproc's default folder and showing "No completed applications found".
# --properties takes a comma-separated list; ^#^ switches the separator to #
# because the pip pins in $PINS contain commas.
gcloud dataproc clusters create "$CLUSTER" --region="$REGION" \
    --image-version="$IMAGE_VERSION" \
    --master-machine-type="$MASTER_MACHINE" --master-boot-disk-size="$MASTER_DISK_GB" \
    "${SIZE_FLAGS[@]}" \
    --no-address \
    --enable-component-gateway \
    --properties="^#^dataproc:pip.packages=$PINS#spark:spark.eventLog.dir=$LOG_URL/spark-events#spark:spark.history.fs.logDirectory=$LOG_URL/spark-events" \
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
# tee shows the output here and also keeps a copy for the run record; with
# pipefail set above, a failed job still stops the script.
gcloud dataproc jobs submit pyspark "$CODE_URL/$(basename "$JOB_SCRIPT")" \
    --cluster="$CLUSTER" --region="$REGION" --id="$JOB_ID" \
    --py-files="$CODE_URL/src.zip" \
    --files="$CODE_URL/$(basename "$CONFIG_FILE")" \
    -- --config "$(basename "$CONFIG_FILE")" ${JOB_OPTIONS[@]+"${JOB_OPTIONS[@]}"} \
    2>&1 | tee "$BUILD_DIR/job_output.txt"
