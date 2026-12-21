import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { api, type Schema } from "~/api/client";
import { queries } from "~/api/queries";
import { ErrorNote, Loaded, Select } from "~/components/common";
import { ProductSearch } from "~/components/product-search";
import { nameOf, useLanguage } from "~/i18n";
import { day, hsCode } from "~/lib/format";

export function Plans() {
  const { t, language } = useLanguage();
  const plans = useQuery(queries.plans());
  return (
    <>
      <PlanForm />
      <Loaded query={plans}>
        {(items) =>
          items.length === 0 ? (
            <p>{t.mine.noPlans}</p>
          ) : (
            <ul className="list">
              {items.map((plan) => (
                <li key={plan.id}>
                  <div>
                    {plan.status === "done" ? (
                      <Link to={`/my/plans/${plan.id}`}>{plan.product_name}</Link>
                    ) : (
                      <strong>{plan.product_name}</strong>
                    )}
                    <span className="muted">
                      {plan.destination} · {day(plan.created_at, language)}
                    </span>
                    <span className="tag">{t.mine.planStatus[plan.status]}</span>
                  </div>
                </li>
              ))}
            </ul>
          )
        }
      </Loaded>
    </>
  );
}

function PlanForm() {
  const { t, language } = useLanguage();
  const client = useQueryClient();
  const [params, setParams] = useSearchParams();
  const code = params.get("code") ?? "";
  const product = useQuery(queries.product(code));
  const countries = useQuery(queries.countries());
  const [destination, setDestination] = useState("DE");
  const create = useMutation({
    mutationFn: () => api.post("/api/v1/my/plans", { body: { product_code: code, destination } }),
    onSuccess: async () => {
      setParams({});
      await client.invalidateQueries({ queryKey: ["my", "plans"] });
    },
  });
  return (
    <form
      className="panel stack"
      onSubmit={(event) => {
        event.preventDefault();
        create.mutate();
      }}
    >
      <h2>{t.mine.planCreate}</h2>
      <p className="muted">{t.mine.planHint}</p>
      {product.data ? (
        <p className="chosen">
          <strong>{nameOf(product.data, language)}</strong> HS {hsCode(product.data.hs6)}{" "}
          <button type="button" className="quiet" onClick={() => setParams({})}>
            {t.origin.change}
          </button>
        </p>
      ) : (
        <ProductSearch onSelect={(hs6) => setParams({ code: hs6 })} />
      )}
      <Select
        label={t.mine.planCountry}
        value={destination}
        onChange={setDestination}
        options={(countries.data ?? []).map((country) => ({ value: country.code, label: country.name }))}
      />
      {create.error && <ErrorNote error={create.error} />}
      <button type="submit" className="primary" disabled={!product.data || create.isPending}>
        {t.mine.planCreate}
      </button>
    </form>
  );
}

export function PlanPage() {
  const { t } = useLanguage();
  const { id = "" } = useParams();
  const plan = useQuery(queries.plan(id));
  return (
    <Loaded query={plan}>
      {({ document }) => (document ? <PlanSheet document={document} /> : <p>{t.mine.planStatus.running}…</p>)}
    </Loaded>
  );
}

function PlanSheet({
  document: { plan, product_name, product_code, destination, written_by },
}: {
  document: Schema["PlanDocument"];
}) {
  const { t, language } = useLanguage();
  const country = new Intl.DisplayNames([language], { type: "region" }).of(destination);
  return (
    <article className="plan">
      <h2>
        {t.mine.planTitle}: {product_name} → {country}
      </h2>
      <p className="muted">
        HS {hsCode(product_code)} · {t.mine.planBy[written_by]}
      </p>
      <p className="lead">{plan.summary}</p>
      {(["market", "price", "origin"] as const).map((part) => (
        <section key={part}>
          <h3>{t.mine.planParts[part]}</h3>
          <p>{plan[part]}</p>
        </section>
      ))}
      <h3>{t.mine.planParts.steps}</h3>
      <ol className="plan-steps">
        {plan.steps.map((step) => (
          <li key={step.action}>
            <strong>{step.when}</strong> <span className="tag">{t.mine.owner[step.owner]}</span>
            <p>{step.action}</p>
            <p className="muted">{step.why}</p>
          </li>
        ))}
      </ol>
      {(["rules", "risks"] as const).map((part) => (
        <section key={part}>
          <h3>{t.mine.planParts[part]}</h3>
          <ul>
            {plan[part].map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </section>
      ))}
      <button type="button" className="no-print" onClick={() => window.print()}>
        {t.print}
      </button>
    </article>
  );
}
