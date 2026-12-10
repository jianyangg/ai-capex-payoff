// Written by `python -m src.charts.build_demo` from the public files in data_public/ and results/.
// Do not edit by hand: rerun the script instead.
window.DEMO_DATA = {
 "min_firms": 5,
 "facts": {
  "run_date": "2026-11-26",
  "airflow_run_id": "manual__2026-11-26T15:56:40",
  "chatgpt_release": "2022-11-30",
  "study_firms": 1764,
  "sec_html_gb": 118.3,
  "sec_stored_gb": 7.63,
  "spark_workers": 8,
  "call_table_gb": 65,
  "call_month_files": 94,
  "max_snippet_chars": 4000,
  "stage_table_firms": 1762,
  "share_using_2022": 0.12,
  "share_using_2025": 0.283,
  "results_identical": true
 },
 "notes": {
  "0": [
   "The study covers 1,764 US companies worth at least $300M at the end of 2022 and followed by at least one analyst. Banks, other financial companies and utilities are left out.",
   "The same code runs as a laptop trial on 106 companies and as the full cloud run. Only a settings file differs between the two."
  ],
  "1": [
   "The SEC blocks clients faster than 10 requests a second, so 8 download threads share one rate limiter. The 6 downloads that failed worked on retry.",
   "Each download stops at the first </DOCUMENT> tag, which skips the exhibits. The reports are stored as Parquet, a compressed column file format."
  ],
  "2": [
   "The 14.7 minutes is the Spark job alone. The Airflow task that wraps it took 19.3 minutes, because it also starts and deletes the Dataproc cluster.",
   "Dataproc's out-of-memory killer stopped 6 of 23 executors and Spark ran their tasks again, so the output is complete but the time includes redone work.",
   "The executor memory fix. Python and Java's memory outside the heap peaked at about 1,030 MB, and Dataproc reserves 384 MB for them by default. We kept 3,277 MB per executor but split it as a 2,048 MB heap and 1,229 MB outside it.",
   "On the 2024 reports alone, 4 times the CPUs made the job 2.03 times as fast, at almost twice the cost per GB."
  ],
  "3": [
   "Every request sends the labelling guide and worked examples plus one snippet, about 5,300 tokens in all. The model returns the stage, the type of use and the sentence that is its evidence.",
   "Why the batches failed. OpenAI's Batch API is half the price, but the account may have 20 million tokens waiting at once and one batch of about 7,600 snippets held about 40 million. Seven of the first eight batches failed, so we switched to live requests, 7 at a time.",
   "The bill for every OpenAI request in the project was $12.82, because 93% of input tokens came from the cheaper prompt cache.",
   "The model is cautious. It says \"using\" for 49 test snippets against 66 in the reference, and 43 of its 49 are right, so it misses about a third of real users and rarely claims use that is not there.",
   "The four example labels shown here were made by gpt-6-luna in the laptop trial, with the same prompt as the full run."
  ],
  "4": [
   "The licence allows call text only on a model we run ourselves, so it goes to Qwen3-8B, an open-weights model, served with vLLM on one Colab L4 GPU.",
   "The GPU had room for about 3 full requests, yet vLLM ran 32 at a time, because every request starts with the same guide and that part is stored once.",
   "Call labels have no blind test, so wrong \"using\" labels from calls are not measured."
  ],
  "5": [
   "A company-quarter takes the higher of its report stage and its call stage. A quarter with a report but no AI passage counts as no AI.",
   "The chart is drawn from the public sector table, which leaves out a sector in any quarter where it has fewer than 5 companies. The yearly shares in the caption are the paper's, counted over every company.",
   "The 2026 share, 35.1%, is not comparable with earlier years. Only part of the year is reported, and first quarters weigh more because annual reports describe AI more fully."
  ],
  "6": [
   "The gap compares 563 companies in the most AI-exposed industries with 588 in the least exposed, before and after ChatGPT, with errors clustered by industry.",
   "The smallest margin effect the data could detect is 3.5 points, so a gain of 2.1 points can be neither confirmed nor ruled out.",
   "Companies at \"using\" in every quarter from 2022 Q4 to 2024 Q4 grew revenue per employee 7.8% more than companies never at \"using\" (p = 0.024). This is a link and does not show cause.",
   "The 6.2% is the central case. US businesses would pay the five builders $1.34tn for AI in 2035 and must earn $1.50 back per $1 paid. The 70 past stretches overlap, so they hold about 8 independent ones."
  ],
  "7": [
   "The 7 download tasks were skipped on purpose, since downloading again could change the data under the frozen results, e.g. when WRDS revises past quarters.",
   "Two tasks took most of the time, the Spark job on Dataproc (19.3 minutes) and the Q2 test (52.4 minutes, mostly its wild bootstrap).",
   "Airflow cannot hold a Colab GPU session, so the call labelling is run by hand and a pipeline task waits until the call labels are in the bucket."
  ]
 },
 "stages": [
  {
   "id": "download",
   "name": "Download",
   "tool": "Python, 8 threads",
   "rows_in": 51829,
   "rows_in_unit": "reports listed",
   "rows_out": 51829,
   "rows_out_unit": "reports stored",
   "minutes": 102,
   "minutes_what": "the 1.7 hours it took to fetch the 48,754 reports not already downloaded in the laptop trial",
   "airflow": {
    "state": "skipped",
    "seconds": 0.939166,
    "n_tasks": 7
   }
  },
  {
   "id": "spark",
   "name": "Find AI text",
   "tool": "Spark on Dataproc",
   "rows_in": 51829,
   "rows_in_unit": "reports",
   "rows_out": 61888,
   "rows_out_unit": "AI passages",
   "minutes": 14.7,
   "minutes_what": "the Spark job alone, from the Spark History Server",
   "airflow": {
    "state": "done",
    "seconds": 1158.553618,
    "n_tasks": 1
   }
  },
  {
   "id": "snippets",
   "name": "Cut snippets",
   "tool": "pandas",
   "rows_in": 130469,
   "rows_in_unit": "pieces of text",
   "rows_out": 109419,
   "rows_out_unit": "snippets",
   "minutes": 4.1,
   "minutes_what": "the Airflow task build_units in the run of 26 Nov 2026 (247.5 seconds)",
   "airflow": {
    "state": "done",
    "seconds": 247.525032,
    "n_tasks": 1
   }
  },
  {
   "id": "label_sec",
   "name": "Label reports",
   "tool": "gpt-6-luna",
   "rows_in": 57407,
   "rows_in_unit": "SEC snippets",
   "rows_out": 57407,
   "rows_out_unit": "labels",
   "minutes": 176.9,
   "minutes_what": "the live run that labelled 51,583 of them. The other 5,824 went through the Batch API over 25.2 hours",
   "airflow": {
    "state": "done",
    "seconds": 48.68731,
    "n_tasks": 1
   }
  },
  {
   "id": "label_calls",
   "name": "Label calls",
   "tool": "Qwen3-8B on our GPU",
   "rows_in": 52012,
   "rows_in_unit": "call snippets",
   "rows_out": 52012,
   "rows_out_unit": "labels",
   "minutes": 356.7,
   "minutes_what": "the labelling hours on one Colab L4 GPU, without the time to load the model",
   "airflow": {
    "state": "done",
    "seconds": 34.91372,
    "n_tasks": 1
   }
  },
  {
   "id": "stage_table",
   "name": "Join by company",
   "tool": "pandas",
   "rows_in": 109419,
   "rows_in_unit": "labelled snippets",
   "rows_out": 52054,
   "rows_out_unit": "company-quarters",
   "minutes": 0.8,
   "minutes_what": "the Airflow task stage_table in the run of 26 Nov 2026 (45.1 seconds)",
   "airflow": {
    "state": "done",
    "seconds": 45.12413,
    "n_tasks": 1
   }
  },
  {
   "id": "analysis",
   "name": "Answer",
   "tool": "SciPy, pyfixest",
   "rows_in": 52054,
   "rows_in_unit": "company-quarters",
   "rows_out": 23,
   "rows_out_unit": "public result tables",
   "minutes": 55.5,
   "minutes_what": "the 11 analysis and chart tasks of the Airflow run of 26 Nov 2026 added up (3,328 seconds), 52.4 minutes of it the Q2 test",
   "airflow": {
    "state": "done",
    "seconds": 3328.174161,
    "n_tasks": 11
   }
  }
 ],
 "run": {
  "n_tasks": 23,
  "n_done": 16,
  "n_skipped": 7,
  "wall_seconds": 4907.181016,
  "tasks": [
   {
    "task_id": "wrds_sample",
    "state": "skipped",
    "seconds": 0.126763
   },
   {
    "task_id": "public_download",
    "state": "skipped",
    "seconds": 0.147616
   },
   {
    "task_id": "wrds_lenders",
    "state": "skipped",
    "seconds": 0.112579
   },
   {
    "task_id": "sec_index",
    "state": "skipped",
    "seconds": 0.098131
   },
   {
    "task_id": "wrds_calls",
    "state": "skipped",
    "seconds": 0.143874
   },
   {
    "task_id": "wrds_pull",
    "state": "skipped",
    "seconds": 0.207668
   },
   {
    "task_id": "exposure",
    "state": "done",
    "seconds": 32.737529
   },
   {
    "task_id": "q3_lenders",
    "state": "done",
    "seconds": 16.769085
   },
   {
    "task_id": "sec_download",
    "state": "skipped",
    "seconds": 0.102535
   },
   {
    "task_id": "panel",
    "state": "done",
    "seconds": 7.583187
   },
   {
    "task_id": "q1_reverse_dcf",
    "state": "done",
    "seconds": 4.371371
   },
   {
    "task_id": "spark_extract",
    "state": "done",
    "seconds": 1158.553618
   },
   {
    "task_id": "q2_event_study",
    "state": "done",
    "seconds": 3145.044271
   },
   {
    "task_id": "q1_base_rate",
    "state": "done",
    "seconds": 6.960832
   },
   {
    "task_id": "build_units",
    "state": "done",
    "seconds": 247.525032
   },
   {
    "task_id": "q1_customer_payoff",
    "state": "done",
    "seconds": 5.333517
   },
   {
    "task_id": "label_sec",
    "state": "done",
    "seconds": 48.68731
   },
   {
    "task_id": "wait_for_call_labels",
    "state": "done",
    "seconds": 34.91372
   },
   {
    "task_id": "keyword_baseline",
    "state": "done",
    "seconds": 30.979098
   },
   {
    "task_id": "stage_table",
    "state": "done",
    "seconds": 45.12413
   },
   {
    "task_id": "llm_runs",
    "state": "done",
    "seconds": 33.87425
   },
   {
    "task_id": "q2_usage",
    "state": "done",
    "seconds": 20.459695
   },
   {
    "task_id": "charts",
    "state": "done",
    "seconds": 24.061326
   }
  ]
 },
 "rules": {
  "ai_terms": [
   {
    "source": "\\b(?:AI|GenAI|LLMs?|GPT[-\\w]*)\\b|\\bA\\.I\\.",
    "flags": ""
   },
   {
    "source": "\\b(?:artificial intelligence|machine learning|generative|large language model|deep learning|neural network|chatbot|copilot)",
    "flags": "i"
   }
  ],
  "context_paragraphs": 1,
  "keyword_rule": [
   {
    "stage": "using",
    "source": "\\b(?:deployed|launched|in production|rolled out|generally available|now use|have implemented)\\b",
    "flags": "i"
   },
   {
    "stage": "testing",
    "source": "\\b(?:pilot|trial|testing|proof of concept|beta|preview|developing|experiment)\\b",
    "flags": "i"
   }
  ],
  "default_stage": "talks"
 },
 "examples": [
  {
   "id": "main",
   "role": "The paragraph the replay follows through steps 1 to 3",
   "company": "Baker Hughes Co",
   "form": "10-K",
   "filed": "2021-02-25",
   "edgar_url": "https://www.sec.gov/Archives/edgar/data/1701605/0001701605-21-000026.txt",
   "passage": "• Digital capabilities: We expect to benefit from the emerging demand for artificial intelligence (AI) based solutions as part of our customers’ digital transformation initiatives. Launched in 2019, our partnership with C3.ai is enabling us to deliver AI that is faster, easier, and more scalable to drive outcomes for our customers. [...] We are also deploying these applications internally to improve operational efficiencies, specifically for inventory optimization.",
   "model": "gpt-6-luna",
   "model_stage": "using",
   "model_use_type": "internal",
   "evidence": "We are also deploying these applications internally to improve operational efficiencies, specifically for inventory optimization.",
   "keyword_stage": "using",
   "guide_stage": "using",
   "why_chosen": "One paragraph that mentions AI with one plain neighbour on each side, so it shows the Spark rule exactly. The text is clean and the use it names (inventory) is easy to follow.",
   "paragraph_before": "• Technology: Our culture is built on a heritage of innovation and invention in research and development, with complementary capabilities.",
   "paragraph_after": "• Energy transition solutions: We are positioned to support our customers' efforts to reduce their carbon footprint with a range of emissions-reduction products and services.",
   "ai_terms": [
    {
     "start": 74,
     "end": 97,
     "text": "artificial intelligence"
    },
    {
     "start": 99,
     "end": 101,
     "text": "AI"
    },
    {
     "start": 252,
     "end": 254,
     "text": "AI"
    }
   ],
   "keyword_words": [
    {
     "start": 181,
     "end": 189,
     "text": "Launched",
     "stage": "using"
    }
   ],
   "evidence_start": 340
  },
  {
   "id": "talks",
   "role": "Example of the stage talks",
   "company": "Interpublic Group of Companies, Inc.",
   "form": "10-K",
   "filed": "2024-02-20",
   "edgar_url": "https://www.sec.gov/Archives/edgar/data/51644/0000051644-24-000013.txt",
   "passage": "As data-driven marketing solutions become increasingly core to the success of our brands, and with the development of new and emerging technologies like generative AI, any failure to keep up with rapidly changing technologies and standards in this space could harm our competitive position. These technologies also present risks related to ethical considerations, intellectual property protection and privacy and data protection.",
   "model": "gpt-6-luna",
   "model_stage": "talks",
   "model_use_type": "na",
   "evidence": "As data-driven marketing solutions become increasingly core to the success of our brands, and with the development of new and emerging technologies like generative AI, any failure to keep up with rapidly changing technologies and standards in this space could harm our competitive position.",
   "keyword_stage": "talks",
   "guide_stage": "talks",
   "why_chosen": "A risk about AI as a trend, the most common kind of AI text. It is the labelling guide's first worked example.",
   "ai_terms": [
    {
     "start": 153,
     "end": 163,
     "text": "generative"
    },
    {
     "start": 164,
     "end": 166,
     "text": "AI"
    }
   ],
   "keyword_words": [],
   "evidence_start": 0
  },
  {
   "id": "none",
   "role": "Example of the stage none",
   "company": "Franchise Group, Inc.",
   "form": "10-Q",
   "filed": "2022-11-03",
   "edgar_url": "https://www.sec.gov/Archives/edgar/data/1528930/0001528930-22-000046.txt",
   "passage": "Our acquisition strategy typically targets businesses that are highly cash flow generative with compelling unit economics that can be scaled by adding franchise and company owned units, or that can be restructured to enhance performance and value to Franchise Group. We strive to create value for our stockholders by generating free cash flow and capital-efficient growth across economic cycles.",
   "model": "gpt-6-luna",
   "model_stage": "none",
   "model_use_type": "na",
   "evidence": "",
   "keyword_stage": "talks",
   "guide_stage": "none",
   "why_chosen": "Spark keeps it because of the word generative, which here describes cash flow. It is the labelling guide's own example of the stage none.",
   "ai_terms": [
    {
     "start": 80,
     "end": 90,
     "text": "generative"
    }
   ],
   "keyword_words": [],
   "evidence_start": null
  },
  {
   "id": "testing",
   "role": "Example of the stage testing, and the passage the keyword rule gets wrong",
   "company": "Alphabet Inc.",
   "form": "10-K",
   "filed": "2022-02-02",
   "edgar_url": "https://www.sec.gov/Archives/edgar/data/1652044/0001652044-22-000019.txt",
   "passage": "People thought we were crazy when we acquired YouTube and Android and when we launched Chrome, but those efforts have matured into major platforms for digital video and mobile devices and a safer, popular browser. [...] Across the company, investments in AI and machine learning are increasingly driving many of our latest innovations and have enabled us to build products that are smarter and more helpful. [...] We are currently experimenting with MUM’s capabilities to make searching more natural and intuitive and even enable entirely new ways to search.",
   "model": "gpt-6-luna",
   "model_stage": "testing",
   "model_use_type": "product",
   "evidence": "We are currently experimenting with MUM’s capabilities to make searching more natural and intuitive and even enable entirely new ways to search.",
   "keyword_stage": "using",
   "guide_stage": "testing",
   "why_chosen": "The keyword rule sees launched, which is about the Chrome browser, and says using. The model reads the sentence about experimenting and says testing, as the labelling guide does.",
   "note": "MUM is a Google AI model, the Multitask Unified Model.",
   "ai_terms": [
    {
     "start": 255,
     "end": 257,
     "text": "AI"
    },
    {
     "start": 262,
     "end": 278,
     "text": "machine learning"
    }
   ],
   "keyword_words": [
    {
     "start": 78,
     "end": 86,
     "text": "launched",
     "stage": "using"
    }
   ],
   "evidence_start": 414
  }
 ],
 "filing": {
  "example": "main",
  "n_paragraphs_in_report": 1270,
  "n_ai_paragraphs_in_report": 6,
  "first_shown": 38,
  "ai_paragraph": 51,
  "chars": [
   42,
   940,
   458,
   877,
   199,
   225,
   221,
   497,
   537,
   40,
   212,
   373,
   555,
   792,
   550,
   311,
   524,
   269,
   524,
   599,
   246,
   955,
   605,
   1517,
   527,
   687,
   490
  ],
  "ai_position": 13
 },
 "accuracy": {
  "n_snippets": 250,
  "kappa_bar": 0.7,
  "passes": false,
  "model": {
   "accuracy": 0.812,
   "kappa": 0.6053073563990594
  },
  "keyword_rule": {
   "accuracy": 0.584,
   "kappa": 0.07631092795225247
  }
 },
 "adoption": {
  "stages": [
   "none",
   "talks",
   "testing",
   "using"
  ],
  "last_year": 2025,
  "event_quarter": "2022Q4",
  "series": [
   {
    "code": "all",
    "name": "All sectors",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.8082936777702243,
      "share_talks": 0.06526172671651938,
      "share_testing": 0.02379333786539769,
      "share_using": 0.1026512576478586,
      "n_firms": 1471
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.8338892595063375,
      "share_talks": 0.061374249499666446,
      "share_testing": 0.025350233488992662,
      "share_using": 0.07938625750500333,
      "n_firms": 1499
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.8352010547132498,
      "share_talks": 0.055372445616348055,
      "share_testing": 0.028345418589321027,
      "share_using": 0.08108108108108109,
      "n_firms": 1517
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.8382923673997412,
      "share_talks": 0.04915912031047866,
      "share_testing": 0.03040103492884864,
      "share_using": 0.08214747736093143,
      "n_firms": 1546
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.7795733678086619,
      "share_talks": 0.0691661279896574,
      "share_testing": 0.02456367162249515,
      "share_using": 0.12669683257918551,
      "n_firms": 1547
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.8605398457583547,
      "share_talks": 0.05848329048843188,
      "share_testing": 0.01992287917737789,
      "share_using": 0.061053984575835475,
      "n_firms": 1556
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.835633626097867,
      "share_talks": 0.04705144291091593,
      "share_testing": 0.02132998745294856,
      "share_using": 0.0959849435382685,
      "n_firms": 1594
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.8134969325153374,
      "share_talks": 0.05521472392638037,
      "share_testing": 0.025153374233128835,
      "share_using": 0.10613496932515337,
      "n_firms": 1630
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.7531683765841883,
      "share_talks": 0.07604103802051901,
      "share_testing": 0.022933011466505733,
      "share_using": 0.14785757392878696,
      "n_firms": 1657
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.8022432113341205,
      "share_talks": 0.06493506493506493,
      "share_testing": 0.02715466351829988,
      "share_using": 0.10566706021251476,
      "n_firms": 1694
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.8057680988816951,
      "share_talks": 0.0659211300765156,
      "share_testing": 0.022366097704532076,
      "share_using": 0.10594467333725721,
      "n_firms": 1699
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.804920913884007,
      "share_talks": 0.06619800820152313,
      "share_testing": 0.025190392501464556,
      "share_using": 0.10369068541300527,
      "n_firms": 1707
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.7149560117302053,
      "share_talks": 0.08269794721407625,
      "share_testing": 0.02287390029325513,
      "share_using": 0.17947214076246334,
      "n_firms": 1705
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.8067717454757735,
      "share_talks": 0.07063631056625802,
      "share_testing": 0.021599532983070636,
      "share_using": 0.10099241097489783,
      "n_firms": 1713
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.809495896834701,
      "share_talks": 0.06447831184056271,
      "share_testing": 0.0246189917936694,
      "share_using": 0.10140679953106682,
      "n_firms": 1706
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.8044237485448196,
      "share_talks": 0.07334109429569266,
      "share_testing": 0.02270081490104773,
      "share_using": 0.09953434225844005,
      "n_firms": 1718
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.6911332941867293,
      "share_talks": 0.0904286553141515,
      "share_testing": 0.024075161479741633,
      "share_using": 0.19436288901937757,
      "n_firms": 1703
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.7359384251036116,
      "share_talks": 0.08052101835405566,
      "share_testing": 0.03907637655417407,
      "share_using": 0.14446417998815866,
      "n_firms": 1689
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.6578313253012048,
      "share_talks": 0.11566265060240964,
      "share_testing": 0.043373493975903614,
      "share_using": 0.18313253012048192,
      "n_firms": 1660
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.6650573325286663,
      "share_talks": 0.11164755582377792,
      "share_testing": 0.04465902232951117,
      "share_using": 0.17863608931804467,
      "n_firms": 1657
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.432449105490438,
      "share_talks": 0.2529302899444787,
      "share_testing": 0.03701418877236274,
      "share_using": 0.27760641579272055,
      "n_firms": 1621
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.5607187112763321,
      "share_talks": 0.17100371747211895,
      "share_testing": 0.058240396530359353,
      "share_using": 0.2100371747211896,
      "n_firms": 1614
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.5528301886792453,
      "share_talks": 0.1779874213836478,
      "share_testing": 0.04905660377358491,
      "share_using": 0.22012578616352202,
      "n_firms": 1590
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.5305993690851735,
      "share_talks": 0.19621451104100945,
      "share_testing": 0.05362776025236593,
      "share_using": 0.2195583596214511,
      "n_firms": 1585
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.25563425627817127,
      "share_talks": 0.3631680618158403,
      "share_testing": 0.04764971023824855,
      "share_using": 0.33354797166773986,
      "n_firms": 1553
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.5080906148867314,
      "share_talks": 0.2,
      "share_testing": 0.0511326860841424,
      "share_using": 0.2407766990291262,
      "n_firms": 1545
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.4376640419947507,
      "share_talks": 0.20931758530183728,
      "share_testing": 0.07874015748031496,
      "share_using": 0.2742782152230971,
      "n_firms": 1524
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.38517538054268696,
      "share_talks": 0.2442091330244871,
      "share_testing": 0.071475843812045,
      "share_using": 0.29913964262078097,
      "n_firms": 1511
     }
    ]
   },
   {
    "code": "21",
    "name": "Mining, oil and gas",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.9111111111111111,
      "share_talks": 0.022222222222222223,
      "share_testing": 0.011111111111111112,
      "share_using": 0.05555555555555555,
      "n_firms": 90
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.978021978021978,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.02197802197802198,
      "n_firms": 91
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.9550561797752809,
      "share_talks": 0.02247191011235955,
      "share_testing": 0.011235955056179775,
      "share_using": 0.011235955056179775,
      "n_firms": 89
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.967032967032967,
      "share_talks": 0.0,
      "share_testing": 0.01098901098901099,
      "share_using": 0.02197802197802198,
      "n_firms": 91
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.9111111111111111,
      "share_talks": 0.011111111111111112,
      "share_testing": 0.011111111111111112,
      "share_using": 0.06666666666666667,
      "n_firms": 90
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.9565217391304348,
      "share_talks": 0.021739130434782608,
      "share_testing": 0.010869565217391304,
      "share_using": 0.010869565217391304,
      "n_firms": 92
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.9555555555555556,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.044444444444444446,
      "n_firms": 90
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.9456521739130435,
      "share_talks": 0.0,
      "share_testing": 0.03260869565217391,
      "share_using": 0.021739130434782608,
      "n_firms": 92
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.9032258064516129,
      "share_talks": 0.021505376344086023,
      "share_testing": 0.010752688172043012,
      "share_using": 0.06451612903225806,
      "n_firms": 93
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.9032258064516129,
      "share_talks": 0.021505376344086023,
      "share_testing": 0.053763440860215055,
      "share_using": 0.021505376344086023,
      "n_firms": 93
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.967741935483871,
      "share_talks": 0.010752688172043012,
      "share_testing": 0.0,
      "share_using": 0.021505376344086023,
      "n_firms": 93
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.8936170212765957,
      "share_talks": 0.06382978723404255,
      "share_testing": 0.02127659574468085,
      "share_using": 0.02127659574468085,
      "n_firms": 94
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.9354838709677419,
      "share_talks": 0.010752688172043012,
      "share_testing": 0.0,
      "share_using": 0.053763440860215055,
      "n_firms": 93
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.9789473684210527,
      "share_talks": 0.0,
      "share_testing": 0.010526315789473684,
      "share_using": 0.010526315789473684,
      "n_firms": 95
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.9690721649484536,
      "share_talks": 0.020618556701030927,
      "share_testing": 0.010309278350515464,
      "share_using": 0.0,
      "n_firms": 97
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.9484536082474226,
      "share_talks": 0.030927835051546393,
      "share_testing": 0.010309278350515464,
      "share_using": 0.010309278350515464,
      "n_firms": 97
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.8645833333333334,
      "share_talks": 0.020833333333333332,
      "share_testing": 0.041666666666666664,
      "share_using": 0.07291666666666667,
      "n_firms": 96
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.9381443298969072,
      "share_talks": 0.010309278350515464,
      "share_testing": 0.0,
      "share_using": 0.05154639175257732,
      "n_firms": 97
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.8829787234042553,
      "share_talks": 0.07446808510638298,
      "share_testing": 0.02127659574468085,
      "share_using": 0.02127659574468085,
      "n_firms": 94
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.9120879120879121,
      "share_talks": 0.02197802197802198,
      "share_testing": 0.03296703296703297,
      "share_using": 0.03296703296703297,
      "n_firms": 91
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.6067415730337079,
      "share_talks": 0.30337078651685395,
      "share_testing": 0.011235955056179775,
      "share_using": 0.07865168539325842,
      "n_firms": 89
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.6477272727272727,
      "share_talks": 0.3068181818181818,
      "share_testing": 0.03409090909090909,
      "share_using": 0.011363636363636364,
      "n_firms": 88
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.7647058823529411,
      "share_talks": 0.16470588235294117,
      "share_testing": 0.03529411764705882,
      "share_using": 0.03529411764705882,
      "n_firms": 85
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.6707317073170732,
      "share_talks": 0.25609756097560976,
      "share_testing": 0.024390243902439025,
      "share_using": 0.04878048780487805,
      "n_firms": 82
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.35443037974683544,
      "share_talks": 0.4936708860759494,
      "share_testing": 0.02531645569620253,
      "share_using": 0.12658227848101267,
      "n_firms": 79
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.7341772151898734,
      "share_talks": 0.189873417721519,
      "share_testing": 0.0379746835443038,
      "share_using": 0.0379746835443038,
      "n_firms": 79
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.6025641025641025,
      "share_talks": 0.2564102564102564,
      "share_testing": 0.01282051282051282,
      "share_using": 0.1282051282051282,
      "n_firms": 78
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.6710526315789473,
      "share_talks": 0.19736842105263158,
      "share_testing": 0.02631578947368421,
      "share_using": 0.10526315789473684,
      "n_firms": 76
     }
    ]
   },
   {
    "code": "23",
    "name": "Construction",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.96875,
      "share_talks": 0.03125,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.96875,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.03125,
      "n_firms": 32
     },
     {
      "quarter": "2019Q3",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.96875,
      "share_talks": 0.03125,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.9354838709677419,
      "share_talks": 0.03225806451612903,
      "share_testing": 0.03225806451612903,
      "share_using": 0.0,
      "n_firms": 31
     },
     {
      "quarter": "2020Q2",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 30
     },
     {
      "quarter": "2020Q3",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 31
     },
     {
      "quarter": "2020Q4",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 31
     },
     {
      "quarter": "2021Q1",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2021Q2",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.96875,
      "share_talks": 0.0,
      "share_testing": 0.03125,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2021Q4",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.9375,
      "share_talks": 0.03125,
      "share_testing": 0.0,
      "share_using": 0.03125,
      "n_firms": 32
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.96875,
      "share_talks": 0.03125,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.96875,
      "share_talks": 0.03125,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2022Q4",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.875,
      "share_talks": 0.125,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.96875,
      "share_talks": 0.03125,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.8125,
      "share_talks": 0.15625,
      "share_testing": 0.03125,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.8125,
      "share_talks": 0.15625,
      "share_testing": 0.0,
      "share_using": 0.03125,
      "n_firms": 32
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.59375,
      "share_talks": 0.34375,
      "share_testing": 0.0,
      "share_using": 0.0625,
      "n_firms": 32
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.75,
      "share_talks": 0.25,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.6875,
      "share_talks": 0.25,
      "share_testing": 0.0,
      "share_using": 0.0625,
      "n_firms": 32
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.6875,
      "share_talks": 0.28125,
      "share_testing": 0.0,
      "share_using": 0.03125,
      "n_firms": 32
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.28125,
      "share_talks": 0.5625,
      "share_testing": 0.0625,
      "share_using": 0.09375,
      "n_firms": 32
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.71875,
      "share_talks": 0.28125,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.625,
      "share_talks": 0.375,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.5625,
      "share_talks": 0.34375,
      "share_testing": 0.0,
      "share_using": 0.09375,
      "n_firms": 32
     }
    ]
   },
   {
    "code": "31",
    "name": "Manufacturing (food, drink and textiles)",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.9473684210526315,
      "share_talks": 0.017543859649122806,
      "share_testing": 0.017543859649122806,
      "share_using": 0.017543859649122806,
      "n_firms": 57
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.9482758620689655,
      "share_talks": 0.017241379310344827,
      "share_testing": 0.034482758620689655,
      "share_using": 0.0,
      "n_firms": 58
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.9285714285714286,
      "share_talks": 0.03571428571428571,
      "share_testing": 0.017857142857142856,
      "share_using": 0.017857142857142856,
      "n_firms": 56
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.9661016949152542,
      "share_talks": 0.0,
      "share_testing": 0.01694915254237288,
      "share_using": 0.01694915254237288,
      "n_firms": 59
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.9491525423728814,
      "share_talks": 0.05084745762711865,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 59
     },
     {
      "quarter": "2020Q2",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 56
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.95,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.05,
      "n_firms": 60
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.9661016949152542,
      "share_talks": 0.03389830508474576,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 59
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.9333333333333333,
      "share_talks": 0.03333333333333333,
      "share_testing": 0.016666666666666666,
      "share_using": 0.016666666666666666,
      "n_firms": 60
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.9672131147540983,
      "share_talks": 0.01639344262295082,
      "share_testing": 0.0,
      "share_using": 0.01639344262295082,
      "n_firms": 61
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.9333333333333333,
      "share_talks": 0.05,
      "share_testing": 0.016666666666666666,
      "share_using": 0.0,
      "n_firms": 60
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.9672131147540983,
      "share_talks": 0.01639344262295082,
      "share_testing": 0.0,
      "share_using": 0.01639344262295082,
      "n_firms": 61
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.8548387096774194,
      "share_talks": 0.08064516129032258,
      "share_testing": 0.0,
      "share_using": 0.06451612903225806,
      "n_firms": 62
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.9193548387096774,
      "share_talks": 0.06451612903225806,
      "share_testing": 0.0,
      "share_using": 0.016129032258064516,
      "n_firms": 62
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.9333333333333333,
      "share_talks": 0.016666666666666666,
      "share_testing": 0.0,
      "share_using": 0.05,
      "n_firms": 60
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.9193548387096774,
      "share_talks": 0.06451612903225806,
      "share_testing": 0.016129032258064516,
      "share_using": 0.0,
      "n_firms": 62
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.8524590163934426,
      "share_talks": 0.08196721311475409,
      "share_testing": 0.01639344262295082,
      "share_using": 0.04918032786885246,
      "n_firms": 61
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.8852459016393442,
      "share_talks": 0.06557377049180328,
      "share_testing": 0.01639344262295082,
      "share_using": 0.03278688524590164,
      "n_firms": 61
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.7966101694915254,
      "share_talks": 0.15254237288135594,
      "share_testing": 0.01694915254237288,
      "share_using": 0.03389830508474576,
      "n_firms": 59
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.8852459016393442,
      "share_talks": 0.09836065573770492,
      "share_testing": 0.01639344262295082,
      "share_using": 0.0,
      "n_firms": 61
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.5666666666666667,
      "share_talks": 0.35,
      "share_testing": 0.05,
      "share_using": 0.03333333333333333,
      "n_firms": 60
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.75,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.08333333333333333,
      "share_using": 0.0,
      "n_firms": 60
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.7068965517241379,
      "share_talks": 0.20689655172413793,
      "share_testing": 0.017241379310344827,
      "share_using": 0.06896551724137931,
      "n_firms": 58
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.7627118644067796,
      "share_talks": 0.13559322033898305,
      "share_testing": 0.06779661016949153,
      "share_using": 0.03389830508474576,
      "n_firms": 59
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.36363636363636365,
      "share_talks": 0.45454545454545453,
      "share_testing": 0.03636363636363636,
      "share_using": 0.14545454545454545,
      "n_firms": 55
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.7543859649122807,
      "share_talks": 0.17543859649122806,
      "share_testing": 0.017543859649122806,
      "share_using": 0.05263157894736842,
      "n_firms": 57
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.5964912280701754,
      "share_talks": 0.21052631578947367,
      "share_testing": 0.12280701754385964,
      "share_using": 0.07017543859649122,
      "n_firms": 57
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.6666666666666666,
      "share_talks": 0.22807017543859648,
      "share_testing": 0.07017543859649122,
      "share_using": 0.03508771929824561,
      "n_firms": 57
     }
    ]
   },
   {
    "code": "32",
    "name": "Manufacturing (chemicals, paper and plastics)",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.9552238805970149,
      "share_talks": 0.0037313432835820895,
      "share_testing": 0.0037313432835820895,
      "share_using": 0.03731343283582089,
      "n_firms": 268
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.9522058823529411,
      "share_talks": 0.011029411764705883,
      "share_testing": 0.014705882352941176,
      "share_using": 0.022058823529411766,
      "n_firms": 272
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.9471830985915493,
      "share_talks": 0.007042253521126761,
      "share_testing": 0.01056338028169014,
      "share_using": 0.035211267605633804,
      "n_firms": 284
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.9417808219178082,
      "share_talks": 0.00684931506849315,
      "share_testing": 0.0136986301369863,
      "share_using": 0.03767123287671233,
      "n_firms": 292
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.9259259259259259,
      "share_talks": 0.013468013468013467,
      "share_testing": 0.003367003367003367,
      "share_using": 0.05723905723905724,
      "n_firms": 297
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.9429530201342282,
      "share_talks": 0.02348993288590604,
      "share_testing": 0.006711409395973154,
      "share_using": 0.026845637583892617,
      "n_firms": 298
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.9423076923076923,
      "share_talks": 0.003205128205128205,
      "share_testing": 0.009615384615384616,
      "share_using": 0.04487179487179487,
      "n_firms": 312
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.9339622641509434,
      "share_talks": 0.015723270440251572,
      "share_testing": 0.012578616352201259,
      "share_using": 0.03773584905660377,
      "n_firms": 318
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.8830769230769231,
      "share_talks": 0.036923076923076927,
      "share_testing": 0.009230769230769232,
      "share_using": 0.07076923076923076,
      "n_firms": 325
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.9041916167664671,
      "share_talks": 0.029940119760479042,
      "share_testing": 0.011976047904191617,
      "share_using": 0.05389221556886228,
      "n_firms": 334
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.9164179104477612,
      "share_talks": 0.026865671641791045,
      "share_testing": 0.011940298507462687,
      "share_using": 0.04477611940298507,
      "n_firms": 335
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.937125748502994,
      "share_talks": 0.020958083832335328,
      "share_testing": 0.0,
      "share_using": 0.041916167664670656,
      "n_firms": 334
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.8656716417910447,
      "share_talks": 0.03582089552238806,
      "share_testing": 0.005970149253731343,
      "share_using": 0.09253731343283582,
      "n_firms": 335
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.9226190476190477,
      "share_talks": 0.02976190476190476,
      "share_testing": 0.0,
      "share_using": 0.047619047619047616,
      "n_firms": 336
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.9198813056379822,
      "share_talks": 0.02373887240356083,
      "share_testing": 0.008902077151335312,
      "share_using": 0.04747774480712166,
      "n_firms": 337
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.9161676646706587,
      "share_talks": 0.029940119760479042,
      "share_testing": 0.011976047904191617,
      "share_using": 0.041916167664670656,
      "n_firms": 334
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.8592814371257484,
      "share_talks": 0.029940119760479042,
      "share_testing": 0.014970059880239521,
      "share_using": 0.09580838323353294,
      "n_firms": 334
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.9186746987951807,
      "share_talks": 0.030120481927710843,
      "share_testing": 0.012048192771084338,
      "share_using": 0.0391566265060241,
      "n_firms": 332
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.8501529051987767,
      "share_talks": 0.09174311926605505,
      "share_testing": 0.009174311926605505,
      "share_using": 0.04892966360856269,
      "n_firms": 327
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.8105590062111802,
      "share_talks": 0.11180124223602485,
      "share_testing": 0.018633540372670808,
      "share_using": 0.059006211180124224,
      "n_firms": 322
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.5686900958466453,
      "share_talks": 0.28434504792332266,
      "share_testing": 0.006389776357827476,
      "share_using": 0.14057507987220447,
      "n_firms": 313
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.7363344051446945,
      "share_talks": 0.15755627009646303,
      "share_testing": 0.012861736334405145,
      "share_using": 0.0932475884244373,
      "n_firms": 311
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.698051948051948,
      "share_talks": 0.18831168831168832,
      "share_testing": 0.022727272727272728,
      "share_using": 0.09090909090909091,
      "n_firms": 308
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.672077922077922,
      "share_talks": 0.21753246753246752,
      "share_testing": 0.02922077922077922,
      "share_using": 0.08116883116883117,
      "n_firms": 308
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.3256578947368421,
      "share_talks": 0.46710526315789475,
      "share_testing": 0.04276315789473684,
      "share_using": 0.16447368421052633,
      "n_firms": 304
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.6046511627906976,
      "share_talks": 0.2558139534883721,
      "share_testing": 0.036544850498338874,
      "share_using": 0.10299003322259136,
      "n_firms": 301
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.5694915254237288,
      "share_talks": 0.2440677966101695,
      "share_testing": 0.0711864406779661,
      "share_using": 0.1152542372881356,
      "n_firms": 295
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.5154639175257731,
      "share_talks": 0.3024054982817869,
      "share_testing": 0.058419243986254296,
      "share_using": 0.12371134020618557,
      "n_firms": 291
     }
    ]
   },
   {
    "code": "33",
    "name": "Manufacturing (metals, machines and electronics)",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.8261904761904761,
      "share_talks": 0.09047619047619047,
      "share_testing": 0.01904761904761905,
      "share_using": 0.06428571428571428,
      "n_firms": 420
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.8255813953488372,
      "share_talks": 0.08372093023255814,
      "share_testing": 0.030232558139534883,
      "share_using": 0.06046511627906977,
      "n_firms": 430
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.8430913348946136,
      "share_talks": 0.09133489461358314,
      "share_testing": 0.0117096018735363,
      "share_using": 0.053864168618266976,
      "n_firms": 427
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.8375870069605569,
      "share_talks": 0.06960556844547564,
      "share_testing": 0.030162412993039442,
      "share_using": 0.06264501160092807,
      "n_firms": 431
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.786046511627907,
      "share_talks": 0.09302325581395349,
      "share_testing": 0.023255813953488372,
      "share_using": 0.09767441860465116,
      "n_firms": 430
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.8646788990825688,
      "share_talks": 0.07110091743119266,
      "share_testing": 0.022935779816513763,
      "share_using": 0.04128440366972477,
      "n_firms": 436
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.8390804597701149,
      "share_talks": 0.08275862068965517,
      "share_testing": 0.009195402298850575,
      "share_using": 0.06896551724137931,
      "n_firms": 435
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.8031319910514542,
      "share_talks": 0.09172259507829977,
      "share_testing": 0.020134228187919462,
      "share_using": 0.08501118568232663,
      "n_firms": 447
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.76,
      "share_talks": 0.09777777777777778,
      "share_testing": 0.028888888888888888,
      "share_using": 0.11333333333333333,
      "n_firms": 450
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.7964989059080962,
      "share_talks": 0.0962800875273523,
      "share_testing": 0.03282275711159737,
      "share_using": 0.07439824945295405,
      "n_firms": 457
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.8169934640522876,
      "share_talks": 0.08932461873638345,
      "share_testing": 0.0196078431372549,
      "share_using": 0.07407407407407407,
      "n_firms": 459
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.7908496732026143,
      "share_talks": 0.09803921568627451,
      "share_testing": 0.017429193899782137,
      "share_using": 0.09368191721132897,
      "n_firms": 459
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.7217391304347827,
      "share_talks": 0.11304347826086956,
      "share_testing": 0.030434782608695653,
      "share_using": 0.13478260869565217,
      "n_firms": 460
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.7883369330453563,
      "share_talks": 0.09719222462203024,
      "share_testing": 0.038876889848812095,
      "share_using": 0.0755939524838013,
      "n_firms": 463
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.8183807439824945,
      "share_talks": 0.08533916849015317,
      "share_testing": 0.019693654266958426,
      "share_using": 0.07658643326039387,
      "n_firms": 457
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.8099352051835853,
      "share_talks": 0.09503239740820735,
      "share_testing": 0.012958963282937365,
      "share_using": 0.08207343412526998,
      "n_firms": 463
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.7006507592190889,
      "share_talks": 0.1301518438177874,
      "share_testing": 0.019522776572668113,
      "share_using": 0.14967462039045554,
      "n_firms": 461
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.738562091503268,
      "share_talks": 0.12200435729847495,
      "share_testing": 0.0392156862745098,
      "share_using": 0.10021786492374728,
      "n_firms": 459
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.6704035874439462,
      "share_talks": 0.14349775784753363,
      "share_testing": 0.033632286995515695,
      "share_using": 0.15246636771300448,
      "n_firms": 446
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.661504424778761,
      "share_talks": 0.12831858407079647,
      "share_testing": 0.04424778761061947,
      "share_using": 0.16592920353982302,
      "n_firms": 452
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.4330357142857143,
      "share_talks": 0.2767857142857143,
      "share_testing": 0.03571428571428571,
      "share_using": 0.2544642857142857,
      "n_firms": 448
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.5327313769751693,
      "share_talks": 0.22799097065462753,
      "share_testing": 0.06320541760722348,
      "share_using": 0.17607223476297967,
      "n_firms": 443
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.517162471395881,
      "share_talks": 0.2334096109839817,
      "share_testing": 0.038901601830663615,
      "share_using": 0.21052631578947367,
      "n_firms": 437
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.5113636363636364,
      "share_talks": 0.22272727272727272,
      "share_testing": 0.05227272727272727,
      "share_using": 0.21363636363636362,
      "n_firms": 440
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.26229508196721313,
      "share_talks": 0.3793911007025761,
      "share_testing": 0.05620608899297424,
      "share_using": 0.30210772833723654,
      "n_firms": 427
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.5105882352941177,
      "share_talks": 0.2235294117647059,
      "share_testing": 0.03529411764705882,
      "share_using": 0.23058823529411765,
      "n_firms": 425
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.43478260869565216,
      "share_talks": 0.24879227053140096,
      "share_testing": 0.07971014492753623,
      "share_using": 0.23671497584541062,
      "n_firms": 414
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.36342042755344417,
      "share_talks": 0.28741092636579574,
      "share_testing": 0.07600950118764846,
      "share_using": 0.27315914489311166,
      "n_firms": 421
     }
    ]
   },
   {
    "code": "42",
    "name": "Wholesale trade",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.9104477611940298,
      "share_talks": 0.05970149253731343,
      "share_testing": 0.029850746268656716,
      "share_using": 0.0,
      "n_firms": 67
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.9558823529411765,
      "share_talks": 0.029411764705882353,
      "share_testing": 0.0,
      "share_using": 0.014705882352941176,
      "n_firms": 68
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.8955223880597015,
      "share_talks": 0.014925373134328358,
      "share_testing": 0.05970149253731343,
      "share_using": 0.029850746268656716,
      "n_firms": 67
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.8714285714285714,
      "share_talks": 0.05714285714285714,
      "share_testing": 0.02857142857142857,
      "share_using": 0.04285714285714286,
      "n_firms": 70
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.9,
      "share_talks": 0.05714285714285714,
      "share_testing": 0.0,
      "share_using": 0.04285714285714286,
      "n_firms": 70
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.9558823529411765,
      "share_talks": 0.029411764705882353,
      "share_testing": 0.0,
      "share_using": 0.014705882352941176,
      "n_firms": 68
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.9714285714285714,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.02857142857142857,
      "n_firms": 70
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.9428571428571428,
      "share_talks": 0.014285714285714285,
      "share_testing": 0.014285714285714285,
      "share_using": 0.02857142857142857,
      "n_firms": 70
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.9014084507042254,
      "share_talks": 0.028169014084507043,
      "share_testing": 0.028169014084507043,
      "share_using": 0.04225352112676056,
      "n_firms": 71
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.9154929577464789,
      "share_talks": 0.028169014084507043,
      "share_testing": 0.014084507042253521,
      "share_using": 0.04225352112676056,
      "n_firms": 71
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.8714285714285714,
      "share_talks": 0.07142857142857142,
      "share_testing": 0.04285714285714286,
      "share_using": 0.014285714285714285,
      "n_firms": 70
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.9166666666666666,
      "share_talks": 0.027777777777777776,
      "share_testing": 0.013888888888888888,
      "share_using": 0.041666666666666664,
      "n_firms": 72
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.875,
      "share_talks": 0.041666666666666664,
      "share_testing": 0.027777777777777776,
      "share_using": 0.05555555555555555,
      "n_firms": 72
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.9295774647887324,
      "share_talks": 0.04225352112676056,
      "share_testing": 0.0,
      "share_using": 0.028169014084507043,
      "n_firms": 71
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.9142857142857143,
      "share_talks": 0.014285714285714285,
      "share_testing": 0.014285714285714285,
      "share_using": 0.05714285714285714,
      "n_firms": 70
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.9166666666666666,
      "share_talks": 0.013888888888888888,
      "share_testing": 0.0,
      "share_using": 0.06944444444444445,
      "n_firms": 72
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.8169014084507042,
      "share_talks": 0.056338028169014086,
      "share_testing": 0.028169014084507043,
      "share_using": 0.09859154929577464,
      "n_firms": 71
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.8732394366197183,
      "share_talks": 0.028169014084507043,
      "share_testing": 0.056338028169014086,
      "share_using": 0.04225352112676056,
      "n_firms": 71
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.7246376811594203,
      "share_talks": 0.14492753623188406,
      "share_testing": 0.014492753623188406,
      "share_using": 0.11594202898550725,
      "n_firms": 69
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.7857142857142857,
      "share_talks": 0.12857142857142856,
      "share_testing": 0.02857142857142857,
      "share_using": 0.05714285714285714,
      "n_firms": 70
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.5652173913043478,
      "share_talks": 0.2028985507246377,
      "share_testing": 0.10144927536231885,
      "share_using": 0.13043478260869565,
      "n_firms": 69
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.6911764705882353,
      "share_talks": 0.058823529411764705,
      "share_testing": 0.08823529411764706,
      "share_using": 0.16176470588235295,
      "n_firms": 68
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.6470588235294118,
      "share_talks": 0.07352941176470588,
      "share_testing": 0.1323529411764706,
      "share_using": 0.14705882352941177,
      "n_firms": 68
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.6461538461538462,
      "share_talks": 0.2,
      "share_testing": 0.06153846153846154,
      "share_using": 0.09230769230769231,
      "n_firms": 65
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.34328358208955223,
      "share_talks": 0.43283582089552236,
      "share_testing": 0.029850746268656716,
      "share_using": 0.19402985074626866,
      "n_firms": 67
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.6666666666666666,
      "share_talks": 0.10606060606060606,
      "share_testing": 0.10606060606060606,
      "share_using": 0.12121212121212122,
      "n_firms": 66
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.5909090909090909,
      "share_talks": 0.10606060606060606,
      "share_testing": 0.13636363636363635,
      "share_using": 0.16666666666666666,
      "n_firms": 66
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.47540983606557374,
      "share_talks": 0.22950819672131148,
      "share_testing": 0.04918032786885246,
      "share_using": 0.2459016393442623,
      "n_firms": 61
     }
    ]
   },
   {
    "code": "44",
    "name": "Retail (cars, building supplies and food)",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.8181818181818182,
      "share_talks": 0.030303030303030304,
      "share_testing": 0.06060606060606061,
      "share_using": 0.09090909090909091,
      "n_firms": 33
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.8823529411764706,
      "share_talks": 0.0,
      "share_testing": 0.029411764705882353,
      "share_using": 0.08823529411764706,
      "n_firms": 34
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.8611111111111112,
      "share_talks": 0.027777777777777776,
      "share_testing": 0.0,
      "share_using": 0.1111111111111111,
      "n_firms": 36
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.8055555555555556,
      "share_talks": 0.05555555555555555,
      "share_testing": 0.027777777777777776,
      "share_using": 0.1111111111111111,
      "n_firms": 36
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.8108108108108109,
      "share_talks": 0.08108108108108109,
      "share_testing": 0.08108108108108109,
      "share_using": 0.02702702702702703,
      "n_firms": 37
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.918918918918919,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.08108108108108109,
      "n_firms": 37
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.7368421052631579,
      "share_talks": 0.02631578947368421,
      "share_testing": 0.07894736842105263,
      "share_using": 0.15789473684210525,
      "n_firms": 38
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.8421052631578947,
      "share_talks": 0.02631578947368421,
      "share_testing": 0.02631578947368421,
      "share_using": 0.10526315789473684,
      "n_firms": 38
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.8461538461538461,
      "share_talks": 0.07692307692307693,
      "share_testing": 0.02564102564102564,
      "share_using": 0.05128205128205128,
      "n_firms": 39
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.8461538461538461,
      "share_talks": 0.02564102564102564,
      "share_testing": 0.02564102564102564,
      "share_using": 0.10256410256410256,
      "n_firms": 39
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.8157894736842105,
      "share_talks": 0.0,
      "share_testing": 0.02631578947368421,
      "share_using": 0.15789473684210525,
      "n_firms": 38
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.7692307692307693,
      "share_talks": 0.02564102564102564,
      "share_testing": 0.07692307692307693,
      "share_using": 0.1282051282051282,
      "n_firms": 39
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.7435897435897436,
      "share_talks": 0.1282051282051282,
      "share_testing": 0.0,
      "share_using": 0.1282051282051282,
      "n_firms": 39
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.8461538461538461,
      "share_talks": 0.02564102564102564,
      "share_testing": 0.02564102564102564,
      "share_using": 0.10256410256410256,
      "n_firms": 39
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.8947368421052632,
      "share_talks": 0.0,
      "share_testing": 0.05263157894736842,
      "share_using": 0.05263157894736842,
      "n_firms": 38
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.8717948717948718,
      "share_talks": 0.0,
      "share_testing": 0.07692307692307693,
      "share_using": 0.05128205128205128,
      "n_firms": 39
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.7435897435897436,
      "share_talks": 0.05128205128205128,
      "share_testing": 0.0,
      "share_using": 0.20512820512820512,
      "n_firms": 39
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.7567567567567568,
      "share_talks": 0.02702702702702703,
      "share_testing": 0.05405405405405406,
      "share_using": 0.16216216216216217,
      "n_firms": 37
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.7105263157894737,
      "share_talks": 0.05263157894736842,
      "share_testing": 0.02631578947368421,
      "share_using": 0.21052631578947367,
      "n_firms": 38
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.6842105263157895,
      "share_talks": 0.10526315789473684,
      "share_testing": 0.07894736842105263,
      "share_using": 0.13157894736842105,
      "n_firms": 38
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.5526315789473685,
      "share_talks": 0.18421052631578946,
      "share_testing": 0.05263157894736842,
      "share_using": 0.21052631578947367,
      "n_firms": 38
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.7297297297297297,
      "share_talks": 0.08108108108108109,
      "share_testing": 0.08108108108108109,
      "share_using": 0.10810810810810811,
      "n_firms": 37
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.8108108108108109,
      "share_talks": 0.02702702702702703,
      "share_testing": 0.08108108108108109,
      "share_using": 0.08108108108108109,
      "n_firms": 37
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.6666666666666666,
      "share_talks": 0.027777777777777776,
      "share_testing": 0.027777777777777776,
      "share_using": 0.2777777777777778,
      "n_firms": 36
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.42857142857142855,
      "share_talks": 0.14285714285714285,
      "share_testing": 0.05714285714285714,
      "share_using": 0.37142857142857144,
      "n_firms": 35
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.6666666666666666,
      "share_talks": 0.05555555555555555,
      "share_testing": 0.08333333333333333,
      "share_using": 0.19444444444444445,
      "n_firms": 36
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.5277777777777778,
      "share_talks": 0.05555555555555555,
      "share_testing": 0.1388888888888889,
      "share_using": 0.2777777777777778,
      "n_firms": 36
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.3611111111111111,
      "share_talks": 0.1111111111111111,
      "share_testing": 0.1111111111111111,
      "share_using": 0.4166666666666667,
      "n_firms": 36
     }
    ]
   },
   {
    "code": "45",
    "name": "Retail (general stores and other shops)",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.8518518518518519,
      "share_talks": 0.037037037037037035,
      "share_testing": 0.037037037037037035,
      "share_using": 0.07407407407407407,
      "n_firms": 54
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.8909090909090909,
      "share_talks": 0.03636363636363636,
      "share_testing": 0.0,
      "share_using": 0.07272727272727272,
      "n_firms": 55
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.8727272727272727,
      "share_talks": 0.01818181818181818,
      "share_testing": 0.01818181818181818,
      "share_using": 0.09090909090909091,
      "n_firms": 55
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.8421052631578947,
      "share_talks": 0.03508771929824561,
      "share_testing": 0.05263157894736842,
      "share_using": 0.07017543859649122,
      "n_firms": 57
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.7818181818181819,
      "share_talks": 0.09090909090909091,
      "share_testing": 0.05454545454545454,
      "share_using": 0.07272727272727272,
      "n_firms": 55
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.9464285714285714,
      "share_talks": 0.03571428571428571,
      "share_testing": 0.017857142857142856,
      "share_using": 0.0,
      "n_firms": 56
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.8771929824561403,
      "share_talks": 0.03508771929824561,
      "share_testing": 0.017543859649122806,
      "share_using": 0.07017543859649122,
      "n_firms": 57
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.8813559322033898,
      "share_talks": 0.01694915254237288,
      "share_testing": 0.01694915254237288,
      "share_using": 0.0847457627118644,
      "n_firms": 59
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.8064516129032258,
      "share_talks": 0.08064516129032258,
      "share_testing": 0.016129032258064516,
      "share_using": 0.0967741935483871,
      "n_firms": 62
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.9365079365079365,
      "share_talks": 0.015873015873015872,
      "share_testing": 0.0,
      "share_using": 0.047619047619047616,
      "n_firms": 63
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.859375,
      "share_talks": 0.046875,
      "share_testing": 0.015625,
      "share_using": 0.078125,
      "n_firms": 64
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.875,
      "share_talks": 0.03125,
      "share_testing": 0.0625,
      "share_using": 0.03125,
      "n_firms": 64
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.765625,
      "share_talks": 0.078125,
      "share_testing": 0.046875,
      "share_using": 0.109375,
      "n_firms": 64
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.8571428571428571,
      "share_talks": 0.031746031746031744,
      "share_testing": 0.015873015873015872,
      "share_using": 0.09523809523809523,
      "n_firms": 63
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.873015873015873,
      "share_talks": 0.07936507936507936,
      "share_testing": 0.015873015873015872,
      "share_using": 0.031746031746031744,
      "n_firms": 63
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.859375,
      "share_talks": 0.046875,
      "share_testing": 0.03125,
      "share_using": 0.0625,
      "n_firms": 64
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.7580645161290323,
      "share_talks": 0.0967741935483871,
      "share_testing": 0.06451612903225806,
      "share_using": 0.08064516129032258,
      "n_firms": 62
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.8095238095238095,
      "share_talks": 0.06349206349206349,
      "share_testing": 0.06349206349206349,
      "share_using": 0.06349206349206349,
      "n_firms": 63
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.7704918032786885,
      "share_talks": 0.04918032786885246,
      "share_testing": 0.04918032786885246,
      "share_using": 0.13114754098360656,
      "n_firms": 61
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.6885245901639344,
      "share_talks": 0.09836065573770492,
      "share_testing": 0.04918032786885246,
      "share_using": 0.16393442622950818,
      "n_firms": 61
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.45614035087719296,
      "share_talks": 0.22807017543859648,
      "share_testing": 0.07017543859649122,
      "share_using": 0.24561403508771928,
      "n_firms": 57
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.6,
      "share_talks": 0.13333333333333333,
      "share_testing": 0.05,
      "share_using": 0.21666666666666667,
      "n_firms": 60
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.7192982456140351,
      "share_talks": 0.08771929824561403,
      "share_testing": 0.07017543859649122,
      "share_using": 0.12280701754385964,
      "n_firms": 57
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.543859649122807,
      "share_talks": 0.21052631578947367,
      "share_testing": 0.07017543859649122,
      "share_using": 0.17543859649122806,
      "n_firms": 57
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.3392857142857143,
      "share_talks": 0.35714285714285715,
      "share_testing": 0.017857142857142856,
      "share_using": 0.2857142857142857,
      "n_firms": 56
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.5714285714285714,
      "share_talks": 0.21428571428571427,
      "share_testing": 0.03571428571428571,
      "share_using": 0.17857142857142858,
      "n_firms": 56
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.6,
      "share_talks": 0.16363636363636364,
      "share_testing": 0.03636363636363636,
      "share_using": 0.2,
      "n_firms": 55
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.4,
      "share_talks": 0.21818181818181817,
      "share_testing": 0.10909090909090909,
      "share_using": 0.2727272727272727,
      "n_firms": 55
     }
    ]
   },
   {
    "code": "48",
    "name": "Transport",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.8,
      "share_talks": 0.1111111111111111,
      "share_testing": 0.044444444444444446,
      "share_using": 0.044444444444444446,
      "n_firms": 45
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.9361702127659575,
      "share_talks": 0.0425531914893617,
      "share_testing": 0.0,
      "share_using": 0.02127659574468085,
      "n_firms": 47
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.9574468085106383,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0425531914893617,
      "n_firms": 47
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.8936170212765957,
      "share_talks": 0.02127659574468085,
      "share_testing": 0.0425531914893617,
      "share_using": 0.0425531914893617,
      "n_firms": 47
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.8297872340425532,
      "share_talks": 0.0425531914893617,
      "share_testing": 0.06382978723404255,
      "share_using": 0.06382978723404255,
      "n_firms": 47
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.9574468085106383,
      "share_talks": 0.02127659574468085,
      "share_testing": 0.0,
      "share_using": 0.02127659574468085,
      "n_firms": 47
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.9361702127659575,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.06382978723404255,
      "n_firms": 47
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.9148936170212766,
      "share_talks": 0.02127659574468085,
      "share_testing": 0.0,
      "share_using": 0.06382978723404255,
      "n_firms": 47
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.8723404255319149,
      "share_talks": 0.0425531914893617,
      "share_testing": 0.0,
      "share_using": 0.0851063829787234,
      "n_firms": 47
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.9183673469387755,
      "share_talks": 0.061224489795918366,
      "share_testing": 0.02040816326530612,
      "share_using": 0.0,
      "n_firms": 49
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.9591836734693877,
      "share_talks": 0.02040816326530612,
      "share_testing": 0.0,
      "share_using": 0.02040816326530612,
      "n_firms": 49
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.9387755102040817,
      "share_talks": 0.02040816326530612,
      "share_testing": 0.02040816326530612,
      "share_using": 0.02040816326530612,
      "n_firms": 49
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.7755102040816326,
      "share_talks": 0.08163265306122448,
      "share_testing": 0.04081632653061224,
      "share_using": 0.10204081632653061,
      "n_firms": 49
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.9591836734693877,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.04081632653061224,
      "n_firms": 49
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.9183673469387755,
      "share_talks": 0.04081632653061224,
      "share_testing": 0.02040816326530612,
      "share_using": 0.02040816326530612,
      "n_firms": 49
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.9591836734693877,
      "share_talks": 0.02040816326530612,
      "share_testing": 0.0,
      "share_using": 0.02040816326530612,
      "n_firms": 49
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.8367346938775511,
      "share_talks": 0.04081632653061224,
      "share_testing": 0.0,
      "share_using": 0.12244897959183673,
      "n_firms": 49
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.9166666666666666,
      "share_talks": 0.0,
      "share_testing": 0.041666666666666664,
      "share_using": 0.041666666666666664,
      "n_firms": 48
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.8333333333333334,
      "share_talks": 0.020833333333333332,
      "share_testing": 0.041666666666666664,
      "share_using": 0.10416666666666667,
      "n_firms": 48
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.8297872340425532,
      "share_talks": 0.0425531914893617,
      "share_testing": 0.02127659574468085,
      "share_using": 0.10638297872340426,
      "n_firms": 47
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.4888888888888889,
      "share_talks": 0.35555555555555557,
      "share_testing": 0.0,
      "share_using": 0.15555555555555556,
      "n_firms": 45
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.8181818181818182,
      "share_talks": 0.09090909090909091,
      "share_testing": 0.022727272727272728,
      "share_using": 0.06818181818181818,
      "n_firms": 44
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.8372093023255814,
      "share_talks": 0.046511627906976744,
      "share_testing": 0.023255813953488372,
      "share_using": 0.09302325581395349,
      "n_firms": 43
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.8095238095238095,
      "share_talks": 0.11904761904761904,
      "share_testing": 0.023809523809523808,
      "share_using": 0.047619047619047616,
      "n_firms": 42
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.11904761904761904,
      "share_talks": 0.5476190476190477,
      "share_testing": 0.047619047619047616,
      "share_using": 0.2857142857142857,
      "n_firms": 42
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.7317073170731707,
      "share_talks": 0.0975609756097561,
      "share_testing": 0.024390243902439025,
      "share_using": 0.14634146341463414,
      "n_firms": 41
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.525,
      "share_talks": 0.175,
      "share_testing": 0.075,
      "share_using": 0.225,
      "n_firms": 40
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.43902439024390244,
      "share_talks": 0.21951219512195122,
      "share_testing": 0.07317073170731707,
      "share_using": 0.2682926829268293,
      "n_firms": 41
     }
    ]
   },
   {
    "code": "51",
    "name": "Information",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.5351351351351351,
      "share_talks": 0.0918918918918919,
      "share_testing": 0.021621621621621623,
      "share_using": 0.35135135135135137,
      "n_firms": 185
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.5555555555555556,
      "share_talks": 0.1164021164021164,
      "share_testing": 0.042328042328042326,
      "share_using": 0.2857142857142857,
      "n_firms": 189
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.5786802030456852,
      "share_talks": 0.09137055837563451,
      "share_testing": 0.08121827411167512,
      "share_using": 0.24873096446700507,
      "n_firms": 197
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.6059113300492611,
      "share_talks": 0.10837438423645321,
      "share_testing": 0.04433497536945813,
      "share_using": 0.2413793103448276,
      "n_firms": 203
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.5049019607843137,
      "share_talks": 0.08333333333333333,
      "share_testing": 0.03431372549019608,
      "share_using": 0.37745098039215685,
      "n_firms": 204
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.6057692307692307,
      "share_talks": 0.1201923076923077,
      "share_testing": 0.02403846153846154,
      "share_using": 0.25,
      "n_firms": 208
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.5879629629629629,
      "share_talks": 0.09722222222222222,
      "share_testing": 0.046296296296296294,
      "share_using": 0.26851851851851855,
      "n_firms": 216
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.5434782608695652,
      "share_talks": 0.08695652173913043,
      "share_testing": 0.05217391304347826,
      "share_using": 0.3173913043478261,
      "n_firms": 230
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.45147679324894513,
      "share_talks": 0.08860759493670886,
      "share_testing": 0.02531645569620253,
      "share_using": 0.4345991561181435,
      "n_firms": 237
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.5447154471544715,
      "share_talks": 0.1016260162601626,
      "share_testing": 0.036585365853658534,
      "share_using": 0.3170731707317073,
      "n_firms": 246
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.5301204819277109,
      "share_talks": 0.12449799196787148,
      "share_testing": 0.04819277108433735,
      "share_using": 0.2971887550200803,
      "n_firms": 249
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.5697211155378487,
      "share_talks": 0.099601593625498,
      "share_testing": 0.04780876494023904,
      "share_using": 0.28286852589641437,
      "n_firms": 251
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.37349397590361444,
      "share_talks": 0.10843373493975904,
      "share_testing": 0.03614457831325301,
      "share_using": 0.4819277108433735,
      "n_firms": 249
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.576,
      "share_talks": 0.112,
      "share_testing": 0.024,
      "share_using": 0.288,
      "n_firms": 250
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.54,
      "share_talks": 0.096,
      "share_testing": 0.048,
      "share_using": 0.316,
      "n_firms": 250
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.5277777777777778,
      "share_talks": 0.15476190476190477,
      "share_testing": 0.04365079365079365,
      "share_using": 0.27380952380952384,
      "n_firms": 252
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.3170731707317073,
      "share_talks": 0.11788617886178862,
      "share_testing": 0.044715447154471545,
      "share_using": 0.5203252032520326,
      "n_firms": 246
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.3179916317991632,
      "share_talks": 0.12133891213389121,
      "share_testing": 0.08786610878661087,
      "share_using": 0.47280334728033474,
      "n_firms": 239
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.2175732217573222,
      "share_talks": 0.14225941422594143,
      "share_testing": 0.09205020920502092,
      "share_using": 0.5481171548117155,
      "n_firms": 239
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.27848101265822783,
      "share_talks": 0.1308016877637131,
      "share_testing": 0.05485232067510549,
      "share_using": 0.5358649789029536,
      "n_firms": 237
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.1471861471861472,
      "share_talks": 0.15151515151515152,
      "share_testing": 0.03896103896103896,
      "share_using": 0.6623376623376623,
      "n_firms": 231
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.18859649122807018,
      "share_talks": 0.13157894736842105,
      "share_testing": 0.07894736842105263,
      "share_using": 0.6008771929824561,
      "n_firms": 228
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.18421052631578946,
      "share_talks": 0.17543859649122806,
      "share_testing": 0.05263157894736842,
      "share_using": 0.5877192982456141,
      "n_firms": 228
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.18859649122807018,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.04824561403508772,
      "share_using": 0.5964912280701754,
      "n_firms": 228
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.08520179372197309,
      "share_talks": 0.17040358744394618,
      "share_testing": 0.04484304932735426,
      "share_using": 0.6995515695067265,
      "n_firms": 223
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.1324200913242009,
      "share_talks": 0.1415525114155251,
      "share_testing": 0.0776255707762557,
      "share_using": 0.6484018264840182,
      "n_firms": 219
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.1050228310502283,
      "share_talks": 0.136986301369863,
      "share_testing": 0.0547945205479452,
      "share_using": 0.7031963470319634,
      "n_firms": 219
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.09345794392523364,
      "share_talks": 0.1542056074766355,
      "share_testing": 0.06074766355140187,
      "share_using": 0.6915887850467289,
      "n_firms": 214
     }
    ]
   },
   {
    "code": "52",
    "name": "Finance and insurance",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.9,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.1,
      "n_firms": 10
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.5,
      "share_talks": 0.3,
      "share_testing": 0.2,
      "share_using": 0.0,
      "n_firms": 10
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.8,
      "share_talks": 0.1,
      "share_testing": 0.0,
      "share_using": 0.1,
      "n_firms": 10
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.6,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.4,
      "n_firms": 10
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.6,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.2,
      "n_firms": 10
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.8,
      "share_talks": 0.1,
      "share_testing": 0.1,
      "share_using": 0.0,
      "n_firms": 10
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.8181818181818182,
      "share_talks": 0.09090909090909091,
      "share_testing": 0.0,
      "share_using": 0.09090909090909091,
      "n_firms": 11
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.5454545454545454,
      "share_talks": 0.18181818181818182,
      "share_testing": 0.09090909090909091,
      "share_using": 0.18181818181818182,
      "n_firms": 11
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.5454545454545454,
      "share_talks": 0.18181818181818182,
      "share_testing": 0.0,
      "share_using": 0.2727272727272727,
      "n_firms": 11
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.8181818181818182,
      "share_talks": 0.09090909090909091,
      "share_testing": 0.0,
      "share_using": 0.09090909090909091,
      "n_firms": 11
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.6666666666666666,
      "share_talks": 0.08333333333333333,
      "share_testing": 0.0,
      "share_using": 0.25,
      "n_firms": 12
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.6666666666666666,
      "share_talks": 0.25,
      "share_testing": 0.0,
      "share_using": 0.08333333333333333,
      "n_firms": 12
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.5833333333333334,
      "share_talks": 0.08333333333333333,
      "share_testing": 0.0,
      "share_using": 0.3333333333333333,
      "n_firms": 12
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.6666666666666666,
      "share_talks": 0.25,
      "share_testing": 0.0,
      "share_using": 0.08333333333333333,
      "n_firms": 12
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.75,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.08333333333333333,
      "share_using": 0.0,
      "n_firms": 12
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.6666666666666666,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.0,
      "share_using": 0.16666666666666666,
      "n_firms": 12
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.4166666666666667,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.5833333333333334,
      "n_firms": 12
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.5833333333333334,
      "share_talks": 0.08333333333333333,
      "share_testing": 0.08333333333333333,
      "share_using": 0.25,
      "n_firms": 12
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.5,
      "share_talks": 0.0,
      "share_testing": 0.08333333333333333,
      "share_using": 0.4166666666666667,
      "n_firms": 12
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.5,
      "share_talks": 0.08333333333333333,
      "share_testing": 0.16666666666666666,
      "share_using": 0.25,
      "n_firms": 12
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.25,
      "share_talks": 0.08333333333333333,
      "share_testing": 0.0,
      "share_using": 0.6666666666666666,
      "n_firms": 12
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.3333333333333333,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.08333333333333333,
      "share_using": 0.4166666666666667,
      "n_firms": 12
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.3333333333333333,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.08333333333333333,
      "share_using": 0.4166666666666667,
      "n_firms": 12
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.5,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.16666666666666666,
      "share_using": 0.16666666666666666,
      "n_firms": 12
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.16666666666666666,
      "share_talks": 0.08333333333333333,
      "share_testing": 0.0,
      "share_using": 0.75,
      "n_firms": 12
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.5833333333333334,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.08333333333333333,
      "share_using": 0.16666666666666666,
      "n_firms": 12
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.5,
      "share_talks": 0.08333333333333333,
      "share_testing": 0.08333333333333333,
      "share_using": 0.3333333333333333,
      "n_firms": 12
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.16666666666666666,
      "share_talks": 0.25,
      "share_testing": 0.16666666666666666,
      "share_using": 0.4166666666666667,
      "n_firms": 12
     }
    ]
   },
   {
    "code": "53",
    "name": "Real estate and rental",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.8125,
      "share_talks": 0.0625,
      "share_testing": 0.0,
      "share_using": 0.125,
      "n_firms": 16
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.8666666666666667,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.13333333333333333,
      "n_firms": 15
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.8,
      "share_talks": 0.0,
      "share_testing": 0.06666666666666667,
      "share_using": 0.13333333333333333,
      "n_firms": 15
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.8666666666666667,
      "share_talks": 0.06666666666666667,
      "share_testing": 0.0,
      "share_using": 0.06666666666666667,
      "n_firms": 15
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.8666666666666667,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.13333333333333333,
      "n_firms": 15
     },
     {
      "quarter": "2020Q2",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 15
     },
     {
      "quarter": "2020Q3",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 15
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.9333333333333333,
      "share_talks": 0.06666666666666667,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 15
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.9333333333333333,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.06666666666666667,
      "n_firms": 15
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.9375,
      "share_talks": 0.0,
      "share_testing": 0.0625,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.9375,
      "share_talks": 0.0,
      "share_testing": 0.0625,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.9375,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0625,
      "n_firms": 16
     },
     {
      "quarter": "2022Q1",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.9375,
      "share_talks": 0.0625,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2022Q3",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2022Q4",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2023Q1",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2023Q2",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.9375,
      "share_talks": 0.0,
      "share_testing": 0.0625,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2023Q4",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.5625,
      "share_talks": 0.375,
      "share_testing": 0.0625,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.875,
      "share_talks": 0.125,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.7333333333333333,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.06666666666666667,
      "n_firms": 15
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.6,
      "share_talks": 0.3333333333333333,
      "share_testing": 0.0,
      "share_using": 0.06666666666666667,
      "n_firms": 15
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.4666666666666667,
      "share_talks": 0.4666666666666667,
      "share_testing": 0.0,
      "share_using": 0.06666666666666667,
      "n_firms": 15
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.5333333333333333,
      "share_talks": 0.26666666666666666,
      "share_testing": 0.0,
      "share_using": 0.2,
      "n_firms": 15
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.5,
      "share_talks": 0.35714285714285715,
      "share_testing": 0.07142857142857142,
      "share_using": 0.07142857142857142,
      "n_firms": 14
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.5,
      "share_talks": 0.2857142857142857,
      "share_testing": 0.07142857142857142,
      "share_using": 0.14285714285714285,
      "n_firms": 14
     }
    ]
   },
   {
    "code": "54",
    "name": "Professional and technical services",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.4406779661016949,
      "share_talks": 0.1694915254237288,
      "share_testing": 0.11864406779661017,
      "share_using": 0.2711864406779661,
      "n_firms": 59
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.6129032258064516,
      "share_talks": 0.1774193548387097,
      "share_testing": 0.04838709677419355,
      "share_using": 0.16129032258064516,
      "n_firms": 62
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.6190476190476191,
      "share_talks": 0.14285714285714285,
      "share_testing": 0.09523809523809523,
      "share_using": 0.14285714285714285,
      "n_firms": 63
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.6825396825396826,
      "share_talks": 0.1111111111111111,
      "share_testing": 0.09523809523809523,
      "share_using": 0.1111111111111111,
      "n_firms": 63
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.43548387096774194,
      "share_talks": 0.22580645161290322,
      "share_testing": 0.03225806451612903,
      "share_using": 0.3064516129032258,
      "n_firms": 62
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.6349206349206349,
      "share_talks": 0.1746031746031746,
      "share_testing": 0.07936507936507936,
      "share_using": 0.1111111111111111,
      "n_firms": 63
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.6153846153846154,
      "share_talks": 0.06153846153846154,
      "share_testing": 0.1076923076923077,
      "share_using": 0.2153846153846154,
      "n_firms": 65
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.6153846153846154,
      "share_talks": 0.13846153846153847,
      "share_testing": 0.046153846153846156,
      "share_using": 0.2,
      "n_firms": 65
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.46153846153846156,
      "share_talks": 0.27692307692307694,
      "share_testing": 0.06153846153846154,
      "share_using": 0.2,
      "n_firms": 65
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.5441176470588235,
      "share_talks": 0.14705882352941177,
      "share_testing": 0.058823529411764705,
      "share_using": 0.25,
      "n_firms": 68
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.6119402985074627,
      "share_talks": 0.13432835820895522,
      "share_testing": 0.029850746268656716,
      "share_using": 0.22388059701492538,
      "n_firms": 67
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.5797101449275363,
      "share_talks": 0.17391304347826086,
      "share_testing": 0.043478260869565216,
      "share_using": 0.2028985507246377,
      "n_firms": 69
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.45454545454545453,
      "share_talks": 0.15151515151515152,
      "share_testing": 0.045454545454545456,
      "share_using": 0.3484848484848485,
      "n_firms": 66
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.5652173913043478,
      "share_talks": 0.17391304347826086,
      "share_testing": 0.057971014492753624,
      "share_using": 0.2028985507246377,
      "n_firms": 69
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.5942028985507246,
      "share_talks": 0.17391304347826086,
      "share_testing": 0.08695652173913043,
      "share_using": 0.14492753623188406,
      "n_firms": 69
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.5942028985507246,
      "share_talks": 0.10144927536231885,
      "share_testing": 0.043478260869565216,
      "share_using": 0.2608695652173913,
      "n_firms": 69
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.44776119402985076,
      "share_talks": 0.22388059701492538,
      "share_testing": 0.029850746268656716,
      "share_using": 0.29850746268656714,
      "n_firms": 67
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.4057971014492754,
      "share_talks": 0.2318840579710145,
      "share_testing": 0.043478260869565216,
      "share_using": 0.3188405797101449,
      "n_firms": 69
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.36231884057971014,
      "share_talks": 0.11594202898550725,
      "share_testing": 0.14492753623188406,
      "share_using": 0.37681159420289856,
      "n_firms": 69
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.3181818181818182,
      "share_talks": 0.18181818181818182,
      "share_testing": 0.16666666666666666,
      "share_using": 0.3333333333333333,
      "n_firms": 66
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.14285714285714285,
      "share_talks": 0.2222222222222222,
      "share_testing": 0.06349206349206349,
      "share_using": 0.5714285714285714,
      "n_firms": 63
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.26153846153846155,
      "share_talks": 0.18461538461538463,
      "share_testing": 0.1076923076923077,
      "share_using": 0.4461538461538462,
      "n_firms": 65
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.23076923076923078,
      "share_talks": 0.2,
      "share_testing": 0.1076923076923077,
      "share_using": 0.46153846153846156,
      "n_firms": 65
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.2153846153846154,
      "share_talks": 0.2,
      "share_testing": 0.16923076923076924,
      "share_using": 0.4153846153846154,
      "n_firms": 65
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.09375,
      "share_talks": 0.140625,
      "share_testing": 0.078125,
      "share_using": 0.6875,
      "n_firms": 64
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.2,
      "share_talks": 0.27692307692307694,
      "share_testing": 0.1076923076923077,
      "share_using": 0.4153846153846154,
      "n_firms": 65
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.18461538461538463,
      "share_talks": 0.16923076923076924,
      "share_testing": 0.09230769230769231,
      "share_using": 0.5538461538461539,
      "n_firms": 65
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.078125,
      "share_talks": 0.265625,
      "share_testing": 0.046875,
      "share_using": 0.609375,
      "n_firms": 64
     }
    ]
   },
   {
    "code": "56",
    "name": "Administrative and support services",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.4838709677419355,
      "share_talks": 0.25806451612903225,
      "share_testing": 0.03225806451612903,
      "share_using": 0.22580645161290322,
      "n_firms": 31
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.5806451612903226,
      "share_talks": 0.1935483870967742,
      "share_testing": 0.0,
      "share_using": 0.22580645161290322,
      "n_firms": 31
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.6451612903225806,
      "share_talks": 0.16129032258064516,
      "share_testing": 0.06451612903225806,
      "share_using": 0.12903225806451613,
      "n_firms": 31
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.7419354838709677,
      "share_talks": 0.06451612903225806,
      "share_testing": 0.03225806451612903,
      "share_using": 0.16129032258064516,
      "n_firms": 31
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.5161290322580645,
      "share_talks": 0.16129032258064516,
      "share_testing": 0.0967741935483871,
      "share_using": 0.22580645161290322,
      "n_firms": 31
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.6333333333333333,
      "share_talks": 0.13333333333333333,
      "share_testing": 0.13333333333333333,
      "share_using": 0.1,
      "n_firms": 30
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.5757575757575758,
      "share_talks": 0.12121212121212122,
      "share_testing": 0.06060606060606061,
      "share_using": 0.24242424242424243,
      "n_firms": 33
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.5882352941176471,
      "share_talks": 0.058823529411764705,
      "share_testing": 0.058823529411764705,
      "share_using": 0.29411764705882354,
      "n_firms": 34
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.38235294117647056,
      "share_talks": 0.20588235294117646,
      "share_testing": 0.058823529411764705,
      "share_using": 0.35294117647058826,
      "n_firms": 34
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.5588235294117647,
      "share_talks": 0.14705882352941177,
      "share_testing": 0.029411764705882353,
      "share_using": 0.2647058823529412,
      "n_firms": 34
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.6176470588235294,
      "share_talks": 0.058823529411764705,
      "share_testing": 0.029411764705882353,
      "share_using": 0.29411764705882354,
      "n_firms": 34
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.47058823529411764,
      "share_talks": 0.08823529411764706,
      "share_testing": 0.11764705882352941,
      "share_using": 0.3235294117647059,
      "n_firms": 34
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.3235294117647059,
      "share_talks": 0.23529411764705882,
      "share_testing": 0.029411764705882353,
      "share_using": 0.4117647058823529,
      "n_firms": 34
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.5588235294117647,
      "share_talks": 0.17647058823529413,
      "share_testing": 0.029411764705882353,
      "share_using": 0.23529411764705882,
      "n_firms": 34
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.5882352941176471,
      "share_talks": 0.20588235294117646,
      "share_testing": 0.029411764705882353,
      "share_using": 0.17647058823529413,
      "n_firms": 34
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.5588235294117647,
      "share_talks": 0.17647058823529413,
      "share_testing": 0.029411764705882353,
      "share_using": 0.23529411764705882,
      "n_firms": 34
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.38235294117647056,
      "share_talks": 0.14705882352941177,
      "share_testing": 0.029411764705882353,
      "share_using": 0.4411764705882353,
      "n_firms": 34
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.45454545454545453,
      "share_talks": 0.06060606060606061,
      "share_testing": 0.0,
      "share_using": 0.48484848484848486,
      "n_firms": 33
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.36363636363636365,
      "share_talks": 0.18181818181818182,
      "share_testing": 0.030303030303030304,
      "share_using": 0.42424242424242425,
      "n_firms": 33
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.3939393939393939,
      "share_talks": 0.030303030303030304,
      "share_testing": 0.12121212121212122,
      "share_using": 0.45454545454545453,
      "n_firms": 33
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.21212121212121213,
      "share_talks": 0.09090909090909091,
      "share_testing": 0.12121212121212122,
      "share_using": 0.5757575757575758,
      "n_firms": 33
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.30303030303030304,
      "share_talks": 0.12121212121212122,
      "share_testing": 0.12121212121212122,
      "share_using": 0.45454545454545453,
      "n_firms": 33
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.24242424242424243,
      "share_talks": 0.12121212121212122,
      "share_testing": 0.18181818181818182,
      "share_using": 0.45454545454545453,
      "n_firms": 33
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.3333333333333333,
      "share_talks": 0.15151515151515152,
      "share_testing": 0.15151515151515152,
      "share_using": 0.36363636363636365,
      "n_firms": 33
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.09375,
      "share_talks": 0.34375,
      "share_testing": 0.0625,
      "share_using": 0.5,
      "n_firms": 32
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.3225806451612903,
      "share_talks": 0.16129032258064516,
      "share_testing": 0.03225806451612903,
      "share_using": 0.4838709677419355,
      "n_firms": 31
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.1875,
      "share_talks": 0.1875,
      "share_testing": 0.25,
      "share_using": 0.375,
      "n_firms": 32
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.16129032258064516,
      "share_talks": 0.22580645161290322,
      "share_testing": 0.0967741935483871,
      "share_using": 0.5161290322580645,
      "n_firms": 31
     }
    ]
   },
   {
    "code": "61",
    "name": "Education",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.4444444444444444,
      "share_talks": 0.1111111111111111,
      "share_testing": 0.0,
      "share_using": 0.4444444444444444,
      "n_firms": 9
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.5555555555555556,
      "share_talks": 0.2222222222222222,
      "share_testing": 0.1111111111111111,
      "share_using": 0.1111111111111111,
      "n_firms": 9
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.5555555555555556,
      "share_talks": 0.0,
      "share_testing": 0.1111111111111111,
      "share_using": 0.3333333333333333,
      "n_firms": 9
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.5555555555555556,
      "share_talks": 0.1111111111111111,
      "share_testing": 0.0,
      "share_using": 0.3333333333333333,
      "n_firms": 9
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.4444444444444444,
      "share_talks": 0.2222222222222222,
      "share_testing": 0.0,
      "share_using": 0.3333333333333333,
      "n_firms": 9
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.8888888888888888,
      "share_talks": 0.0,
      "share_testing": 0.1111111111111111,
      "share_using": 0.0,
      "n_firms": 9
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.8888888888888888,
      "share_talks": 0.1111111111111111,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 9
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.6666666666666666,
      "share_talks": 0.0,
      "share_testing": 0.2222222222222222,
      "share_using": 0.1111111111111111,
      "n_firms": 9
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.5555555555555556,
      "share_talks": 0.1111111111111111,
      "share_testing": 0.0,
      "share_using": 0.3333333333333333,
      "n_firms": 9
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.7,
      "share_talks": 0.2,
      "share_testing": 0.1,
      "share_using": 0.0,
      "n_firms": 10
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.6,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.2,
      "n_firms": 10
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.8,
      "share_talks": 0.1,
      "share_testing": 0.0,
      "share_using": 0.1,
      "n_firms": 10
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.5,
      "share_talks": 0.0,
      "share_testing": 0.1,
      "share_using": 0.4,
      "n_firms": 10
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.8,
      "share_talks": 0.1,
      "share_testing": 0.0,
      "share_using": 0.1,
      "n_firms": 10
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.7,
      "share_talks": 0.1,
      "share_testing": 0.0,
      "share_using": 0.2,
      "n_firms": 10
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.7,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.1,
      "n_firms": 10
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.3,
      "share_talks": 0.4,
      "share_testing": 0.0,
      "share_using": 0.3,
      "n_firms": 10
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.5,
      "share_talks": 0.2,
      "share_testing": 0.2,
      "share_using": 0.1,
      "n_firms": 10
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.5,
      "share_talks": 0.1,
      "share_testing": 0.2,
      "share_using": 0.2,
      "n_firms": 10
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.3,
      "share_talks": 0.3,
      "share_testing": 0.1,
      "share_using": 0.3,
      "n_firms": 10
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.2,
      "share_talks": 0.3,
      "share_testing": 0.1,
      "share_using": 0.4,
      "n_firms": 10
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.3,
      "share_talks": 0.2,
      "share_testing": 0.2,
      "share_using": 0.3,
      "n_firms": 10
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.5,
      "share_talks": 0.2,
      "share_testing": 0.1,
      "share_using": 0.2,
      "n_firms": 10
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.3333333333333333,
      "share_talks": 0.1111111111111111,
      "share_testing": 0.2222222222222222,
      "share_using": 0.3333333333333333,
      "n_firms": 9
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.1111111111111111,
      "share_talks": 0.1111111111111111,
      "share_testing": 0.2222222222222222,
      "share_using": 0.5555555555555556,
      "n_firms": 9
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.3333333333333333,
      "share_talks": 0.3333333333333333,
      "share_testing": 0.1111111111111111,
      "share_using": 0.2222222222222222,
      "n_firms": 9
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.1111111111111111,
      "share_talks": 0.2222222222222222,
      "share_testing": 0.2222222222222222,
      "share_using": 0.4444444444444444,
      "n_firms": 9
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.2222222222222222,
      "share_talks": 0.1111111111111111,
      "share_testing": 0.3333333333333333,
      "share_using": 0.3333333333333333,
      "n_firms": 9
     }
    ]
   },
   {
    "code": "62",
    "name": "Health care",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.75,
      "share_talks": 0.09375,
      "share_testing": 0.0625,
      "share_using": 0.09375,
      "n_firms": 32
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.90625,
      "share_talks": 0.03125,
      "share_testing": 0.0625,
      "share_using": 0.0,
      "n_firms": 32
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.8484848484848485,
      "share_talks": 0.030303030303030304,
      "share_testing": 0.030303030303030304,
      "share_using": 0.09090909090909091,
      "n_firms": 33
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.8823529411764706,
      "share_talks": 0.029411764705882353,
      "share_testing": 0.058823529411764705,
      "share_using": 0.029411764705882353,
      "n_firms": 34
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.6764705882352942,
      "share_talks": 0.058823529411764705,
      "share_testing": 0.058823529411764705,
      "share_using": 0.20588235294117646,
      "n_firms": 34
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.8571428571428571,
      "share_talks": 0.08571428571428572,
      "share_testing": 0.02857142857142857,
      "share_using": 0.02857142857142857,
      "n_firms": 35
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.7837837837837838,
      "share_talks": 0.05405405405405406,
      "share_testing": 0.05405405405405406,
      "share_using": 0.10810810810810811,
      "n_firms": 37
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.7837837837837838,
      "share_talks": 0.02702702702702703,
      "share_testing": 0.02702702702702703,
      "share_using": 0.16216216216216217,
      "n_firms": 37
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.6052631578947368,
      "share_talks": 0.05263157894736842,
      "share_testing": 0.07894736842105263,
      "share_using": 0.2631578947368421,
      "n_firms": 38
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.8292682926829268,
      "share_talks": 0.024390243902439025,
      "share_testing": 0.0,
      "share_using": 0.14634146341463414,
      "n_firms": 41
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.8048780487804879,
      "share_talks": 0.024390243902439025,
      "share_testing": 0.0,
      "share_using": 0.17073170731707318,
      "n_firms": 41
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.8048780487804879,
      "share_talks": 0.04878048780487805,
      "share_testing": 0.04878048780487805,
      "share_using": 0.0975609756097561,
      "n_firms": 41
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.6341463414634146,
      "share_talks": 0.0975609756097561,
      "share_testing": 0.0,
      "share_using": 0.2682926829268293,
      "n_firms": 41
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.7317073170731707,
      "share_talks": 0.04878048780487805,
      "share_testing": 0.07317073170731707,
      "share_using": 0.14634146341463414,
      "n_firms": 41
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.7619047619047619,
      "share_talks": 0.023809523809523808,
      "share_testing": 0.023809523809523808,
      "share_using": 0.19047619047619047,
      "n_firms": 42
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.7857142857142857,
      "share_talks": 0.047619047619047616,
      "share_testing": 0.047619047619047616,
      "share_using": 0.11904761904761904,
      "n_firms": 42
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.5952380952380952,
      "share_talks": 0.07142857142857142,
      "share_testing": 0.0,
      "share_using": 0.3333333333333333,
      "n_firms": 42
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.7692307692307693,
      "share_talks": 0.10256410256410256,
      "share_testing": 0.02564102564102564,
      "share_using": 0.10256410256410256,
      "n_firms": 39
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.7631578947368421,
      "share_talks": 0.10526315789473684,
      "share_testing": 0.0,
      "share_using": 0.13157894736842105,
      "n_firms": 38
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.8974358974358975,
      "share_talks": 0.02564102564102564,
      "share_testing": 0.02564102564102564,
      "share_using": 0.05128205128205128,
      "n_firms": 39
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.40540540540540543,
      "share_talks": 0.1891891891891892,
      "share_testing": 0.08108108108108109,
      "share_using": 0.32432432432432434,
      "n_firms": 37
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.7368421052631579,
      "share_talks": 0.05263157894736842,
      "share_testing": 0.07894736842105263,
      "share_using": 0.13157894736842105,
      "n_firms": 38
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.7777777777777778,
      "share_talks": 0.08333333333333333,
      "share_testing": 0.05555555555555555,
      "share_using": 0.08333333333333333,
      "n_firms": 36
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.7027027027027027,
      "share_talks": 0.10810810810810811,
      "share_testing": 0.08108108108108109,
      "share_using": 0.10810810810810811,
      "n_firms": 37
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.24324324324324326,
      "share_talks": 0.24324324324324326,
      "share_testing": 0.02702702702702703,
      "share_using": 0.4864864864864865,
      "n_firms": 37
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.5555555555555556,
      "share_talks": 0.1388888888888889,
      "share_testing": 0.1111111111111111,
      "share_using": 0.19444444444444445,
      "n_firms": 36
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.3888888888888889,
      "share_talks": 0.25,
      "share_testing": 0.05555555555555555,
      "share_using": 0.3055555555555556,
      "n_firms": 36
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.5142857142857142,
      "share_talks": 0.08571428571428572,
      "share_testing": 0.2,
      "share_using": 0.2,
      "n_firms": 35
     }
    ]
   },
   {
    "code": "71",
    "name": "Arts, entertainment and recreation",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 13
     },
     {
      "quarter": "2019Q2",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 15
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.8,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.2,
      "n_firms": 15
     },
     {
      "quarter": "2019Q4",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 15
     },
     {
      "quarter": "2020Q1",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 14
     },
     {
      "quarter": "2020Q2",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 15
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.9375,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0625,
      "n_firms": 16
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.9375,
      "share_talks": 0.0,
      "share_testing": 0.0625,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2021Q1",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2021Q2",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.875,
      "share_talks": 0.0,
      "share_testing": 0.0625,
      "share_using": 0.0625,
      "n_firms": 16
     },
     {
      "quarter": "2021Q4",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 15
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.875,
      "share_talks": 0.0625,
      "share_testing": 0.0,
      "share_using": 0.0625,
      "n_firms": 16
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.9375,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0625,
      "n_firms": 16
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.875,
      "share_talks": 0.0625,
      "share_testing": 0.0,
      "share_using": 0.0625,
      "n_firms": 16
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.9375,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0625,
      "n_firms": 16
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.875,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.125,
      "n_firms": 16
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.9375,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0625,
      "n_firms": 16
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.75,
      "share_talks": 0.0625,
      "share_testing": 0.0625,
      "share_using": 0.125,
      "n_firms": 16
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.8125,
      "share_talks": 0.1875,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 16
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.6,
      "share_talks": 0.26666666666666666,
      "share_testing": 0.0,
      "share_using": 0.13333333333333333,
      "n_firms": 15
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.6875,
      "share_talks": 0.125,
      "share_testing": 0.125,
      "share_using": 0.0625,
      "n_firms": 16
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.8666666666666667,
      "share_talks": 0.06666666666666667,
      "share_testing": 0.06666666666666667,
      "share_using": 0.0,
      "n_firms": 15
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.8,
      "share_talks": 0.13333333333333333,
      "share_testing": 0.06666666666666667,
      "share_using": 0.0,
      "n_firms": 15
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.35714285714285715,
      "share_talks": 0.42857142857142855,
      "share_testing": 0.07142857142857142,
      "share_using": 0.14285714285714285,
      "n_firms": 14
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.6666666666666666,
      "share_talks": 0.2,
      "share_testing": 0.06666666666666667,
      "share_using": 0.06666666666666667,
      "n_firms": 15
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.7142857142857143,
      "share_talks": 0.07142857142857142,
      "share_testing": 0.14285714285714285,
      "share_using": 0.07142857142857142,
      "n_firms": 14
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.7142857142857143,
      "share_talks": 0.07142857142857142,
      "share_testing": 0.14285714285714285,
      "share_using": 0.07142857142857142,
      "n_firms": 14
     }
    ]
   },
   {
    "code": "72",
    "name": "Hotels and restaurants",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.95,
      "share_talks": 0.025,
      "share_testing": 0.0,
      "share_using": 0.025,
      "n_firms": 40
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.9230769230769231,
      "share_talks": 0.0,
      "share_testing": 0.05128205128205128,
      "share_using": 0.02564102564102564,
      "n_firms": 39
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.925,
      "share_talks": 0.025,
      "share_testing": 0.025,
      "share_using": 0.025,
      "n_firms": 40
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.9,
      "share_talks": 0.0,
      "share_testing": 0.025,
      "share_using": 0.075,
      "n_firms": 40
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.8780487804878049,
      "share_talks": 0.024390243902439025,
      "share_testing": 0.04878048780487805,
      "share_using": 0.04878048780487805,
      "n_firms": 41
     },
     {
      "quarter": "2020Q2",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 41
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.9512195121951219,
      "share_talks": 0.0,
      "share_testing": 0.04878048780487805,
      "share_using": 0.0,
      "n_firms": 41
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.926829268292683,
      "share_talks": 0.024390243902439025,
      "share_testing": 0.0,
      "share_using": 0.04878048780487805,
      "n_firms": 41
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.8780487804878049,
      "share_talks": 0.04878048780487805,
      "share_testing": 0.024390243902439025,
      "share_using": 0.04878048780487805,
      "n_firms": 41
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.8536585365853658,
      "share_talks": 0.024390243902439025,
      "share_testing": 0.07317073170731707,
      "share_using": 0.04878048780487805,
      "n_firms": 41
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.8571428571428571,
      "share_talks": 0.047619047619047616,
      "share_testing": 0.023809523809523808,
      "share_using": 0.07142857142857142,
      "n_firms": 42
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.8571428571428571,
      "share_talks": 0.023809523809523808,
      "share_testing": 0.07142857142857142,
      "share_using": 0.047619047619047616,
      "n_firms": 42
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.8333333333333334,
      "share_talks": 0.023809523809523808,
      "share_testing": 0.047619047619047616,
      "share_using": 0.09523809523809523,
      "n_firms": 42
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.8809523809523809,
      "share_talks": 0.023809523809523808,
      "share_testing": 0.047619047619047616,
      "share_using": 0.047619047619047616,
      "n_firms": 42
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.8333333333333334,
      "share_talks": 0.047619047619047616,
      "share_testing": 0.07142857142857142,
      "share_using": 0.047619047619047616,
      "n_firms": 42
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.8809523809523809,
      "share_talks": 0.0,
      "share_testing": 0.09523809523809523,
      "share_using": 0.023809523809523808,
      "n_firms": 42
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.8333333333333334,
      "share_talks": 0.047619047619047616,
      "share_testing": 0.047619047619047616,
      "share_using": 0.07142857142857142,
      "n_firms": 42
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.8333333333333334,
      "share_talks": 0.047619047619047616,
      "share_testing": 0.07142857142857142,
      "share_using": 0.047619047619047616,
      "n_firms": 42
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.7317073170731707,
      "share_talks": 0.0975609756097561,
      "share_testing": 0.12195121951219512,
      "share_using": 0.04878048780487805,
      "n_firms": 41
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.8536585365853658,
      "share_talks": 0.04878048780487805,
      "share_testing": 0.04878048780487805,
      "share_using": 0.04878048780487805,
      "n_firms": 41
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.45,
      "share_talks": 0.3,
      "share_testing": 0.075,
      "share_using": 0.175,
      "n_firms": 40
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.725,
      "share_talks": 0.075,
      "share_testing": 0.1,
      "share_using": 0.1,
      "n_firms": 40
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.7,
      "share_talks": 0.1,
      "share_testing": 0.075,
      "share_using": 0.125,
      "n_firms": 40
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.6666666666666666,
      "share_talks": 0.10256410256410256,
      "share_testing": 0.05128205128205128,
      "share_using": 0.1794871794871795,
      "n_firms": 39
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.3076923076923077,
      "share_talks": 0.358974358974359,
      "share_testing": 0.05128205128205128,
      "share_using": 0.28205128205128205,
      "n_firms": 39
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.6410256410256411,
      "share_talks": 0.10256410256410256,
      "share_testing": 0.10256410256410256,
      "share_using": 0.15384615384615385,
      "n_firms": 39
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.5641025641025641,
      "share_talks": 0.1794871794871795,
      "share_testing": 0.1282051282051282,
      "share_using": 0.1282051282051282,
      "n_firms": 39
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.5135135135135135,
      "share_talks": 0.2702702702702703,
      "share_testing": 0.02702702702702703,
      "share_using": 0.1891891891891892,
      "n_firms": 37
     }
    ]
   },
   {
    "code": "81",
    "name": "Other services",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.8,
      "share_talks": 0.0,
      "share_testing": 0.2,
      "share_using": 0.0,
      "n_firms": 5
     },
     {
      "quarter": "2019Q2",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 5
     },
     {
      "quarter": "2019Q3",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 6
     },
     {
      "quarter": "2019Q4",
      "share_none": 1.0,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 6
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.8333333333333334,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.16666666666666666,
      "n_firms": 6
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.8,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 5
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.8333333333333334,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 6
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.8333333333333334,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 6
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.8571428571428571,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.14285714285714285,
      "n_firms": 7
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.8571428571428571,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.14285714285714285,
      "n_firms": 7
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.8571428571428571,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.14285714285714285,
      "n_firms": 7
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.8571428571428571,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.14285714285714285,
      "n_firms": 7
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.8571428571428571,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.14285714285714285,
      "n_firms": 7
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.8571428571428571,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.14285714285714285,
      "n_firms": 7
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.8571428571428571,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.14285714285714285,
      "n_firms": 7
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.7142857142857143,
      "share_talks": 0.0,
      "share_testing": 0.14285714285714285,
      "share_using": 0.14285714285714285,
      "n_firms": 7
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.8571428571428571,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.14285714285714285,
      "n_firms": 7
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.8571428571428571,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.14285714285714285,
      "n_firms": 7
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.7142857142857143,
      "share_talks": 0.2857142857142857,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 7
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.7142857142857143,
      "share_talks": 0.2857142857142857,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 7
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.8571428571428571,
      "share_talks": 0.0,
      "share_testing": 0.0,
      "share_using": 0.14285714285714285,
      "n_firms": 7
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.8571428571428571,
      "share_talks": 0.14285714285714285,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 7
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.5,
      "share_talks": 0.3333333333333333,
      "share_testing": 0.0,
      "share_using": 0.16666666666666666,
      "n_firms": 6
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.6666666666666666,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.0,
      "share_using": 0.16666666666666666,
      "n_firms": 6
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.3333333333333333,
      "share_talks": 0.3333333333333333,
      "share_testing": 0.16666666666666666,
      "share_using": 0.16666666666666666,
      "n_firms": 6
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.8333333333333334,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 6
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.5,
      "share_talks": 0.3333333333333333,
      "share_testing": 0.0,
      "share_using": 0.16666666666666666,
      "n_firms": 6
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.0,
      "share_talks": 0.3333333333333333,
      "share_testing": 0.16666666666666666,
      "share_using": 0.5,
      "n_firms": 6
     }
    ]
   },
   {
    "code": "99",
    "name": "Not classified",
    "quarters": [
     {
      "quarter": "2019Q1",
      "share_none": 0.8,
      "share_talks": 0.0,
      "share_testing": 0.2,
      "share_using": 0.0,
      "n_firms": 5
     },
     {
      "quarter": "2019Q2",
      "share_none": 0.8,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 5
     },
     {
      "quarter": "2019Q3",
      "share_none": 0.8,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 5
     },
     {
      "quarter": "2019Q4",
      "share_none": 0.8,
      "share_talks": 0.0,
      "share_testing": 0.2,
      "share_using": 0.0,
      "n_firms": 5
     },
     {
      "quarter": "2020Q1",
      "share_none": 0.8,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 5
     },
     {
      "quarter": "2020Q2",
      "share_none": 0.8,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 5
     },
     {
      "quarter": "2020Q3",
      "share_none": 0.6,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.2,
      "n_firms": 5
     },
     {
      "quarter": "2020Q4",
      "share_none": 0.8,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 5
     },
     {
      "quarter": "2021Q1",
      "share_none": 0.6,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.2,
      "n_firms": 5
     },
     {
      "quarter": "2021Q2",
      "share_none": 0.8,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 5
     },
     {
      "quarter": "2021Q3",
      "share_none": 0.8,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 5
     },
     {
      "quarter": "2021Q4",
      "share_none": 0.8333333333333334,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 6
     },
     {
      "quarter": "2022Q1",
      "share_none": 0.8333333333333334,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 6
     },
     {
      "quarter": "2022Q2",
      "share_none": 0.8333333333333334,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 6
     },
     {
      "quarter": "2022Q3",
      "share_none": 0.6,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.2,
      "n_firms": 5
     },
     {
      "quarter": "2022Q4",
      "share_none": 0.6666666666666666,
      "share_talks": 0.3333333333333333,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 6
     },
     {
      "quarter": "2023Q1",
      "share_none": 0.6666666666666666,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.0,
      "share_using": 0.16666666666666666,
      "n_firms": 6
     },
     {
      "quarter": "2023Q2",
      "share_none": 0.8333333333333334,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 6
     },
     {
      "quarter": "2023Q3",
      "share_none": 0.8,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.0,
      "n_firms": 5
     },
     {
      "quarter": "2023Q4",
      "share_none": 0.6666666666666666,
      "share_talks": 0.16666666666666666,
      "share_testing": 0.16666666666666666,
      "share_using": 0.0,
      "n_firms": 6
     },
     {
      "quarter": "2024Q1",
      "share_none": 0.3333333333333333,
      "share_talks": 0.5,
      "share_testing": 0.0,
      "share_using": 0.16666666666666666,
      "n_firms": 6
     },
     {
      "quarter": "2024Q2",
      "share_none": 0.5,
      "share_talks": 0.3333333333333333,
      "share_testing": 0.0,
      "share_using": 0.16666666666666666,
      "n_firms": 6
     },
     {
      "quarter": "2024Q3",
      "share_none": 0.4,
      "share_talks": 0.4,
      "share_testing": 0.0,
      "share_using": 0.2,
      "n_firms": 5
     },
     {
      "quarter": "2024Q4",
      "share_none": 0.4,
      "share_talks": 0.4,
      "share_testing": 0.0,
      "share_using": 0.2,
      "n_firms": 5
     },
     {
      "quarter": "2025Q1",
      "share_none": 0.2,
      "share_talks": 0.6,
      "share_testing": 0.0,
      "share_using": 0.2,
      "n_firms": 5
     },
     {
      "quarter": "2025Q2",
      "share_none": 0.4,
      "share_talks": 0.4,
      "share_testing": 0.0,
      "share_using": 0.2,
      "n_firms": 5
     },
     {
      "quarter": "2025Q3",
      "share_none": 0.4,
      "share_talks": 0.2,
      "share_testing": 0.0,
      "share_using": 0.4,
      "n_firms": 5
     },
     {
      "quarter": "2025Q4",
      "share_none": 0.4,
      "share_talks": 0.2,
      "share_testing": 0.2,
      "share_using": 0.2,
      "n_firms": 5
     }
    ]
   }
  ]
 },
 "margin": {
  "event_quarter": "2022Q4",
  "points": [
   {
    "quarter": "2019Q1",
    "k": -15,
    "beta": -0.014208677624635253,
    "ci_low": -0.032445112479429224,
    "ci_high": 0.004027757230158718,
    "n_firms_high": 508,
    "n_firms_low": 561
   },
   {
    "quarter": "2019Q2",
    "k": -14,
    "beta": -0.018532897850119613,
    "ci_low": -0.03421506870130075,
    "ci_high": -0.0028507269989384784,
    "n_firms_high": 517,
    "n_firms_low": 567
   },
   {
    "quarter": "2019Q3",
    "k": -13,
    "beta": -0.023223793011219455,
    "ci_low": -0.03819794415945603,
    "ci_high": -0.008249641862982882,
    "n_firms_high": 521,
    "n_firms_low": 566
   },
   {
    "quarter": "2019Q4",
    "k": -12,
    "beta": -0.002732054765703825,
    "ci_low": -0.02112988070636493,
    "ci_high": 0.01566577117495728,
    "n_firms_high": 535,
    "n_firms_low": 574
   },
   {
    "quarter": "2020Q1",
    "k": -11,
    "beta": 0.0019088876696054576,
    "ci_low": -0.00992495977234581,
    "ci_high": 0.013742735111556725,
    "n_firms_high": 551,
    "n_firms_low": 574
   },
   {
    "quarter": "2020Q2",
    "k": -10,
    "beta": 0.020904055620385654,
    "ci_low": -0.02320364266691464,
    "ci_high": 0.06501175390768595,
    "n_firms_high": 551,
    "n_firms_low": 574
   },
   {
    "quarter": "2020Q3",
    "k": -9,
    "beta": 0.01620591144760548,
    "ci_low": -0.010671092392405861,
    "ci_high": 0.04308291528761682,
    "n_firms_high": 554,
    "n_firms_low": 574
   },
   {
    "quarter": "2020Q4",
    "k": -8,
    "beta": 0.012141322693442414,
    "ci_low": -0.007949395019090165,
    "ci_high": 0.03223204040597499,
    "n_firms_high": 553,
    "n_firms_low": 577
   },
   {
    "quarter": "2021Q1",
    "k": -7,
    "beta": 0.008830671309639774,
    "ci_low": -0.013310153223358843,
    "ci_high": 0.03097149584263839,
    "n_firms_high": 557,
    "n_firms_low": 582
   },
   {
    "quarter": "2021Q2",
    "k": -6,
    "beta": 0.004695157920445727,
    "ci_low": -0.006114405661753511,
    "ci_high": 0.015504721502644965,
    "n_firms_high": 560,
    "n_firms_low": 584
   },
   {
    "quarter": "2021Q3",
    "k": -5,
    "beta": -0.001643997340930953,
    "ci_low": -0.01425613828184083,
    "ci_high": 0.010968143599978924,
    "n_firms_high": 561,
    "n_firms_low": 585
   },
   {
    "quarter": "2021Q4",
    "k": -4,
    "beta": 0.007569379545608922,
    "ci_low": -0.005266555773624915,
    "ci_high": 0.02040531486484276,
    "n_firms_high": 561,
    "n_firms_low": 584
   },
   {
    "quarter": "2022Q1",
    "k": -3,
    "beta": 0.006165962913518729,
    "ci_low": -0.004936855011908736,
    "ci_high": 0.017268780838946195,
    "n_firms_high": 561,
    "n_firms_low": 583
   },
   {
    "quarter": "2022Q2",
    "k": -2,
    "beta": -0.011682541726697589,
    "ci_low": -0.028199533653405117,
    "ci_high": 0.00483445020000994,
    "n_firms_high": 562,
    "n_firms_low": 584
   },
   {
    "quarter": "2022Q3",
    "k": -1,
    "beta": -0.006397386800945468,
    "ci_low": -0.0242338466341131,
    "ci_high": 0.011439073032222163,
    "n_firms_high": 561,
    "n_firms_low": 584
   },
   {
    "quarter": "2022Q4",
    "k": 0,
    "beta": 0.009971869158097935,
    "ci_low": -0.005253280835297372,
    "ci_high": 0.025197019151493243,
    "n_firms_high": 561,
    "n_firms_low": 583
   },
   {
    "quarter": "2023Q1",
    "k": 1,
    "beta": 0.005159132635514515,
    "ci_low": -0.012395023250096384,
    "ci_high": 0.022713288521125412,
    "n_firms_high": 556,
    "n_firms_low": 577
   },
   {
    "quarter": "2023Q2",
    "k": 2,
    "beta": -0.0010406923128131657,
    "ci_low": -0.01967145952057327,
    "ci_high": 0.017590074894946937,
    "n_firms_high": 551,
    "n_firms_low": 576
   },
   {
    "quarter": "2023Q3",
    "k": 3,
    "beta": 0.007551126463547881,
    "ci_low": -0.012807014530384781,
    "ci_high": 0.02790926745748054,
    "n_firms_high": 542,
    "n_firms_low": 570
   },
   {
    "quarter": "2023Q4",
    "k": 4,
    "beta": 0.022912564526951434,
    "ci_low": -0.0029891699760393464,
    "ci_high": 0.048814299029942214,
    "n_firms_high": 535,
    "n_firms_low": 566
   },
   {
    "quarter": "2024Q1",
    "k": 5,
    "beta": 0.013499053415262216,
    "ci_low": -0.01088190846345744,
    "ci_high": 0.03788001529398187,
    "n_firms_high": 530,
    "n_firms_low": 564
   },
   {
    "quarter": "2024Q2",
    "k": 6,
    "beta": 0.007574044530317026,
    "ci_low": -0.018232417157510946,
    "ci_high": 0.033380506218145,
    "n_firms_high": 528,
    "n_firms_low": 559
   },
   {
    "quarter": "2024Q3",
    "k": 7,
    "beta": 0.02014592763864568,
    "ci_low": -0.006972748889021482,
    "ci_high": 0.04726460416631284,
    "n_firms_high": 519,
    "n_firms_low": 552
   },
   {
    "quarter": "2024Q4",
    "k": 8,
    "beta": 0.027324156373898657,
    "ci_low": -0.0036973406581912865,
    "ci_high": 0.0583456534059886,
    "n_firms_high": 513,
    "n_firms_low": 545
   },
   {
    "quarter": "2025Q1",
    "k": 9,
    "beta": 0.029740233811348517,
    "ci_low": -0.002124586112664171,
    "ci_high": 0.06160505373536121,
    "n_firms_high": 508,
    "n_firms_low": 541
   },
   {
    "quarter": "2025Q2",
    "k": 10,
    "beta": 0.02563471167707823,
    "ci_low": -0.0058521034860898255,
    "ci_high": 0.05712152684024629,
    "n_firms_high": 502,
    "n_firms_low": 537
   },
   {
    "quarter": "2025Q3",
    "k": 11,
    "beta": 0.031409378753935145,
    "ci_low": -0.0033551161552051387,
    "ci_high": 0.06617387366307542,
    "n_firms_high": 494,
    "n_firms_low": 534
   },
   {
    "quarter": "2025Q4",
    "k": 12,
    "beta": 0.050144722521937246,
    "ci_low": 0.013290843136873468,
    "ci_high": 0.08699860190700102,
    "n_firms_high": 477,
    "n_firms_low": 530
   },
   {
    "quarter": "2026Q1",
    "k": 13,
    "beta": 0.04642531702235979,
    "ci_low": 0.008529378949357305,
    "ci_high": 0.08432125509536227,
    "n_firms_high": 472,
    "n_firms_low": 521
   },
   {
    "quarter": "2026Q2",
    "k": 14,
    "beta": 0.03594792165644562,
    "ci_low": 0.00025275984144570995,
    "ci_high": 0.07164308347144553,
    "n_firms_high": 467,
    "n_firms_low": 510
   }
  ],
  "main": {
   "effect": 0.021172862612958275,
   "ci_low": -0.0033909315328106947,
   "ci_high": 0.04573665675872725,
   "p_wild": 0.16031603160316032,
   "mde": 0.03506020176636747,
   "n_firms_high": 563.0,
   "n_firms_low": 588.0
  }
 },
 "payoff": {
  "needed": 0.061860007650815785,
  "usual": 0.03312377564021518,
  "n_stretches": 70,
  "n_reaching": 2,
  "best": {
   "growth": 0.0708774156970462,
   "start_year": 1958,
   "end_year": 1967
  },
  "stretches": [
   {
    "start_year": 1947,
    "end_year": 1956,
    "real_growth": 0.05985390935898249
   },
   {
    "start_year": 1948,
    "end_year": 1957,
    "real_growth": 0.032950283228905475
   },
   {
    "start_year": 1949,
    "end_year": 1958,
    "real_growth": 0.024578639337659025
   },
   {
    "start_year": 1950,
    "end_year": 1959,
    "real_growth": 0.026988711745433713
   },
   {
    "start_year": 1951,
    "end_year": 1960,
    "real_growth": 0.01713528596513547
   },
   {
    "start_year": 1952,
    "end_year": 1961,
    "real_growth": 0.02538837113253023
   },
   {
    "start_year": 1953,
    "end_year": 1962,
    "real_growth": 0.03861182995326673
   },
   {
    "start_year": 1954,
    "end_year": 1963,
    "real_growth": 0.051174648015014146
   },
   {
    "start_year": 1955,
    "end_year": 1964,
    "real_growth": 0.03281631803160456
   },
   {
    "start_year": 1956,
    "end_year": 1965,
    "real_growth": 0.04998160106124594
   },
   {
    "start_year": 1957,
    "end_year": 1966,
    "real_growth": 0.06028581298463487
   },
   {
    "start_year": 1958,
    "end_year": 1967,
    "real_growth": 0.0708774156970462
   },
   {
    "start_year": 1959,
    "end_year": 1968,
    "real_growth": 0.04881296275302405
   },
   {
    "start_year": 1960,
    "end_year": 1969,
    "real_growth": 0.04227475922373203
   },
   {
    "start_year": 1961,
    "end_year": 1970,
    "real_growth": 0.019207931343941498
   },
   {
    "start_year": 1962,
    "end_year": 1971,
    "real_growth": 0.018025037897781315
   },
   {
    "start_year": 1963,
    "end_year": 1972,
    "real_growth": 0.02215873067173879
   },
   {
    "start_year": 1964,
    "end_year": 1973,
    "real_growth": 0.020398550588746067
   },
   {
    "start_year": 1965,
    "end_year": 1974,
    "real_growth": -0.011633565699515902
   },
   {
    "start_year": 1966,
    "end_year": 1975,
    "real_growth": -0.015167680950687878
   },
   {
    "start_year": 1967,
    "end_year": 1976,
    "real_growth": 0.009495222323782304
   },
   {
    "start_year": 1968,
    "end_year": 1977,
    "real_growth": 0.01670927378168452
   },
   {
    "start_year": 1969,
    "end_year": 1978,
    "real_growth": 0.03500765200402256
   },
   {
    "start_year": 1970,
    "end_year": 1979,
    "real_growth": 0.049625129554901504
   },
   {
    "start_year": 1971,
    "end_year": 1980,
    "real_growth": 0.009559234227970004
   },
   {
    "start_year": 1972,
    "end_year": 1981,
    "real_growth": -0.00400470058206337
   },
   {
    "start_year": 1973,
    "end_year": 1982,
    "real_growth": -0.02643198220300247
   },
   {
    "start_year": 1974,
    "end_year": 1983,
    "real_growth": 0.01011767609784009
   },
   {
    "start_year": 1975,
    "end_year": 1984,
    "real_growth": 0.025817330270168748
   },
   {
    "start_year": 1976,
    "end_year": 1985,
    "real_growth": 0.00771330623305877
   },
   {
    "start_year": 1977,
    "end_year": 1986,
    "real_growth": -0.01549270189137486
   },
   {
    "start_year": 1978,
    "end_year": 1987,
    "real_growth": -0.012553348376808438
   },
   {
    "start_year": 1979,
    "end_year": 1988,
    "real_growth": 0.002745109774186849
   },
   {
    "start_year": 1980,
    "end_year": 1989,
    "real_growth": 0.024863301558053053
   },
   {
    "start_year": 1981,
    "end_year": 1990,
    "real_growth": 0.019215453666292515
   },
   {
    "start_year": 1982,
    "end_year": 1991,
    "real_growth": 0.037829310944456074
   },
   {
    "start_year": 1983,
    "end_year": 1992,
    "real_growth": 0.023192673715296985
   },
   {
    "start_year": 1984,
    "end_year": 1993,
    "real_growth": 0.013872480076361438
   },
   {
    "start_year": 1985,
    "end_year": 1994,
    "real_growth": 0.02990427390513406
   },
   {
    "start_year": 1986,
    "end_year": 1995,
    "real_growth": 0.05320028215327022
   },
   {
    "start_year": 1987,
    "end_year": 1996,
    "real_growth": 0.051371408788909445
   },
   {
    "start_year": 1988,
    "end_year": 1997,
    "real_growth": 0.05178101559452175
   },
   {
    "start_year": 1989,
    "end_year": 1998,
    "real_growth": 0.04735875854570537
   },
   {
    "start_year": 1990,
    "end_year": 1999,
    "real_growth": 0.055155307604204395
   },
   {
    "start_year": 1991,
    "end_year": 2000,
    "real_growth": 0.0426528257153711
   },
   {
    "start_year": 1992,
    "end_year": 2001,
    "real_growth": 0.02924825608748094
   },
   {
    "start_year": 1993,
    "end_year": 2002,
    "real_growth": 0.038758907490334504
   },
   {
    "start_year": 1994,
    "end_year": 2003,
    "real_growth": 0.03545873632587071
   },
   {
    "start_year": 1995,
    "end_year": 2004,
    "real_growth": 0.04501832530584271
   },
   {
    "start_year": 1996,
    "end_year": 2005,
    "real_growth": 0.04835051291693615
   },
   {
    "start_year": 1997,
    "end_year": 2006,
    "real_growth": 0.047468779034636865
   },
   {
    "start_year": 1998,
    "end_year": 2007,
    "real_growth": 0.0462513303586114
   },
   {
    "start_year": 1999,
    "end_year": 2008,
    "real_growth": 0.020601125864021963
   },
   {
    "start_year": 2000,
    "end_year": 2009,
    "real_growth": 0.03680450688899484
   },
   {
    "start_year": 2001,
    "end_year": 2010,
    "real_growth": 0.06945347116968259
   },
   {
    "start_year": 2002,
    "end_year": 2011,
    "real_growth": 0.05367025474028542
   },
   {
    "start_year": 2003,
    "end_year": 2012,
    "real_growth": 0.04847377877341397
   },
   {
    "start_year": 2004,
    "end_year": 2013,
    "real_growth": 0.027630681090250686
   },
   {
    "start_year": 2005,
    "end_year": 2014,
    "real_growth": 0.019803126824399664
   },
   {
    "start_year": 2006,
    "end_year": 2015,
    "real_growth": 0.009583974708184506
   },
   {
    "start_year": 2007,
    "end_year": 2016,
    "real_growth": 0.016711338581531843
   },
   {
    "start_year": 2008,
    "end_year": 2017,
    "real_growth": 0.04232431882481702
   },
   {
    "start_year": 2009,
    "end_year": 2018,
    "real_growth": 0.039537286273373606
   },
   {
    "start_year": 2010,
    "end_year": 2019,
    "real_growth": 0.019325837310572247
   },
   {
    "start_year": 2011,
    "end_year": 2020,
    "real_growth": 0.013182107982573354
   },
   {
    "start_year": 2012,
    "end_year": 2021,
    "real_growth": 0.027474487922339863
   },
   {
    "start_year": 2013,
    "end_year": 2022,
    "real_growth": 0.02843511689634104
   },
   {
    "start_year": 2014,
    "end_year": 2023,
    "real_growth": 0.025742952801728558
   },
   {
    "start_year": 2015,
    "end_year": 2024,
    "real_growth": 0.0294800062175804
   },
   {
    "start_year": 2016,
    "end_year": 2025,
    "real_growth": 0.03803037546303045
   }
  ],
  "levels": [
   {
    "year": 1946,
    "profits_busd": 18.243
   },
   {
    "year": 1947,
    "profits_busd": 24.164
   },
   {
    "year": 1948,
    "profits_busd": 31.393
   },
   {
    "year": 1949,
    "profits_busd": 29.058
   },
   {
    "year": 1950,
    "profits_busd": 36.059
   },
   {
    "year": 1951,
    "profits_busd": 41.198
   },
   {
    "year": 1952,
    "profits_busd": 39.665
   },
   {
    "year": 1953,
    "profits_busd": 40.294
   },
   {
    "year": 1954,
    "profits_busd": 39.46
   },
   {
    "year": 1955,
    "profits_busd": 50.168
   },
   {
    "year": 1956,
    "profits_busd": 49.646
   },
   {
    "year": 1957,
    "profits_busd": 49.14
   },
   {
    "year": 1958,
    "profits_busd": 43.857
   },
   {
    "year": 1959,
    "profits_busd": 55.514
   },
   {
    "year": 1960,
    "profits_busd": 54.68
   },
   {
    "year": 1961,
    "profits_busd": 55.945
   },
   {
    "year": 1962,
    "profits_busd": 64.043
   },
   {
    "year": 1963,
    "profits_busd": 70.508
   },
   {
    "year": 1964,
    "profits_busd": 77.708
   },
   {
    "year": 1965,
    "profits_busd": 89.289
   },
   {
    "year": 1966,
    "profits_busd": 96.122
   },
   {
    "year": 1967,
    "profits_busd": 93.866
   },
   {
    "year": 1968,
    "profits_busd": 101.747
   },
   {
    "year": 1969,
    "profits_busd": 98.416
   },
   {
    "year": 1970,
    "profits_busd": 86.244
   },
   {
    "year": 1971,
    "profits_busd": 100.647
   },
   {
    "year": 1972,
    "profits_busd": 117.212
   },
   {
    "year": 1973,
    "profits_busd": 133.39
   },
   {
    "year": 1974,
    "profits_busd": 125.705
   },
   {
    "year": 1975,
    "profits_busd": 138.859
   },
   {
    "year": 1976,
    "profits_busd": 174.338
   },
   {
    "year": 1977,
    "profits_busd": 205.783
   },
   {
    "year": 1978,
    "profits_busd": 238.569
   },
   {
    "year": 1979,
    "profits_busd": 249.216
   },
   {
    "year": 1980,
    "profits_busd": 223.126
   },
   {
    "year": 1981,
    "profits_busd": 245.894
   },
   {
    "year": 1982,
    "profits_busd": 227.756
   },
   {
    "year": 1983,
    "profits_busd": 277.903
   },
   {
    "year": 1984,
    "profits_busd": 337.268
   },
   {
    "year": 1985,
    "profits_busd": 353.078
   },
   {
    "year": 1986,
    "profits_busd": 323.565
   },
   {
    "year": 1987,
    "profits_busd": 370.812
   },
   {
    "year": 1988,
    "profits_busd": 416.243
   },
   {
    "year": 1989,
    "profits_busd": 418.718
   },
   {
    "year": 1990,
    "profits_busd": 419.33
   },
   {
    "year": 1991,
    "profits_busd": 448.742
   },
   {
    "year": 1992,
    "profits_busd": 481.29
   },
   {
    "year": 1993,
    "profits_busd": 530.717
   },
   {
    "year": 1994,
    "profits_busd": 634.091
   },
   {
    "year": 1995,
    "profits_busd": 716.678
   },
   {
    "year": 1996,
    "profits_busd": 803.572
   },
   {
    "year": 1997,
    "profits_busd": 889.866
   },
   {
    "year": 1998,
    "profits_busd": 835.167
   },
   {
    "year": 1999,
    "profits_busd": 866.758
   },
   {
    "year": 2000,
    "profits_busd": 826.41
   },
   {
    "year": 2001,
    "profits_busd": 787.191
   },
   {
    "year": 2002,
    "profits_busd": 930.366
   },
   {
    "year": 2003,
    "profits_busd": 1077.068
   },
   {
    "year": 2004,
    "profits_busd": 1320.544
   },
   {
    "year": 2005,
    "profits_busd": 1530.044
   },
   {
    "year": 2006,
    "profits_busd": 1696.104
   },
   {
    "year": 2007,
    "profits_busd": 1595.804
   },
   {
    "year": 2008,
    "profits_busd": 1345.62
   },
   {
    "year": 2009,
    "profits_busd": 1425.652
   },
   {
    "year": 2010,
    "profits_busd": 1774.475
   },
   {
    "year": 2011,
    "profits_busd": 1862.428
   },
   {
    "year": 2012,
    "profits_busd": 2057.733
   },
   {
    "year": 2013,
    "profits_busd": 2081.14
   },
   {
    "year": 2014,
    "profits_busd": 2212.833
   },
   {
    "year": 2015,
    "profits_busd": 2173.128
   },
   {
    "year": 2016,
    "profits_busd": 2144.311
   },
   {
    "year": 2017,
    "profits_busd": 2225.241
   },
   {
    "year": 2018,
    "profits_busd": 2365.167
   },
   {
    "year": 2019,
    "profits_busd": 2471.321
   },
   {
    "year": 2020,
    "profits_busd": 2411.521
   },
   {
    "year": 2021,
    "profits_busd": 3099.628
   },
   {
    "year": 2022,
    "profits_busd": 3364.658
   },
   {
    "year": 2023,
    "profits_busd": 3580.523
   },
   {
    "year": 2024,
    "profits_busd": 3736.001
   },
   {
    "year": 2025,
    "profits_busd": 4024.962
   }
  ]
 },
 "result_tables": [
  {
   "name": "Question 1, the payoff",
   "tables": [
    {
     "file": "q1_customer_payoff",
     "name": "AI revenue each case needs",
     "rows": 489,
     "in_demo": true
    },
    {
     "file": "q1_required_path",
     "name": "Revenue path to 2035",
     "rows": 36,
     "in_demo": false
    },
    {
     "file": "q1_profit_growth_history",
     "name": "Profit growth, nine-year stretches",
     "rows": 70,
     "in_demo": true
    },
    {
     "file": "q1_profit_levels",
     "name": "US profits each year",
     "rows": 80,
     "in_demo": true
    },
    {
     "file": "q1_profits_and_prices",
     "name": "Profits against share prices",
     "rows": 79,
     "in_demo": false
    },
    {
     "file": "q1_productivity_history",
     "name": "Past productivity growth",
     "rows": 4,
     "in_demo": false
    },
    {
     "file": "q1_base_rate",
     "name": "How often firms grew that fast",
     "rows": 36,
     "in_demo": false
    },
    {
     "file": "q1_base_rate_exceedance",
     "name": "Firms reaching each growth rate",
     "rows": 24,
     "in_demo": false
    },
    {
     "file": "q1_base_rate_level",
     "name": "Sales of the largest firms",
     "rows": 4,
     "in_demo": false
    }
   ]
  },
  {
   "name": "Question 2, use and margins",
   "tables": [
    {
     "file": "stage_by_industry_quarter",
     "name": "AI stages by sector and quarter",
     "rows": 639,
     "in_demo": true
    },
    {
     "file": "q2_adoption",
     "name": "AI stages, exposed against not",
     "rows": 60,
     "in_demo": false
    },
    {
     "file": "q2_hype_gap",
     "name": "Talk against use, by sector",
     "rows": 600,
     "in_demo": false
    },
    {
     "file": "q2_event_coefficients",
     "name": "Margin gap by quarter",
     "rows": 69,
     "in_demo": true
    },
    {
     "file": "q2_main",
     "name": "The main margin result",
     "rows": 3,
     "in_demo": true
    },
    {
     "file": "q2_robustness",
     "name": "Margin result, other versions",
     "rows": 28,
     "in_demo": false
    },
    {
     "file": "q2_usage",
     "name": "Users against non-users",
     "rows": 18,
     "in_demo": false
    },
    {
     "file": "q2_usage_association",
     "name": "Use and revenue per employee",
     "rows": 9,
     "in_demo": false
    },
    {
     "file": "q2_usage_checks",
     "name": "Checks on that link",
     "rows": 9,
     "in_demo": false
    }
   ]
  },
  {
   "name": "Question 3, lenders",
   "tables": [
    {
     "file": "q3_reactions",
     "name": "Price reactions to capex",
     "rows": 40,
     "in_demo": false
    }
   ]
  },
  {
   "name": "The run itself",
   "tables": [
    {
     "file": "spark_scaling",
     "name": "Spark speed test",
     "rows": 8,
     "in_demo": false
    },
    {
     "file": "spark_scaling_prices",
     "name": "Google's prices for the test",
     "rows": 4,
     "in_demo": false
    },
    {
     "file": "llm_runs",
     "name": "Labelling speed and cost",
     "rows": 3,
     "in_demo": true
    }
   ]
  },
  {
   "name": "The paper",
   "tables": [
    {
     "file": "paper_stats",
     "name": "Every test in the paper",
     "rows": 223,
     "in_demo": false
    }
   ]
  }
 ]
};
