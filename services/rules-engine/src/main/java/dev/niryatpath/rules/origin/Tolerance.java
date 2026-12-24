package dev.niryatpath.rules.origin;

import dev.niryatpath.rules.shared.HsCode;
import dev.niryatpath.rules.shared.Percent;
import java.math.BigDecimal;
import java.util.List;
import java.util.Objects;
import java.util.Optional;

/**
 * Small amounts of foreign material that may break a rule (Article 3.4 and Annex 3-A, Notes 7 and
 * 8).
 *
 * <p>Article 3.4 counts <em>all</em> foreign materials, not only the ones that break the rule. If
 * only the latter fit the limit we do not say yes, because customs could read it the strict way.
 */
final class Tolerance {

    record Result(Outcome outcome, String explanation) {}

    private static final BigDecimal FIVE = BigDecimal.valueOf(5);
    private static final BigDecimal NINE = BigDecimal.valueOf(9);
    private static final BigDecimal TEN = BigDecimal.TEN;

    private Tolerance() {}

    static Optional<Result> apply(Production production, List<Material> offending) {
        HsCode product = production.product();
        if (offending.isEmpty()) {
            return Optional.empty();
        }
        if (product.matches("50-63")) {
            return textiles(production, offending);
        }
        if (product.matches("1603-1605")) {
            return Optional.empty(); // processed fish has no tolerance
        }
        if (product.matchesAny(List.of("01-08", "10", "13"))) {
            return byWeight(production, offending, FIVE);
        }
        if (product.matches("09-24")) {
            return byWeight(production, offending, TEN);
        }
        return byValue(production, offending);
    }

    private static Optional<Result> byWeight(
            Production p, List<Material> offending, BigDecimal limit) {
        Optional<BigDecimal> all = p.foreignWeight(List.of());
        if (all.isEmpty() || p.netWeightKg() == null) {
            return Optional.of(
                    new Result(
                            Outcome.REVIEW,
                            "A tolerance of "
                                    + Wording.percent(limit)
                                    + " of the weight may help. Enter the weights to test it (Article 3.4)."));
        }
        BigDecimal broken = sum(offending.stream().map(Material::weightKg).toList());
        return decide(
                Percent.isAtMost(all.get(), p.netWeightKg(), limit),
                Percent.isAtMost(broken, p.netWeightKg(), limit),
                Wording.percent(limit) + " of the product's weight");
    }

    private static Optional<Result> byValue(Production p, List<Material> offending) {
        BigDecimal price = higherPrice(p);
        if (price == null) {
            return Optional.of(
                    new Result(
                            Outcome.REVIEW,
                            "A tolerance of 10 % of the price may help. Enter the price to test it (Article 3.4)."));
        }
        BigDecimal broken = sum(offending.stream().map(Material::value).toList());
        return decide(
                Percent.isAtMost(p.foreignValue(), price, TEN),
                Percent.isAtMost(broken, price, TEN),
                "10 % of the price");
    }

    private static Optional<Result> decide(boolean allFit, boolean offendingFit, String limit) {
        if (allFit) {
            return Optional.of(
                    new Result(
                            Outcome.PASS,
                            "All foreign materials together stay within the tolerance of "
                                    + limit
                                    + " (Article 3.4)."));
        }
        return offendingFit
                ? Optional.of(
                        new Result(
                                Outcome.REVIEW,
                                "The materials that break the rule are within "
                                        + limit
                                        + ", but Article 3.4 counts all foreign materials. Ask customs for a ruling."))
                : Optional.empty();
    }

    private static Optional<Result> textiles(Production p, List<Material> offending) {
        boolean madeUp = p.product().matches("61-63");
        boolean noteEightFits =
                offending.stream()
                        .allMatch(
                                m ->
                                        m.role() != MaterialRole.LINING
                                                && !m.hsCode().sharesPrefix(p.product(), 4));
        BigDecimal price = higherPrice(p);
        BigDecimal value = sum(offending.stream().map(Material::value).toList());
        if (madeUp && noteEightFits && price != null && Percent.isAtMost(value, price, NINE)) {
            return Optional.of(
                    new Result(
                            Outcome.PASS,
                            "The foreign textiles are at most 9 % of the price, which Annex 3-A, Note 8 allows."));
        }
        List<Material> textiles =
                p.materials().stream().filter(m -> m.hsCode().matches("50-63")).toList();
        boolean weightsKnown = textiles.stream().map(Material::weightKg).noneMatch(Objects::isNull);
        if (weightsKnown && textiles.size() > 1) {
            BigDecimal total = sum(textiles.stream().map(Material::weightKg).toList());
            BigDecimal foreign =
                    sum(
                            textiles.stream()
                                    .filter(Material::isForeign)
                                    .map(Material::weightKg)
                                    .toList());
            if (total.signum() > 0 && Percent.isAtMost(foreign, total, TEN)) {
                return Optional.of(
                        new Result(
                                Outcome.REVIEW,
                                "Foreign textiles are at most 10 % of the textile weight. Annex 3-A, Note 7 accepts that"
                                        + " if the product mixes two or more basic fibres, such as cotton and polyester."));
            }
        }
        return Optional.empty();
    }

    /** The article allows either basis, and the FOB price is normally the higher one. */
    private static BigDecimal higherPrice(Production p) {
        if (p.exWorksPrice() == null) {
            return p.fobPrice();
        }
        return p.fobPrice() == null ? p.exWorksPrice() : p.exWorksPrice().max(p.fobPrice());
    }

    private static BigDecimal sum(List<BigDecimal> numbers) {
        return numbers.stream().filter(Objects::nonNull).reduce(BigDecimal.ZERO, BigDecimal::add);
    }
}
