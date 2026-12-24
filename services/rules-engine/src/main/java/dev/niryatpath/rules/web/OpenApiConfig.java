package dev.niryatpath.rules.web;

import io.swagger.v3.oas.models.OpenAPI;
import io.swagger.v3.oas.models.info.Info;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
class OpenApiConfig {

    @Bean
    OpenAPI description(@Value("${engine.version}") String version) {
        return new OpenAPI()
                .info(
                        new Info()
                                .title("NiryatPath rules engine")
                                .version(version)
                                .description(
                                        "Origin decisions under the India-EU Free Trade Agreement, and landed cost."));
    }
}
