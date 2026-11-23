"""The label values of labeling/labeling_guide.md, in one place.

The hand-labelling form (label_form.py) and, later, the LLM prompt and its
JSON schema (Step 16) all read these lists, so a person and the model can
only ever pick from the same values.
"""

# In order from least to most adoption. Step 20 relies on this order when it
# gives each firm-quarter the highest stage among its units.
STAGES = ["none", "talks", "testing", "using"]

USE_TYPES = ["internal", "product", "both", "na"]
