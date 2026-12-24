package dev.niryatpath.rules.origin;

import dev.niryatpath.rules.shared.HsCode;
import java.util.List;

/** An easier rule for a limited yearly volume (Appendix 3-B-4). */
public record OriginQuota(
        String id,
        List<String> hs,
        int tonnesPerYear,
        String statementPhrase,
        List<List<Requirement>> alternatives) {

    boolean covers(HsCode code) {
        return code.matchesAny(hs);
    }
}
