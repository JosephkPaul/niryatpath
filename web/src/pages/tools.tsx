import { Link } from "react-router";
import { useLanguage } from "~/i18n";

const PAGES = [
  { to: "/opportunities", key: "markets" },
  { to: "/origin", key: "origin" },
  { to: "/landed-cost", key: "cost" },
  { to: "/my/products", key: "products" },
  { to: "/my/documents", key: "documents" },
  { to: "/my/plans", key: "plans" },
] as const;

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
    </>
  );
}
