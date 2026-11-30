# Retrieval Eval Results

Graph: `harness_check`
Gold set: `tests/harness/eval_sets/retrieval_gold.yaml`

## Run provenance

- Run at: 2026-11-30T20:01:28+00:00
- Graph: `harness_check`
- Gold graph field: `harness_check`

## Retriever `v2`

- **Macro recall@5:** 90.0%
- **Macro recall@10:** 95.6%
- **Macro MRR:** 0.788
- **Hit rate:** 97.9%
- **Cases scored:** 48 (skipped 0 with empty expected)

| case | k | recall@k | MRR | hit |
| --- | ---: | ---: | ---: | --- |
| abcc3-amplification-canonical | 10 | 100.0% | 1.000 | yes |
| agr2-expression-canonical | 10 | 100.0% | 1.000 | yes |
| akt1-e17k-canonical | 10 | 100.0% | 1.000 | yes |
| akt1-e17k-short-protein | 10 | 100.0% | 1.000 | yes |
| akt1-e17k-long-protein | 10 | 100.0% | 1.000 | yes |
| akt2-expression-canonical | 10 | 100.0% | 1.000 | yes |
| akt3-overexpression-canonical | 10 | 100.0% | 1.000 | yes |
| ar-overexpression-canonical | 10 | 100.0% | 1.000 | yes |
| ass1-underexpression-canonical | 10 | 100.0% | 1.000 | yes |
| brca1-loss-of-function-canonical | 10 | 100.0% | 1.000 | yes |
| brca2-loss-of-function-canonical | 10 | 100.0% | 1.000 | yes |
| brca2-mutation-canonical | 10 | 100.0% | 1.000 | yes |
| ccnd1-amplification-canonical | 10 | 100.0% | 0.500 | yes |
| ccnd1-overexpression-canonical | 10 | 100.0% | 1.000 | yes |
| ccne1-amplification-canonical | 10 | 100.0% | 0.500 | yes |
| ccne1-underexpression-canonical | 10 | 100.0% | 1.000 | yes |
| cdk4-amplification-canonical | 10 | 100.0% | 1.000 | yes |
| cdk4-expression-canonical | 10 | 100.0% | 0.333 | yes |
| cdk6-overexpression-canonical | 10 | 100.0% | 1.000 | yes |
| cdkn1b-cytoplasmic-mislocalization-canonical | 10 | 100.0% | 1.000 | yes |
| cdkn2a-loss-canonical | 10 | 100.0% | 1.000 | yes |
| cdkn2b-loss-canonical | 10 | 100.0% | 1.000 | yes |
| col1a1::pdgfb-fusion-canonical | 10 | 100.0% | 1.000 | yes |
| ctag1b-expression-canonical | 10 | 100.0% | 1.000 | yes |
| eml4::ntrk3-fusion-canonical | 10 | 100.0% | 1.000 | yes |
| erbb2-amplification-canonical | 10 | 40.0% | 1.000 | yes |
| erbb2-d769h-canonical | 10 | 100.0% | 0.200 | yes |
| erbb2-d769h-short-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-d769h-long-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-d769y-canonical | 10 | 100.0% | 0.200 | yes |
| erbb2-d769y-short-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-d769y-long-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-g309a-canonical | 10 | 100.0% | 0.200 | yes |
| erbb2-g309a-short-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-g309a-long-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-g778_p780dup-canonical | 10 | 100.0% | 0.200 | yes |
| erbb2-l755s-canonical | 10 | 100.0% | 0.250 | yes |
| erbb2-l755s-short-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-l755s-long-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-l755w-canonical | 10 | 100.0% | 0.200 | yes |
| erbb2-l755w-short-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-l755w-long-protein | 10 | 100.0% | 1.000 | yes |
| her2-alias-erbb2 | 10 | 50.0% | 1.000 | yes |
| akt1-breast-trials | 10 | 100.0% | 0.500 | yes |
| ccne1-breast-trials | 10 | 100.0% | 0.333 | yes |
| erbb2-breast-trials | 10 | 0.0% | 0.091 | no |
| pik3ca-breast-trials | 10 | 100.0% | 0.167 | yes |
| pten-breast-trials | 10 | 100.0% | 0.143 | yes |

