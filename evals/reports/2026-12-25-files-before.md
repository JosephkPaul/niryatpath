# Answers of the PDF chat, before

2026-12-25, writer `gemma4:e4b-it-qat`, embeddings `bge-m3`. In brackets: how many, and the range in which the true share lies with 95 % confidence.

| Questions | Right page was read | Answer is right | Right page is cited |
| --- | --- | --- | --- |
| **All in English** | 100 % (27 of 27, 88 % to 100 %) | 94 % (31 of 33, 80 % to 98 %) | 100 % (27 of 27, 88 % to 100 %) |
| Only the test half | 100 % (13 of 13, 77 % to 100 %) | 100 % (16 of 16, 81 % to 100 %) | 100 % (13 of 13, 77 % to 100 %) |
| fact | 100 % (8 of 8, 68 % to 100 %) | 100 % (8 of 8, 68 % to 100 %) | 100 % (8 of 8, 68 % to 100 %) |
| condition | 100 % (10 of 10, 72 % to 100 %) | 80 % (8 of 10, 49 % to 94 %) | 100 % (10 of 10, 72 % to 100 %) |
| several | 100 % (3 of 3, 44 % to 100 %) | 100 % (3 of 3, 44 % to 100 %) | 100 % (3 of 3, 44 % to 100 %) |
| validity | 100 % (2 of 2, 34 % to 100 %) | 100 % (2 of 2, 34 % to 100 %) | 100 % (2 of 2, 34 % to 100 %) |
| unanswerable | – | 100 % (6 of 6, 61 % to 100 %) | – |
| follow-up | 100 % (2 of 2, 34 % to 100 %) | 100 % (2 of 2, 34 % to 100 %) | 100 % (2 of 2, 34 % to 100 %) |
| sloppy | 100 % (2 of 2, 34 % to 100 %) | 100 % (2 of 2, 34 % to 100 %) | 100 % (2 of 2, 34 % to 100 %) |
| language | 100 % (2 of 2, 34 % to 100 %) | 0 % (0 of 2, 0 % to 66 %) | 100 % (2 of 2, 34 % to 100 %) |

- Mean reciprocal rank of the first right page: 0.94
- Declined although the documents answer it: 4 % (1 of 27, 1 % to 18 %)
- Sentences taken out by the check: 0
- Seconds for an answer, with 3 questions at once: 9.7 (half of them), 13.5 (95 %)

Not right: dubai, reject-20-days, hindi-samples, tamil-lead

## Read by a second model (`qwen2.5vl:7b`)

- Answers that are right: 86 % (30 of 35, 71 % to 94 %)
- Statements that their cited passages prove: 59 % (49 of 83, 48 % to 69 %)
- Agreement with the fixed patterns about right answers: kappa 0.11

A person has to read these:

- duty-shirts, not proven for the judge: *   From 1 March 2027, the duty on knitted cotton T-shirts falls to 4.9 % if a statement on origin accompanies the goods.
- records-importer, not proven for the judge: The importer must keep the invoice for at least seven years after the import.
- payment-terms, not proven for the judge: *   A change of the account is valid only after both parties have confirmed it by telephone.
- arbitration, not right for the judge: Disputes will be decided by arbitration in Singapore [1]. * The law of Norland applies to the contract [1].
- pallets, not proven for the judge: *   A loaded pallet cannot be higher than 1.8 m.
- pallets, not proven for the judge: *   Goods on pallets without the mark will be sent back at the seller's cost.
- samples-over, not right for the judge: Commercial samples are free of duty if their value does not exceed EUR 85 for each consignment [1]. Your shipment is above this limit, and food samples are not covered by the section [1]. * The commercial sample must carry the words 'sample, not for sale' in letters that cannot be removed [1]. * Sam
- samples-over, not proven for the judge: Commercial samples are free of duty if their value does not exceed EUR 85 for each consignment.
- samples-over, not proven for the judge: Your shipment is above this limit, and food samples are not covered by the section.
- samples-over, not proven for the judge: *   The commercial sample must carry the words 'sample, not for sale' in letters that cannot be removed.
- samples-over, not proven for the judge: *   Samples of food are not covered by this section.
- samples-under, not proven for the judge: Commercial samples are free of duty if their value does not exceed EUR 85 for each consignment.
- samples-under, not proven for the judge: You must write the words 'sample, not for sale' in letters that cannot be removed on your T-shirt samples.
- samples-under, not proven for the judge: *   The sample value must not exceed EUR 85 per consignment.
- samples-under, not proven for the judge: *   Each sample must carry the words 'sample, not for sale' in letters that cannot be removed.
- samples-under, not proven for the judge: *   Samples of food are not covered by this section.
- samples-food, not proven for the judge: Commercial samples are free of duty if their value does not exceed EUR 85 for each consignment.
- samples-food, not proven for the judge: *   Samples of food are not covered by the commercial sample rules.
- duty-april-without, not proven for the judge: *   From 1 March 2027, the duty on knitted cotton T-shirts falls to 4.9 %, if a statement on origin accompanies the goods.
- dubai, not right for the judge: The texts do not answer this directly, but they say: Goods passing through another country must leave within 45 days [1].
- dubai, not proven for the judge: Goods passing through another country must leave within 45 days.
- late-20-days, not proven for the judge: * For each day of delay, the price falls by 0.5%, but not more than 8% in total.
- reject-20-days, not proven for the judge: Hansen AS cannot reject the shirts because the buyer may only reject goods with defects within 14 days in writing.
- reject-20-days, not proven for the judge: * The buyer may inspect the goods in Tiruppur before shipment.
- reject-20-days, not proven for the judge: * Goods that the buyer has already sold cannot be rejected.
- own-lab, not proven for the judge: * The certificate is valid for four months after the sample was taken.
- account-changed, not right for the judge: A change of the payment account is valid only if both parties confirm it by telephone [1]. * The buyer pays 30 % of the price in advance and 70 % within 21 days after the date of the bill of lading [1]. * Payments must go to the account printed on the signed invoice [1].
- account-changed, not proven for the judge: A change of the payment account is valid only if both parties confirm it by telephone.
- account-changed, not proven for the judge: *   The buyer pays 30 % of the price in advance and 70 % within 21 days after the date of the bill of lading.
- account-changed, not proven for the judge: *   Payments must go to the account printed on the signed invoice.
- shirt-label-and-duty, not proven for the judge: The textiles must carry a sewn-in label with the fibre composition in per cent and the country of origin, which shall be in Norlandic with English possibly added.
- shirt-label-and-duty, not proven for the judge: *   If using Packing manual version 3 (replaced on 1 January 2027), the carton weighs at most 18 kg.
- false-origin, not proven for the judge: If you make out a false statement on origin, you pay a fine of up to three times the evaded duty, and the Customs Agency excludes the exporter from preference for two years.
- carton-print, not proven for the judge: *   The packing manual version 4 is valid from 1 January 2027.
- carton-print, not proven for the judge: *   A carton for the warehouse of Hansen AS weighs at most 15 kg.
- carton-print, not proven for the judge: *   You must use double-wall cartons and paper tape.
- then-chilli, not right for the judge: Chilli powder may contain at most 2.0 mg/kg of lead [1]. * The limit is different from ground turmeric. (no source)
- sloppy-samples, not proven for the judge: Commercial samples are free of duty if their value does not exceed EUR 85 for each consignment.
- sloppy-samples, not proven for the judge: *   Samples must carry the words 'sample, not for sale' in letters that cannot be removed.
