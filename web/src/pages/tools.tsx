import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { queries } from "~/api/queries";
import { useLanguage } from "~/i18n";
import { day } from "~/lib/format";

const PAGES = [
  { to: "/opportunities", key: "markets" },
  { to: "/origin", key: "origin" },
  { to: "/landed-cost", key: "cost" },
  { to: "/documents", key: "library" },
  { to: "/my/products", key: "products" },
  { to: "/my/documents", key: "documents" },
  { to: "/my/plans", key: "plans" },
] as const;

/** What the staff has chosen in the back office. Without news there is nothing to see. */
function News() {
  const { t, language } = useLanguage();
  const { data } = useQuery(queries.agreement());
  if (!data?.news.length) return null;
  return (
    <section>
      <h2>{t.tools.news}</h2>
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

/** Every page behind the assistant, for people who want to open one of them directly. */
export function ToolsPage() {
  const { t } = useLanguage();
  return (
    <>
      <title>{`${t.nav.tools} – NiryatPath`}</title>
      <h1>{t.nav.tools}</h1>
      <p className="lead">{t.tools.lead}</p>
      <ul className="tools">
        {PAGES.map(({ to, key }) => (
          <li key={to}>
            <Link to={to}>{t.tools[key].name}</Link>
            <p>{t.tools[key].text}</p>
          </li>
        ))}
      </ul>
      <News />
    </>
  );
}