## Retriever `chat_v1`

- **Macro recall@5:** 74.4%
- **Macro recall@10:** 74.4%
- **Macro MRR:** 0.726
- **Hit rate:** 77.1%
- **Cases scored:** 48 (skipped 0 with empty expected)

| case | k | recall@k | MRR | hit |
| --- | ---: | ---: | ---: | --- |
| abcc3-amplification-canonical | 10 | 100.0% | 1.000 | yes |
| agr2-expression-canonical | 10 | 100.0% | 1.000 | yes |
| akt1-e17k-canonical | 10 | 100.0% | 1.000 | yes |
| akt1-e17k-short-protein | 10 | 100.0% | 1.000 | yes |
| akt1-e17k-long-protein | 10 | 100.0% | 1.000 | yes |
| akt2-expression-canonical | 10 | 100.0% | 1.000 | yes |
| akt3-overexpression-canonical | 10 | 100.0% | 1.000 | yes |
| ar-overexpression-canonical | 10 | 100.0% | 1.000 | yes |
| ass1-underexpression-canonical | 10 | 100.0% | 1.000 | yes |
| brca1-loss-of-function-canonical | 10 | 100.0% | 1.000 | yes |
| brca2-loss-of-function-canonical | 10 | 100.0% | 0.500 | yes |
| brca2-mutation-canonical | 10 | 100.0% | 1.000 | yes |
| ccnd1-amplification-canonical | 10 | 100.0% | 0.500 | yes |
| ccnd1-overexpression-canonical | 10 | 100.0% | 1.000 | yes |
| ccne1-amplification-canonical | 10 | 100.0% | 0.500 | yes |
| ccne1-underexpression-canonical | 10 | 100.0% | 1.000 | yes |
| cdk4-amplification-canonical | 10 | 100.0% | 1.000 | yes |
| cdk4-expression-canonical | 10 | 100.0% | 0.333 | yes |
| cdk6-overexpression-canonical | 10 | 100.0% | 1.000 | yes |
| cdkn1b-cytoplasmic-mislocalization-canonical | 10 | 100.0% | 1.000 | yes |
| cdkn2a-loss-canonical | 10 | 100.0% | 1.000 | yes |
| cdkn2b-loss-canonical | 10 | 100.0% | 1.000 | yes |
| col1a1::pdgfb-fusion-canonical | 10 | 100.0% | 1.000 | yes |
| ctag1b-expression-canonical | 10 | 100.0% | 1.000 | yes |
| eml4::ntrk3-fusion-canonical | 10 | 100.0% | 1.000 | yes |
| erbb2-amplification-canonical | 10 | 20.0% | 1.000 | yes |
| erbb2-d769h-canonical | 10 | 0.0% | 0.000 | no |
| erbb2-d769h-short-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-d769h-long-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-d769y-canonical | 10 | 0.0% | 0.000 | no |
| erbb2-d769y-short-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-d769y-long-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-g309a-canonical | 10 | 0.0% | 0.000 | no |
| erbb2-g309a-short-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-g309a-long-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-g778_p780dup-canonical | 10 | 0.0% | 0.000 | no |
| erbb2-l755s-canonical | 10 | 0.0% | 0.000 | no |
| erbb2-l755s-short-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-l755s-long-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-l755w-canonical | 10 | 0.0% | 0.000 | no |
| erbb2-l755w-short-protein | 10 | 100.0% | 1.000 | yes |
| erbb2-l755w-long-protein | 10 | 100.0% | 1.000 | yes |
| her2-alias-erbb2 | 10 | 50.0% | 1.000 | yes |
| akt1-breast-trials | 10 | 0.0% | 0.000 | no |
| ccne1-breast-trials | 10 | 0.0% | 0.000 | no |
| erbb2-breast-trials | 10 | 0.0% | 0.000 | no |
| pik3ca-breast-trials | 10 | 0.0% | 0.000 | no |
| pten-breast-trials | 10 | 0.0% | 0.000 | no |
