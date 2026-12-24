import type { Schema } from "~/api/client";
import { useLanguage } from "~/i18n";
import { day } from "~/lib/format";

const FIELDS = [
  "number",
  "exporter_name",
  "exporter_reference",
  "exporter_address",
  "importer_name",
  "importer_address",
  "document",
  "product_description",
  "hs_code",
  "origin_criterion",
  "article_3_2_3",
  "declaration",
  "place_and_date",
] as const;

/** The Statement on Origin of Annex 3-C, for the screen and for paper. */
export function StatementSheet({ content }: { content: Schema["StatementContent"] }) {
  const { t, language } = useLanguage();
  return (
    <div className="sheet">
      {!content.is_usable && <p className="note">{t.mine.draftOnly}</p>}
      <dl>
        {FIELDS.filter((field) => content[field]).map((field) => (
          <div key={field}>
            <dt>{t.mine.fields[field]}</dt>
            <dd>{content[field]}</dd>
          </div>
        ))}
      </dl>
      <p className="muted">{t.mine.validUntil(day(content.valid_until, language))}</p>
      {content.warnings.length > 0 && (
        <ul className="no-print">
          {content.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
