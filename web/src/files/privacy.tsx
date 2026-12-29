import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId } from "react";
import { Link } from "react-router";
import { ErrorNote } from "~/components/common";
import { fileQueries, people } from "./api";
import { PRIVACY_VERSION } from "./contract";
import { texts } from "./texts";

/** Open for everybody, also before the sign-in. */
export function PrivacyPage() {
  const day = new Date(PRIVACY_VERSION).toLocaleDateString("en-GB", { dateStyle: "long", timeZone: "UTC" });
  return (
    <div className="narrow page">
      <title>{`${texts.privacy.title} – NiryatPath`}</title>
      <h1>{texts.privacy.title}</h1>
      <p className="muted">{texts.privacy.since(day)}</p>
      {texts.privacy.parts.map(({ title, lines }) => (
        <section key={title}>
          <h2>{title}</h2>
          {lines.map((line) => (
            <p key={line}>{line}</p>
          ))}
        </section>
      ))}
    </div>
  );
}

/** Both buttons look the same, because both answers are fine. */
function Choice({ marked }: { marked?: boolean | null }) {
  const client = useQueryClient();
  const choose = useMutation({
    mutationFn: people.choose,
    onSuccess: (choice) => client.setQueryData(fileQueries.choice().queryKey, choice),
  });
  return (
    <>
      <div className="buttons">
        {[true, false].map((may) => (
          <button
            key={String(may)}
            type="button"
            disabled={choose.isPending}
            aria-pressed={marked === undefined ? undefined : marked === may}
            onClick={() => choose.mutate(may)}
          >
            {may ? texts.privacy.yes : texts.privacy.no}
          </button>
        ))}
      </div>
      {choose.error && <ErrorNote error={choose.error} />}
    </>
  );
}

/** Asks once. Until somebody answers, nobody reads their chats, and everything works as before. */
export function ChatNotice() {
  const title = useId();
  const { data } = useQuery(fileQueries.choice());
  if (data?.may_read !== null) return null;
  return (
    <section className="panel chat-notice" aria-labelledby={title}>
      <h2 id={title}>{texts.privacy.ask}</h2>
      <p>
        {texts.privacy.askText} <Link to="/privacy">{texts.privacy.more}</Link>
      </p>
      <Choice />
    </section>
  );
}

/** The same question on the account page, with the present answer. */
export function ChatChoiceSection() {
  const { data } = useQuery(fileQueries.choice());
  if (!data) return null;
  return (
    <section>
      <h2>{texts.privacy.ask}</h2>
      <p>
        {data.may_read ? texts.privacy.isYes : texts.privacy.isNo}{" "}
        <Link to="/privacy">{texts.privacy.more}</Link>
      </p>
      <Choice marked={data.may_read ?? false} />
    </section>
  );
}
