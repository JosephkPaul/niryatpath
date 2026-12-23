import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { ApiError, type Schema } from "~/api/client";
import { queries } from "~/api/queries";
import { nameOf, useLanguage } from "~/i18n";
import { type KnownFacts, useFacts } from "~/lib/facts";
import { hsCode } from "~/lib/format";
import { Loaded, Loading } from "./common";
import { ProductSearch } from "./product-search";

const EXAMPLES = [
  { code: "610910", en: "Cotton T-shirts", hi: "सूती टी-शर्ट", ta: "பருத்தி டி-ஷர்ட்" },
  { code: "030617", en: "Frozen shrimp", hi: "जमी हुई झींगा", ta: "உறைந்த இறால்" },
  { code: "640399", en: "Leather shoes", hi: "चमड़े के जूते", ta: "தோல் காலணிகள்" },
  { code: "690721", en: "Ceramic tiles", hi: "सिरेमिक टाइल", ta: "செராமிக் டைல்ஸ்" },
  { code: "711319", en: "Gold jewellery", hi: "सोने के गहने", ta: "தங்க நகைகள்" },
  { code: "401110", en: "Car tyres", hi: "कार के टायर", ta: "கார் டயர்கள்" },
] as const;

type Product = Schema["ProductDetails"];

/** Nothing is known yet: one field, a few examples to tap, or the assistant for everybody who prefers to talk. */
export function ProductChoice({
  onSelect,
  autoFocus = false,
}: {
  onSelect: (hs6: string) => void;
  autoFocus?: boolean;
}) {
  const { t, language } = useLanguage();
  return (
    <div className="choose">
      <ProductSearch onSelect={onSelect} autoFocus={autoFocus} />
      <ul className="suggestions" aria-label={t.search.examples}>
        {EXAMPLES.map((example) => (
          <li key={example.code}>
            <button type="button" onClick={() => onSelect(example.code)}>
              {example[language]}
            </button>
          </li>
        ))}
      </ul>
      <p className="muted">
        {t.search.unsure} <Link to="/">{t.search.describe}</Link>
      </p>
    </div>
  );
}

/** True for a number that no product has, from an old link or a typing mistake. */
export function isUnknown(code: string, error: Error | null): boolean {
  if (code && !/^\d{6,10}$/.test(code)) return true;
  return error instanceof ApiError && (error.status === 404 || error.status === 422);
}

/** Which product a page is about: the one in its address, else the one of the last conversation, else it asks. */
export function WithProduct({ children }: { children: (product: Product, known: KnownFacts) => ReactNode }) {
  const { t, language } = useLanguage();
  const [params, setParams] = useSearchParams();
  const [isChoosing, setIsChoosing] = useState(false);
  const known = useFacts(params.get("code") ?? "");
  const code = isChoosing ? "" : (known.facts.hs_code ?? "");
  const product = useQuery(queries.product(code.slice(0, 6)));

  if (!known.isReady) return <Loading />;
  if (!code || isUnknown(code, product.error)) {
    return (
      <>
        {code && <p className="note">{t.search.unknown(code)}</p>}
        <ProductChoice
          autoFocus={isChoosing}
          onSelect={(hs6) => {
            setIsChoosing(false);
            setParams({ code: hs6 });
          }}
        />
      </>
    );
  }
  return (
    <Loaded query={product}>
      {(data) => (
        <>
          <p className="chosen">
            <Link to={`/products/${data.hs6}`}>{nameOf(data, language)}</Link>{" "}
            <span className="muted">HS {hsCode(data.hs6)}</span>{" "}
            <button type="button" className="quiet" onClick={() => setIsChoosing(true)}>
              {t.search.change}
            </button>
          </p>
          {children(data, known)}
        </>
      )}
    </Loaded>
  );
}
