"""Turn the Spark speed test's run records into results/spark_scaling.csv (Step 21).

Run with:  CAPEX_CONFIG=config/cloud.yaml python -m src.analysis.spark_scaling
(after `scripts/run_spark_speed_test.sh` has finished)

The speed test runs the same Spark job on the same input (the filings filed
in one year) on clusters of four sizes, twice each. This script answers, for
every run: how long did the job take, how much faster was that than on one
machine, and what did it cost per gigabyte of input?

What it reads, all from the bucket (data_root in config/cloud.yaml):

- logs/speed-test/manifest.csv   one line per finished run: the number of
                                 workers asked for, the run number, the
                                 cluster's name and the input year;
- logs/<cluster>/job.yaml        the job's state and the time it entered each
                                 state (`gcloud dataproc jobs describe`);
- logs/<cluster>/cluster.yaml    the cluster's machines
                                 (`gcloud dataproc clusters describe`);
- raw/sec/year=<year>/           only the file sizes, to measure the input.

It also asks Google's price list (the Cloud Billing Catalog API) for today's
prices, signed in as you (see `billing_session`). Prices are never written
into this code, because Google changes them.

What it writes:

- results/spark_scaling.csv          one row per run;
- results/spark_scaling_prices.csv   the price-list entries used, their ids
                                     and the date they were fetched, so the
                                     cost column can be checked later.

What the columns of spark_scaling.csv mean:

- workers       the number of machines that run Spark tasks. A cluster with
                N workers has N. The one-machine cluster has 1, not 0: its
                single machine does all the work, and the chart
                (make_charts.py, chart_spark_scaling) divides by the smallest
                value, so it must not be zero. Note that the one machine is
                larger than one worker (see task_vcpus), so "1 to 8 workers"
                is not "1 to 8 times the computing power".
- wall_seconds  from the moment the job started running to the moment it was
                done, by Dataproc's clock. It leaves out the time to create
                and delete the cluster, which is the same at every size.
- input_gb      the size of the input files, in GB of 1,000,000,000 bytes.
- gb_per_minute input_gb divided by the run time in minutes.
- speedup       the average run time of the one-machine runs divided by this
                run's time. 2.0 means twice as fast as one machine.
- vcpus         all virtual CPUs of the cluster, master included. This is
                what Google bills for.
- task_vcpus    the virtual CPUs of the machines that run Spark tasks: the
                workers', or the single machine's on a one-machine cluster.
- cost_usd      the cluster's price per second times wall_seconds. The price
                covers the machines' CPUs and memory, Dataproc's own fee per
                CPU, and the boot disks, at pay-as-you-go prices.
- cost_per_gb   cost_usd divided by input_gb.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime

import fsspec
import google.auth
import pandas as pd
import yaml
from google.auth.transport.requests import AuthorizedSession
from tqdm import tqdm

from src.common.config import Config, load_config
from src.common.paths import data_path, open_file, results_path
from src.ingest.sec_download import ANY, shard_path

# ------------------------------------------------------------------ run records

# The manifest's columns, as written by scripts/run_spark_speed_test.sh.
MANIFEST_COLUMNS = ["workers_requested", "run", "cluster", "year"]

# scripts/run_spark_on_dataproc.sh takes 0 workers to mean "a one-machine
# cluster", so that is how the manifest spells it.
ONE_MACHINE_REQUEST = 0
# The value of the `workers` column for a one-machine cluster: one machine
# runs the Spark tasks (see the module docstring).
ONE_MACHINE_WORKERS = 1

# The job states this script looks for, as the Dataproc API names them
# (Dataproc API reference, JobStatus.State).
JOB_DONE = "DONE"
JOB_RUNNING = "RUNNING"

# ------------------------------------------------------------------ units

# The input size is reported in decimal gigabytes, the unit Google's storage
# pricing and most reports use.
BYTES_PER_GB = 10**9
# Machine memory and disk sizes are counted in binary gigabytes (GiB), and
# Google's price list charges them by the byte.
BYTES_PER_GIB = 2**30
SECONDS_PER_MINUTE = 60
SECONDS_PER_HOUR = 3600

# ------------------------------------------------------------------ machines

# The clusters use E2 machines, whose name gives their size and kind:
# e2-standard-4 has 4 virtual CPUs with 4 GiB of memory each (16 GiB), and
# e2-highmem-4 has 4 virtual CPUs with 8 GiB each (32 GiB) (Compute Engine
# documentation, "General-purpose machine family", E2 machine types). The
# workers are e2-standard; the one-machine cluster of the speed test is
# e2-highmem, because it also runs the driver and Hadoop's services (see
# SINGLE_NODE_MACHINE in scripts/run_spark_on_dataproc.sh). Both kinds are
# billed through the same two price-list entries, E2 CPU and E2 memory, so
# only the memory per CPU differs.
E2_MACHINE_NAME = re.compile(r"e2-(standard|highmem)-(\d+)")
E2_GIB_PER_VCPU = {"standard": 4, "highmem": 8}

# ------------------------------------------------------------------ price list

BILLING_API = "https://cloudbilling.googleapis.com/v1"
# The widest sign-in permission Google's own tools ask for; reading the price
# list needs no more than this.
CLOUD_PLATFORM_SCOPE = "https://www.googleapis.com/auth/cloud-platform"
# The most entries the price list returns per request (Cloud Billing Catalog
# API reference, services.skus.list, pageSize).
PRICE_LIST_PAGE_SIZE = 5000
REQUEST_TIMEOUT_SECONDS = 60
CURRENCY = "USD"
# A price in the list is whole units plus billionths of a unit ("nanos").
NANOS_PER_UNIT = 10**9
# "OnDemand" is the pay-as-you-go price, as opposed to spot or committed-use.
ON_DEMAND = "OnDemand"

# The name of the Google service in the price list that sells all four things
# a cluster is billed for. Dataproc's fee for a cluster of machines is listed
# under Compute Engine too: the service named "Dataproc" lists only Dataproc
# Serverless, a different product (checked in the price list, 24 Nov 2026).
COMPUTE_ENGINE = "Compute Engine"
# Dataproc's fee is one price for the whole world, listed under this "region".
GLOBAL_REGION = "global"

# The smallest unit the price list charges each kind of thing in: seconds for
# a CPU, byte-seconds for memory and disk.
PER_SECOND = "s"
PER_BYTE_SECOND = "By.s"

# How each price-list entry's description starts. The description goes on to
# name the area, e.g. "E2 Instance Core running in Americas", and the area
# names are Google's to choose, so the match is on the start of the text plus
# the region the entry is sold in.
E2_VCPU_DESCRIPTION = "E2 Instance Core running in"
E2_RAM_DESCRIPTION = "E2 Instance Ram running in"
# The price list also has "Licensing Fee for Google Cloud Dataproc on VM (CPU
# cost)", at the same $0.01 per CPU-hour on 24 Nov 2026. It does not start
# with this text, so the match stays at exactly one entry.
DATAPROC_FEE_DESCRIPTION = "Licensing Fee for Google Cloud Dataproc (CPU cost)"
# Boot disk type, as cluster.yaml names it, to the start of its description.
DISK_DESCRIPTIONS = {
    "pd-standard": "Storage PD Capacity",
    "pd-balanced": "Balanced PD Capacity",
    "pd-ssd": "SSD backed PD Capacity",
}

RESULT_FILE = "spark_scaling.csv"
PRICES_FILE = "spark_scaling_prices.csv"


# ================================================================== run time


def as_time(value: str | datetime) -> datetime:
    """Return a timestamp from job.yaml as a datetime.

    gcloud writes times as text such as "2026-11-24T15:10:00.123456Z". The
    YAML reader hands quoted times over as text and unquoted ones already as
    datetimes, so both are accepted.
    """
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


def wall_seconds(job: dict) -> float:
    """Return how long a finished job ran: the time it was DONE minus the time it started RUNNING.

    job.yaml keeps the job's present state under `status` and every earlier
    state under `statusHistory`, each with the time the job entered it. A
    finished job is DONE now and was RUNNING before.

    A job that did not finish, or that started running more than once (a
    restart), has no single honest run time, so both stop the script.
    """
    job_id = job["reference"]["jobId"]
    final = job["status"]
    if final["state"] != JOB_DONE:
        raise ValueError(f"Job {job_id} is {final['state']}, not {JOB_DONE}: it has no run time to report")

    starts = [step["stateStartTime"] for step in job["statusHistory"] if step["state"] == JOB_RUNNING]
    if len(starts) != 1:
        raise ValueError(f"Job {job_id} entered {JOB_RUNNING} {len(starts)} times, expected exactly once")
    return (as_time(final["stateStartTime"]) - as_time(starts[0])).total_seconds()


# ================================================================== cluster shape


@dataclass(frozen=True)
class MachineGroup:
    """Machines of one kind in a cluster: the master, or all the workers."""

    count: int
    machine_type: str  # e.g. "e2-standard-4"
    disk_gib: int
    disk_type: str  # e.g. "pd-standard"


@dataclass(frozen=True)
class ClusterShape:
    """What a cluster was made of, read from its cluster.yaml."""

    region: str
    master: MachineGroup
    # None for a one-machine cluster, where the master does all the work.
    workers: MachineGroup | None

    @property
    def groups(self) -> list[MachineGroup]:
        return [self.master] if self.workers is None else [self.master, self.workers]

    @property
    def task_group(self) -> MachineGroup:
        """The machines that run Spark tasks."""
        return self.master if self.workers is None else self.workers


def last_part(uri: str) -> str:
    """Return the text after the last "/": ".../machineTypes/e2-standard-4" -> "e2-standard-4".

    cluster.yaml gives machine types and zones sometimes as a full web
    address and sometimes as the bare name; this handles both.
    """
    return uri.rsplit("/", 1)[-1]


def machine_group(section: dict) -> MachineGroup:
    """Read one group of machines (masterConfig or workerConfig) from cluster.yaml."""
    disk = section["diskConfig"]
    return MachineGroup(
        count=section["numInstances"],
        machine_type=last_part(section["machineTypeUri"]),
        disk_gib=disk["bootDiskSizeGb"],
        disk_type=disk["bootDiskType"],
    )


def cluster_shape(cluster: dict, workers_requested: int) -> ClusterShape:
    """Read a cluster's region and machines, and check them against what the test asked for.

    A one-machine cluster has no workers, and the Dataproc API leaves out
    what is zero, so there the `workerConfig` section (or its `numInstances`)
    is simply absent. Reading "absent" as "no workers" is only safe because
    the count is then compared with the number the speed test asked for: a
    cluster.yaml that is broken in some other way does not match and stops
    the script.
    """
    name = cluster["clusterName"]
    config = cluster["config"]
    found_workers = config.get("workerConfig", {}).get("numInstances", 0)
    if found_workers != workers_requested:
        raise ValueError(f"Cluster {name} has {found_workers} workers, but the manifest says {workers_requested}")
    # Dataproc can add cheaper "secondary" workers. The speed test never asks
    # for them, and the cost below would be wrong if a cluster had some.
    if "numInstances" in config.get("secondaryWorkerConfig", {}):
        raise ValueError(f"Cluster {name} has secondary workers, which this script does not price")

    # A zone is a region plus a letter: "us-east1-b" is in region "us-east1".
    zone = last_part(config["gceClusterConfig"]["zoneUri"])
    return ClusterShape(
        region=zone.rsplit("-", 1)[0],
        master=machine_group(config["masterConfig"]),
        workers=machine_group(config["workerConfig"]) if found_workers else None,
    )


def e2_kind_and_vcpus(machine_type: str) -> tuple[str, int]:
    """Split an E2 machine name into its kind and CPU count: "e2-highmem-4" -> ("highmem", 4).

    Any other machine family stops the script, since its prices would need
    other price-list entries than the ones looked up here.
    """
    match = E2_MACHINE_NAME.fullmatch(machine_type)
    if match is None:
        raise ValueError(f"Machine type {machine_type!r} is not e2-standard-N or e2-highmem-N, "
                         "the only kinds this script can price")
    return match.group(1), int(match.group(2))


def vcpus_per_machine(machine_type: str) -> int:
    """Return the virtual CPUs of an E2 machine, from its name: "e2-standard-4" -> 4."""
    return e2_kind_and_vcpus(machine_type)[1]


def memory_gib_per_machine(machine_type: str) -> int:
    """Return the memory of an E2 machine in GiB: "e2-standard-4" -> 16, "e2-highmem-4" -> 32."""
    kind, vcpus = e2_kind_and_vcpus(machine_type)
    return vcpus * E2_GIB_PER_VCPU[kind]


def total_vcpus(groups: list[MachineGroup]) -> int:
    return sum(group.count * vcpus_per_machine(group.machine_type) for group in groups)


# ================================================================== prices


@dataclass(frozen=True)
class SkuSearch:
    """What to look for in Google's price list for one thing we pay for.

    Google calls a price-list entry a SKU (stock-keeping unit).
    """

    item: str  # our own name for it, e.g. "e2_vcpu"
    service: str  # Google's name of the service that sells it
    description_start: str
    region: str
    base_unit: str  # the unit we expect it to be charged in

    def __str__(self) -> str:
        return (f"{self.item}: a {self.service} SKU whose description starts with {self.description_start!r}, "
                f"sold in region {self.region!r}, usage type {ON_DEMAND!r}")


@dataclass(frozen=True)
class Price:
    """One price-list entry we use, with everything needed to check it later."""

    item: str
    service: str
    sku_id: str
    description: str
    region: str
    usage_unit: str  # the unit Google quotes the price in, e.g. "h" or "GiBy.mo"
    usd_per_usage_unit: float
    base_unit: str  # the unit we calculate in, e.g. "s" or "By.s"
    usd_per_base_unit: float
    effective_time: str  # since when Google has charged this price


def sku_searches(region: str, disk_type: str) -> list[SkuSearch]:
    """Return the four things a cluster is billed for, as price-list searches."""
    if disk_type not in DISK_DESCRIPTIONS:
        raise ValueError(f"No price-list description known for disk type {disk_type!r}; "
                         f"known: {sorted(DISK_DESCRIPTIONS)}")
    return [
        SkuSearch("e2_vcpu", COMPUTE_ENGINE, E2_VCPU_DESCRIPTION, region, PER_SECOND),
        SkuSearch("e2_ram", COMPUTE_ENGINE, E2_RAM_DESCRIPTION, region, PER_BYTE_SECOND),
        SkuSearch("boot_disk", COMPUTE_ENGINE, DISK_DESCRIPTIONS[disk_type], region, PER_BYTE_SECOND),
        SkuSearch("dataproc_fee", COMPUTE_ENGINE, DATAPROC_FEE_DESCRIPTION, GLOBAL_REGION, PER_SECOND),
    ]


def find_sku(skus: list[dict], search: SkuSearch) -> dict:
    """Return the one price-list entry that fits the search, or stop.

    Matching on the START of the description matters: "Spot Preemptible E2
    Instance Core running in Americas" is a different, cheaper price that
    merely contains the text we look for.

    Zero matches means Google reworded the entry; several mean the search is
    too loose. Either way a guess could price the test wrongly, so the error
    names what was searched and what was found, for a person to decide.
    """
    matches = [
        sku for sku in skus
        if sku["description"].startswith(search.description_start)
        and search.region in sku["serviceRegions"]
        and sku["category"]["usageType"] == ON_DEMAND
    ]
    if len(matches) != 1:
        found = [f"{sku['skuId']} {sku['description']!r}" for sku in matches]
        raise LookupError(f"Expected exactly one price-list entry for {search}; found {len(matches)}: {found}")
    return matches[0]


def usd_of(unit_price: dict, label: str) -> float:
    """Return a price-list amount in US dollars: whole dollars plus billionths ("nanos")."""
    if unit_price["currencyCode"] != CURRENCY:
        raise ValueError(f"{label} is priced in {unit_price['currencyCode']}, expected {CURRENCY}")
    return int(unit_price["units"]) + unit_price["nanos"] / NANOS_PER_UNIT


def paid_rate(tiers: list[dict], label: str) -> float:
    """Return the one price a SKU charges once any free allowance is used up.

    A SKU can charge different prices at different amounts of use, in
    "tiers". Two shapes are understood:

    - one tier: that is the price;
    - a first tier of $0 followed by one paid tier: the first is Google's
      free allowance (for standard disk, the first 30 GiB-months, measured
      on 24 Nov 2026), and the second is the price.

    The free allowance is shared by everything on the billing account in a
    month, so no part of it belongs to one run. The cost of a run therefore
    uses the paid rate throughout: what one more GiB costs once the
    allowance is spent (the marginal price). This can only overstate a
    run's cost, never understate it.

    Any other shape (several paid tiers, a free tier that is not first)
    stops the script, because it would need a decision on which price fits.
    """
    rates = [usd_of(tier["unitPrice"], label) for tier in tiers]
    has_free_first_tier = len(rates) > 1 and rates[0] == 0
    paid = rates[1:] if has_free_first_tier else rates
    if len(paid) != 1 or paid[0] == 0:
        raise ValueError(f"{label} has price tiers {rates} (US$ per usage unit); expected one price, "
                         "or a free first tier followed by one price")
    return paid[0]


def price_of(sku: dict, search: SkuSearch) -> Price:
    """Read the price out of a price-list entry.

    The entry quotes a price per "usage unit" (say, per hour) and says how
    many "base units" (say, seconds) one usage unit is. Dividing gives the
    price per base unit, which is what the cost sum needs. Using Google's
    own conversion number avoids assuming how long a billing month is.

    Stops if the entry has several price periods, another currency, an
    unexpected unit or price tiers `paid_rate` cannot read, since each would
    need a decision.
    """
    label = f"SKU {sku['skuId']} ({sku['description']!r})"
    if len(sku["pricingInfo"]) != 1:
        raise ValueError(f"{label} has {len(sku['pricingInfo'])} pricing periods, expected 1")
    pricing = sku["pricingInfo"][0]
    expression = pricing["pricingExpression"]
    if expression["baseUnit"] != search.base_unit:
        raise ValueError(f"{label} is charged per {expression['baseUnit']!r}, expected {search.base_unit!r}")
    usd_per_usage_unit = paid_rate(expression["tieredRates"], label)
    return Price(
        item=search.item,
        service=search.service,
        sku_id=sku["skuId"],
        description=sku["description"],
        region=search.region,
        usage_unit=expression["usageUnit"],
        usd_per_usage_unit=usd_per_usage_unit,
        base_unit=expression["baseUnit"],
        usd_per_base_unit=usd_per_usage_unit / expression["baseUnitConversionFactor"],
        effective_time=pricing["effectiveTime"],
    )


def cluster_usd_per_second(shape: ClusterShape, prices: dict[str, Price]) -> float:
    """Return what a cluster costs for each second it is up.

    For every machine: its CPUs (Compute Engine's price plus Dataproc's fee
    per CPU), its memory and its boot disk. `prices` is keyed by SkuSearch.item.
    """
    usd_per_vcpu_second = prices["e2_vcpu"].usd_per_base_unit + prices["dataproc_fee"].usd_per_base_unit
    total = 0.0
    for group in shape.groups:
        vcpus = vcpus_per_machine(group.machine_type)
        ram_bytes = memory_gib_per_machine(group.machine_type) * BYTES_PER_GIB
        disk_bytes = group.disk_gib * BYTES_PER_GIB
        usd_per_machine_second = (
            vcpus * usd_per_vcpu_second
            + ram_bytes * prices["e2_ram"].usd_per_base_unit
            + disk_bytes * prices["boot_disk"].usd_per_base_unit
        )
        total += group.count * usd_per_machine_second
    return total


# ---- talking to the price list (network; not covered by the unit tests)


def billing_session() -> AuthorizedSession:
    """Return a web session signed in as you, for the Cloud Billing Catalog API.

    It uses Application Default Credentials: the sign-in that
    `gcloud auth application-default login` saves on this laptop, the same
    one gcsfs uses to reach the bucket. No key is stored in the project.
    """
    credentials, _ = google.auth.default(scopes=[CLOUD_PLATFORM_SCOPE])
    return AuthorizedSession(credentials)


def fetch_all(session: AuthorizedSession, url: str, items_key: str, extra_params: dict[str, str]) -> list[dict]:
    """Download a whole list from the Billing API, which hands it out a page at a time.

    Each answer carries a `nextPageToken` to send back for the next page; an
    empty or absent token means that was the last page (the API's own rule).

    `extra_params` are the request settings only this list accepts. The API
    refuses a setting it does not know: the list of SKUs takes a currency,
    the list of services does not (measured on 24 Nov 2026).
    """
    items: list[dict] = []
    page_token = ""
    with tqdm(desc=f"Price list: {url.removeprefix(BILLING_API)}", unit=" pages") as pages:
        while True:
            response = session.get(
                url,
                params={"pageSize": PRICE_LIST_PAGE_SIZE, "pageToken": page_token, **extra_params},
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            if not response.ok:
                # Google's answer says what to do, e.g. turn on the Cloud
                # Billing API for the project, so it is shown in full.
                raise RuntimeError(f"GET {url} failed with status {response.status_code}: {response.text}")
            body = response.json()
            # A page with no entries leaves the key out; that is the API
            # saying "empty list", not a missing value.
            items += body.get(items_key, [])
            pages.update()
            page_token = body.get("nextPageToken", "")
            if not page_token:
                return items


def service_ids(session: AuthorizedSession, names: set[str]) -> dict[str, str]:
    """Look up the price-list id of each named Google service, e.g. "Compute Engine"."""
    services = fetch_all(session, f"{BILLING_API}/services", "services", extra_params={})
    ids = {}
    for name in sorted(names):
        matches = [service["name"] for service in services if service["displayName"] == name]
        if len(matches) != 1:
            raise LookupError(f"Expected exactly one Google service named {name!r} in the price list; found {matches}")
        ids[name] = matches[0]  # of the form "services/6F81-5844-456A"
    return ids


def fetch_prices(searches: list[SkuSearch]) -> list[Price]:
    """Fetch today's price for each search from Google's price list."""
    session = billing_session()
    ids = service_ids(session, {search.service for search in searches})
    skus_of = {
        name: fetch_all(session, f"{BILLING_API}/{service_id}/skus", "skus", extra_params={"currencyCode": CURRENCY})
        for name, service_id in ids.items()
    }
    return [price_of(find_sku(skus_of[search.service], search), search) for search in searches]


# ================================================================== the table


def read_yaml(path: str) -> dict:
    with open_file(path) as f:
        return yaml.safe_load(f)


def read_manifest(cfg: Config) -> pd.DataFrame:
    """Read the list of finished runs and check it is one coherent test."""
    path = data_path(cfg, "logs", "speed-test", "manifest.csv")
    with open_file(path) as f:
        manifest = pd.read_csv(f)
    if list(manifest.columns) != MANIFEST_COLUMNS:
        raise ValueError(f"{path} has columns {list(manifest.columns)}, expected {MANIFEST_COLUMNS}")
    if manifest.empty:
        raise ValueError(f"{path} lists no finished run: run scripts/run_spark_speed_test.sh first")
    if manifest.duplicated(["workers_requested", "run"]).any() or manifest["cluster"].duplicated().any():
        raise ValueError(f"{path} lists a run or a cluster twice")
    if manifest["year"].nunique() != 1:
        raise ValueError(f"{path} mixes input years {sorted(manifest['year'].unique())}; the runs are not comparable")
    return manifest


def read_runs(cfg: Config, manifest: pd.DataFrame) -> pd.DataFrame:
    """Return one row per run with its run time and its cluster's shape, from the run records."""
    rows = []
    for entry in tqdm(manifest.itertuples(index=False), total=len(manifest), desc="Reading run records"):
        job = read_yaml(data_path(cfg, "logs", entry.cluster, "job.yaml"))
        cluster = read_yaml(data_path(cfg, "logs", entry.cluster, "cluster.yaml"))
        rows.append({
            "workers_requested": entry.workers_requested,
            "run": entry.run,
            "cluster": entry.cluster,
            "wall_seconds": wall_seconds(job),
            "shape": cluster_shape(cluster, entry.workers_requested),
        })
    return pd.DataFrame(rows)


def input_bytes(cfg: Config, year: int) -> int:
    """Return the total size of the year's filing files, the job's input.

    One listing of the folder gives every file's size; no file is opened.
    The pattern is the very one the Spark job reads (`shard_path`), so the
    two cannot drift apart.
    """
    pattern = shard_path(cfg, str(year), ANY)
    fs, fs_pattern = fsspec.core.url_to_fs(pattern)
    # detail=True returns, for each matching file, a record with its size.
    files = fs.glob(fs_pattern, detail=True)
    if not files:
        raise FileNotFoundError(f"No input files match {pattern}")
    return sum(info["size"] for info in files.values())


def speedups(runs: pd.DataFrame) -> pd.Series:
    """Return each run's speed-up: the one-machine runs' average time divided by the run's time.

    The average of the one-machine runs is the yardstick, rather than one of
    them, so the answer does not depend on which of the two happened to be
    the slower.
    """
    one_machine = runs.loc[runs["workers"] == ONE_MACHINE_WORKERS, "wall_seconds"]
    if one_machine.empty:
        raise ValueError("No one-machine run in the manifest, so there is nothing to measure speed-up against")
    return one_machine.mean() / runs["wall_seconds"]


def scaling_table(runs: pd.DataFrame, n_input_bytes: int, prices: dict[str, Price]) -> pd.DataFrame:
    """Build the results table from the runs, the input size and the prices.

    `runs` has the columns workers_requested, run, cluster, wall_seconds and
    shape (a ClusterShape).
    """
    shapes = runs["shape"]
    table = runs[["run", "cluster", "wall_seconds"]].copy()
    table.insert(0, "workers", runs["workers_requested"].replace(ONE_MACHINE_REQUEST, ONE_MACHINE_WORKERS))
    table["input_gb"] = n_input_bytes / BYTES_PER_GB
    table["gb_per_minute"] = table["input_gb"] / (table["wall_seconds"] / SECONDS_PER_MINUTE)
    table["speedup"] = speedups(table)
    table["vcpus"] = shapes.map(lambda shape: total_vcpus(shape.groups))
    table["task_vcpus"] = shapes.map(lambda shape: total_vcpus([shape.task_group]))
    usd_per_second = shapes.map(lambda shape: cluster_usd_per_second(shape, prices))
    table["cluster_usd_per_hour"] = usd_per_second * SECONDS_PER_HOUR
    table["cost_usd"] = usd_per_second * table["wall_seconds"]
    table["cost_per_gb"] = table["cost_usd"] / table["input_gb"]
    table["master_machine"] = shapes.map(lambda shape: shape.master.machine_type)
    # Empty for a one-machine cluster, which has no worker machines.
    table["worker_machine"] = shapes.map(lambda shape: shape.workers.machine_type if shape.workers else None)
    return table.sort_values(["workers", "run"], ignore_index=True)


def the_only(values: pd.Series, what: str) -> str:
    """Return the single value every run shares, or stop: one price list can serve only one."""
    distinct = sorted(set(values))
    if len(distinct) != 1:
        raise ValueError(f"The runs differ in {what}: {distinct}; they cannot be priced from one price list")
    return distinct[0]


def main() -> None:
    cfg = load_config()
    manifest = read_manifest(cfg)
    runs = read_runs(cfg, manifest)
    n_input_bytes = input_bytes(cfg, int(manifest["year"].iloc[0]))

    region = the_only(runs["shape"].map(lambda shape: shape.region), "region")
    disk_type = the_only(
        pd.Series([group.disk_type for shape in runs["shape"] for group in shape.groups]), "boot disk type")
    prices = fetch_prices(sku_searches(region, disk_type))
    table = scaling_table(runs, n_input_bytes, {price.item: price for price in prices})

    # The results folder comes from the config, so the trial run writes to
    # results/trial/ and can never overwrite the cloud run's results/.
    results = results_path(cfg)
    results.mkdir(parents=True, exist_ok=True)
    table.to_csv(results / RESULT_FILE, index=False)
    fetched_on = datetime.now(UTC).date().isoformat()
    pd.DataFrame([vars(price) for price in prices]).assign(fetched_on=fetched_on).to_csv(
        results / PRICES_FILE, index=False)

    print(f"{len(table)} runs written to {results / RESULT_FILE}; prices of {fetched_on} in {results / PRICES_FILE}")
    print(table.drop(columns="cluster").round(3).to_string(index=False))


if __name__ == "__main__":
    main()
