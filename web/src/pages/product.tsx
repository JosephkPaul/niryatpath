import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { Link, useParams } from "react-router";
import { api, type Schema } from "~/api/client";
import { queries } from "~/api/queries";
import { Bars, Columns } from "~/components/charts";
import { Checkbox, Loaded, NumberField, Select } from "~/components/common";
import { nameOf, say, sayField, useLanguage } from "~/i18n";
import { hasGsp, periods, type Range, rangeOf, rateToday, shortDescription } from "~/lib/duty";
import { change, day, euro, euroShort, hsCode, percent, share, toNumber } from "~/lib/format";
import { ASSISTANT } from "~/lib/paths";

type Product = Schema["ProductDetails"];
type Line = Schema["LineInfo"];

export function ProductPage() {
  const { code = "" } = useParams();
  const query = useQuery(queries.product(code));
  return <Loaded query={query}>{(product) => <Details key={product.hs6} product={product} />}</Loaded>;
}

export function Tile({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="tile">
      <dt>{label}</dt>
      <dd>
        <strong>{value}</strong>
        {hint && <span>{hint}</span>}
      </dd>
    </div>
  );
}

function Details({ product }: { product: Product }) {
  const { t, language } = useLanguage();
  const code = product.hs6;
  return (
    <>
      <title>{`${nameOf(product, language)} – NiryatPath`}</title>
      <header className="page-head">
        <h1>{nameOf(product, language)}</h1>
        <p className="muted">
          HS {hsCode(code)} · {product.sector}
        </p>
      </header>
      <DutyTiles product={product} />
      <Calculator product={product} />
      <section>
        <h2>{t.product.next}</h2>
        <ul className="links">
          <li>
            <Link to={`/origin?code=${code}`}>{t.product.checkOrigin}</Link>
          </li>
          <li>
            <Link to={`/landed-cost?code=${code}`}>{t.product.compareCost}</Link>
          </li>
          <li>
            <Link to={`/my/plans?code=${code}`}>{t.product.plan}</Link>
          </li>
          <li>
            <Link to={`${ASSISTANT}?code=${code}`}>{t.product.ask}</Link>
          </li>
        </ul>
      </section>
      <Lines product={product} />
      <Rules code={code} />
      <Market product={product} />
    </>
  );
}

function DutyTiles({ product }: { product: Product }) {
  const { t } = useLanguage();
  const { duty, lines, market } = product;
  const rate = (range: Range | null) => {
    if (!range) return t.product.byWeight;
    if (range.max === 0) return t.free;
    return range.min === range.max
      ? percent(range.max)
      : `${Number(range.min.toFixed(2))}–${percent(range.max)}`;
  };
  const today = rangeOf(lines.map(rateToday));
  const normal = rangeOf(lines.map((line) => line.mfn_pct));
  const isFree = today?.max === 0 && !duty.has_other_charges;
  const treatment = t.product.treatment[duty.treatment];
  let todayHint = t.product.normalDuty;
  if (duty.has_other_charges) todayHint = t.product.byWeightHint;
  else if (lines.some(hasGsp)) todayHint = t.product.withGsp(rate(normal));
  return (
    <dl className="tiles">
      <Tile
        label={t.product.dutyToday}
        value={rate(today)}
        hint={isFree && normal?.max === 0 ? undefined : todayHint}
      />
      <Tile
        label={t.product.underAgreement}
        value={isFree ? t.free : treatment.title}
        hint={isFree ? t.product.alreadyFree : treatment.text}
      />
      {market && (
        <Tile label={t.product.indiaShare} value={share(market.india_share)} hint={`${market.trade_year}`} />
      )}
    </dl>
  );
}

function Calculator({ product }: { product: Product }) {
  const { t } = useLanguage();
  const [code, setCode] = useState(product.lines[0]?.code ?? "");
  const [value, setValue] = useState("10,000");
  const [weight, setWeight] = useState("");
  const [usesGsp, setUsesGsp] = useState(true);
  const line = product.lines.find((candidate) => candidate.code === code);
  const needsWeight = line?.mfn_pct === null;
  const body = {
    code,
    value_eur: toNumber(value) ?? 0,
    net_weight_kg: needsWeight ? (toNumber(weight) ?? null) : null,
    uses_gsp: usesGsp,
  };
  const savings = useQuery({
    queryKey: ["savings", body],
    queryFn: () => api.post("/api/v1/savings", { body }),
    enabled: body.value_eur > 0 && (!needsWeight || body.net_weight_kg !== null),
    placeholderData: keepPreviousData,
  });
  if (!line) return null;
  return (
    <section>
      <h2>{t.product.calculator}</h2>
      <div className="panel">
        <div className="fields">
          {product.lines.length > 1 && (
            <Select
              label={t.product.line}
              value={code}
              onChange={setCode}
              options={product.lines.map((option) => ({
                value: option.code,
                label: `${hsCode(option.code)} – ${shortDescription(option.description)}`,
              }))}
            />
          )}
          <NumberField
            label={t.product.value}
            value={value}
            onChange={(event) => setValue(event.target.value)}
          />
          {needsWeight && (
            <NumberField
              label={t.product.weight}
              value={weight}
              onChange={(event) => setWeight(event.target.value)}
            />
          )}
        </div>
        {hasGsp(line) && line.gsp_pct !== line.mfn_pct && (
          <Checkbox
            label={t.product.usesGsp}
            checked={usesGsp}
            onChange={(event) => setUsesGsp(event.target.checked)}
          />
        )}
        {(savings.data || savings.error) && (
          <Loaded query={savings}>
            {(result) => <Savings result={result} today={usesGsp ? rateToday(line) : line.mfn_pct} />}
          </Loaded>
        )}
      </div>
    </section>
  );
}

