import type { ReactNode } from "react";
import { Link } from "react-router";
import type { Schema } from "~/api/client";
import { type Language, nameOf, sayField, useLanguage } from "~/i18n";
import { useAssistantTexts } from "~/i18n/assistant";
import { euro, euroShort, percent, share } from "~/lib/format";

type Result = Schema["ToolResult"];

/** Their work is visible elsewhere: as a step, or as the sources of the answer. */
const WITHOUT_CARD = new Set(["find_product", "search_notes"]);

export function ResultCards({ results }: { results: Result[] }) {
  const cards = results.filter((result) => !WITHOUT_CARD.has(result.tool));
  if (cards.length === 0) return null;
  return (
    <div className="result-cards">
      {cards.map((result, index) => (
        // The same tool can answer twice, and results never change their order.
        // biome-ignore lint/suspicious/noArrayIndexKey: see above
        <ResultCard key={`${result.tool}-${index}`} result={result} />
      ))}
    </div>
  );
}

/** What each tool shows large. `needs` are the fields without which the card says less than the plain one. */
const CARDS: Record<string, { needs: string[]; Body: (props: { result: Result }) => ReactNode }> = {
  duty_savings: { needs: ["years", "today_basis"], Body: DutyBody },
  check_origin: { needs: ["verdict"], Body: OriginBody },
  origin_rule: { needs: ["rules"], Body: RuleBody },
  eu_requirements: { needs: ["requirements"], Body: RequirementsBody },
  landed_cost: { needs: ["today", "under_agreement"], Body: CostBody },
  market_position: { needs: ["eu_import_eur"], Body: MarketBody },
  best_opportunities: { needs: ["items"], Body: OpportunitiesBody },
  service_offer: { needs: ["kind"], Body: ServiceBody },
};

function ResultCard({ result }: { result: Result }) {
  const { language } = useLanguage();
  const texts = useAssistantTexts();
  const data = result.data ?? {};
  const card = CARDS[result.tool];
  const Body = card?.needs.every((field) => data[field] != null) ? card.Body : PlainBody;
  const isPlain = Body === PlainBody;
  return (
    <section className="result-card">
      <h2>{sayField(result, "title", language)}</h2>
      <Body result={result} />
      <div className="card-more">
        {/* A plain card without a sentence would be empty, so it shows its facts openly. */}
        {(result.facts.length > 0 || result.link) && Body !== ServiceBody && (
          <details open={isPlain && !summaryOf(result, language)}>
            <summary>{texts.details}</summary>
            {result.tool === "check_origin" && !isPlain && <Improvements result={result} />}
            <Facts facts={result.facts} />
            {result.link && <Link to={result.link}>{texts.openPage}</Link>}
          </details>
        )}
      </div>
    </section>
  );
}

function summaryOf(result: Result, language: Language): string {
  return sayField({ ...result, summary: result.summary ?? "" }, "summary", language);
}

function Facts({ facts }: { facts: Schema["Fact"][] }) {
  const { language } = useLanguage();
  return (
    <dl>
      {facts.map((fact) => (
        <div key={fact.label + fact.value}>
          <dt>{sayField(fact, "label", language)}</dt>
          <dd>{sayField(fact, "value", language)}</dd>
        </div>
      ))}
    </dl>
  );
}

function Summary({ result }: { result: Result }) {
  const { language } = useLanguage();
  const summary = summaryOf(result, language);
  return summary && <p>{summary}</p>;
}

/** The text of the answer is the summary, so the card only has the conditions. */
function ServiceBody({ result }: { result: Result }) {
  return <Facts facts={result.facts} />;
}

function PlainBody({ result }: { result: Result }) {
  return <Summary result={result} />;
}

function DutyBody({ result }: { result: Result }) {
  const { t, language } = useLanguage();
  const texts = useAssistantTexts().card;
  const data = result.data as Schema["SavingsResponse"];
  const first = data.years[0];
  const last = data.years.at(-1);
  const rate = (text: string) => (text === "Free" ? t.free : text);
  const today = data.today_basis === "GSP" ? data.gsp_duty_text : data.normal_duty_text;
  return (
    <>
      <p className="big">
        {data.first_year_saving_eur > 0
          ? texts.lessDuty(euro(data.first_year_saving_eur, language))
          : last && last.saving > 0
            ? texts.lessDuty(euro(last.saving, language))
            : texts.noSaving}
      </p>
      {data.first_year_saving_eur > 0 ? (
        <p>{texts.onGoods(euro(data.value_eur, language))}</p>
      ) : (
        last && last.saving > 0 && <p>{texts.laterFrom(yearOfSaving(data.years, last.saving))}</p>
      )}
      {first && (
        <FromTo
          from={{ label: texts.today, value: rate(today) }}
          to={{ label: texts.firstDay, value: rate(first.duty_text) }}
        />
      )}
    </>
  );
}

