package dev.niryatpath.rules.web;

import dev.niryatpath.rules.cost.LandedCostCalculator;
import dev.niryatpath.rules.cost.LandedCostRequest;
import dev.niryatpath.rules.cost.LandedCostResult;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

@RestController
class LandedCostController {

    private final LandedCostCalculator calculator;

    LandedCostController(LandedCostCalculator calculator) {
        this.calculator = calculator;
    }

    @PostMapping("/v1/landed-costs")
    LandedCostResult compare(@Valid @RequestBody LandedCostRequest request) {
        return calculator.compare(request);
    }
}
