# Synthetic worked example — report excerpt

> **EXAMPLE ONLY.** `SCIVIZ-EXAMPLE-001` is generated synthetic data. This is not an official benchmark case, scientific evidence, or a score.

- Run status: `complete`; case_id: `SCIVIZ-EXAMPLE-001`
- Figures rendered: 3 of 3
- Machine self-checks: 28/28 passed
- Raw rows: 37; cleaned rows: 37; declared missing codes to null: 1
- Duplicate groups flagged (not deleted): 1; outlier values flagged only: 5

## Captions in the example run

- Figure 1. Synthetic outcome by group. Boxes show the median (centre line) and interquartile range (box); whiskers extend to the most extreme observations within 1.5 times the IQR. Jittered points are individual observations. Group counts: Control n=13, DrugA n=12, DrugB n=12. Two-sided Kruskal-Wallis H(2) = 5.138, p = 0.077; epsilon squared = 0.09229; alpha=0.05. Follow-up pairwise tests used Holm adjustment across all pairs; see result.json figure statistics. Declared outliers were retained; missing values were excluded only for this figure. Synthetic data only: these distributions do not describe any drug or real cohort.
- Figure 2. Synthetic outcome against covariate x1. Each point is one source row (37 complete pairs); points are coloured and shaped by Synthetic group. Lines are ordinary least-squares fits over the observed x range only; they do not imply causation. Group-specific correlations and fits use 3 group(s); pooled correlation is descriptive only. Missing pairs and non-numeric values were excluded only for this figure and counted in result.json. Synthetic data only; colour/shape encode the synthetic group. Group fits describe this fixture, not a causal effect.
- Figure 3. Synthetic correlation structure. Pairwise-complete Pearson correlations among 4 variables; each cell gives r, with n ranging from 34 to 37. The colour scale is fixed at -1 to +1 and every numeric r is printed. An asterisk marks Benjamini-Hochberg q < 0.05 across 6 testable pairs. Correlations are descriptive associations and do not establish causation. Largest absolute coefficient: x1 vs x3, r = -0.5058. Synthetic numeric columns only; asterisks mark BH q < 0.05. These are associations in generated rows.

## Annotations actually rendered from the same numbers

**fig1_group_box**

```text
Kruskal-Wallis H(2) = 5.138, p = 0.077; epsilon squared = 0.09229
Pairwise Holm-adjusted results are in the figure table.
```

**fig2_scatter**

```text
Control: r = 0.8218, p < 0.001, n = 13
DrugA: r = 0.6021, p = 0.038, n = 12
DrugB: r = 0.4176, p = 0.177, n = 12
Pooled Pearson r = 0.4971 (descriptive)
```

**fig3_corr**

```text
n pairs testable = 6; range of pairwise n = 34-37
```

## What is not included here

The runtime run also writes PDF/PNG files, raw/clean snapshots, change logs, all plotting CSV tables, manifest.json and result.json. Only SVG (text), captions and an illustrative JSON excerpt are stored inside this text-only submission example; the full generated files stay outside the submitted Skill directory.

