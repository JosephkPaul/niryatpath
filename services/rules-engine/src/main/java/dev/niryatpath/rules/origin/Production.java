package dev.niryatpath.rules.origin;

import dev.niryatpath.rules.shared.HsCode;
import java.math.BigDecimal;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.function.Predicate;

/**
 * What the exporter makes, from what, and how.
 *
 * <p>"Foreign" is our short word for the treaty's "non-originating": not from India or the EU, or
 * not proven to be.
 *
 * @param exWorksPrice price at the factory gate, without export taxes that are refunded; may be
 *     null
 * @param fobPrice price on board at the Indian port; may be null
 * @param netWeightKg weight of the product; may be null
 */
public record Production(
        HsCode product,
        BigDecimal exWorksPrice,
        BigDecimal fobPrice,
        BigDecimal netWeightKg,
        List<Material> materials,
        Set<String> operations) {

    public Production {
        materials = List.copyOf(materials);
        operations = Set.copyOf(operations);
    }

    public Production withoutUnprovenOrigin() {
        return new Production(
                product,
                exWorksPrice,
                fobPrice,
                netWeightKg,
                materials.stream().map(Material::withoutUnprovenOrigin).toList(),
                operations);
    }

    /**
     * Foreign materials that have to pass the product rule, so without packaging and accessories.
     */
    public List<Material> foreignInputs() {
        return materials.stream().filter(m -> m.isForeign() && m.role().mustMeetRule()).toList();
    }

    /** VNM: the value of all foreign materials (Annex 3-A, Note 4). */
    public BigDecimal foreignValue() {
        return sumOfValues(m -> true);
    }

    public BigDecimal foreignValue(List<String> codes) {
        return codes.isEmpty() ? foreignValue() : sumOfValues(m -> m.hsCode().matchesAny(codes));
    }

    private BigDecimal sumOfValues(Predicate<Material> filter) {
        return materials.stream()
                .filter(m -> m.isForeign() && m.role().countsTowardsValue())
                .filter(filter)
                .map(Material::value)
                .reduce(BigDecimal.ZERO, BigDecimal::add);
    }

    /** Weight of foreign inputs, or empty if one of them has no weight. */
    public Optional<BigDecimal> foreignWeight(List<String> codes) {
        List<BigDecimal> weights =
                foreignInputs().stream()
                        .filter(m -> codes.isEmpty() || m.hsCode().matchesAny(codes))
                        .map(Material::weightKg)
                        .toList();
        return weights.stream().anyMatch(Objects::isNull)
                ? Optional.empty()
                : Optional.of(weights.stream().reduce(BigDecimal.ZERO, BigDecimal::add));
    }

    public boolean isWhollyObtained() {
        return !materials.isEmpty()
                && materials.stream()
                        .filter(m -> m.role().mustMeetRule())
                        .allMatch(m -> m.origin() == MaterialOrigin.WHOLLY_OBTAINED);
    }
}
