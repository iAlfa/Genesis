# References & Data Sources

> **Educational & Non-Distribution Notice:**  
> This bibliography lists the academic papers, preprints, and public datasets studied while building and validating the research modules in this repository. No full-text articles, copyrighted PDFs, book excerpts, or proprietary paywalled materials are stored in or distributed by this repository. Any referenced papers accessed during personal study remain solely for non-commercial educational review under their respective publishers' terms.

---

## Academic Literature (APA 7th Edition)

Bailey, D. H., & López de Prado, M. (2014). The deflated Sharpe ratio: Correcting for selection bias, backtest overfitting, and non-normality. *The Journal of Portfolio Management*, *40*(5), 94–107. https://www.pm-research.com/content/iijpormgmt/40/5/94

Barber, B. M., Lee, Y.-T., Liu, Y.-J., & Odean, T. (2014). The cross-section of speculator skill: Evidence from day trading. *Journal of Financial Markets*, *18*.

Carhart, M. M. (1997). On persistence in mutual fund performance. *The Journal of Finance*, *52*(1), 57–82. https://doi.org/10.1111/j.1540-6261.1997.tb03808.x

Cederburg, S., O'Doherty, M. S., Wang, F., & Yan, X. (2020). On the performance of volatility-managed portfolios. *Journal of Financial Economics*, *138*(1), 95–117. https://ideas.repec.org/a/eee/jfinec/v138y2020i1p95-117.html

Chague, F., De-Losso, R., & Giovannetti, B. (2020). *Day trading for a living?* (Texto para Discussão No. 525). FGV EESP - Escola de Economia de São Paulo. https://repositorio.fgv.br/items/e87d04fc-4b4c-4a56-ab5a-1c84c1afde1b

Devanathan, N., Tzikas, A. E., & Boyd, S. P. (2026). *Simple dynamic stock/bond/gold portfolios*. arXiv. https://arxiv.org/abs/2609.07946

Fama, E. F., & French, K. R. (1993). Common risk factors in the returns on stocks and bonds. *Journal of Financial Economics*, *33*(1), 3–56. https://doi.org/10.1016/0304-405X(93)90023-5

Fama, E. F., & French, K. R. (2015). A five-factor asset pricing model. *Journal of Financial Economics*, *116*(1), 1–22. https://doi.org/10.1016/j.jfineco.2014.10.010

Harvey, C. R., Hoyle, E., Korgaonkar, R., Rattray, S., Sargaison, M., & Van Hemert, O. (2018). The impact of volatility targeting. *The Journal of Portfolio Management*, *45*(1), 14–33. https://doi.org/10.3905/jpm.2018.45.1.014

Jegadeesh, N., & Titman, S. (1993). Returns to buying winners and selling losers: Implications for stock market efficiency. *The Journal of Finance*, *48*(1), 65–91. https://doi.org/10.1111/j.1540-6261.1993.tb04702.x

Jobson, J. D., & Korkie, B. M. (1981). Performance hypothesis testing with the Sharpe and Treynor measures. *The Journal of Finance*, *36*(4), 889–908. https://doi.org/10.1111/j.1540-6261.1981.tb04891.x

Memmel, C. (2003). Performance hypothesis testing with the Sharpe ratio. *Finance Letters*, *1*, 21–23.

Moreira, A., & Muir, T. (2017). Volatility-managed portfolios. *The Journal of Finance*, *72*(4), 1611–1644. https://doi.org/10.1111/jofi.12513

Moskowitz, T. J., Ooi, Y. H., & Pedersen, L. H. (2012). Time series momentum. *Journal of Financial Economics*, *104*(2), 228–250.

---

## Market & Macroeconomic Data Sources

- **Kenneth R. French Data Library** (Dartmouth College) — `Fama/French 5 Factors (2x3)`, `Momentum Factor (Mom)`, `6 Portfolios (2x3)` sorts, and `49 Industry Portfolios` (`1963–2026`). https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html
- **Federal Reserve Economic Data (FRED)** (Federal Reserve Bank of St. Louis) — `DGS10`, `DTB3`, and `CPIAUCSL` macroeconomic series (`1962–2026`). https://fred.stlouisfed.org/
- **Tiingo & Yahoo Finance** — End-of-day ETF adjusted and unadjusted OHLCV price history used for cross-vendor parity verification (`data_foundation/`) and ETF stress tests (`v3/`, `track_stress_lab/`), subject to each provider's terms of service.
