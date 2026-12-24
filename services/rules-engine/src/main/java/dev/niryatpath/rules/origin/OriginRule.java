package dev.niryatpath.rules.origin;

import dev.niryatpath.rules.shared.HsCode;
import java.util.List;

/**
 * One row of Annex 3-B.
 *
 * @param condition which goods of this code the row is for, if the annex splits them
 *     ("Embroidered")
 * @param alternatives meeting every requirement of any one alternative is enough (Annex 3-A, Note
 *     2)
 */
public record OriginRule(
        String id,
        String hsFrom,
        String hsTo,
        int level,
        String condition,
        String text,
        String source,
        int page,
        List<List<Requirement>> alternatives) {

    boolean covers(HsCode code) {
        return code.matches(hsFrom + "-" + hsTo);
    }
}
