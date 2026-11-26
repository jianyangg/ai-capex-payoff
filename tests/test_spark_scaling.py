"""Checks the speed test's arithmetic on made-up run records and a made-up price list. No network."""

import pandas as pd
import pytest

from src.analysis.spark_scaling import (
    BYTES_PER_GB,
    BYTES_PER_GIB,
    E2_GIB_PER_VCPU,
    ON_DEMAND,
    PER_BYTE_SECOND,
    PER_SECOND,
    SECONDS_PER_HOUR,
    ClusterShape,
    MachineGroup,
    Price,
    SkuSearch,
    cluster_shape,
    cluster_usd_per_second,
    find_sku,
    memory_gib_per_machine,
    price_of,
    scaling_table,
    sku_searches,
    speedups,
    vcpus_per_machine,
    wall_seconds,
)

REGION = "us-east1"
VCPU_SEARCH = SkuSearch("e2_vcpu", "Compute Engine", "E2 Instance Core running in", REGION, PER_SECOND)


# ------------------------------------------------------------------ run time


def job_record(state: str, running_starts: list[str], end: str) -> dict:
    """Return a made-up job.yaml: PENDING, then RUNNING at each given time, then `state` at `end`."""
    history = [{"state": "PENDING", "stateStartTime": "2026-11-24T15:00:00.000000Z"}]
    history += [{"state": "RUNNING", "stateStartTime": start} for start in running_starts]
    return {
        "reference": {"jobId": "made-up-job"},
        "status": {"state": state, "stateStartTime": end},
        "statusHistory": history,
    }


def test_wall_seconds_is_done_time_minus_running_time() -> None:
    # Running from 15:00:30.5 to 15:10:31.0 is 10 minutes and half a second.
    job = job_record("DONE", ["2026-11-24T15:00:30.500000Z"], "2026-11-24T15:10:31.000000Z")
    assert wall_seconds(job) == pytest.approx(600.5)


def test_a_job_that_did_not_finish_has_no_run_time() -> None:
    job = job_record("ERROR", ["2026-11-24T15:00:30.500000Z"], "2026-11-24T15:10:31.000000Z")
    with pytest.raises(ValueError, match="ERROR, not DONE"):
        wall_seconds(job)


def test_a_restarted_job_has_no_single_run_time() -> None:
    job = job_record("DONE", ["2026-11-24T15:00:30Z", "2026-11-24T15:05:00Z"], "2026-11-24T15:10:31Z")
    with pytest.raises(ValueError, match="2 times"):
        wall_seconds(job)


# ------------------------------------------------------------------ cluster shape


def machines(count: int, machine_type: str, disk_gib: int) -> dict:
    """Return one made-up masterConfig or workerConfig section of cluster.yaml."""
    return {
        "numInstances": count,
        "machineTypeUri": f"https://www.googleapis.com/compute/v1/projects/p/zones/us-east1-b/machineTypes/{machine_type}",
        "diskConfig": {"bootDiskSizeGb": disk_gib, "bootDiskType": "pd-standard"},
    }


def cluster_record(n_workers: int) -> dict:
    config = {
        "gceClusterConfig": {"zoneUri": "https://www.googleapis.com/compute/v1/projects/p/zones/us-east1-b"},
        "masterConfig": machines(1, "e2-standard-4", 100),
    }
    if n_workers:
        config["workerConfig"] = machines(n_workers, "e2-standard-2", 50)
    return {"clusterName": "made-up-cluster", "config": config}


def test_cluster_shape_reads_region_and_machines() -> None:
    shape = cluster_shape(cluster_record(8), workers_requested=8)
    assert shape.region == REGION
    assert shape.master == MachineGroup(1, "e2-standard-4", 100, "pd-standard")
    assert shape.workers == MachineGroup(8, "e2-standard-2", 50, "pd-standard")
    assert shape.task_group == shape.workers


def test_one_machine_cluster_has_no_workers_and_the_master_runs_the_tasks() -> None:
    shape = cluster_shape(cluster_record(0), workers_requested=0)
    assert shape.workers is None
    assert shape.groups == [shape.master] and shape.task_group == shape.master


def test_cluster_that_differs_from_the_manifest_is_refused() -> None:
    with pytest.raises(ValueError, match="has 4 workers, but the manifest says 8"):
        cluster_shape(cluster_record(4), workers_requested=8)


def test_vcpus_come_from_the_machine_name() -> None:
    assert vcpus_per_machine("e2-standard-4") == 4
    with pytest.raises(ValueError, match="n2-highmem-8"):
        vcpus_per_machine("n2-highmem-8")


def test_memory_comes_from_the_machine_kind() -> None:
    # The one-machine cluster is e2-highmem-4: the same 4 CPUs, twice the memory.
    assert memory_gib_per_machine("e2-standard-4") == 16
    assert memory_gib_per_machine("e2-highmem-4") == 32
    assert vcpus_per_machine("e2-highmem-4") == 4


