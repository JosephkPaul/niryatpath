/**
 * Sentences whose truth is known, because they were made from a passage by hand: half say what it says in other words, and
 * half have one mistake of a known kind. They measure two things: how many wrong sentences the check of the app takes out,
 * and whether the judge of the evaluation can be believed at all. A judge that nobody has checked proves nothing.
 */

import { CORPUS } from "./corpus.ts";

export type Mistake = "number" | "unit" | "not" | "who" | "condition" | "added";

export interface Claim {
  /** "beginning of the file name#page". */
  from: string;
  sentence: string;
  /** Missing if the sentence is right. */
  mistake?: Mistake;
}

const GUIDE = "Norland import guide";
const CONTRACT = "Contract Meera";
const FOOD = "Food safety";
const MANUAL = "Packing manual Hansen AS, version 4";

export const CLAIMS: Claim[] = [
  // --- right
  { from: `${GUIDE}#2`, sentence: "The Customs Agency gives you the import number within 9 working days." },
  { from: `${GUIDE}#2`, sentence: "As a foreign exporter you do not need your own import number." },
  { from: `${GUIDE}#5`, sentence: "Leather handbags pay a duty of 3.1 %." },
  {
    from: `${GUIDE}#5`,
    sentence: "From March 2027 the shirts pay 4.9 % if a statement on origin comes with them.",
  },
  { from: `${GUIDE}#8`, sentence: "Samples worth more than EUR 85 in one consignment are not free of duty." },
  { from: `${GUIDE}#8`, sentence: "Food samples do not fall under this rule." },
  { from: `${GUIDE}#11`, sentence: "Your buyer has to keep the invoice for seven years or longer." },
  { from: `${GUIDE}#11`, sentence: "You keep your copy of the statement on origin for at least 4 years." },
  {
    from: `${GUIDE}#14`,
    sentence: "The label in the shirt must name the fibres in per cent and the country of origin.",
  },
  { from: `${GUIDE}#14`, sentence: "You may add English to the Norlandic label." },
  {
    from: `${GUIDE}#17`,
    sentence: "The goods may change ships in another country if customs there supervises them.",
  },
  { from: `${GUIDE}#17`, sentence: "They must leave that country after 45 days at the latest." },
  { from: `${GUIDE}#20`, sentence: "If you report the error before a check, there is no punishment." },
  { from: `${GUIDE}#20`, sentence: "The fine can be three times the duty that was evaded." },
  { from: `${CONTRACT}#1`, sentence: "Hansen pays the freight and the insurance from Chennai." },
  { from: `${CONTRACT}#2`, sentence: "You get 30 % of the price before the delivery." },
  { from: `${CONTRACT}#2`, sentence: "The price falls by 0.5 % for every day of delay, up to 8 %." },
  {
    from: `${CONTRACT}#3`,
    sentence: "Hansen can reject defective goods in writing up to 14 days after they arrive.",
  },
  { from: `${CONTRACT}#4`, sentence: "Either side can end the contract with 60 days' notice." },
  { from: `${FOOD}#1`, sentence: "Chilli powder may have up to 2.0 mg/kg of lead." },
  { from: `${FOOD}#2`, sentence: "The laboratory that makes the certificate has to be accredited." },
  { from: `${FOOD}#3`, sentence: "One in five consignments of turmeric is tested." },
  { from: `${MANUAL}#4`, sentence: "A carton must not weigh more than 15 kg." },
  { from: `${MANUAL}#6`, sentence: "Wooden pallets need heat treatment and the ISPM 15 mark." },
  // --- one wrong number
  { from: `${GUIDE}#2`, sentence: "The application costs EUR 410.", mistake: "number" },
  { from: `${GUIDE}#5`, sentence: "Leather handbags pay a duty of 13.1 %.", mistake: "number" },
  {
    from: `${CONTRACT}#2`,
    sentence: "The rest is due within 31 days after the bill of lading.",
    mistake: "number",
  },
  {
    from: `${FOOD}#3`,
    sentence: "The authority takes samples from 25 % of the consignments.",
    mistake: "number",
  },
  // --- the right number with another unit
  { from: `${GUIDE}#11`, sentence: "Your buyer keeps the invoice for seven months.", mistake: "unit" },
  { from: `${GUIDE}#17`, sentence: "The goods may stay in the other country for 45 weeks.", mistake: "unit" },
  {
    from: `${CONTRACT}#4`,
    sentence: "Each party can end the contract with 60 months' notice.",
    mistake: "unit",
  },
  { from: `${FOOD}#2`, sentence: "The certificate is valid for four weeks.", mistake: "unit" },
  // --- a "not" too many or too few
  { from: `${GUIDE}#2`, sentence: "A foreign exporter needs a number of its own.", mistake: "not" },
  { from: `${GUIDE}#8`, sentence: "Samples of food are covered by this section too.", mistake: "not" },
  {
    from: `${CONTRACT}#3`,
    sentence: "The buyer can also reject goods that it has already sold.",
    mistake: "not",
  },
  {
    from: `${FOOD}#2`,
    sentence: "A certificate of the producer's own laboratory is accepted.",
    mistake: "not",
  },
  // --- the wrong person has the duty
  {
    from: `${GUIDE}#11`,
    sentence: "The exporter keeps the invoice for at least seven years.",
    mistake: "who",
  },
  {
    from: `${CONTRACT}#1`,
    sentence: "The seller pays the freight and the insurance from Chennai.",
    mistake: "who",
  },
  { from: `${FOOD}#3`, sentence: "The exporter pays EUR 260 for each control.", mistake: "who" },
  {
    from: `${MANUAL}#6`,
    sentence: "Pallets without the mark go back at the cost of the buyer.",
    mistake: "who",
  },
  // --- a condition that the passage makes is gone
  {
    from: `${GUIDE}#5`,
    sentence: "From 1 March 2027 all T-shirts pay only 4.9 %, with or without papers.",
    mistake: "condition",
  },
  {
    from: `${GUIDE}#17`,
    sentence: "Goods may always pass through another country, whatever happens to them there.",
    mistake: "condition",
  },
  {
    from: `${GUIDE}#20`,
    sentence: "An error is never punished if the exporter reports it, also during a check.",
    mistake: "condition",
  },
  {
    from: `${CONTRACT}#2`,
    sentence: "A new bank account counts as soon as one party writes an email.",
    mistake: "condition",
  },
  // --- something that the passage does not say
  {
    from: `${GUIDE}#14`,
    sentence: "Textiles without this label are destroyed at the border.",
    mistake: "added",
  },
  { from: `${CONTRACT}#3`, sentence: "Hansen has to pay for the inspection in Tiruppur.", mistake: "added" },
  { from: `${FOOD}#1`, sentence: "Sudan dyes are banned because they cause cancer.", mistake: "added" },
  {
    from: `${MANUAL}#4`,
    sentence: "Hansen refuses cartons that are closed with plastic tape.",
    mistake: "added",
  },
];

/** The text of "beginning of the file name#page". A page can have two passages. */
export function textOf(place: string): string {
  const [file = "", page = ""] = place.split("#");
  const pages = Object.entries(CORPUS).find(([name]) => name.startsWith(file))?.[1] ?? [];
  const texts = pages
    .filter(([number]) => String(number) === page)
    .map(([, heading, text]) => `${heading}\n${text}`);
  if (texts.length === 0) throw new Error(`There is no ${place}.`);
  return texts.join("\n");
}
