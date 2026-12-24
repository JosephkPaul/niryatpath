package dev.niryatpath.rules.origin;

import dev.niryatpath.rules.shared.Percent;
import java.math.BigDecimal;

/** "Min QVC 55 % (FOB)": value that is not foreign is at least this share of the FOB price. */
record MinQualifyingValue(String kind, BigDecimal pct, String text, String relief)
        implements Requirement {

    @Override
    public Check check(Production production) {
        BigDecimal price = production.fobPrice();
        if (price == null) {
            return Check.of(this, Outcome.REVIEW, "Enter the FOB price to run this test.");
        }
        BigDecimal qualifying = price.subtract(production.foreignValue());
        BigDecimal actual = Percent.of(qualifying, price);
        boolean passes = Percent.isAtLeast(qualifying, price, pct);
        return Check.of(
                        this,
                        passes ? Outcome.PASS : Outcome.FAIL,
                        "Indian and EU value is "
                                + Wording.percent(actual)
                                + " of the FOB price. The minimum is "
                                + Wording.percent(pct)
                                + ".")
                .withNumbers(actual, pct);
    }
}
