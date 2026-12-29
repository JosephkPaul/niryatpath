import { useQuery } from "@tanstack/react-query";
import { useId } from "react";
import { ErrorNote, Loaded } from "~/components/common";
import { fileQueries } from "./api";
import type { FreeService, Meter } from "./contract";
import { isDaily, levelOf, runsOut } from "./services";
import { meterTexts, serviceTexts, servicesTexts as texts } from "./services-texts";
import "./services.css";

/** Only for the operator: how much of every free plan is used, and what is left. */
export function ServicesPage() {
  const query = useQuery(fileQueries.services());
  return (
    <div className="services">
      <title>{`${texts.title} – NiryatPath`}</title>
      <h1>{texts.title}</h1>
      <p className="lead">{texts.lead}</p>
      <Loaded query={query}>
        {(services) => (
          <>
            <div className="services-read">
              <p className="muted">{texts.readAt(new Date(query.dataUpdatedAt))}</p>
              <button type="button" disabled={query.isFetching} onClick={() => void query.refetch()}>
                {texts.again}
              </button>
            </div>
            {query.error && <ErrorNote error={query.error} />}
            <Attention services={services} now={query.dataUpdatedAt} />
            <div className="services-grid">
              {services.map((service) => (
                <Service key={service.name} service={service} now={query.dataUpdatedAt} />
              ))}
            </div>
          </>
        )}
      </Loaded>
    </div>
  );
}

/** The few lines that count, so that nobody has to compare all the numbers. */
function Attention({ services, now }: { services: FreeService[]; now: number }) {
  const lines = services.flatMap(({ name, meters }) =>
    meters.flatMap((meter) => {
      const level = levelOf(meter);
      const last = runsOut(meter, now);
      if (level !== "used_up" && level !== "close" && !last) return [];
      const { title, after } = meterTexts[meter.name];
      const state =
        level === "used_up"
          ? texts.usedUpUntil(meter.resets, after)
          : texts.nearly(Math.floor((100 * (meter.used ?? 0)) / meter.limit), after);
      return [
        <li key={meter.name}>
          <strong>
            {title} ({serviceTexts[name].title}):
          </strong>{" "}
          {state} {last && texts.runsOut(last)}
        </li>,
      ];
    }),
  );
  if (lines.length === 0) return <p className="services-fine">{texts.allFine}</p>;
  return (
    <section className="services-attention">
      <h2>{texts.attention}</h2>
      <ul>{lines}</ul>
    </section>
  );
}

function Service({ service, now }: { service: FreeService; now: number }) {
  const { title, use, url, link, closed } = serviceTexts[service.name];
  const problem = {
    read: null,
    no_key: texts.noKey(title),
    refused: texts.refused(title),
    silent: texts.silent(title),
    not_offered: closed,
  }[service.reading];
  return (
    <section className="panel">
      <header>
        <h2>{title}</h2>
        <p className="muted">{use}</p>
      </header>
      {service.meters.map((meter) => (
        <Limit key={meter.name} meter={meter} now={now} />
      ))}
      {problem && <p className="services-note">{problem}</p>}
      <p>
        <a href={url} target="_blank" rel="noreferrer">
          {link}
        </a>
      </p>
    </section>
  );
}

function Limit({ meter, now }: { meter: Meter; now: number }) {
  const id = useId();
  const { title, amount } = meterTexts[meter.name];
  const level = levelOf(meter);
  if (meter.used === null || !level) {
    return (
      <div className="limit">
        <h3>{title}</h3>
        <span className="muted">{texts.unread}</span>
        <small>{texts.onlyLimit(amount(meter.limit), isDaily(meter))}</small>
      </div>
    );
  }
  const used = texts.used(amount(meter.used), amount(meter.limit));
  const last = runsOut(meter, now);
  const source = (meter.counted_by === "app" ? texts.byApp : texts.byService)[meter.name];
  return (
    <div className="limit">
      <h3 id={id}>{title}</h3>
      <strong>{texts.left(amount(Math.max(0, meter.limit - meter.used)))}</strong>
      {/* biome-ignore lint/a11y/useSemanticElements: every browser draws <meter> in its own colors, also in dark mode. */}
      <div
        className={`limit-bar ${level}`}
        role="meter"
        aria-labelledby={id}
        aria-valuemin={0}
        aria-valuemax={meter.limit}
        aria-valuenow={Math.min(meter.used, meter.limit)}
        aria-valuetext={used}
      >
        <span style={{ inlineSize: `${Math.min(100, (100 * meter.used) / meter.limit)}%` }} />
      </div>
      <small>
        {level !== "fine" && (
          <span className={`tag ${level === "close" ? "warning" : "bad"}`}>
            {level === "close" ? texts.close : texts.usedUp}
          </span>
        )}{" "}
        {used} {meter.resets ? texts.resets(meter.resets) : texts.never} {last && texts.runsOut(last)}{" "}
        {source}
      </small>
    </div>
  );
}
