import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { FormEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { api, type Schema } from "~/api/client";
import { queries } from "~/api/queries";
import { ErrorNote, Field, Loaded } from "~/components/common";
import { StatementSheet } from "~/components/statement";
import { useLanguage } from "~/i18n";
import { hsCode } from "~/lib/format";

export function Documents() {
  const { t } = useLanguage();
  const [params] = useSearchParams();
  const product = useQuery(queries.myProduct(params.get("product") ?? ""));
  const statements = useQuery(queries.statements());
  return (
    <>
      {product.data && <StatementForm product={product.data} />}
      <Loaded query={statements}>
        {(items) =>
          items.length === 0 ? (
            <p>
              {t.mine.noDocuments} {t.mine.documentsHint}
            </p>
          ) : (
            <ul className="list">
              {items.map(({ id, content }) => (
                <li key={id}>
                  <div>
                    <Link to={`/my/documents/${id}`}>{content.number}</Link>
                    <span className="muted">
                      {content.product_description} · HS {hsCode(content.hs_code)}
                    </span>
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

function StatementForm({ product }: { product: Schema["SavedProduct"] }) {
  const { t } = useLanguage();
  const client = useQueryClient();
  const navigate = useNavigate();
  const today = new Date().toISOString().slice(0, 10);
  const create = useMutation({
    mutationFn: (form: FormData) => {
      const text = (key: string) => String(form.get(key) ?? "").trim();
      return api.post("/api/v1/my/statements", {
        body: {
          product_id: product.id,
          product_description: product.name,
          hs_code: product.code.slice(0, 6),
          criterion: "PSR",
          invoice_number: text("invoice"),
          invoice_date: text("date"),
          importer_name: text("importer"),
          place: text("place"),
          statement_date: today,
        },
      });
    },
    onSuccess: async ({ id }) => {
      await client.invalidateQueries({ queryKey: ["my", "statements"] });
      await navigate(`/my/documents/${id}`);
    },
  });
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    create.mutate(new FormData(event.currentTarget));
  };
  return (
    <form className="panel stack" onSubmit={submit}>
      <h2>
        {t.mine.statement}: {product.name}
      </h2>
      <div className="fields">
        <Field label={t.mine.invoice} name="invoice" required maxLength={60} />
        <Field label={t.mine.invoiceDate} name="date" type="date" required defaultValue={today} />
        <Field label={t.mine.place} name="place" required maxLength={80} />
        <Field label={t.mine.importer} name="importer" maxLength={200} />
      </div>
      {create.error && <ErrorNote error={create.error} />}
      <button type="submit" className="primary" disabled={create.isPending}>
        {t.mine.create}
      </button>
    </form>
  );
}

export function Document() {
  const { t } = useLanguage();
  const { id = "" } = useParams();
  const statements = useQuery(queries.statements());
  return (
    <Loaded query={statements}>
      {(items) => {
        const found = items.find((item) => item.id === id);
        if (!found) return <p>{t.notFound.title}</p>;
        return (
          <article>
            <h2>{t.mine.statementTitle}</h2>
            <StatementSheet content={found.content} />
            <button type="button" className="no-print" onClick={() => window.print()}>
              {t.print}
            </button>
          </article>
        );
      }}
    </Loaded>
  );
}