function Savings({ result, today }: { result: Schema["SavingsResponse"]; today: number | null }) {
  const { t, language } = useLanguage();
  const rows = periods(result.years);
  const last = rows.at(-1);
  const isStaged = rows.length > 1 && today !== null && rows.every((row) => row.rate !== null);
  const todayText = result.today_basis === "GSP" ? result.gsp_duty_text : result.normal_duty_text;
  let message = t.product.savesNothing;
  if (result.first_year_saving_eur > 0) {
    message = t.product.savesFirstYear(euro(result.first_year_saving_eur, language));
  } else if (last && last.saving > 0) {
    message = t.product.savesLater(euro(last.saving, language), last.from);
  }
  return (
    <div aria-live="polite">
      <p className="result">{message}</p>
      {isStaged && (
        <Columns
          title={t.product.chart}
          columns={[
            { key: "today", label: t.product.today, value: today, text: percent(today), isContext: true },
            ...result.years.map((year) => ({
              key: String(year.year),
              label: year.starts.slice(0, 4),
              value: year.duty_pct ?? 0,
              text: year.duty_pct === 0 ? t.free : percent(year.duty_pct ?? 0),
            })),
          ]}
        />
      )}
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>{t.product.year}</th>
              <th className="number">{t.product.rate}</th>
              <th className="number">{t.product.duty}</th>
              <th className="number">{t.product.saving}</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">{t.product.today}</th>
              <td className="number">{todayText}</td>
              <td className="number">{euro(result.today_eur, language)}</td>
              <td className="number">–</td>
            </tr>
            {rows.map((row) => (
              <tr key={row.from}>
                <th scope="row">{row.label}</th>
                <td className="number">{row.text === "Free" ? t.free : row.text}</td>
                <td className="number">{euro(row.duty, language)}</td>
                <td className="number">{row.saving > 0 ? euro(row.saving, language) : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {result.notes.map((note) => (
        <p key={note.en} className="note">
          {say(note, language)}
        </p>
      ))}
    </div>
  );
}

function rateText(line: Line, free: string): string {
  if (line.mfn_pct === null) return line.base_rate;
  const today = rateToday(line);
  return today === 0 ? free : percent(today ?? line.mfn_pct);
}

function Lines({ product }: { product: Product }) {
  const { t, language } = useLanguage();
  return (
    <details>
      <summary>
        {t.product.lines} ({product.lines.length})
      </summary>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>{t.product.code}</th>
              <th>{t.product.description}</th>
              <th className="number">{t.product.dutyToday}</th>
              <th>{t.product.agreement}</th>
            </tr>
          </thead>
          <tbody>
            {product.lines.map((line) => (
              <tr key={line.code}>
                <td className="code">{hsCode(line.code)}</td>
                <td>{shortDescription(line.description)}</td>
                <td className="number">{rateText(line, t.free)}</td>
                <td>
                  {sayField(line.staging, "label", language)}{" "}
                  <small title={line.source}>({line.staging.code})</small>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function Rules({ code }: { code: string }) {
  const { t, language } = useLanguage();
  const query = useQuery(queries.requirements(code));
  return (
    <section id="rules">
      <h2>{t.product.rules}</h2>
      {t.englishOnly && <p className="muted">{t.englishOnly}</p>}
      <Loaded query={query}>
        {(rules) => (
          <div className="rules">
            {rules.map((rule) => (
              <details key={rule.id}>
                <summary>
                  <span>{rule.title}</span>
                  <span className={`tag ${rule.severity}`}>{t.product.severity[rule.severity]}</span>
                  {rule.is_upcoming && rule.applies_from && (
                    <span className="tag upcoming">{t.product.from(day(rule.applies_from, language))}</span>
                  )}
                </summary>
                <p>{rule.summary}</p>
                <p>
                  <strong>{t.product.evidence}:</strong> {rule.evidence.join(", ")}.
                </p>
                <p className="muted">
                  {t.product.who[rule.who]} · {t.source}:{" "}
                  <a href={rule.source_url} target="_blank" rel="noreferrer">
                    {rule.source_label}
                  </a>
                </p>
              </details>
            ))}
          </div>
        )}
      </Loaded>
    </section>
  );
}

function Market({ product }: { product: Product }) {
  const { t, language } = useLanguage();
  const { market } = product;
  const country = new Intl.DisplayNames([language], { type: "region" });
  return (
    <section id="market">
      <h2>{t.product.market}</h2>
      {market ? (
        <>
          <dl className="tiles">
            <Tile
              label={t.product.imports}
              value={euroShort(market.eu_import_eur, language)}
              hint={market.market_growth !== null && `${change(market.market_growth)} ${t.product.growth}`}
            />
            <Tile
              label={t.product.fromIndia}
              value={euroShort(market.india_eur, language)}
              hint={market.india_growth !== null && `${change(market.india_growth)} ${t.product.growth}`}
            />
          </dl>
          <Bars
            title={t.product.marketTitle(market.trade_year)}
            max={1}
            bars={[
              {
                key: "IN",
                label: country.of("IN"),
                value: market.india_share,
                text: share(market.india_share),
              },
              ...(market.top_rival && market.rival_share !== null
                ? [
                    {
                      key: market.top_rival,
                      label: country.of(market.top_rival),
                      value: market.rival_share,
                      text: share(market.rival_share),
                      isContext: true,
                    },
                  ]
                : []),
            ]}
          />
          <p className="note">{t.product.marketNote}</p>
        </>
      ) : (
        <p>{t.product.noMarket}</p>
      )}
    </section>
  );
}
