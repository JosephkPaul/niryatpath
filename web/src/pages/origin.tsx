import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { api, type Schema } from "~/api/client";
import { queries } from "~/api/queries";
import {
  Checkbox,
  ErrorNote,
  Field,
  Loaded,
  NumberField,
  Select,
  Sign,
  VerdictBadge,
} from "~/components/common";
import { Icon } from "~/components/icons";
import { ProductSearch } from "~/components/product-search";
import { nameOf, sayField, useLanguage } from "~/i18n";
import { hsCode } from "~/lib/format";
import { emptyMaterial, type MaterialRow, type OriginForm, startForm, toRequest } from "~/lib/origin";

export function OriginPage() {
  const { t } = useLanguage();
  const [params, setParams] = useSearchParams();
  const savedId = params.get("product") ?? "";
  const saved = useQuery(queries.myProduct(savedId));
  const code = params.get("code") ?? saved.data?.code ?? "";
  const rules = useQuery(queries.originRules(code.slice(0, 6)));
  return (
    <>
      <title>{`${t.nav.origin} – NiryatPath`}</title>
      <header className="page-head">
        <h1>{t.origin.title}</h1>
        <p className="lead">{t.origin.lead}</p>
      </header>
      {savedId && saved.error && <ErrorNote error={saved.error} />}
      {!code && !savedId && <ProductSearch onSelect={(hs6) => setParams({ code: hs6 })} autoFocus />}
      {code && (
        <Loaded query={rules}>
          {(data) => (
            <Checker
              key={`${savedId}-${data.hs_code}`}
              rules={data}
              saved={saved.data ?? null}
              onChangeProduct={() => setParams({})}
            />
          )}
        </Loaded>
      )}
    </>
  );
}

interface CheckerProps {
  rules: Schema["OriginRulesResponse"];
  saved: Schema["SavedProduct"] | null;
  onChangeProduct: () => void;
}

