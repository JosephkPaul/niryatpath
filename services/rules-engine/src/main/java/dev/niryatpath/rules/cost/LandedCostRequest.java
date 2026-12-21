package dev.niryatpath.rules.cost;

import jakarta.validation.Valid;
import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import java.math.BigDecimal;

/**
 * One shipment, all amounts in euro.
 *
 * @param goodsValue FOB value of the goods
 * @param freight transport from the Indian port to the EU border
 * @param handling port, broker and delivery costs inside the EU
 * @param units number of pieces, kilograms or whatever the buyer counts in
 */
public record LandedCostRequest(
        @NotNull @Positive BigDecimal goodsValue,
        @NotNull @DecimalMin("0") BigDecimal freight,
        @NotNull @DecimalMin("0") BigDecimal insurance,
        @NotNull @DecimalMin("0") BigDecimal handling,
        @NotNull @DecimalMin("0") BigDecimal netWeightKg,
        @NotNull @Positive BigDecimal units,
        @NotNull @DecimalMin("0") @DecimalMax("50") BigDecimal vatPercent,
        @NotNull @Valid DutyRate dutyToday,
        @NotNull @Valid DutyRate dutyUnderAgreement) {}
