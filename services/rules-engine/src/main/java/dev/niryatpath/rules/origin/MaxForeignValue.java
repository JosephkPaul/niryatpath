package dev.niryatpath.rules.origin;

import dev.niryatpath.rules.shared.Percent;
import java.math.BigDecimal;

/** "MaxNOM 50 % (EXW)": foreign materials are at most this share of the ex-works price. */
record MaxForeignValue(String kind, BigDecimal pct, String text, String relief)
        implements Requirement {

    @Override
    public Check check(Production production) {
        BigDecimal price = production.exWorksPrice();
        if (price == null) {
            return Check.of(this, Outcome.REVIEW, "Enter the ex-works price to run this test.");
        }
        BigDecimal foreign = production.foreignValue();
        BigDecimal actual = Percent.of(foreign, price);
        boolean passes = Percent.isAtMost(foreign, price, pct);
        return Check.of(
                        this,
                        passes ? Outcome.PASS : Outcome.FAIL,
                        "Foreign materials are "
                                + Wording.percent(actual)
                                + " of the ex-works price. The limit is "
                                + Wording.percent(pct)
                                + ".")
                .withNumbers(actual, pct);
    }
}
