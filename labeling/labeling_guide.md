# Labelling guide: how far has this firm got with AI?

This guide is the one standard for everyone who labels a unit. That covers the people who label the development set by hand, the two LLMs that label every unit (`gpt-6-luna` for SEC filings, Qwen3-8B for earnings calls) and Claude Fable 5.2, which labelled the 250-unit test set blind to give the reference labels for Step 18. The LLMs' prompt (`src/llm/prompt.py`) copies the "Stages", "Use type", "Rules" and "Hard cases and the decision taken" sections word for word. If two labels of the same unit disagree, this guide decides which is right. That is why Step 18's accuracy check only means something if every labeller follows it.

Editing any of those four sections changes the prompt, and so the prompt version saved with every label. Labels made under the old wording would then no longer match the guide.

## What you are labelling

You label one unit at a time. A unit is one short piece of AI text, at most 4,000 characters, from one firm in one calendar quarter. There are two sources:

- `sec`: a passage of a 10-K or 10-Q filing around a sentence that mentions AI, together with its neighbouring paragraphs;
- `call`: one speaker turn from an earnings call that mentions AI, or a piece of a long turn.

Unit ids look like `012141_2024Q3_sec_2`. That is firm `012141` (Microsoft's Compustat id, called a gvkey), calendar quarter 2024 Q3, source SEC filing, and the third unit of that firm-quarter, counting from 0.

Each unit gets a stage, a use type and the evidence sentence. A firm-quarter's final stage is the highest stage among its units (Step 20). So you never need to weigh one unit against another: judge only the text in front of you.

## Stages

| Stage | Definition | Example wording |
|---|---|---|
| `none` | The unit has no text about artificial intelligence at all. This happens when the AI term in it means something else, e.g. "businesses that are highly cash flow generative" (Franchise Group 10-K, `188856_2022Q4_sec_0`). | A paragraph only about cybersecurity incidents. |
| `talks` | The firm mentions AI as a trend, a risk, a plan or an intention, or talks about other companies' AI. Nothing concrete the firm itself is doing now. Risk-factor boilerplate goes here. | "AI may disrupt our industry." "We intend to explore AI." |
| `testing` | The firm itself runs a pilot, trial, proof of concept, prototype or limited rollout, or has an AI product in development that is not yet generally available. | "We are piloting an AI assistant with select customers." |
| `using` | The firm itself has AI in production: used in its own operations, or built into its own product that customers can buy now. Selling chips, servers or services that other firms use to run their AI does not count (rule 4), and neither does a bare claim of use with no purpose or tool named (rule 8). | "Our AI claims tool processed 40% of claims this quarter." |

## Use type

| Use type | Meaning |
|---|---|
| `internal` | AI used in the firm's own operations (e.g. coding, customer support, product development). |
| `product` | AI in something the firm sells or offers to customers. |
| `both` | The evidence names both. |
| `na` | For `none` and `talks`, where there is no use to classify. |

For `testing`, the use type is what the pilot or prototype is for: `internal` or `product`.

## Rules

1. Pick the highest stage that has explicit evidence in the unit. One clear sentence is enough. "We utilize generative AI in the conduct of our business and are exploring the expanded use of GenAI" is `using`, even though the second half is only a plan.
2. When unsure between two stages, pick the lower one.
3. The evidence must be about AI. Words like "launched", "implemented" or "trial" count only when they describe AI. In a Microsoft 10-K AI passage, "have implemented policies, training, and internal controls" is about anti-corruption, so it is not evidence of AI use.
4. The evidence must be about this firm using AI. Competitors', customers', partners' or part-owned companies' AI is `talks`. Selling chips, servers, cloud capacity or consulting that other firms use to run their AI is not the firm's own use either: the project asks whether AI pays off for the firms that use it, and a seller gains from demand for AI whether or not anyone's AI works. Such a unit gets whatever stage its text shows for the firm's own use, usually `talks`. If the firm sells a product that helps customers run their own AI pilots, judge the firm's product, not the customers' pilots.
5. Future tense is a plan. "We plan to use", "we expect to", "we will" are `talks`, however specific the plan is.
6. Copy the one sentence your label rests on into `evidence`, word for word from the unit. For `none`, leave `evidence` empty.
7. Judge only the text in the unit. Don't use what you know about the firm from elsewhere.
8. `using` needs the text to say what the AI is used for or which AI tool or product it is, e.g. "machine learning models to estimate daily active people", "AI in product development" or "a claims tool". A named business function such as product development, customer support or coding is enough. "Our business", "our operations" or "our products" alone is not, so a bare "we use AI in our business" is `talks`. Since 2024 many risk-factor sections add such a line, and counting it would let a one-line legal disclosure make adoption look higher than it is.

## Worked examples from our filings

All quotes are from SEC filings in the trial sample, so they are public text. The unit id lets you open the full unit in `derived/units.parquet`.

| Unit | Quote | Label | Why |
|---|---|---|---|
| Interpublic 10-K, `006136_2024Q1_sec_3` | "with the development of new and emerging technologies like generative AI, any failure to keep up with rapidly changing technologies and standards in this space could harm our competitive position." | `talks`, `na` | A risk about AI as a trend. The firm does nothing concrete with AI here. |
| Eventbrite 10-K, `034076_2024Q1_sec_1` | "We plan to use a combination of artificial intelligence, machine learning, and human curation to further personalize the search experience" | `talks`, `na` | Specific, but a plan (rule 5). |
| NVIDIA 10-K, `117768_2024Q1_sec_10` | "A significant source of competition comes from companies that provide or intend to provide GPUs, CPUs, DPUs, embedded SoCs, and other accelerated, AI computing processor products" | `talks`, `na` | About competitors (rule 4). Units where NVIDIA describes selling its own AI chips are `talks` too, since selling AI hardware is not using AI (rule 4). |
| Alphabet 10-K, `160329_2022Q1_sec_2` | "We are currently experimenting with MUM's capabilities to make searching more natural and intuitive" | `testing`, `product` | An experiment, aimed at Search, which customers use. |
| Alphabet 10-K, `160329_2025Q1_sec_2` | "We are using Gemini 2.0 in new research prototypes, including Project Astra [...] and Project Mariner, an early prototype capable of taking actions in Chrome as an experimental extension." | `testing`, `product` | The verb is "using", but what is described is prototypes. The stage follows what the firm does, not the verb. |
| Zoom 10-Q, `035005_2025Q4_sec_6` | "Earlier this year, we launched several products and enhancements, including new agentic AI offerings that drive productivity and collaboration" | `using`, `product` | Launched and on sale. |
| Baker Hughes 10-K, `032106_2021Q1_sec_0` | "We are delivering existing technology to oil and gas customers and collaborating on new AI applications specific for oil and gas outcomes." | `using`, `product` | AI technology delivered to customers now. The "collaborating on new AI applications" part would only be `testing`, and rule 1 takes the higher stage. |
| Merit Medical 10-K, `021777_2026Q1_sec_0` | "We have integrated AI into our some of our product development activities and into our business operations generally." | `using`, `internal` | In use in the firm's own work. The typo "our some of our" is in the filing. |
| Guardant Health 10-K, `034102_2026Q1_sec_7` | "We currently utilize, and expect to increasingly rely on, artificial intelligence (AI) in our operations and certain of our products" | `talks`, `na` | It claims use but names no function or tool, only "our operations" and "certain of our products" (rule 8). Under a looser rule it would be `using`, `both`. |

## Hard cases and the decision taken

Each entry is a case met in real units, with the decision. Add to this list whenever a new kind of case comes up, and tell the others.

1. **A plain-word trap.** "trial" in Thermo Fisher's "clinical services trials" means drug trials, and "pilot" in NVIDIA's "AI can drive the car itself as a pilot" means a driver. Neither is a pilot of AI. Decision: rule 3.
2. **A risk factor that admits use.** "We use AI in our business, and challenges with properly managing its use could result in harm to our brands" (Coty 10-K, `012151_2024Q3_sec_1`). Decision (22 Nov 2026): `talks`, by rule 8. The sentence says Coty uses AI but not what for. "We are evaluating and increasingly utilizing artificial intelligence ("AI") across our business" (Moog 10-K, `007549_2026Q4_sec_2`) is the same case.
3. **A risk sentence that assumes use.** "our use of artificial intelligence may result in increased claims of infringement" (PepsiCo 10-K, `008479_2025Q1_sec_4`). Decision: `talks`. The sentence is about a possible risk, and it never says what PepsiCo uses AI for, or that it does yet.
4. **A trial offered to customers.** "a new trial for Zoom AI (Meeting Summary and Team Chat Compose)" (Zoom 10-Q, `035005_2023Q3_sec_1`). Decision: `testing`, `product`. A trial is a limited rollout, not general availability.
5. **Customers' pilots in a seller's marketing.** "Processes take AI from a collection of disconnected pilots to an enterprise-wide capability" (Appian 10-K, `031236_2025Q1_sec_1`). Decision: the pilots are the customers', so they do not make Appian `testing` (rule 4). Label by what the unit says Appian itself offers.
6. **Selling the tools for other firms' AI.** NVIDIA's AI chips, or Applied Industrial's distribution of "machine learning technologies for OEMs". Decision (22 Nov 2026): not `using`, by rule 4. It mostly affects chip and cloud firms such as NVIDIA.
7. **A stake in an AI company.** Moog holds 42.5% of NOVI, which "specializes in applying machine learning algorithms to space situational awareness" (Moog 10-Q, `007549_2023Q2_sec_0`). Decision: `talks`. The AI is NOVI's, not Moog's own (rule 4).
8. **Relying on AI, with only risks named.** Meta's "products and internal systems rely on software and hardware, including [...] AI technologies and services", followed by risks "introduced through the use of AI to develop or maintain software" (Meta 10-K, `170617_2026Q1_sec_35`). Decision: `talks`, by rule 8. The unit implies use but never says plainly what Meta uses AI for.
9. **A wholly owned subsidiary's AI.** Microsoft bought all of Nuance, which it describes as "a cloud and artificial intelligence (“AI”) software provider with healthcare and enterprise AI experience" (`012141_2022Q4_sec_0`). Decision: a subsidiary the firm owns outright is the firm itself, unlike the part-owned company in hard case 7. The unit still needs a named AI function or product (rule 8), and this one only describes the company bought, so it is `talks`.
10. **An AI model or AI service the firm built and sells.** E.g. Google's Gemini models offered through its Vertex AI platform, or a named model Meta licenses to other firms. Decision (22 Nov 2026): `using`, `product` when the model or service is named, because the firm's own AI does the work for its customers. This differs from hard case 6: chips, servers, raw cloud capacity and consulting do no AI work themselves. An unnamed "AI technology we make available to third parties" (`170617_2023Q4_sec_11`) is still `talks` by rule 8.
11. **Investing in a named AI tool that already exists.** Meta is "investing in our artificial intelligence-powered discovery engine" (`170617_2023Q1_sec_12`). Decision: `using`. The tool is named, runs now and has a stated purpose. Investing in "AI" in general (Interpublic, `006136_2024Q3_sec_0`) stays `talks`.
12. **A risk factor that names a real purpose.** Upwork's risk factor says it runs its trust and safety program "through the use of algorithms and machine learning techniques" (`034101_2025Q2_sec_4`). Decision: `using`, `internal`. Rule 8 asks what the text says, not where it sits in the filing, and this sentence names the function.
13. **A plan sentence about a product that already uses AI.** ACV plans to win more customers for an inventory system that, in the present tense, already uses machine learning to price dealers' stock (`038374_2023Q2_sec_2`). Decision: `using`, `product`. Rule 5 lowers the stage only when the AI itself is in the future.

## Agreement check (Step 14 is done when this passes)

All three of us label the same 10 units, drawn by `python -m src.llm.draw_sheet guide_check_10`, without talking to each other. At least 8 of the 10 stages must match across all three. If fewer match, sharpen the definitions above and repeat with 10 new units.

1. Open `labeling/guide_check_10.csv`.
2. Save your own copy as `labeling/guide_check_10_<your initials>.csv`, e.g. `guide_check_10_jl.csv`.
3. Fill in `stage`, `use_type` and `evidence` for each row, following this guide.

The easier way is a form. `python -m src.llm.label_form labeling/guide_check_10.csv` writes `labeling/guide_check_10_form.html`, with one card per unit, the AI terms highlighted and a button that copies your answers. Each person should label without draft labels, since a draft pulls the labeller towards it.

What was actually done: in the laptop trial one person labelled the 10 units alone, starting from draft labels (`--drafts labeling/guide_check_10_drafts.csv`), and kept all 10. That only checked the form and the guide's wording. The full run reused the trial's guide unchanged and did not repeat the check with three people, so the project has no figure for how often two people agree.
