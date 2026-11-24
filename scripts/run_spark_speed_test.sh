#!/usr/bin/env bash
# Run the Spark speed test (execution plan Step 21): the same Spark job, on
# the same input (the filings filed in 2024), on four cluster sizes, twice
# each, so the report can show how much faster the job gets with more
# machines.
#
# Usage, from the repository folder:
#   scripts/run_spark_speed_test.sh
#
# Before running: the same as for scripts/run_spark_on_dataproc.sh (REGION and
# BUCKET set, config/cloud.yaml pointing at gs://$BUCKET, src/ committed).
#
# What the script does:
#   - It calls scripts/run_spark_on_dataproc.sh eight times, one after the
#     other: 0 workers (one machine), 2, 4 and 8 workers, then all four again.
#     One at a time because the project may run 32 virtual CPUs at once, and
#     because two clusters reading the same files together would slow each
#     other down and spoil the timing.
#   - Each run gets a cluster name of its own, e.g. capex-speed-w8-r1-143005
#     (8 workers, run 1, started at 14:30:05), and writes its tables to
#     gs://$BUCKET/scratch/speed-test/w8-run1, never to the folder the real
#     pipeline reads.
#   - After each run that succeeds, it adds one line to the list of finished
#     runs (the "manifest") and copies the list to
#     gs://$BUCKET/logs/speed-test/manifest.csv. The analysis script
#     (python -m src.analysis.spark_scaling) reads that list to find each
#     run's record under gs://$BUCKET/logs/<cluster name>/.
#
# If a run fails, the whole test stops there with a message. A timing test
# with a missing run is not a finished test, and carrying on would spend money
# on clusters while the cause is still unknown.
#
# Running the script again continues the test: a run that is already in the
# manifest is skipped, and a run that failed (so never reached the manifest)
# is done again. A repeated run writes over the tables of the failed attempt
# (the job writes in "overwrite" mode) and gets a new cluster name, so its
# record never mixes with the failed attempt's. Skipping finished runs is the
# choice here because each run costs money and several minutes, and a
# finished run's timing does not get better by repeating it.
#
# To start the whole test afresh, delete the manifest first:
#   gcloud storage rm gs://$BUCKET/logs/speed-test/manifest.csv
#
# Only one copy of this script may run at a time: the manifest in the bucket
# is replaced as a whole after each run, so two copies would lose each
# other's lines.

# -e: stop at the first failing command. -u: an unset variable is an error,
# not an empty string. pipefail: a pipeline fails if any part of it fails.
set -euo pipefail

# The cluster sizes of the execution plan's Step 21 table. 0 means one machine
# that does all the work (run_spark_on_dataproc.sh's --single-node case).
WORKER_COUNTS="0 2 4 8"
# The plan asks for each size twice, to see how much two runs of the same
# size differ.
RUNS_PER_SIZE=2
# The fixed input: every size reads the filings filed in this one year, so
# the run times differ only because of the cluster size (plan, Step 21).
TEST_YEAR=2024
RUN_SCRIPT=scripts/run_spark_on_dataproc.sh
# The first line of the manifest. src/analysis/spark_scaling.py reads the
# columns by these names.
MANIFEST_HEADER="workers_requested,run,cluster,year"

: "${REGION:?Set REGION first, e.g. export REGION=us-east1}"
: "${BUCKET:?Set BUCKET first, e.g. export BUCKET=\${PROJECT_ID}-data}"
MANIFEST_URL=gs://$BUCKET/logs/speed-test/manifest.csv
OUTPUT_URL=gs://$BUCKET/scratch/speed-test

# The script works on a local copy of the manifest and copies it to the
# bucket after every change. An object in a bucket cannot be added to, only
# replaced, so "append a line" means "add it locally, then upload the file".
WORK_DIR=$(mktemp -d)
MANIFEST=$WORK_DIR/manifest.csv

# Make sure a manifest exists in the bucket, then fetch it.
# --no-clobber means "do not replace a file that is already there": on the
# first start this uploads a manifest with only the header line, and on a
# later start it leaves the existing one alone. Either way the download that
# follows must succeed, so a real problem (no access, wrong bucket) stops the
# script here instead of being mistaken for "no runs finished yet".
echo "$MANIFEST_HEADER" > "$WORK_DIR/header_only.csv"
gcloud storage cp --no-clobber "$WORK_DIR/header_only.csv" "$MANIFEST_URL"
gcloud storage cp "$MANIFEST_URL" "$MANIFEST"
if [[ $(head -n 1 "$MANIFEST") != "$MANIFEST_HEADER" ]]; then
    echo "$MANIFEST_URL does not start with the line '$MANIFEST_HEADER'; it is not a manifest of this script. Look at it, and delete it to start the test afresh." >&2
    exit 1
fi

# Succeeds if the manifest already has a line for this size and run number.
is_finished() {
    local workers=$1 run=$2
    grep -q "^$workers,$run," "$MANIFEST"
}

# Run the job once on a cluster of the given size, then record the run.
run_once() {
    local workers=$1 run=$2
    local cluster=capex-speed-w$workers-r$run-$(date +%H%M%S)
    echo
    echo "=== Speed test: $workers workers, run $run of $RUNS_PER_SIZE, cluster $cluster ==="
    # "if !" keeps set -e from stopping the script silently, so the message
    # below can say which run failed and what to do next.
    if ! CLUSTER_NAME=$cluster "$RUN_SCRIPT" "$workers" \
            --year "$TEST_YEAR" --output-folder "$OUTPUT_URL/w$workers-run$run"; then
        echo >&2
        echo "Speed test stopped: the run with $workers workers (run $run, cluster $cluster) failed." >&2
        echo "Its record, if one was saved, is in gs://$BUCKET/logs/$cluster/." >&2
        echo "Fix the cause, then run $0 again: it skips the runs already in $MANIFEST_URL and repeats this one." >&2
        exit 1
    fi
    echo "$workers,$run,$cluster,$TEST_YEAR" >> "$MANIFEST"
    gcloud storage cp "$MANIFEST" "$MANIFEST_URL"
}

# The run number is the outer loop: all four sizes once, then all four again.
# If the bucket or the network is slower at one time of day than another, this
# order spreads that over every size, instead of giving one size both of its
# runs in the slow period.
for run in $(seq 1 "$RUNS_PER_SIZE"); do
    for workers in $WORKER_COUNTS; do
        if is_finished "$workers" "$run"; then
            echo "Skipping $workers workers, run $run: already in $MANIFEST_URL"
        else
            run_once "$workers" "$run"
        fi
    done
done

echo
echo "Speed test finished: every run is in $MANIFEST_URL"
echo "Check that no cluster is left:  gcloud dataproc clusters list --region=$REGION"
echo "Then build the results table:   CAPEX_CONFIG=config/cloud.yaml python -m src.analysis.spark_scaling"
