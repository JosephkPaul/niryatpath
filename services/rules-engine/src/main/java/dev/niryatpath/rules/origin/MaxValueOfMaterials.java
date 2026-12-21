package dev.niryatpath.rules.origin;

import dev.niryatpath.rules.shared.Percent;
import java.math.BigDecimal;
import java.util.List;

/**
 * A value cap on some materials, as a share of the ex-works price or, alternatively, of the FOB
 * price.
 */
record MaxValueOfMaterials(
        String kind,
        BigDecimal pct,
        BigDecimal pctFob,
        List<String> codes,
        String text,
        String relief)
        implements Requirement {

    public MaxValueOfMaterials {
        codes = codes == null ? List.of() : List.copyOf(codes);
    }

    @Override
    public Check check(Production production) {
        BigDecimal exWorks = production.exWorksPrice();
        BigDecimal fob = production.fobPrice();
        if (exWorks == null && fob == null) {
            return Check.of(
                    this, Outcome.REVIEW, "Enter the ex-works or FOB price to run this test.");
        }
        BigDecimal value = production.foreignValue(codes);
        boolean passes =
                (exWorks != null && Percent.isAtMost(value, exWorks, pct))
                        || (fob != null && Percent.isAtMost(value, fob, pctFob));
        BigDecimal actual = Percent.of(value, exWorks != null ? exWorks : fob);
        BigDecimal limit = exWorks != null ? pct : pctFob;
        String basis = exWorks != null ? "ex-works" : "FOB";
        return Check.of(
                        this,
                        passes ? Outcome.PASS : Outcome.FAIL,
                        "The foreign materials this rule limits are "
                                + Wording.percent(actual)
                                + " of the "
                                + basis
                                + " price. The limit is "
                                + Wording.percent(limit)
                                + ".")
                .withNumbers(actual, limit);
    }
}
