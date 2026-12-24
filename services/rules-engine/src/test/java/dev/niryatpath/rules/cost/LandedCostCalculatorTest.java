package dev.niryatpath.rules.cost;

import static org.assertj.core.api.Assertions.assertThat;

import java.math.BigDecimal;
import org.junit.jupiter.api.Test;

class LandedCostCalculatorTest {

    private final LandedCostCalculator calculator = new LandedCostCalculator();

    private static DutyRate duty(String percent, String perHundredKg) {
        return new DutyRate(new BigDecimal(percent), new BigDecimal(perHundredKg));
    }

    private static LandedCostRequest shipment(DutyRate today, DutyRate agreement) {
        return new LandedCostRequest(
                new BigDecimal("10000"),
                new BigDecimal("600"),
                new BigDecimal("50"),
                new BigDecimal("400"),
                new BigDecimal("2000"),
                new BigDecimal("2500"),
                new BigDecimal("19"),
                today,
                agreement);
    }

    @Test
    void dutyIsChargedOnGoodsFreightAndInsurance() {
        LandedCostResult result = calculator.compare(shipment(duty("9.6", "0"), duty("0", "0")));
        assertThat(result.today().customsValue()).isEqualByComparingTo("10650");
        assertThat(result.today().duty()).isEqualByComparingTo("1022.40");
        assertThat(result.today().landedCost()).isEqualByComparingTo("12072.40");
        assertThat(result.today().importVat()).isEqualByComparingTo("2293.76");
        assertThat(result.underAgreement().landedCostPerUnit()).isEqualByComparingTo("4.42");
        assertThat(result.buyerSaves()).isEqualByComparingTo("1022.40");
        assertThat(result.priceRoomPercent()).isEqualByComparingTo("10.2");
    }

    @Test
    void specificDutiesUseTheWeight() {
        LandedCostResult result = calculator.compare(shipment(duty("5", "20"), duty("0", "20")));
        assertThat(result.today().duty()).isEqualByComparingTo("932.50"); // 532.50 + 400
        assertThat(result.underAgreement().duty()).isEqualByComparingTo("400");
    }

    @Test
    void usingTheWholePriceRoomLeavesTheBuyerWhereTheyAreToday() {
        LandedCostRequest before = shipment(duty("12", "0"), duty("4.5", "0"));
        LandedCostResult result = calculator.compare(before);
        LandedCostRequest raised =
                new LandedCostRequest(
                        before.goodsValue().add(result.priceRoom()),
                        before.freight(),
                        before.insurance(),
                        before.handling(),
                        before.netWeightKg(),
                        before.units(),
                        before.vatPercent(),
                        before.dutyToday(),
                        before.dutyUnderAgreement());
        BigDecimal newCost = calculator.compare(raised).underAgreement().landedCost();
        assertThat(newCost).isLessThanOrEqualTo(result.today().landedCost());
        assertThat(result.today().landedCost().subtract(newCost))
                .isLessThan(new BigDecimal("0.03"));
    }
}
