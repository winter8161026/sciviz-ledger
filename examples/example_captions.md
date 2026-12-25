# Figure captions — SCIVIZ-EXAMPLE-001

Each caption below is self-contained and is bound to the structured result and exported files.

## Figure 1 — Synthetic outcome by group

Figure 1. Synthetic outcome by group. Boxes show the median (centre line) and interquartile range (box); whiskers extend to the most extreme observations within 1.5 times the IQR. Jittered points are individual observations. Group counts: Control n=13, DrugA n=12, DrugB n=12. Two-sided Kruskal-Wallis H(2) = 5.138, p = 0.077; epsilon squared = 0.09229; alpha=0.05. Follow-up pairwise tests used Holm adjustment across all pairs; see result.json figure statistics. Declared outliers were retained; missing values were excluded only for this figure. Synthetic data only: these distributions do not describe any drug or real cohort.

**Alt text:** Grouped box strip chart of Synthetic outcome (arbitrary units) across Synthetic group with 3 groups.

**Files:** `figures/fig1_group_box.svg`, `figures/fig1_group_box.pdf`, `figures/fig1_group_box.png`

## Figure 2 — Synthetic outcome against covariate x1

Figure 2. Synthetic outcome against covariate x1. Each point is one source row (37 complete pairs); points are coloured and shaped by Synthetic group. Lines are ordinary least-squares fits over the observed x range only; they do not imply causation. Group-specific correlations and fits use 3 group(s); pooled correlation is descriptive only. Missing pairs and non-numeric values were excluded only for this figure and counted in result.json. Synthetic data only; colour/shape encode the synthetic group. Group fits describe this fixture, not a causal effect.

**Alt text:** Scatter plot of Synthetic outcome (arbitrary units) against Synthetic covariate x1 (arbitrary units) with 37 points and least-squares lines.

**Files:** `figures/fig2_scatter.svg`, `figures/fig2_scatter.pdf`, `figures/fig2_scatter.png`

## Figure 3 — Synthetic correlation structure

Figure 3. Synthetic correlation structure. Pairwise-complete Pearson correlations among 4 variables; each cell gives r, with n ranging from 34 to 37. The colour scale is fixed at -1 to +1 and every numeric r is printed. An asterisk marks Benjamini-Hochberg q < 0.05 across 6 testable pairs. Correlations are descriptive associations and do not establish causation. Largest absolute coefficient: x1 vs x3, r = -0.5058. Synthetic numeric columns only; asterisks mark BH q < 0.05. These are associations in generated rows.

**Alt text:** Heatmap of pearson correlations among 4 variables with numeric values and a fixed -1 to +1 colour scale.

**Files:** `figures/fig3_corr.svg`, `figures/fig3_corr.pdf`, `figures/fig3_corr.png`
