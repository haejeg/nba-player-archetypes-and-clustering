# Report figures

Charts used in the Overleaf report. Each one is the repo's own plotting code, rerun on the
data in `data/` (commit 6e0a6bb). Season-level charts use `SEASON = '25-26'`.

| File | Source |
|---|---|
| eda_correlation.png | notebooks/exploratory-data-analysis/nba_player_archetypes_eda.ipynb |
| shot_zone_profiles.png | notebooks/exploratory-data-analysis/initial_shooting_data_analysis.ipynb |
| winshare_r2.png | notebooks/exploratory-data-analysis/win_share_r2_analysis.ipynb |
| pca_scree.png, pca_pairplot_positions.png | notebooks/exploratory-data-analysis/principal-component-analysis.ipynb |
| kmeans_*.png, gmm_bic.png | notebooks/archetypes/kmeans.ipynb |
| dt_*.png | notebooks/archetypes/percentile-decision-tree.ipynb |
| synergy_offense_profiles.png | notebooks/archetypes/nba_api_kmeans.ipynb |
| anomaly_*.png | `plot_summary`, `plot_season(res, '25-26')`, `plot_repeat_heatmap` in notebooks/anomly-detection/anomaly_pipeline.py |
