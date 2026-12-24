package dev.niryatpath.rules.lambda;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

class LambdaHandlerTest {

    private static final JsonMapper JSON = JsonMapper.builder().build();
    private final LambdaHandler handler = new LambdaHandler();

    private JsonNode send(String method, String path, String body) throws IOException {
        var http =
                JSON.createObjectNode()
                        .put("method", method)
                        .put("path", path)
                        .put("protocol", "HTTP/1.1")
                        .put("sourceIp", "127.0.0.1");
        var context = JSON.createObjectNode().put("stage", "$default");
        context.set("http", http);
        var headers = JSON.createObjectNode().put("content-type", "application/json");
        var event =
                JSON.createObjectNode()
                        .put("version", "2.0")
                        .put("rawPath", path)
                        .put("rawQueryString", "")
                        .put("body", body)
                        .put("isBase64Encoded", false);
        event.set("headers", headers);
        event.set("requestContext", context);
        var answer = new ByteArrayOutputStream();
        handler.handleRequest(
                new ByteArrayInputStream(JSON.writeValueAsBytes(event)), answer, null);
        return JSON.readTree(answer.toString(StandardCharsets.UTF_8));
    }

    @Test
    void answersARequestOfAFunctionUrl() throws IOException {
        JsonNode answer = send("GET", "/v1/origin/rules/610910", null);
        assertThat(answer.get("statusCode").asInt()).isEqualTo(200);
        assertThat(answer.get("body").asString()).contains("610910");
    }

    @Test
    void refusesABadRequestWithAProblemDocument() throws IOException {
        JsonNode answer = send("POST", "/v1/landed-costs", "{}");
        assertThat(answer.get("statusCode").asInt()).isEqualTo(400);
        assertThat(answer.get("body").asString()).contains("errors");
    }

    @Test
    void warmsUpBeforeThePictureIsTaken() throws IOException {
        handler.beforeCheckpoint(null);
        handler.afterRestore(null);
        assertThat(send("GET", "/v1/origin/rules/091030", null).get("statusCode").asInt())
                .isEqualTo(200);
    }
}
