package dev.niryatpath.rules.origin;

import dev.niryatpath.rules.shared.Percent;
import java.math.BigDecimal;
import java.util.List;
import java.util.Optional;

/** "The weight of non-originating sugar does not exceed 40 % of the weight of the product." */
record MaxForeignWeight(String kind, BigDecimal pct, List<String> codes, String text, String relief)
        implements Requirement {

    public MaxForeignWeight {
        codes = codes == null ? List.of() : List.copyOf(codes);
    }

    @Override
    public Check check(Production production) {
        Optional<BigDecimal> weight = production.foreignWeight(codes);
        String what =
                codes.isEmpty()
                        ? "Foreign materials"
                        : "Foreign materials of HS " + String.join(", ", codes);
        if (weight.isPresent() && weight.get().signum() == 0) {
            return Check.of(this, Outcome.PASS, what + " are not used.")
                    .withNumbers(BigDecimal.ZERO, pct);
        }
        if (weight.isEmpty() || production.netWeightKg() == null) {
            return Check.of(
                    this,
                    Outcome.REVIEW,
                    "Enter the weight of the product and of each foreign material to run this test.");
        }
        BigDecimal actual = Percent.of(weight.get(), production.netWeightKg());
        boolean passes = Percent.isAtMost(weight.get(), production.netWeightKg(), pct);
        return Check.of(
                        this,
                        passes ? Outcome.PASS : Outcome.FAIL,
                        what
                                + " are "
                                + Wording.percent(actual)
                                + " of the product's weight. The limit is "
                                + Wording.percent(pct)
                                + ".")
                .withNumbers(actual, pct);
    }
}
