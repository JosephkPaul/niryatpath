package dev.niryatpath.rules.origin;

import java.util.ArrayList;
import java.util.List;

/**
 * CC, CTH, CTSH: every foreign material has a different chapter, heading or subheading than the
 * product.
 *
 * @param codes materials the rule excludes even if their code differs ("CTH except from heading
 *     64.06")
 */
record TariffShift(String kind, List<String> codes, String text, String relief)
        implements Requirement {

    private enum Level {
        CC(2, "chapter"),
        CTH(4, "heading"),
        CTSH(6, "subheading");

        final int digits;
        final String noun;

        Level(int digits, String noun) {
            this.digits = digits;
            this.noun = noun;
        }
    }

    public TariffShift {
        codes = codes == null ? List.of() : List.copyOf(codes);
    }

    @Override
    public boolean allowsTolerance() {
        return true;
    }

    @Override
    public Check check(Production production) {
        Level level = Level.valueOf(kind);
        List<Material> sameCode = new ArrayList<>();
        List<Material> excluded = new ArrayList<>();
        List<Material> tooShort = new ArrayList<>();
        for (Material material : production.foreignInputs()) {
            if (material.hsCode().sharesPrefix(production.product(), level.digits)) {
                sameCode.add(material);
            } else if (material.hsCode().matchesAny(codes)) {
                excluded.add(material);
            } else if (material.hsCode().length() < level.digits
                    && production
                            .product()
                            .sharesPrefix(material.hsCode(), material.hsCode().length())) {
                tooShort.add(material);
            }
        }
        if (!sameCode.isEmpty()) {
            return Check.of(
                            this,
                            Outcome.FAIL,
                            "These foreign materials have the same "
                                    + level.noun
                                    + " as the product ("
                                    + production.product().digits().substring(0, level.digits)
                                    + "): "
                                    + Wording.names(sameCode)
                                    + ".")
                    .withOffending(join(sameCode, excluded));
        }
        if (!excluded.isEmpty()) {
            return Check.of(
                            this,
                            Outcome.FAIL,
                            "The rule does not accept foreign materials of HS "
                                    + String.join(", ", codes)
                                    + ": "
                                    + Wording.names(excluded)
                                    + ".")
                    .withOffending(excluded);
        }
        if (!tooShort.isEmpty()) {
            return Check.of(
                    this,
                    Outcome.REVIEW,
                    "Give at least "
                            + level.digits
                            + " digits of the HS code for: "
                            + Wording.names(tooShort)
                            + ".");
        }
        return Check.of(
                this,
                Outcome.PASS,
                "Every foreign material has a different " + level.noun + " than the product.");
    }

    private static List<Material> join(List<Material> first, List<Material> second) {
        List<Material> all = new ArrayList<>(first);
        all.addAll(second);
        return all;
    }
}
