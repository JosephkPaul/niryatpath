package dev.niryatpath.rules.cost;

import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotNull;
import java.math.BigDecimal;

/**
 * An EU duty: a percentage of the customs value plus, for some goods, an amount per 100 kg.
 *
 * @param percent for example 9.6 for 9.6 %
 * @param perHundredKg amount in euro, 0 if there is none
 */
public record DutyRate(
        @NotNull @DecimalMin("0") BigDecimal percent,
        @NotNull @DecimalMin("0") BigDecimal perHundredKg) {}
