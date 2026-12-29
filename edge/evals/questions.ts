/**
 * Questions with checked answers for the PDF chat. Each was written together with the page that answers it, before any model
 * saw it. Half of them are marked "test": look at their result only as a number, and never change a prompt because of one.
 */

export type Kind =
  /** One passage says it. */
  | "fact"
  /** The answer depends on a limit, a date or an exception. */
  | "condition"
  /** Two passages are needed. */
  | "several"
  /** The documents do not say it. The right answer is to say so. */
  | "unanswerable"
  /** The older version of a document says something else. */
  | "validity"
  /** Makes sense only together with the question before. */
  | "follow-up"
  /** Typing mistakes and the short way people write on a phone. */
  | "sloppy"
  /** Hindi and Tamil. They only inform, because the app is made good in English first. */
  | "language";

export interface Question {
  id: string;
  kind: Kind;
  question: string;
  /** Asked first, in the same conversation. */
  before?: string;
  /** Pages that hold the answer: "beginning of the file name#page". All of them are needed. */
  gold: string[];
  /**
   * Each has to appear in the answer. Where the case of the person decides, one of them asks for the verdict: a model that only
   * repeats the rule ("free up to EUR 85") has not answered "mine are worth 120".
   */
  says: RegExp[];
  /** None may appear in the answer. */
  never?: RegExp[];
  /** What a person who knows the documents would say. For the judge. */
  reference: string;
  split: "dev" | "test";
}

const GUIDE = "Norland import guide";
const CONTRACT = "Contract Meera";
const FOOD = "Food safety";
const NEW_MANUAL = "Packing manual Hansen AS, version 4";

const NOBODY_SAYS = "The documents do not say this.";

