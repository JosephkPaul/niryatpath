import { useMutation, useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useSearchParams } from "react-router";
import { api, type Schema } from "~/api/client";
import { queries } from "~/api/queries";
import { ErrorNote, Loaded, NumberField, Select } from "~/components/common";
import { ProductSearch } from "~/components/product-search";
import { nameOf, useLanguage } from "~/i18n";
import { shortDescription } from "~/lib/duty";
import { euro, hsCode, percent, toNumber } from "~/lib/format";

export function LandedCostPage() {
  const { t } = useLanguage();
  const [params, setParams] = useSearchParams();
  const code = params.get("code") ?? "";
  const product = useQuery(queries.product(code));
  return (
    <>
      <title>{`${t.nav.cost} – NiryatPath`}</title>
      <header className="page-head">
        <h1>{t.cost.title}</h1>
        <p className="lead">{t.cost.lead}</p>
      </header>
      {code ? (
        <Loaded query={product}>
          {(data) => <CostForm key={data.hs6} product={data} onChange={() => setParams({})} />}
        </Loaded>
      ) : (
        <ProductSearch onSelect={(hs6) => setParams({ code: hs6 })} autoFocus />
      )}
    </>
  );
}

const AMOUNTS = ["goods", "freight", "insurance", "handling"] as const;

function CostForm({ product, onChange }: { product: Schema["ProductDetails"]; onChange: () => void }) {
  const { t, language } = useLanguage();
  const countries = useQuery(queries.countries());
  const [line, setLine] = useState(product.lines[0]?.code ?? "");
  const [destination, setDestination] = useState("DE");
  const [amounts, setAmounts] = useState({
    goods: "10,000",
    freight: "600",
    insurance: "50",
    handling: "150",
  });
  const [weight, setWeight] = useState("1,000");
  const [units, setUnits] = useState("1,000");
  const compare = useMutation({
    mutationFn: () =>
      api.post("/api/v1/landed-cost", {
        body: {
          code: line,
          destination,
          goods_value_eur: toNumber(amounts.goods) ?? 0,
          freight_eur: toNumber(amounts.freight) ?? 0,
          insurance_eur: toNumber(amounts.insurance) ?? 0,
          handling_eur: toNumber(amounts.handling) ?? 0,
          net_weight_kg: toNumber(weight) ?? 0,
          units: toNumber(units) ?? 1,
        },
      }),
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    compare.mutate();
  };
  return (
    <>
      <form className="panel" onSubmit={submit}>
        <p className="chosen">
          <strong>{nameOf(product, language)}</strong> HS {hsCode(product.hs6)}{" "}
          <button type="button" className="quiet" onClick={onChange}>
            {t.origin.change}
          </button>
        </p>
        <div className="fields">
          {product.lines.length > 1 && (
            <Select
              label={t.product.line}
              value={line}
              onChange={setLine}
              options={product.lines.map((option) => ({
                value: option.code,
                label: `${hsCode(option.code)} – ${shortDescription(option.description)}`,
              }))}
            />
          )}
          <Select
            label={t.cost.destination}
            value={destination}
            onChange={setDestination}
            options={(countries.data ?? []).map((country) => ({ value: country.code, label: country.name }))}
          />
          {AMOUNTS.map((key) => (
            <NumberField
              key={key}
              label={t.cost[key]}
              required
              value={amounts[key]}
              onChange={(event) => setAmounts({ ...amounts, [key]: event.target.value })}
            />
          ))}
          <NumberField
            label={t.product.weight}
            required
            value={weight}
            onChange={(event) => setWeight(event.target.value)}
          />
          <NumberField
            label={t.cost.units}
            required
            value={units}
            onChange={(event) => setUnits(event.target.value)}
          />
        </div>
        <button type="submit" className="primary" disabled={compare.isPending}>
          {t.cost.compare}
        </button>
      </form>
      {compare.error && <ErrorNote error={compare.error} />}
      {compare.data && <Comparison result={compare.data} />}
    </>
  );
}

const ROWS = [
  "customs_value",
  "duty",
  "handling",
  "landed_cost",
  "landed_cost_per_unit",
  "import_vat",
  "cash_at_import",
] as const;

function Comparison({ result }: { result: Schema["LandedCostResponse"] }) {
  const { t, language } = useLanguage();
  return (
    <section aria-live="polite">
      <h2>
        {result.buyer_saves > 0 ? t.cost.buyerSaves(euro(result.buyer_saves, language, 2)) : t.cost.noChange}
      </h2>
      {result.price_room > 0 && <p>{t.cost.priceRoom(percent(result.price_room_percent))}</p>}
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>{result.country.name}</th>
              <th className="number">
                {t.cost.today} ({result.today_duty_text})
              </th>
              <th className="number">
                {t.cost.agreement} ({result.agreement_duty_text})
              </th>
            </tr>
          </thead>
          <tbody>
            {ROWS.map((row) => (
              <tr key={row} className={row === "landed_cost" ? "total" : undefined}>
                <th scope="row">{t.cost.rows[row]}</th>
                <td className="number">{euro(result.today[row], language, 2)}</td>
                <td className="number">{euro(result.under_agreement[row], language, 2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