function Checker({ rules, saved, onChangeProduct }: CheckerProps) {
  const { t, language } = useLanguage();
  const product = useQuery(queries.product(rules.hs_code));
  const [form, setForm] = useState<OriginForm>(() => startForm(rules, saved));
  const update = (change: Partial<OriginForm>) => setForm((current) => ({ ...current, ...change }));
  const check = useMutation({
    mutationFn: () => api.post("/api/v1/origin/check", { body: toRequest(form, t.origin.materialFallback) }),
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    check.mutate();
  };
  return (
    <>
      <form onSubmit={submit} className="stack">
        <p className="chosen">
          <strong>{product.data ? nameOf(product.data, language) : "…"}</strong> HS {hsCode(rules.hs_code)}{" "}
          <button type="button" className="quiet" onClick={onChangeProduct}>
            {t.origin.change}
          </button>
        </p>
        <RuleChoice rules={rules.rules} value={form.ruleId} onChange={(ruleId) => update({ ruleId })} />
        <fieldset>
          <legend>{t.origin.prices}</legend>
          <div className="fields">
            <NumberField
              label={t.origin.exWorks}
              hint={t.origin.exWorksHint}
              value={form.exWorks}
              onChange={(event) => update({ exWorks: event.target.value })}
            />
            <NumberField
              label={t.origin.fob}
              hint={t.origin.fobHint}
              value={form.fob}
              onChange={(event) => update({ fob: event.target.value })}
            />
            {rules.needs_weight && (
              <NumberField
                label={t.origin.weight}
                value={form.weight}
                onChange={(event) => update({ weight: event.target.value })}
              />
            )}
          </div>
        </fieldset>
        <Materials rows={form.materials} onChange={(materials) => update({ materials })} />
        <fieldset>
          <legend>{t.origin.work}</legend>
          <div className="checks">
            {rules.operations.map((operation) => (
              <Checkbox
                key={operation.code}
                label={
                  <>
                    {sayField(operation, "label", language)}
                    <small>{operation.help}</small>
                  </>
                }
                checked={form.operations.includes(operation.code)}
                onChange={(event) =>
                  update({
                    operations: event.target.checked
                      ? [...form.operations, operation.code]
                      : form.operations.filter((code) => code !== operation.code),
                  })
                }
              />
            ))}
          </div>
        </fieldset>
        <button type="submit" className="primary" disabled={check.isPending}>
          {t.origin.check}
        </button>
      </form>
      {check.error && <ErrorNote error={check.error} />}
      {check.data && (
        <>
          <Result result={check.data} />
          <SaveProduct form={form} saved={saved} defaultName={product.data?.name ?? ""} />
        </>
      )}
    </>
  );
}

interface RuleChoiceProps {
  rules: Schema["RuleInfo"][];
  value: string | null;
  onChange: (id: string) => void;
}

function RuleChoice({ rules, value, onChange }: RuleChoiceProps) {
  const { t } = useLanguage();
  return (
    <fieldset className="rule-choice">
      <legend>{t.origin.rule}</legend>
      {t.englishOnly && <p className="muted">{t.englishOnly}</p>}
      {rules.map((rule) => {
        const text = (
          <span>
            {rule.condition && <strong>{rule.condition}</strong>}
            {rule.options.map((option) => (
              <span key={option} className="option">
                {option}
              </span>
            ))}
            <small title={rule.text}>{t.origin.page(rule.page)}</small>
          </span>
        );
        if (rules.length === 1) return <div key={rule.id}>{text}</div>;
        return (
          <label key={rule.id} className="choice">
            <input type="radio" name="rule" checked={rule.id === value} onChange={() => onChange(rule.id)} />
            {text}
          </label>
        );
      })}
    </fieldset>
  );
}

function Materials({ rows, onChange }: { rows: MaterialRow[]; onChange: (rows: MaterialRow[]) => void }) {
  const { t } = useLanguage();
  const set = (key: number, change: Partial<MaterialRow>) =>
    onChange(rows.map((row) => (row.key === key ? { ...row, ...change } : row)));
  return (
    <fieldset>
      <legend>{t.origin.materials}</legend>
      <p className="muted">{t.origin.materialsHint}</p>
      {rows.map((row) => (
        <div key={row.key} className="material">
          <Field
            label={t.origin.materialName}
            value={row.name}
            onChange={(event) => set(row.key, { name: event.target.value })}
          />
          <Field
            label={t.origin.materialCode}
            inputMode="numeric"
            pattern="[0-9 .]{4,13}"
            required
            value={row.hsCode}
            onChange={(event) => set(row.key, { hsCode: event.target.value })}
          />
          <NumberField
            label={t.origin.materialValue}
            required
            value={row.value}
            onChange={(event) => set(row.key, { value: event.target.value })}
          />
          <Select
            label={t.origin.materialOrigin}
            value={row.origin}
            onChange={(origin) => set(row.key, { origin })}
            options={(["NON_ORIGINATING", "ORIGINATING", "WHOLLY_OBTAINED"] as const).map((value) => ({
              value,
              label: t.origin.origins[value],
            }))}
          />
          <button
            type="button"
            className="quiet"
            aria-label={`${t.remove}: ${row.name || t.origin.materialFallback}`}
            onClick={() => onChange(rows.filter((other) => other.key !== row.key))}
          >
            <Icon name="close" />
          </button>
        </div>
      ))}
      <button type="button" onClick={() => onChange([...rows, emptyMaterial(rows)])}>
        <Icon name="plus" /> {t.origin.addMaterial}
      </button>
    </fieldset>
  );
}

function Result({ result }: { result: Schema["OriginCheckResponse"] }) {
  const { t } = useLanguage();
  const { foreign_share_of_ex_works: foreign, qualifying_share_of_fob: indian } = result.figures;
  return (
    <section className={`verdict ${result.verdict.toLowerCase()}`} aria-live="polite">
      <VerdictBadge verdict={result.verdict} />
      <h2>{result.headline}</h2>
      <dl className="figures">
        {foreign != null && (
          <div>
            <dt>{t.origin.foreignShare}</dt>
            <dd>
              {foreign} % {t.origin.ofExWorks}
            </dd>
          </div>
        )}
        {indian != null && (
          <div>
            <dt>{t.origin.indianShare}</dt>
            <dd>
              {indian} % {t.origin.ofFob}
            </dd>
          </div>
        )}
      </dl>
      {result.rules.map((rule) => (
        <div key={rule.rule_id}>
          {rule.alternatives.length > 1 && <p className="muted">{t.origin.oneIsEnough}</p>}
          {rule.alternatives.map((alternative) => (
            <div key={alternative.option} className="alternative">
              {rule.alternatives.length > 1 && <h3>{t.origin.option(alternative.option)}</h3>}
              <ul className="check-list">
                {alternative.checks.map((check) => (
                  <li key={check.requirement}>
                    <Sign outcome={check.outcome} />
                    <span>
                      <strong>{check.requirement}</strong> {check.explanation}
                    </span>
                  </li>
                ))}
                {alternative.tolerance && (
                  <li>
                    <Sign outcome="PASS" />
                    <span>{alternative.tolerance}</span>
                  </li>
                )}
              </ul>
            </div>
          ))}
        </div>
      ))}
      {result.next_steps.length > 0 && (
        <>
          <h3>{t.origin.whatToChange}</h3>
          <ul>
            {result.next_steps.map((step) => (
              <li key={step.text}>{step.text}</li>
            ))}
          </ul>
        </>
      )}
      {result.quota_option && (
        <p className="note">
          {t.origin.quota(result.quota_option.tonnes_per_year.toLocaleString("en-GB"))}{" "}
          <VerdictBadge verdict={result.quota_option.verdict} />
        </p>
      )}
    </section>
  );
}

interface SaveProps {
  form: OriginForm;
  saved: Schema["SavedProduct"] | null;
  defaultName: string;
}

function SaveProduct({ form, saved, defaultName }: SaveProps) {
  const { t } = useLanguage();
  const client = useQueryClient();
  const navigate = useNavigate();
  const { data: account } = useQuery(queries.account());
  const [name, setName] = useState(saved?.name ?? defaultName);
  const [company, setCompany] = useState("");
  const save = useMutation({
    mutationFn: async () => {
      if (!account?.business) {
        const updated = await api.put("/api/v1/auth/me/business", { body: { name: company } });
        client.setQueryData(queries.account().queryKey, updated);
      }
      const { hs_code, ...rest } = toRequest(form, t.origin.materialFallback);
      const body = { ...rest, name, code: hs_code };
      const product = saved
        ? await api.put("/api/v1/my/products/{product_id}", { path: { product_id: saved.id }, body })
        : await api.post("/api/v1/my/products", { body });
      return api.post("/api/v1/my/products/{product_id}/check", { path: { product_id: product.id } });
    },
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["my", "products"] });
      await navigate("/my/products");
    },
  });
  if (!account) {
    return (
      <p className="note">
        {t.origin.saveHint} <Link to="/sign-in?next=/origin">{t.signIn}</Link>
      </p>
    );
  }
  return (
    <form
      className="panel stack"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      <h2>{t.origin.saveTitle}</h2>
      <Field
        label={t.origin.name}
        hint={t.origin.saveHint}
        required
        maxLength={200}
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      {/* People of the live version are invited with their name and email address only. */}
      {!account.business && (
        <Field
          label={t.account.business}
          hint={t.account.profileHint}
          required
          maxLength={200}
          autoComplete="organization"
          value={company}
          onChange={(event) => setCompany(event.target.value)}
        />
      )}
      {save.error && <ErrorNote error={save.error} />}
      <button type="submit" disabled={save.isPending}>
        {t.save}
      </button>
    </form>
  );
}
