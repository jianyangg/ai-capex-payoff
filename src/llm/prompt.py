"""Build what the LLM is sent for every unit: the instructions and the reply format (Step 16).

Three things come out of this file, bundled in one `Prompt` object:

- the system prompt: the labelling guide's own "Stages", "Use type" and
  "Rules" sections, a few worked examples, and an instruction to answer in
  JSON only;
- the JSON schema: the exact shape a reply must have. The server uses it to
  restrict what the model can write ("structured output"), so the model
  cannot pick a stage that does not exist;
- the prompt version: a short fingerprint of the two above. It is saved with
  every label, so we can always tell which wording produced which label.

Why the guide is read from its file at run time, not pasted in here: the
guide is the one standard for the human labellers and the model. A pasted
copy would go stale the first time someone edits the guide, and the model
would then be judged by rules it was never shown. Reading the file makes
that impossible, and an edit to the guide changes the prompt version too.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from src.common.config import PROJECT_ROOT
from src.llm.labels import STAGES, USE_TYPES

GUIDE_PATH = PROJECT_ROOT / "labeling" / "labeling_guide.md"
DEV_SET_PATH = PROJECT_ROOT / "labeling" / "dev_set.csv"

# The guide sections the model must follow, in the order they appear in the guide.
# "Hard cases and the decision taken" holds the team's rulings on the cases the
# rules alone leave open (selling AI chips, a bare "we use AI", a named AI model
# the firm sells, ...). Without it the model guessed those cases, and on the
# development set both models labelled such `talks` units `using`.
GUIDE_SECTIONS = ["Stages", "Use type", "Rules", "Hard cases and the decision taken"]

# The development-set units shown to the model as worked examples, with the
# labels a person gave them. Between them they show every stage the model
# finds hard to tell apart, and the traps both models fell into on the
# development set. The last three were added after the first runs: without
# them Qwen3-8B labelled 8 of 47 scored `talks` units `using`, and with them
# none (prompt e994d6bc). A small model copies an example more reliably than
# it applies a written ruling, so the examples carry the hard cases' decisions.
WORKED_EXAMPLE_IDS = [
    "023843_2024Q2_sec_0",  # talks: AI named only as a risk
    "007549_2023Q3_sec_0",  # talks, the trap: the AI belongs to a part-owned company (rule 4)
    "178976_2025Q3_sec_4",  # testing, product: the firm pilots AI-enabled products
    "035005_2023Q4_sec_3",  # using, product: a named AI product has been introduced
    "034101_2025Q2_sec_4",  # using, internal: a risk factor that names what the AI is for
    "035620_2024Q4_sec_3",  # talks: AI "into our products" with no named tool (rule 8)
    "012141_2024Q1_sec_7",  # talks: building AI infrastructure that others use (rule 4)
    "160329_2024Q1_sec_3",  # using, product: a named AI service sold to customers (hard case 10)
]

# The reply's fields, in the order the model writes them. Evidence comes
# first on purpose: a language model writes left to right, so this makes it
# find and quote the sentence before it commits to a stage, instead of
# picking a stage and then looking for a quote to justify it.
LABEL_FIELDS = ["evidence", "stage", "use_type"]

# Longest evidence the model may write, in characters. Evidence is one
# sentence; the longest one in the development set has 891 characters.
# Without a limit, a model that starts copying the whole unit would not stop.
# The schema carries it as maxLength, and label_units.check_label checks it
# again, since not every server enforces maxLength.
EVIDENCE_MAX_CHARS = 1000

# How many characters of the fingerprint to keep. 8 hexadecimal characters
# give about 4 billion possible values, far more than the handful of prompt
# wordings this project will ever try, and are still short enough to read.
PROMPT_VERSION_LENGTH = 8

TASK = (
    "You label one short piece of text (a unit) from a company's SEC filing or "
    "earnings call. The label says how far the company itself has got with "
    "artificial intelligence (AI). Follow the labelling guide below exactly."
)
EXAMPLES_INTRO = (
    "## Worked examples\n\nEach example is a unit followed by its correct answer."
)
ANSWER_INSTRUCTION = (
    "## Your answer\n\n"
    "Return JSON only: one object with exactly the keys "
    '"evidence", "stage" and "use_type", and no other text. '
    '"evidence" is the one sentence your label rests on, copied word for word '
    'from the unit (empty for the stage "none").'
)
# Two line breaks, i.e. one empty line, between the parts of the prompt.
PART_BREAK = "\n\n"


@dataclass(frozen=True)
class Prompt:
    system: str
    schema: dict
    version: str

    def messages(self, unit_text: str) -> list[dict[str, str]]:
        """Return the chat messages for one unit: the fixed instructions, then the unit.

        The instructions go first and never change, so the server can keep
        its work on them from the previous request and only read the unit.
        """
        return [
            {"role": "system", "content": self.system},
            {"role": "user", "content": unit_block(unit_text)},
        ]


def guide_section(guide: str, heading: str) -> str:
    """Cut one section out of the guide: its "## heading" line and all text below it.

    The pattern reads: a line that is exactly "## <heading>", then as little
    text as possible (".*?") up to the next line that starts a section
    ("## ") or the end of the file ("\\Z"). MULTILINE lets "^" match at the
    start of every line, and DOTALL lets "." run across line breaks.
    """
    pattern = rf"^## {re.escape(heading)}\n.*?(?=^## |\Z)"
    return re.search(pattern, guide, re.MULTILINE | re.DOTALL).group().strip()


def unit_block(unit_text: str) -> str:
    """Wrap a unit in tags, so the model can see where the unit starts and ends."""
    return f"<unit>\n{unit_text}\n</unit>"


def answer_json(label: pd.Series) -> str:
    """Write a label the way the model must: one JSON object, fields in LABEL_FIELDS order.

    ensure_ascii=False keeps characters such as curly quotes as they are in
    the filing, because the evidence must match the unit character for
    character.
    """
    return json.dumps({field: label[field] for field in LABEL_FIELDS}, ensure_ascii=False)


def worked_examples(dev_set: pd.DataFrame, example_ids: list[str]) -> str:
    """Return the chosen development-set units, each followed by its human label."""
    by_id = dev_set.set_index("unit_id")
    examples = [
        f"### Example {number}\n\n{unit_block(by_id.loc[unit_id, 'text'])}\n\n"
        f"Answer: {answer_json(by_id.loc[unit_id])}"
        for number, unit_id in enumerate(example_ids, start=1)
    ]
    return PART_BREAK.join([EXAMPLES_INTRO, *examples])


def system_prompt(guide: str, dev_set: pd.DataFrame, example_ids: list[str]) -> str:
    return PART_BREAK.join(
        [
            TASK,
            *(guide_section(guide, heading) for heading in GUIDE_SECTIONS),
            worked_examples(dev_set, example_ids),
            ANSWER_INSTRUCTION,
        ]
    )


def label_schema() -> dict:
    """Return the JSON schema of a reply, built from the value lists in labels.py.

    "enum" lists the only values a field may take. "required" and
    "additionalProperties: False" together mean: exactly these fields, no
    more and no fewer. The schema cannot say "use_type is na exactly when
    the stage is none or talks"; label_units.py checks that rule itself.
    """
    properties = {
        "evidence": {"type": "string", "maxLength": EVIDENCE_MAX_CHARS},
        "stage": {"type": "string", "enum": STAGES},
        "use_type": {"type": "string", "enum": USE_TYPES},
    }
    return {
        "type": "object",
        "properties": {field: properties[field] for field in LABEL_FIELDS},
        "required": LABEL_FIELDS,
        "additionalProperties": False,
    }


def prompt_version(system: str, schema: dict) -> str:
    """Return a short fingerprint of everything that shapes a label.

    A hash turns any text into a fixed-length code that changes completely
    when a single character of the text changes. The schema is hashed with
    the system prompt because it shapes the reply just as much: a new stage
    in labels.py must give a new version even if no wording changed.
    sort_keys makes the schema's JSON text the same on every run.
    """
    fingerprint = hashlib.sha256((system + json.dumps(schema, sort_keys=True)).encode())
    return fingerprint.hexdigest()[:PROMPT_VERSION_LENGTH]


def units_shown_in_prompt(system: str, dev_set: pd.DataFrame) -> set[str]:
    """Return the development units whose answer the model can read in its prompt.

    These are the worked examples, plus any unit the guide's hard cases cite
    by id together with its decision. Scoring the model on them would measure
    whether it can copy an answer, not whether it can label, so the --dev
    report leaves them out.
    """
    cited = {unit_id for unit_id in dev_set["unit_id"] if unit_id in system}
    return cited | set(WORKED_EXAMPLE_IDS)


def read_dev_set(path: Path = DEV_SET_PATH) -> pd.DataFrame:
    """Read the human-labelled development set.

    Everything is read as text, and an empty cell stays an empty string
    rather than becoming NaN: the evidence of a `none` unit is empty on
    purpose (rule 6 of the guide).
    """
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def build_prompt(guide_path: Path = GUIDE_PATH, dev_set_path: Path = DEV_SET_PATH) -> Prompt:
    system = system_prompt(guide_path.read_text(), read_dev_set(dev_set_path), WORKED_EXAMPLE_IDS)
    schema = label_schema()
    return Prompt(system=system, schema=schema, version=prompt_version(system, schema))
