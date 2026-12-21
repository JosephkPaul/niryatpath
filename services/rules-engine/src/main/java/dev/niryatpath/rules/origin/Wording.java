package dev.niryatpath.rules.origin;

import java.math.BigDecimal;
import java.util.List;
import java.util.Locale;

/** Small text helpers for explanations. */
final class Wording {

    private Wording() {}

    static String names(List<Material> materials) {
        return String.join(", ", materials.stream().map(Material::name).distinct().toList());
    }

    static String percent(BigDecimal value) {
        return value.stripTrailingZeros().toPlainString() + " %";
    }

    static String steps(List<String> codes) {
        return String.join(
                " + ",
                codes.stream().map(c -> c.toLowerCase(Locale.ROOT).replace('_', ' ')).toList());
    }
}
