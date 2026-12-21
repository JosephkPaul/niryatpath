import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, NavLink, Outlet } from "react-router";
import { api, type Schema } from "~/api/client";
import { queries } from "~/api/queries";
import { ErrorNote, Loaded, VerdictBadge } from "~/components/common";
import { useLanguage } from "~/i18n";
import { day, hsCode } from "~/lib/format";
import { SignInForm } from "./sign-in";

const TABS = ["products", "documents", "plans", "profile"] as const;

export function MineLayout() {
  const { t } = useLanguage();
  const account = useQuery(queries.account());
  return (
    <>
      <title>{`${t.mine.title} – NiryatPath`}</title>
      <Loaded query={account}>
        {(user) =>
          user ? (
            <>
              <h1 className="no-print">{user.business?.name || t.mine.title}</h1>
              <nav className="tabs no-print" aria-label={t.mine.title}>
                {TABS.map((tab) => (
                  <NavLink key={tab} to={`/my/${tab}`}>
                    {t.mine[tab]}
                  </NavLink>
                ))}
              </nav>
              <Outlet />
            </>
          ) : (
            <SignInForm />
          )
        }
      </Loaded>
    </>
  );
}

export function MyProducts() {
  const { t } = useLanguage();
  const products = useQuery(queries.myProducts());
  return (
    <Loaded query={products}>
      {(items) =>
        items.length === 0 ? (
          <p>
            {t.mine.noProducts} <Link to="/origin">{t.nav.origin}</Link>
          </p>
        ) : (
          <ul className="list">
            {items.map((product) => (
              <ProductItem key={product.id} product={product} />
            ))}
          </ul>
        )
      }
    </Loaded>
  );
}

function ProductItem({ product }: { product: Schema["SavedProduct"] }) {
  const { t, language } = useLanguage();
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: ["my", "products"] });
  const path = { product_id: product.id };
  const check = useMutation({
    mutationFn: () => api.post("/api/v1/my/products/{product_id}/check", { path }),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: () => api.delete("/api/v1/my/products/{product_id}", { path }),
    onSuccess: refresh,
  });
  const error = check.error ?? remove.error;
  return (
    <li>
      <div>
        <strong>{product.name}</strong>
        <span className="muted">
          HS {hsCode(product.code)} · {day(product.updated_at, language)}
        </span>
        {product.last_verdict ? (
          <VerdictBadge verdict={product.last_verdict} />
        ) : (
          <span className="tag">{t.mine.notChecked}</span>
        )}
      </div>
      <div className="buttons">
        <Link to={`/origin?product=${product.id}`}>{t.mine.edit}</Link>
        {product.last_verdict === "QUALIFIES" && (
          <Link to={`/my/documents?product=${product.id}`}>{t.mine.statement}</Link>
        )}
        <button type="button" className="quiet" disabled={check.isPending} onClick={() => check.mutate()}>
          {t.mine.check}
        </button>
        <button type="button" className="quiet" disabled={remove.isPending} onClick={() => remove.mutate()}>
          {t.remove}
        </button>
      </div>
      {error && <ErrorNote error={error} />}
    </li>
  );
}