/** The first year in which the buyer saves the full amount. */
function yearOfSaving(years: Schema["YearRow"][], amount: number): string {
  return years.find((year) => year.saving === amount)?.starts.slice(0, 4) ?? "";
}

function FromTo({ from, to }: Record<"from" | "to", { label: string; value: string }>) {
  return (
    <dl className="from-to">
      <div>
        <dt>{from.label}</dt>
        <dd>{from.value}</dd>
      </div>
      <div className="now">
        <dt>{to.label}</dt>
        <dd>{to.value}</dd>
      </div>
    </dl>
  );
}

const VERDICTS = {
  QUALIFIES: { tone: "good", sign: "✓" },
  NEEDS_REVIEW: { tone: "warning", sign: "?" },
  DOES_NOT_QUALIFY: { tone: "bad", sign: "✕" },
} as const;

function OriginBody({ result }: { result: Result }) {
  const texts = useAssistantTexts().card;
  const data = result.data as Schema["OriginCheckResponse"];
  // Without prices there are no figures. An amount that nobody gave us must not appear here.
  const figures = data.figures as Schema["Figures"] | null;
  const foreign = figures?.foreign_share_of_ex_works;
  const { tone, sign } = VERDICTS[data.verdict];
  return (
    <>
      <p className={`big ${tone}`}>
        <span aria-hidden="true">{sign}</span> {texts.verdict[data.verdict]}
      </p>
      <Summary result={result} />
      {foreign != null && <p className="muted">{texts.foreign(percent(foreign))}</p>}
    </>
  );
}

function Improvements({ result }: { result: Result }) {
  const texts = useAssistantTexts().card;
  const { verdict, next_steps: steps = [] } = result.data as Schema["OriginCheckResponse"];
  if (verdict === "QUALIFIES" || steps.length === 0) return null;
  return (
    <>
      <p className="muted">{texts.change}</p>
      <ul className="improvements">
        {steps.map((step) => (
          <li key={step.text}>{step.text}</li>
        ))}
      </ul>
    </>
  );
}

function RuleBody({ result }: { result: Result }) {
  const { language } = useLanguage();
  const texts = useAssistantTexts().card;
  const { rules } = result.data as Schema["OriginRulesResponse"];
  const [rule] = rules;
  const summary = summaryOf(result, language);
  // Several rules mean that the description of the product decides. That needs the summary, or the facts below.
  if (summary || !rule || rules.length > 1) return summary && <p>{summary}</p>;
  return (
    <>
      <p>{rule.options.length > 1 ? texts.ruleMany : texts.ruleOne}</p>
      <ul className="either">
        {rule.options.map((option) => (
          <li key={option} data-or={texts.or}>
            {option}
          </li>
        ))}
      </ul>
    </>
  );
}

function RequirementsBody({ result }: { result: Result }) {
  const { language } = useLanguage();
  const texts = useAssistantTexts().card;
  const { requirements } = result.data as { requirements: Schema["RequirementInfo"][] };
  const required = requirements.filter((rule) => rule.severity === "blocker");
  const shown = (required.length > 0 ? required : requirements).slice(0, 3);
  return (
    <>
      <Summary result={result} />
      {required.length > 0 && <p className="muted">{texts.required}</p>}
      <ul className="required">
        {shown.map((rule) => (
          <li key={rule.id}>{sayField(rule, "title", language)}</li>
        ))}
      </ul>
    </>
  );
}

function CostBody({ result }: { result: Result }) {
  const { language } = useLanguage();
  const texts = useAssistantTexts().card;
  const data = result.data as Schema["LandedCostResponse"];
  return (
    <>
      <p className="big">
        {data.buyer_saves > 0 ? texts.buyerSaves(euro(data.buyer_saves, language)) : texts.sameCost}
      </p>
      <FromTo
        from={{ label: texts.today, value: euro(data.today.landed_cost, language) }}
        to={{ label: texts.agreement, value: euro(data.under_agreement.landed_cost, language) }}
      />
    </>
  );
}

function MarketBody({ result }: { result: Result }) {
  const { language } = useLanguage();
  const texts = useAssistantTexts().card;
  const data = result.data as Schema["OpportunityInfo"];
  return (
    <>
      <p className="big">{texts.imports(euroShort(data.eu_import_eur, language))}</p>
      <p>
        {texts.importsHint}, {data.trade_year}
      </p>
      <p>{texts.indiaShare(share(data.india_share))}</p>
    </>
  );
}

function OpportunitiesBody({ result }: { result: Result }) {
  const { language } = useLanguage();
  const texts = useAssistantTexts().card;
  const { items } = result.data as Schema["OpportunityPage"];
  return (
    <>
      <Summary result={result} />
      <ol className="best">
        {items.slice(0, 3).map((item) => (
          <li key={item.hs6}>
            <Link to={`/products/${item.hs6}`}>{nameOf(item, language)}</Link>
            <small>{texts.savingPerYear(euroShort(item.yearly_saving_eur, language))}</small>
          </li>
        ))}
      </ol>
    </>
  );
}
