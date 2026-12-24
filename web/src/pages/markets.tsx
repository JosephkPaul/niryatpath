import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import type { Schema } from "~/api/client";
import { type OpportunityFilter, queries } from "~/api/queries";
import { Bars } from "~/components/charts";
import { Checkbox, Loaded, Select } from "~/components/common";
import { ProductSearch } from "~/components/product-search";
import { nameOf, useLanguage } from "~/i18n";
import { euroShort, hsCode, percent, share } from "~/lib/format";

type Sort = NonNullable<OpportunityFilter["sort"]>;
const SORTS: Sort[] = ["score", "saving", "market", "india", "growth"];
const STEP = 25;
const EXAMPLES = [
  { code: "610910", en: "Cotton T-shirts", hi: "सूती टी-शर्ट", ta: "பருத்தி டி-ஷர்ட்" },
  { code: "030617", en: "Frozen shrimp", hi: "जमी हुई झींगा", ta: "உறைந்த இறால்" },
  { code: "640399", en: "Leather shoes", hi: "चमड़े के जूते", ta: "தோல் காலணிகள்" },
  { code: "690721", en: "Ceramic tiles", hi: "सिरेमिक टाइल", ta: "செராமிக் டைல்ஸ்" },
  { code: "711319", en: "Gold jewellery", hi: "सोने के गहने", ta: "தங்க நகைகள்" },
  { code: "401110", en: "Car tyres", hi: "कार के टायर", ta: "கார் டயர்கள்" },
] as const;

/** The filter lives in the address, so a filtered list can be shared and the back button works. */
export function MarketsPage() {
  const { t, language } = useLanguage();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [limit, setLimit] = useState(STEP);
  const sector = params.get("sector") ?? "";
  const sort = SORTS.find((candidate) => candidate === params.get("sort")) ?? "score";
  const onlySaving = params.get("saving") !== "0";
  const sectors = useQuery(queries.sectors());
  const list = useQuery({
    ...queries.opportunities({ sector, sort, only_with_saving: onlySaving, limit }),
    placeholderData: keepPreviousData,
  });
  const update = (key: string, value: string) => {
    setLimit(STEP);
    setParams(
      (current) => {
        if (value) current.set(key, value);
        else current.delete(key);
        return current;
      },
      { preventScrollReset: true },
    );
  };
  return (
    <>
      <title>{`${t.nav.markets} – NiryatPath`}</title>
      <section className="hero">
        <h1>{t.markets.title}</h1>
        <p className="lead">{t.markets.lead}</p>
        <ProductSearch onSelect={(hs6) => navigate(`/products/${hs6}`)} />
        <p className="chips">
          <span className="muted">{t.markets.examples}:</span>
          {EXAMPLES.map((example) => (
            <Link key={example.code} to={`/products/${example.code}`} className="chip">
              {example[language]}
            </Link>
          ))}
        </p>
        <p className="chips">
          <span className="muted">{t.markets.calculators}:</span>
          <Link to="/origin" className="chip">
            {t.nav.origin}
          </Link>
          <Link to="/landed-cost" className="chip">
            {t.nav.cost}
          </Link>
        </p>
      </section>
      <section>
        <h2>{t.markets.sectorsTitle}</h2>
        <Loaded query={sectors}>
          {(data) => (
            <Bars
              title={t.markets.sectorsLead}
              bars={data.slice(0, 8).map((item) => ({
                key: item.sector,
                label: (
                  <Link to={`/opportunities?sector=${encodeURIComponent(item.sector)}#list`}>
                    {item.sector}
                  </Link>
                ),
                value: item.yearly_saving_eur,
                text: euroShort(item.yearly_saving_eur, language),
              }))}
            />
          )}
        </Loaded>
      </section>
      <h2 id="list">{t.markets.listTitle}</h2>
      <p className="muted">{t.markets.listLead}</p>
      <div className="fields filters">
        <Select
          label={t.markets.sector}
          value={sector}
          onChange={(value) => update("sector", value)}
          options={[
            { value: "", label: t.markets.allSectors },
            ...(sectors.data ?? []).map((item) => ({ value: item.sector, label: item.sector })),
          ]}
        />
        <Select
          label={t.markets.sort}
          value={sort}
          onChange={(value) => update("sort", value)}
          options={SORTS.map((value) => ({ value, label: t.markets.sorts[value] }))}
        />
        <Checkbox
          label={t.markets.onlySaving}
          checked={onlySaving}
          onChange={(event) => update("saving", event.target.checked ? "" : "0")}
        />
      </div>
      <Loaded query={list}>
        {(page) => (
          <>
            <OpportunityTable items={page.items} />
            <p className="more">
              <span className="muted">{t.markets.count(page.items.length, page.total)}</span>
              {page.items.length < Math.min(page.total, 100) && (
                <button type="button" onClick={() => setLimit(limit + STEP)}>
                  {t.markets.more}
                </button>
              )}
            </p>
          </>
        )}
      </Loaded>
    </>
  );
}

function OpportunityTable({ items }: { items: Schema["OpportunityInfo"][] }) {
  const { t, language } = useLanguage();
  const top = Math.max(...items.map((item) => item.yearly_saving_eur), 1);
  const rate = (value: number | null) => (value === null ? "?" : value === 0 ? t.free : percent(value));
  return (
    <table className="cards">
      <thead>
        <tr>
          <th>{t.markets.product}</th>
          <th className="number">{t.markets.imports}</th>
          <th className="number">{t.markets.india}</th>
          <th className="number">{t.markets.duty}</th>
          <th>{t.markets.saving}</th>
        </tr>
      </thead>
      <tbody>
        {items.map((item) => (
          <tr key={item.hs6}>
            <th scope="row">
              <Link to={`/products/${item.hs6}`}>{nameOf(item, language)}</Link>
              <small>
                HS {hsCode(item.hs6)} · {item.sector}
              </small>
              {item.hs6.startsWith("29") && <small>{t.markets.medicines}</small>}
            </th>
            <td className="number" data-label={t.markets.imports}>
              {euroShort(item.eu_import_eur, language)}
            </td>
            <td className="number" data-label={t.markets.india}>
              {euroShort(item.india_eur, language)} <small>{share(item.india_share)}</small>
            </td>
            <td className="number" data-label={t.markets.duty}>
              {rate(item.today_pct)} → {rate(item.agreement_year5_pct)}
            </td>
            <td data-label={t.markets.saving}>
              <span className="bar-track">
                <span className="bar" style={{ inlineSize: `${(60 * item.yearly_saving_eur) / top}%` }} />
                <span className="bar-value">{euroShort(item.yearly_saving_eur, language)}</span>
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
