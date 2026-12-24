package dev.niryatpath.rules.web;

import dev.niryatpath.rules.origin.Material;
import dev.niryatpath.rules.origin.MaterialOrigin;
import dev.niryatpath.rules.origin.MaterialRole;
import dev.niryatpath.rules.origin.Production;
import dev.niryatpath.rules.shared.HsCode;
import jakarta.validation.Valid;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;
import java.math.BigDecimal;
import java.util.List;
import java.util.Set;

/** The JSON body of an origin check. Prices, values and weights must refer to the same quantity. */
public record OriginRequest(
        @NotBlank @Pattern(regexp = CODE, message = "must be an HS code with 6 to 10 digits")
                String hsCode,
        @Size(max = 200) String ruleId,
        @Positive BigDecimal exWorksPrice,
        @Positive BigDecimal fobPrice,
        @Positive BigDecimal netWeightKg,
        @NotEmpty @Size(max = 200) List<@Valid @NotNull Line> materials,
        @Size(max = 60) Set<@NotBlank String> operations) {

    private static final String CODE = "\\d{6,10}";
    private static final String MATERIAL_CODE = "\\d{2,10}";

    /** One material. */
    public record Line(
            @NotBlank @Size(max = 200) String name,
            @NotBlank
                    @Pattern(
                            regexp = MATERIAL_CODE,
                            message = "must be an HS code with 2 to 10 digits")
                    String hsCode,
            @NotNull MaterialOrigin origin,
            MaterialRole role,
            @NotNull @DecimalMin("0") BigDecimal value,
            @DecimalMin("0") BigDecimal weightKg,
            Boolean proofOfOrigin) {

        Material toMaterial() {
            return new Material(
                    name,
                    new HsCode(hsCode),
                    origin,
                    role == null ? MaterialRole.INPUT : role,
                    value,
                    weightKg,
                    Boolean.TRUE.equals(proofOfOrigin));
        }
    }

    Production toProduction() {
        return new Production(
                new HsCode(hsCode),
                exWorksPrice,
                fobPrice,
                netWeightKg,
                materials.stream().map(Line::toMaterial).toList(),
                operations == null ? Set.of() : operations);
    }
}
