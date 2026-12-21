-- A metric view defines "saving" and "weighted duty" once. The dashboard, Genie and every query then mean the same thing.
--   SELECT `Sector`, MEASURE(`Saving`) FROM market_metrics GROUP BY ALL
USE CATALOG IDENTIFIER(:catalog);
USE SCHEMA IDENTIFIER(:gold);

CREATE OR REPLACE VIEW market_metrics WITH METRICS LANGUAGE YAML AS
$$
version: 1.1
comment: "What the India-EU agreement changes, for products that the EU imports"
source: opportunity
joins:
  - name: chapters
    source: chapter_summary
    'on': source.chapter = chapters.chapter
    rely:
      at_most_one_match: true
fields:
  - name: Sector
    expr: chapters.sector
    synonyms: ["industry", "branch"]
  - name: Chapter
    expr: chapters.chapter_name
  - name: HS code
    expr: source.hs6
    synonyms: ["product code"]
  - name: Strongest rival
    expr: source.top_rival
    comment: "Among Bangladesh, China, Pakistan, Turkey and Viet Nam"
measures:
  - name: Products
    expr: COUNT(1)
  - name: Imports from India
    expr: SUM(source.india_eur)
    comment: "EU imports from India in the latest year, in euro"
  - name: Saving
    expr: SUM(source.yearly_saving_eur)
    comment: "Upper estimate of the duty saved in the first year, in euro"
    synonyms: ["duty saving", "benefit"]
  - name: Share of India
    expr: SUM(source.india_eur) / NULLIF(SUM(source.eu_import_eur), 0)
    comment: "India's share of what the EU imports, 0 to 1"
  - name: Weighted duty today
    expr: SUM(source.india_eur * source.today_pct) / NULLIF(SUM(source.india_eur), 0)
    comment: "What Indian exports pay on average today, in percent"
$$;
