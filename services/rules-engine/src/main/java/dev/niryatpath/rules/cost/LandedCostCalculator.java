package dev.niryatpath.rules.cost;

import dev.niryatpath.rules.cost.LandedCostResult.Breakdown;
import java.math.BigDecimal;
import java.math.MathContext;
import java.math.RoundingMode;
import org.springframework.stereotype.Service;

/** Compares the buyer's cost before and after the duty cut. */
@Service
public class LandedCostCalculator {

    private static final BigDecimal HUNDRED = BigDecimal.valueOf(100);
    private static final MathContext PRECISE = MathContext.DECIMAL64;

    public LandedCostResult compare(LandedCostRequest r) {
        Breakdown today = breakdown(r, r.dutyToday());
        Breakdown agreement = breakdown(r, r.dutyUnderAgreement());
        BigDecimal saved = today.landedCost().subtract(agreement.landedCost());
        BigDecimal room = priceRoom(r, saved);
        return new LandedCostResult(
                today,
                agreement,
                saved,
                money(saved.divide(r.units(), PRECISE)),
                room,
                room.multiply(HUNDRED).divide(r.goodsValue(), 1, RoundingMode.HALF_UP));
    }

    private static Breakdown breakdown(LandedCostRequest r, DutyRate rate) {
        BigDecimal customsValue = r.goodsValue().add(r.freight()).add(r.insurance());
        BigDecimal duty =
                money(
                        share(customsValue, rate.percent())
                                .add(share(r.netWeightKg(), rate.perHundredKg())));
        BigDecimal landed = customsValue.add(duty).add(r.handling());
        // EU import VAT is charged on the customs value plus duty plus costs up to the first
        // destination.
        BigDecimal vat = money(share(landed, r.vatPercent()));
        return new Breakdown(
                money(customsValue),
                duty,
                money(r.handling()),
                money(landed),
                money(landed.divide(r.units(), PRECISE)),
                vat,
                money(duty.add(vat).add(r.handling())));
    }

    /**
     * Raising the FOB value by x also raises the duty, so the buyer's cost grows by x × (1 + rate).
     * The saving is used up when x = saving / (1 + rate).
     */
    private static BigDecimal priceRoom(LandedCostRequest r, BigDecimal saved) {
        BigDecimal factor =
                BigDecimal.ONE.add(r.dutyUnderAgreement().percent().divide(HUNDRED, PRECISE));
        return saved.divide(factor, 2, RoundingMode.DOWN);
    }

    private static BigDecimal share(BigDecimal amount, BigDecimal percent) {
        return amount.multiply(percent).divide(HUNDRED, PRECISE);
    }

    private static BigDecimal money(BigDecimal value) {
        return value.setScale(2, RoundingMode.HALF_UP);
    }
}
