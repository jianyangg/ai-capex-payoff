"""The state file of the Batch API labelling: which units are in which batch (Step 16).

Two scripts label units. label_units.py labels "live" (it waits for each
reply), and label_units_batch.py sends units to OpenAI's Batch API, which
answers hours later. The batch script records every batch it starts in a
small JSON file, the state file: <data_root>/derived/labels/<source>_batches.json.

Both scripts need to read that file:

- label_units_batch.py, to know which batches to collect and which units
  are already on their way;
- label_units.py, so that a live run leaves out the units that are inside
  a batch still running. Those units are already paid for, and their labels
  arrive when the batch is collected. Labelling them live as well would pay
  for them twice.

Why this is a module of its own: label_units_batch.py imports label_units.py
(the request, the checks and the saving code). If label_units.py imported
label_units_batch.py back, each would need the other to be loaded first (a
"circular import"), and Python would fail on whichever is run. So the pieces
both need live here, and this module imports neither of them.
"""

import json
from dataclasses import asdict, dataclass

from src.common.config import Config
from src.common.paths import data_path, list_files, open_file, write_text
from src.llm.build_units import SOURCE_SEC

# The only sources whose units may go through the Batch API: public text.
# The Batch API is a hosted service, so WRDS text (source `call`) can never
# be added here. It follows that only these sources ever have a state file.
BATCH_SOURCES = {SOURCE_SEC}


@dataclass
class BatchRecord:
    """What the state file keeps about one batch."""

    batch_id: str
    input_file_id: str
    # The units whose requests are in this batch. While the batch is still
    # running, `submit` and the live path leave these out, so no unit is
    # sent (and paid for) twice.
    unit_ids: list[str]
    submitted_at: str
    # Our estimate of the tokens this batch holds in OpenAI's queue while it
    # runs (the sum of estimated_request_tokens over its requests). None for
    # a batch started before 24 Nov 2026, when this was not yet recorded;
    # label_units_batch.tokens_enqueued says how such a batch is counted.
    estimated_tokens: int | None
    # None until `collect` has finished with this batch, then what became of
    # it: its final status, its times and how many replies it gave.
    outcome: dict | None


@dataclass
class BatchState:
    """The whole state file: every batch ever submitted for one source.

    All batches of one file use one prompt version and one model, the same
    rule as for the labels folder (label_units.units_still_to_label).
    """

    prompt_version: str
    model: str
    batches: list[BatchRecord]


def state_path(cfg: Config, source: str) -> str:
    """The state file sits beside the source's labels folder, under data_root, not in the repo."""
    return data_path(cfg, "derived", "labels", f"{source}_batches.json")


def read_state(path: str) -> BatchState | None:
    """Read the state file; None if no batch was ever submitted."""
    if not list_files(path):
        return None
    with open_file(path, "r") as f:
        raw = json.load(f)
    # A record written before estimated_tokens existed has no such key. It
    # is read as None ("not recorded"), never as a made-up number; a record
    # that has the key keeps its own value (the later entry of a dict wins).
    records = [BatchRecord(**{"estimated_tokens": None, **record}) for record in raw["batches"]]
    return BatchState(**{**raw, "batches": records})


def write_state(state: BatchState, path: str) -> None:
    write_text(json.dumps(asdict(state), indent=1), path)


def unit_ids_still_in_a_batch(state: BatchState) -> set[str]:
    """Return the units whose batch `collect` has not finished with yet."""
    return {unit_id for record in state.batches if record.outcome is None for unit_id in record.unit_ids}
