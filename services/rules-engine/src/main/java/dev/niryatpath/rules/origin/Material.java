package dev.niryatpath.rules.origin;

import dev.niryatpath.rules.shared.HsCode;
import java.math.BigDecimal;

/**
 * One line of the bill of materials. Value is the customs value, including freight to the Indian
 * port.
 */
public record Material(
        String name,
        HsCode hsCode,
        MaterialOrigin origin,
        MaterialRole role,
        BigDecimal value,
        BigDecimal weightKg,
        boolean proofOfOrigin) {

    boolean isForeign() {
        return origin == MaterialOrigin.NON_ORIGINATING;
    }

    /** The same material if its origin cannot be proven: it then counts as non-originating. */
    Material withoutUnprovenOrigin() {
        return isForeign() || proofOfOrigin
                ? this
                : new Material(
                        name, hsCode, MaterialOrigin.NON_ORIGINATING, role, value, weightKg, false);
    }
}
