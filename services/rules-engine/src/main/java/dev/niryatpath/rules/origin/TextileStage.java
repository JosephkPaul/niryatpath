package dev.niryatpath.rules.origin;

import dev.niryatpath.rules.shared.HsCode;
import java.util.List;
import java.util.Set;

/** How far a textile material has been processed. The order runs from fibre to finished article. */
enum TextileStage {
    NOT_TEXTILE(),
    FIBRE("5001-5003", "5101-5105", "5201-5203", "5301-5305", "5501-5507"),
    YARN("5004-5006", "5106-5110", "5204-5207", "5306-5308", "5401-5406", "5508-5511", "5604-5606"),
    FABRIC(
            "5007",
            "5111-5113",
            "5208-5212",
            "5309-5311",
            "5407-5408",
            "5512-5516",
            "5602-5603",
            "58",
            "59",
            "60"),
    ARTICLE("5601", "5607-5609", "57", "61", "62", "63");

    private static final Set<String> MAKES_YARN = Set.of("SPINNING", "EXTRUSION");
    private static final Set<String> MAKES_FABRIC =
            Set.of(
                    "WEAVING",
                    "KNITTING_OR_CROCHETING",
                    "TUFTING",
                    "KNOTTING",
                    "TWISTING",
                    "GIMPING",
                    "MECHANICAL_OPERATION",
                    "YARN_DYEING",
                    "NONWOVEN_FORMATION",
                    "FABRIC_FORMATION",
                    "WADDING_FORMATION");
    private static final Set<String> WORKS_ON_FABRIC =
            Set.of(
                    "MAKING_UP",
                    "EMBROIDERY",
                    "PRINTING",
                    "PRINTING_STANDALONE",
                    "DYEING",
                    "COATING",
                    "LAMINATING",
                    "FLOCKING",
                    "METALISING",
                    "RUBBERISING",
                    "CALENDERING",
                    "TWO_FINISHING_OPERATIONS");

    private final List<String> codes;

    TextileStage(String... codes) {
        this.codes = List.of(codes);
    }

    static TextileStage of(HsCode code) {
        for (TextileStage stage : values()) {
            if (code.matchesAny(stage.codes)) {
                return stage;
            }
        }
        return NOT_TEXTILE;
    }

    /** The most advanced foreign material that a set of steps can start from. */
    static TextileStage acceptedBy(List<String> steps) {
        if (steps.stream().anyMatch(MAKES_YARN::contains)) {
            return FIBRE;
        }
        if (steps.stream().anyMatch(MAKES_FABRIC::contains)) {
            return YARN;
        }
        // Chemical and metal processes are not about textile stages, so nothing is "too advanced"
        // for them.
        return steps.stream().anyMatch(WORKS_ON_FABRIC::contains) ? FABRIC : ARTICLE;
    }

    boolean isAfter(TextileStage other) {
        return compareTo(other) > 0;
    }
}