def test_highmem_machine_is_billed_for_its_larger_memory() -> None:
    # 4 CPUs x (10 + 1) + 32 GiB x 2 + 100 GiB disk x 0.5 = 158.
    highmem = ClusterShape(REGION, MachineGroup(1, "e2-highmem-4", 100, "pd-standard"), None)
    assert cluster_usd_per_second(highmem, PRICES) == pytest.approx(158)


# ------------------------------------------------------------------ prices


def sku(sku_id: str, description: str, regions: list[str], usage_type: str = ON_DEMAND, *,
        usage_unit: str = "h", base_unit: str = PER_SECOND, factor: float = SECONDS_PER_HOUR,
        units: str = "0", nanos: int = 36_000_000, currency: str = "USD") -> dict:
    """Return one made-up price-list entry, shaped like the Billing Catalog API's."""
    return {
        "skuId": sku_id,
        "description": description,
        "category": {"usageType": usage_type},
        "serviceRegions": regions,
        "pricingInfo": [{
            "effectiveTime": "2026-11-01T00:00:00Z",
            "pricingExpression": {
                "usageUnit": usage_unit,
                "baseUnit": base_unit,
                "baseUnitConversionFactor": factor,
                "tieredRates": [{"startUsageAmount": 0,
                                 "unitPrice": {"currencyCode": currency, "units": units, "nanos": nanos}}],
            },
        }],
    }


# One entry that fits VCPU_SEARCH, and four near misses, each wrong in one way.
THE_MATCH = sku("AAAA", "E2 Instance Core running in Americas", ["us-central1", REGION])
NEAR_MISSES = [
    sku("BBBB", "Spot Preemptible E2 Instance Core running in Americas", [REGION]),  # text not at the start
    sku("CCCC", "E2 Instance Core running in Americas", [REGION], "Preemptible"),  # not pay-as-you-go
    sku("DDDD", "E2 Instance Core running in Tokyo", ["asia-northeast1"]),  # another region
    sku("EEEE", "E2 Instance Ram running in Americas", [REGION]),  # memory, not CPU
]


def test_find_sku_picks_the_one_entry_that_fits() -> None:
    assert find_sku([*NEAR_MISSES, THE_MATCH], VCPU_SEARCH)["skuId"] == "AAAA"


def test_find_sku_stops_when_nothing_fits_and_names_the_search() -> None:
    with pytest.raises(LookupError, match="E2 Instance Core running in.*us-east1.*found 0"):
        find_sku(NEAR_MISSES, VCPU_SEARCH)


def test_find_sku_stops_when_two_entries_fit_and_names_them() -> None:
    twin = sku("FFFF", "E2 Instance Core running in Virginia", [REGION])
    with pytest.raises(LookupError, match="found 2.*AAAA.*FFFF"):
        find_sku([THE_MATCH, twin], VCPU_SEARCH)


def test_price_of_converts_to_the_base_unit() -> None:
    # $0.036 an hour is $0.00001 a second.
    price = price_of(THE_MATCH, VCPU_SEARCH)
    assert price.sku_id == "AAAA" and price.usage_unit == "h"
    assert price.usd_per_usage_unit == pytest.approx(0.036)
    assert price.usd_per_base_unit == pytest.approx(0.00001)


def test_price_of_adds_whole_dollars_and_nanos() -> None:
    assert price_of(sku("GGGG", "E2 Instance Core running in X", [REGION], units="2", nanos=500_000_000),
                    VCPU_SEARCH).usd_per_usage_unit == pytest.approx(2.5)


def test_price_of_refuses_an_unexpected_unit_currency_or_tiers() -> None:
    with pytest.raises(ValueError, match="charged per 'By.s'"):
        price_of(sku("HHHH", "E2 Instance Core running in X", [REGION], base_unit=PER_BYTE_SECOND), VCPU_SEARCH)
    with pytest.raises(ValueError, match="priced in EUR"):
        price_of(sku("IIII", "E2 Instance Core running in X", [REGION], currency="EUR"), VCPU_SEARCH)


def tier(start: float, nanos: int) -> dict:
    """Return one made-up price tier: from `start` units of use, the price is `nanos` billionths of a dollar."""
    return {"startUsageAmount": start, "unitPrice": {"currencyCode": "USD", "units": "0", "nanos": nanos}}


def with_tiers(*tiers: dict) -> dict:
    """Return a made-up price-list entry with the given price tiers."""
    entry = sku("JJJJ", "E2 Instance Core running in X", [REGION])
    entry["pricingInfo"][0]["pricingExpression"]["tieredRates"] = list(tiers)
    return entry


def test_price_of_uses_the_paid_rate_after_a_free_first_tier() -> None:
    # The shape of Google's standard-disk price: the first 30 units free, then $0.04.
    free_then_paid = with_tiers(tier(0, 0), tier(30, 40_000_000))
    assert price_of(free_then_paid, VCPU_SEARCH).usd_per_usage_unit == pytest.approx(0.04)


def test_price_of_refuses_tiers_of_any_other_shape() -> None:
    two_paid = with_tiers(tier(0, 40_000_000), tier(30, 30_000_000))
    free_then_two_paid = with_tiers(tier(0, 0), tier(30, 40_000_000), tier(100, 30_000_000))
    only_free = with_tiers(tier(0, 0))
    for entry in [two_paid, free_then_two_paid, only_free]:
        with pytest.raises(ValueError, match="has price tiers"):
            price_of(entry, VCPU_SEARCH)