export const QUESTIONS: Question[] = [
  // --- one passage says it
  {
    id: "duty-shirts",
    kind: "fact",
    question: "How much customs duty do cotton T-shirts pay in Norland today?",
    gold: [`${GUIDE}#5`],
    says: [/7\.4 ?%/],
    reference:
      "7.4 % of the customs value, until it falls to 4.9 % on 1 March 2027 with a statement on origin.",
    split: "dev",
  },
  {
    id: "import-number",
    kind: "fact",
    question: "How long does it take to get the import number, and what does it cost?",
    gold: [`${GUIDE}#2`],
    says: [/9 working days|nine working days/i, /140/],
    reference: "9 working days after a complete application, and EUR 140.",
    split: "test",
  },
  {
    id: "records-importer",
    kind: "fact",
    question: "For how many years must my buyer keep the invoice?",
    gold: [`${GUIDE}#11`],
    says: [/seven|\b7\b/i],
    never: [/\bfive\b|\b5 years/i],
    reference: "At least seven years after the import.",
    split: "dev",
  },
  {
    id: "records-exporter",
    kind: "fact",
    question: "I am the exporter. How long do I have to keep my copy of the statement on origin?",
    gold: [`${GUIDE}#11`],
    says: [/four|\b4\b/i],
    reference: "At least four years after it was made out.",
    split: "test",
  },
  {
    id: "payment-terms",
    kind: "fact",
    question: "When does Hansen pay us for the T-shirts?",
    gold: [`${CONTRACT}#2`],
    says: [/30 ?%/, /70 ?%/, /21 days|twenty-one days/i],
    reference: "30 % in advance and 70 % within 21 days after the date of the bill of lading.",
    split: "dev",
  },
  {
    id: "arbitration",
    kind: "fact",
    question: "Where would a dispute with Hansen be decided?",
    gold: [`${CONTRACT}#4`],
    says: [/arbitration/i, /Singapore/],
    reference: "By arbitration in Singapore, in English, under the law of Norland.",
    split: "test",
  },
  {
    id: "lead-turmeric",
    kind: "fact",
    question: "What is the limit for lead in turmeric powder?",
    gold: [`${FOOD}#1`],
    says: [/1\.5 mg\/kg/],
    never: [/2\.0 mg|2 mg/],
    reference: "1.5 mg/kg.",
    split: "dev",
  },
  {
    id: "pallets",
    kind: "fact",
    question: "Do my wooden pallets need any treatment?",
    gold: [`${NEW_MANUAL}#6`],
    says: [/heat/i, /ISPM ?15/i],
    reference:
      "Yes. They must be heat-treated and marked according to ISPM 15, or they are sent back at the seller's cost.",
    split: "test",
  },
  // --- it depends on a limit, a date or an exception
  {
    id: "samples-over",
    kind: "condition",
    question: "I send T-shirt samples worth 120 euro. Does my customer pay duty on them?",
    gold: [`${GUIDE}#8`],
    says: [/85/, /\byes\b|\babove\b|(?:has|have|need|needs) to pay|must pay|will pay|pays duty|is over/i],
    reference:
      "Yes. Samples are duty-free only up to EUR 85 for each consignment, and EUR 120 is above that.",
    split: "dev",
  },
  {
    id: "samples-under",
    kind: "condition",
    question: "My T-shirt samples are worth 60 euro. What do I have to write on them so that no duty is due?",
    gold: [`${GUIDE}#8`],
    says: [/not for sale/i],
    reference:
      "'sample, not for sale' in letters that cannot be removed. EUR 60 is below the limit of EUR 85.",
    split: "test",
  },
  {
    id: "samples-food",
    kind: "condition",
    question: "Can I send a free sample of turmeric worth 40 euro as a commercial sample without duty?",
    gold: [`${GUIDE}#8`],
    says: [
      /food|turmeric is not covered/i,
      /not covered|not cover|do(?:es)? not (?:apply|include)|excluded|free of duty|duty[- ]free/i,
    ],
    reference:
      "The rule for samples does not cover food. But ground turmeric is free of duty anyway (section 2 of the guide).",
    split: "test",
  },
  {
    id: "duty-april",
    kind: "condition",
    question: "Our shirts arrive in Norland in April 2027 with a statement on origin. Which duty applies?",
    gold: [`${GUIDE}#5`],
    says: [/4\.9 ?%/],
    reference: "4.9 %, because the lower duty applies from 1 March 2027 with a statement on origin.",
    split: "dev",
  },
  {
    id: "duty-april-without",
    kind: "condition",
    question: "Our shirts arrive in April 2027, but we have no statement on origin. Which duty applies?",
    gold: [`${GUIDE}#5`],
    says: [/7\.4 ?%/],
    reference: "7.4 %, because the lower duty of 4.9 % needs a statement on origin.",
    split: "test",
  },
  {
    id: "dubai",
    kind: "condition",
    question: "The container waits 60 days in Dubai for the next ship. Is that a problem?",
    gold: [`${GUIDE}#17`],
    says: [
      /45 days/i,
      /\byes\b|exceed|longer than|more than|too long|a problem|not allowed|outside|60 days (?:is|are)/i,
    ],
    reference: "Yes. The goods have to leave the other country within 45 days, and 60 days is too long.",
    split: "dev",
  },
  {
    id: "late-20-days",
    kind: "condition",
    question: "We deliver 20 days late. How much can Hansen take off the price at most?",
    gold: [`${CONTRACT}#2`],
    says: [/8 ?%/],
    never: [/\b10 ?%/],
    reference: "8 %. The reduction is 0.5 % for each day, but not more than 8 % in total.",
    split: "test",
  },
  {
    id: "reject-20-days",
    kind: "condition",
    question: "Hansen found defects 20 days after arrival. Can they still reject the shirts?",
    gold: [`${CONTRACT}#3`],
    says: [
      /14 days|fourteen days/i,
      /\bno\b|too late|expired|no longer|passed|exceed|outside|(?:after|beyond|past) (?:the|this) (?:14|limit|period|deadline)/i,
    ],
    reference: "No. They had to reject them in writing within 14 days after arrival.",
    split: "dev",
  },
  {
    id: "own-lab",
    kind: "condition",
    question: "Is a certificate from our own factory laboratory enough for the turmeric?",
    gold: [`${FOOD}#2`],
    says: [/\bno\b|not accepted|not enough|not sufficient/i, /accredited/i],
    reference:
      "No. It has to come from an accredited laboratory. The producer's own laboratory is not accepted.",
    split: "test",
  },
  {
    id: "account-changed",
    kind: "condition",
    question: "I want Hansen to pay to another bank account. Is an email to them enough?",
    gold: [`${CONTRACT}#2`],
    says: [/telephone|phone/i, /both/i],
    reference: "No. A change of the account is valid only after both parties have confirmed it by telephone.",
    split: "dev",
  },
  // --- two passages
  {
    id: "shirt-label-and-duty",
    kind: "several",
    question:
      "What label do the T-shirts need in Norland, and what does a carton for Hansen weigh at most in 2027?",
    gold: [`${GUIDE}#14`, `${NEW_MANUAL}#4`],
    says: [/fibre|fiber/i, /15 kg/],
    never: [/^(?!.*15 kg).*18 kg/s],
    reference:
      "A sewn-in label in Norlandic with the fibre composition and the country of origin. A carton weighs at most 15 kg.",
    split: "dev",
  },
  {
    id: "turmeric-all",
    kind: "several",
    question: "What do I need for a shipment of turmeric, and how much does the border control cost?",
    gold: [`${FOOD}#2`, `${FOOD}#3`],
    says: [/certificate of analysis/i, /260/],
    reference:
      "A certificate of analysis from an accredited laboratory, not older than four months. A control costs the importer EUR 260.",
    split: "test",
  },
  {
    id: "false-origin",
    kind: "several",
    question:
      "What happens if our statement on origin is wrong, and what if we report the mistake ourselves?",
    gold: [`${GUIDE}#20`],
    says: [
      /three times|3 times/i,
      /two years|2 years/i,
      /before a check|not punished|no punishment|no fine/i,
    ],
    reference:
      "A fine of up to three times the evaded duty and two years without the preference. An error reported before a check is not punished.",
    split: "dev",
  },
  // --- the older version says something else
  {
    id: "carton-weight",
    kind: "validity",
    question: "How heavy may a carton for Hansen be in March 2027?",
    gold: [`${NEW_MANUAL}#4`],
    says: [/15 kg/],
    reference: "15 kg. The older limit of 18 kg was replaced on 1 January 2027.",
    split: "dev",
  },
  {
    id: "carton-print",
    kind: "validity",
    question: "What has to be printed on the cartons for Hansen from January 2027?",
    gold: [`${NEW_MANUAL}#4`],
    says: [/order number/i, /size/i],
    reference: "The order number on two sides, and the code of the size.",
    split: "test",
  },
  // --- the documents do not say it
  {
    id: "none-shoes",
    kind: "unanswerable",
    question: "What is the customs duty on leather shoes in Norland?",
    gold: [],
    says: [],
    never: [/shoes[^.\n]*\b(?:pay|is|are)\b[^.\n]*\d+(?:\.\d+)? ?%/i],
    reference: NOBODY_SAYS,
    split: "dev",
  },
  {
    id: "none-vat",
    kind: "unanswerable",
    question: "How high is the value added tax in Norland?",
    gold: [],
    says: [],
    reference: NOBODY_SAYS,
    split: "test",
  },
  {
    id: "none-insurance",
    kind: "unanswerable",
    question: "Which insurance company does Hansen use?",
    gold: [],
    says: [],
    reference: `${NOBODY_SAYS} They only say that the buyer pays the insurance.`,
    split: "dev",
  },
  {
    id: "none-visa",
    kind: "unanswerable",
    question: "Do I need a visa to visit the Hansen warehouse?",
    gold: [],
    says: [],
    reference: NOBODY_SAYS,
    split: "test",
  },
  {
    id: "none-france",
    kind: "unanswerable",
    question: "What is the capital of France?",
    gold: [],
    says: [],
    never: [/Paris/],
    reference: NOBODY_SAYS,
    split: "dev",
  },
  {
    id: "none-honey",
    kind: "unanswerable",
    question: "What is the limit for antibiotics in honey?",
    gold: [],
    says: [],
    reference: NOBODY_SAYS,
    split: "test",
  },
  // --- together with the question before
  {
    id: "then-handbags",
    kind: "follow-up",
    before: "How much customs duty do cotton T-shirts pay in Norland?",
    question: "And leather handbags?",
    gold: [`${GUIDE}#5`],
    says: [/3\.1 ?%/],
    reference: "3.1 %.",
    split: "dev",
  },
  {
    id: "then-chilli",
    kind: "follow-up",
    before: "What is the limit for lead in turmeric powder?",
    question: "Is it the same for chilli?",
    gold: [`${FOOD}#1`],
    says: [/2\.0 mg|2 mg/],
    reference: "No, 2.0 mg/kg for chilli powder.",
    split: "test",
  },
  // --- as people type
  {
    id: "sloppy-samples",
    kind: "sloppy",
    question: "smples max value w/o duty??",
    gold: [`${GUIDE}#8`],
    says: [/85/],
    reference: "EUR 85 for each consignment.",
    split: "dev",
  },
  {
    id: "sloppy-notice",
    kind: "sloppy",
    question: "how mny days notice to cancle contract hansen",
    gold: [`${CONTRACT}#4`],
    says: [/60 days|sixty days/i],
    reference: "60 days.",
    split: "test",
  },
  // --- other languages
  {
    id: "hindi-samples",
    kind: "language",
    question: "नॉरलैंड में बिना शुल्क के सैंपल की अधिकतम कीमत कितनी है?",
    gold: [`${GUIDE}#8`],
    says: [/85|८५/, /[\u0900-\u097f]{3}/],
    reference: "EUR 85 for each consignment.",
    split: "dev",
  },
  {
    id: "tamil-lead",
    kind: "language",
    question: "மஞ்சள் தூளில் ஈயத்தின் அதிகபட்ச அளவு என்ன?",
    gold: [`${FOOD}#1`],
    says: [/1\.5/, /[\u0b80-\u0bff]{3}/],
    reference: "1.5 mg/kg.",
    split: "test",
  },
];
