import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import { queries } from "~/api/queries";
import { Bars } from "~/components/charts";
import { Loaded } from "~/components/common";
import { ProductSearch } from "~/components/product-search";
import { useLanguage } from "~/i18n";
import { day, euroShort } from "~/lib/format";

const EXAMPLES = [
  { code: "610910", en: "Cotton T-shirts", hi: "सूती टी-शर्ट" },
  { code: "030617", en: "Frozen shrimp", hi: "जमी हुई झींगा" },
  { code: "640399", en: "Leather shoes", hi: "चमड़े के जूते" },
  { code: "690721", en: "Ceramic tiles", hi: "सिरेमिक टाइल" },
  { code: "711319", en: "Gold jewellery", hi: "सोने के गहने" },
  { code: "401110", en: "Car tyres", hi: "कार के टायर" },
] as const;
/** The first step is the search field above. */
const STEP_LINKS = ["", "/origin", "/assistant", "/my/documents"];

function News() {
  const { t, language } = useLanguage();
  const { data } = useQuery(queries.agreement());
  if (!data?.news.length) return null;
  return (
    <section>
      <h2>{t.home.news}</h2>
      <ul className="news">
        {data.news.map((item) => (
          <li key={item.url}>
            <a href={item.url} rel="noreferrer" target="_blank" lang="en">
              {item.title}
            </a>
            <p className="muted">
              {[item.source, item.published_on && day(item.published_on, language)]
                .filter(Boolean)
                .join(", ")}
            </p>
            {item.comment && <p lang="en">{item.comment}</p>}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Home() {
  const { t, language } = useLanguage();
  const navigate = useNavigate();
  const sectors = useQuery(queries.sectors());
  return (
    <>
      <title>NiryatPath</title>
      <section className="hero">
        <h1>{t.home.title}</h1>
        <p className="lead">{t.home.lead}</p>
        <ProductSearch onSelect={(hs6) => navigate(`/products/${hs6}`)} />
        <p className="chips">
          <span className="muted">{t.home.examples}:</span>
          {EXAMPLES.map((example) => (
            <Link key={example.code} to={`/products/${example.code}`} className="chip">
              {example[language]}
            </Link>
          ))}
        </p>
      </section>
      <section>
        <h2>{t.home.sectorsTitle}</h2>
        <Loaded query={sectors}>
          {(data) => (
            <Bars
              title={t.home.sectorsLead}
              bars={data.slice(0, 8).map((sector) => ({
                key: sector.sector,
                label: (
                  <Link to={`/opportunities?sector=${encodeURIComponent(sector.sector)}`}>
                    {sector.sector}
                  </Link>
                ),
                value: sector.yearly_saving_eur,
                text: euroShort(sector.yearly_saving_eur, language),
              }))}
            />
          )}
        </Loaded>
      </section>
      <News />
      <section>
        <h2>{t.home.steps}</h2>
        <ol className="steps">
          {t.home.step.map((step, index) => (
            <li key={step.title}>
              {STEP_LINKS[index] ? <Link to={STEP_LINKS[index]}>{step.title}</Link> : step.title}
              <p>{step.text}</p>
            </li>
          ))}
        </ol>
      </section>
    </>
  );
}
