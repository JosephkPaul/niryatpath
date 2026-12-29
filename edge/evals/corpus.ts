/**
 * The documents of the evaluation. All of them are invented, and so are the country Norland and its rules. That is on
 * purpose: a model cannot know them from its training, so a right answer can only come from the passages. Some rules
 * differ from the real ones ("seven years" and not five), so that an answer from memory is found out.
 */

import type { Passage } from "../../web/src/files/contract.ts";

export type Page = [page: number, heading: string, text: string];

export const CORPUS: Record<string, Page[]> = {
  "Norland import guide 2026.pdf": [
    [
      2,
      "Section 1 Registration of importers",
      "Every importer needs a Norland Import Number before the first consignment arrives. The Customs Agency issues the number within 9 working days after a complete application. The application costs EUR 140. A foreign exporter does not need a number of its own.",
    ],
    [
      5,
      "Section 2 Customs duties",
      "Knitted cotton T-shirts pay a customs duty of 7.4 % of the customs value. Handbags of leather pay 3.1 %. Ground turmeric is free of duty. From 1 March 2027 the duty on knitted cotton T-shirts falls to 4.9 %, if a statement on origin accompanies the goods.",
    ],
    [
      8,
      "Section 3 Commercial samples",
      "Commercial samples are free of duty if their value does not exceed EUR 85 for each consignment. Each sample shall carry the words 'sample, not for sale' in letters that cannot be removed. Samples of food are not covered by this section.",
    ],
    [
      11,
      "Section 4 Keeping of records",
      "The importer shall keep the invoice, the transport document and the statement on origin for at least seven years after the import. The exporter shall keep a copy of the statement on origin for at least four years after it was made out.",
    ],
    [
      14,
      "Section 5 Labels",
      "Textiles shall carry a sewn-in label with the fibre composition in per cent and the country of origin. The label shall be in Norlandic. English may be added. Labels of food shall show allergens in bold letters.",
    ],
    [
      17,
      "Section 6 Transport through other countries",
      "Goods may pass through another country and may be transhipped there, provided that they remain under customs supervision, are not altered and leave that country within 45 days. The importer proves this with a single transport document or a certificate of the customs authority there.",
    ],
    [
      20,
      "Section 7 False statements",
      "Whoever makes out a false statement on origin pays a fine of up to three times the evaded duty. The Customs Agency shall exclude the exporter from the preference for two years. An error that the exporter reports before a check is not punished.",
    ],
  ],
  "Contract Meera Textiles and Hansen AS.pdf": [
    [
      1,
      "Clause 1 Goods and price",
      "Meera Textiles, Tiruppur, sells 12,000 knitted cotton T-shirts to Hansen AS, Norland. The price is EUR 3.85 for each piece, FOB Chennai (Incoterms 2020). The buyer pays the freight and the insurance from Chennai.",
    ],
    [
      2,
      "Clause 2 Payment",
      "The buyer pays 30 % of the price in advance and 70 % within 21 days after the date of the bill of lading. Payments go to the account that is printed on the signed invoice. A change of the account is valid only after both parties have confirmed it by telephone.",
    ],
    [
      2,
      "Clause 3 Delivery",
      "The seller hands over the goods on board before 15 April 2027. For each day of delay the price falls by 0.5 %, but by not more than 8 % in total. Delay caused by a strike in the port does not count.",
    ],
    [
      3,
      "Clause 4 Inspection",
      "The buyer may inspect the goods in Tiruppur before shipment. After arrival the buyer may reject goods with defects within 14 days in writing. Goods that the buyer has already sold cannot be rejected.",
    ],
    [
      4,
      "Clause 5 Disputes and end of the contract",
      "The law of Norland applies. Disputes are decided by arbitration in Singapore in the English language. Each party may end the contract with a notice of 60 days.",
    ],
  ],
  "Packing manual Hansen AS, version 3, replaced on 1 January 2027.pdf": [
    [
      4,
      "3. Cartons",
      "A carton for the warehouse of Hansen AS weighs at most 18 kg. Use double-wall cartons and paper tape. Print the order number on two sides.",
    ],
  ],
  "Packing manual Hansen AS, version 4, valid from 1 January 2027.pdf": [
    [
      4,
      "3. Cartons",
      "A carton for the warehouse of Hansen AS weighs at most 15 kg. Use double-wall cartons and paper tape. Print the order number on two sides and add the code of the size.",
    ],
    [
      6,
      "4. Pallets",
      "Wooden pallets shall be treated with heat and marked according to ISPM 15. A loaded pallet is not higher than 1.8 m. Goods on pallets without the mark are sent back at the cost of the seller.",
    ],
  ],
  "Food safety circular 14.pdf": [
    [
      1,
      "1. Limits for spices",
      "Ground turmeric may contain at most 1.5 mg/kg of lead and at most 10 µg/kg of aflatoxins. Chilli powder may contain at most 2.0 mg/kg of lead. Sudan dyes are not allowed in any amount.",
    ],
    [
      2,
      "2. Certificates of analysis",
      "Each consignment of spices needs a certificate of analysis from an accredited laboratory. The certificate is valid for four months after the sample was taken. A certificate of the producer's own laboratory is not accepted.",
    ],
    [
      3,
      "3. Controls at the border",
      "The authority takes samples from 20 % of the consignments of ground turmeric. The importer pays EUR 260 for each control. If a limit is exceeded, the consignment is destroyed or sent back within 30 days.",
    ],
  ],
};

export const passagesOf = (pages: Page[]): Passage[] =>
  pages.map(([page, heading, text]) => ({ page, heading, text, boxes: [], scanned: false }));
