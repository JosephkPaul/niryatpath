package dev.niryatpath.rules.origin;

import dev.niryatpath.rules.shared.HsCode;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** Small builder that keeps the origin tests readable. Prices default to 100, weight to 100 kg. */
final class Recipe {

    private final HsCode product;
    private BigDecimal exWorks = BigDecimal.valueOf(100);
    private BigDecimal fob = BigDecimal.valueOf(100);
    private BigDecimal weight = BigDecimal.valueOf(100);
    private final List<Material> materials = new ArrayList<>();
    private final Set<String> steps = new HashSet<>();

    private Recipe(String code) {
        this.product = new HsCode(code);
    }

    static Recipe of(String hsCode) {
        return new Recipe(hsCode);
    }

    Recipe prices(String exWorksPrice, String fobPrice) {
        exWorks = exWorksPrice == null ? null : new BigDecimal(exWorksPrice);
        fob = fobPrice == null ? null : new BigDecimal(fobPrice);
        return this;
    }

    Recipe foreign(String name, String code, String value) {
        return add(
                name, code, MaterialOrigin.NON_ORIGINATING, MaterialRole.INPUT, value, "0", true);
    }

    Recipe foreign(String name, String code, String value, String kg) {
        return add(name, code, MaterialOrigin.NON_ORIGINATING, MaterialRole.INPUT, value, kg, true);
    }

    Recipe foreign(String name, String code, String value, MaterialRole role) {
        return add(name, code, MaterialOrigin.NON_ORIGINATING, role, value, "0", true);
    }

    Recipe grown(String name, String code, String value) {
        return add(
                name, code, MaterialOrigin.WHOLLY_OBTAINED, MaterialRole.INPUT, value, "50", true);
    }

    Recipe made(String name, String code, String value) {
        return add(name, code, MaterialOrigin.ORIGINATING, MaterialRole.INPUT, value, "10", true);
    }

    Recipe madeWithoutProof(String name, String code, String value) {
        return add(name, code, MaterialOrigin.ORIGINATING, MaterialRole.INPUT, value, "10", false);
    }

    Recipe add(
            String name,
            String code,
            MaterialOrigin origin,
            MaterialRole role,
            String value,
            String kg,
            boolean proof) {
        BigDecimal kilos = kg == null ? null : new BigDecimal(kg);
        materials.add(
                new Material(
                        name, new HsCode(code), origin, role, new BigDecimal(value), kilos, proof));
        return this;
    }

    Recipe steps(String... codes) {
        steps.addAll(List.of(codes));
        return this;
    }

    Production build() {
        return new Production(product, exWorks, fob, weight, materials, steps);
    }
}
