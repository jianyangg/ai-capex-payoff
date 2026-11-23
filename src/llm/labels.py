"""The label values of labeling/labeling_guide.md, in one place.

The hand-labelling form (label_form.py) and, later, the LLM prompt and its
JSON schema (Step 16) all read these lists, so a person and the model can
only ever pick from the same values.
"""

# In order from least to most adoption. Step 20 relies on this order when it
# gives each firm-quarter the highest stage among its units.
STAGES = ["none", "talks", "testing", "using"]

USE_TYPES = ["internal", "product", "both", "na"]

# "na" means "there is no use to classify". The guide gives it to exactly the
# two stages below, and to no other.
USE_TYPE_NA = "na"
STAGES_WITHOUT_USE = {"none", "talks"}


def use_type_fits_stage(stage: str, use_type: str) -> bool:
    """Say whether a stage and a use type may go together under the guide.

    `none` and `talks` describe no use of AI, so their use type must be "na".
    `testing` and `using` do describe one, so theirs must not be "na".
    """
    return (use_type == USE_TYPE_NA) == (stage in STAGES_WITHOUT_USE)