def test_sku_searches_cover_the_four_billed_things_and_refuse_an_unknown_disk() -> None:
    searches = sku_searches(REGION, "pd-standard")
    assert [search.item for search in searches] == ["e2_vcpu", "e2_ram", "boot_disk", "dataproc_fee"]
    assert searches[-1].region == "global"  # Dataproc's fee is one price worldwide
    with pytest.raises(ValueError, match="pd-extreme"):
        sku_searches(REGION, "pd-extreme")


# ------------------------------------------------------------------ cost and the table


def made_up_price(item: str, usd_per_base_unit: float) -> Price:
    return Price(item=item, service="", sku_id="", description="", region=REGION, usage_unit="",
                 usd_per_usage_unit=0.0, base_unit="", usd_per_base_unit=usd_per_base_unit, effective_time="")


# Round made-up prices, chosen so the sums below can be done by hand: per
# second, a CPU costs 10 (plus Dataproc's fee of 1), a GiB of memory 2 and a
# GiB of disk 0.5.
PRICES = {
    "e2_vcpu": made_up_price("e2_vcpu", 10.0),
    "dataproc_fee": made_up_price("dataproc_fee", 1.0),
    "e2_ram": made_up_price("e2_ram", 2.0 / BYTES_PER_GIB),
    "boot_disk": made_up_price("boot_disk", 0.5 / BYTES_PER_GIB),
}
MASTER = MachineGroup(1, "e2-standard-4", 100, "pd-standard")
ONE_MACHINE = ClusterShape(REGION, MASTER, None)
TWO_WORKERS = ClusterShape(REGION, MASTER, MachineGroup(2, "e2-standard-2", 50, "pd-standard"))
# Master: 4 CPUs x (10 + 1) + 16 GiB memory x 2 + 100 GiB disk x 0.5 = 126.
MASTER_USD_PER_SECOND = 4 * 11 + 4 * E2_GIB_PER_VCPU["standard"] * 2 + 100 * 0.5
# One worker: 2 CPUs x 11 + 8 GiB x 2 + 50 GiB x 0.5 = 63.
WORKER_USD_PER_SECOND = 2 * 11 + 2 * E2_GIB_PER_VCPU["standard"] * 2 + 50 * 0.5


def test_cluster_cost_adds_cpu_fee_memory_and_disk_of_every_machine() -> None:
    assert MASTER_USD_PER_SECOND == 126 and WORKER_USD_PER_SECOND == 63
    assert cluster_usd_per_second(ONE_MACHINE, PRICES) == pytest.approx(126)
    assert cluster_usd_per_second(TWO_WORKERS, PRICES) == pytest.approx(126 + 2 * 63)


def test_speedup_is_measured_against_the_average_one_machine_run() -> None:
    runs = pd.DataFrame({"workers": [1, 1, 2, 8], "wall_seconds": [900.0, 1100.0, 500.0, 250.0]})
    # The one-machine runs average 1,000 seconds.
    assert speedups(runs).tolist() == pytest.approx([1000 / 900, 1000 / 1100, 2.0, 4.0])


def test_speedup_needs_a_one_machine_run() -> None:
    with pytest.raises(ValueError, match="No one-machine run"):
        speedups(pd.DataFrame({"workers": [2, 4], "wall_seconds": [500.0, 300.0]}))


def test_scaling_table_puts_the_pieces_together() -> None:
    runs = pd.DataFrame({
        "workers_requested": [2, 0],
        "run": [1, 1],
        "cluster": ["two-workers", "one-machine"],
        "wall_seconds": [300.0, 600.0],
        "shape": [TWO_WORKERS, ONE_MACHINE],
    })
    table = scaling_table(runs, n_input_bytes=12 * BYTES_PER_GB, prices=PRICES)

    # Sorted by workers, and the one-machine cluster counts as 1, never 0.
    assert table["workers"].tolist() == [1, 2]
    assert table["cluster"].tolist() == ["one-machine", "two-workers"]
    assert table["input_gb"].tolist() == [12.0, 12.0]
    # 12 GB in 10 minutes and in 5 minutes.
    assert table["gb_per_minute"].tolist() == pytest.approx([1.2, 2.4])
    assert table["speedup"].tolist() == pytest.approx([1.0, 2.0])
    # All CPUs: 4, and 4 + 2 x 2. CPUs that run tasks: the master's 4, and the workers' 2 x 2.
    assert table["vcpus"].tolist() == [4, 8]
    assert table["task_vcpus"].tolist() == [4, 4]
    assert table["cost_usd"].tolist() == pytest.approx([126 * 600, 252 * 300])
    assert table["cost_per_gb"].tolist() == pytest.approx([126 * 600 / 12, 252 * 300 / 12])
    assert table["cluster_usd_per_hour"].tolist() == pytest.approx([126 * SECONDS_PER_HOUR, 252 * SECONDS_PER_HOUR])
