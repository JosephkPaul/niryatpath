import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useState } from "react";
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

function useChoice() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: people.choose,
    onSuccess: (choice) => client.setQueryData(fileQueries.choice().queryKey, choice),
  });
}

/**
 * Says once that we may read chats, and how to switch it off. Only chats from after this moment count, so the server gets to know
 * that the notice was on the page.
 */
export function ChatNotice() {
  const title = useId();
  const client = useQueryClient();
  const { data } = useQuery(fileQueries.choice());
  const choose = useChoice();
  const [isOpen, setOpen] = useState(false);
  const isNew = data?.may_read === null;
  useEffect(() => {
    if (!isNew) return;
    setOpen(true);
    // Without an answer nothing is read, and the notice comes again with the next visit.
    people.sawNotice().then(
      (choice) => client.setQueryData(fileQueries.choice().queryKey, choice),
      () => {},
    );
  }, [isNew, client]);
  if (!isOpen) return null;
  return (
    <section className="panel chat-notice" aria-labelledby={title}>
      <h2 id={title}>{texts.privacy.notice}</h2>
      <p>
        {texts.privacy.noticeText} <Link to="/privacy">{texts.privacy.more}</Link>
      </p>
      <div className="buttons">
        <button type="button" onClick={() => setOpen(false)}>
          {texts.privacy.close}
        </button>
        <button
          type="button"
          disabled={choose.isPending}
          onClick={() => choose.mutate(false, { onSuccess: () => setOpen(false) })}
        >
          {texts.privacy.switchOff}
        </button>
      </div>
      {choose.error && <ErrorNote error={choose.error} />}
    </section>
  );
}

/** The switch on the account page. */
export function ChatChoiceSection() {
  const { data } = useQuery(fileQueries.choice());
  const choose = useChoice();
  if (!data) return null;
  const isOn = data.may_read ?? false;
  return (
    <section>
      <h2>{texts.privacy.section}</h2>
      <p>
        {isOn ? texts.privacy.isOn : texts.privacy.isOff} <Link to="/privacy">{texts.privacy.more}</Link>
      </p>
      <button type="button" disabled={choose.isPending} onClick={() => choose.mutate(!isOn)}>
        {isOn ? texts.privacy.switchOff : texts.privacy.switchOn}
      </button>
      {choose.error && <ErrorNote error={choose.error} />}
    </section>
  );
}
