package dev.niryatpath.rules.cost;

import java.math.BigDecimal;

/**
 * What the buyer pays today and under the agreement.
 *
 * @param priceRoom how much the exporter could add to the FOB value while the buyer's cost stays as
 *     today
 * @param priceRoomPercent the same as a share of the FOB value
 */
public record LandedCostResult(
        Breakdown today,
        Breakdown underAgreement,
        BigDecimal buyerSaves,
        BigDecimal buyerSavesPerUnit,
        BigDecimal priceRoom,
        BigDecimal priceRoomPercent) {

    /**
     * @param customsValue goods, freight and insurance up to the EU border (CIF)
     * @param landedCost what the goods cost the buyer in the warehouse, without VAT
     * @param importVat paid at the border; a VAT-registered buyer normally gets it back
     * @param cashAtImport duty, VAT and handling that the buyer has to pay at import
     */
    public record Breakdown(
            BigDecimal customsValue,
            BigDecimal duty,
            BigDecimal handling,
            BigDecimal landedCost,
            BigDecimal landedCostPerUnit,
            BigDecimal importVat,
            BigDecimal cashAtImport) {}
}
